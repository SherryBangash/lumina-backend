"""AI Gift Concierge — Phase 4: Social Commerce & Viral Discovery.

Implements deep personality-based gift matching and viral group buy logic.
"""

import json
import logging
import re
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc, func, or_
from sqlalchemy.orm import Session

from app.models import (
    ConversationHistory,
    Order,
    OrderItem,
    Product,
    Category,
    GroupBuySession,
)
from app.schemas.concierge import (
    ConciergeAction,
    ConciergeActionResponse,
    ProductSuggestion,
    OrderSummary,
    ValidationResult,
    ValidationStatus,
    ExecutionStatus,
    ToolCall,
)
from app.services.ai_engine import get_ai_engine
from app.utils.datetime import utc_now, utc_now_iso

logger = logging.getLogger(__name__)


class GiftConciergeEngine:
    """Specialized engine for Phase 4: Finding the perfect gift."""

    def __init__(self, db: Session, ai_engine: Any):
        self.db = db
        self.ai = ai_engine

    def resolve_gift_intent(self, user_id: int, message: str, reasoning: List[str]) -> ConciergeActionResponse:
        """Deep personality-to-product mapping for gifting."""
        reasoning.append("Phase 4: Initiating AI Gift Matchmaker...")
        
        # 1. Analyze recipient profile
        # Message may contain "for a gamer", "loves gardening", "30th birthday"
        # We transform this into a discovery prompt
        search_query = message
        if "gift for" in message.lower():
            search_query = message.lower().split("gift for")[-1].strip()
            reasoning.append(f"Extracted recipient profile: '{search_query}'")
        
        # 2. Semantic Search (Vector)
        vector_results = self.ai.search_products(search_query, limit=12)
        
        products = []
        for res in vector_results:
            p = self.db.query(Product).filter(Product.id == res["product_id"], Product.is_active == True).first()
            if p: products.append(p)
            
        if not products:
            return ConciergeActionResponse(
                action=ConciergeAction.ASK_GENERAL,
                assistant_message="I tried to find the perfect gift, but I'm coming up empty. Could you tell me more about their hobbies or the occasion?",
                reasoning="Gift discovery returned 0 viable results."
            )
            
        suggestions = []
        for p in products[:4]:
            suggestion = self._to_suggestion(p)
            # Add gifting reasoning tag
            # In a real LLM setup, this would be a personalized reason
            suggestions.append(suggestion)

        # 3. Viral Opportunity: Suggest Group Buy
        hero_product = products[0]
        viral_msg = f"I've curated a few items for **{search_query}**. My top pick is the **{hero_product.name}**. "
        viral_msg += "\n\n💡 **Viral Tip:** This item is eligible for a **Group Buy Quest**. You can invite 4 friends and get it for 20% off!"

        return ConciergeActionResponse(
            action=ConciergeAction.SEARCH,
            assistant_message=viral_msg,
            suggested_products=suggestions,
            reasoning=f"Gift logic matched '{search_query}' to {len(suggestions)} items with Group Buy upsell."
        )

    def _to_suggestion(self, product: Product) -> ProductSuggestion:
        img = None
        if product.image_urls:
            try:
                urls = json.loads(product.image_urls) if isinstance(product.image_urls, str) else product.image_urls
                img = urls[0] if urls else None
            except: pass
            
        return ProductSuggestion(
            product_id=product.id,
            name=product.name,
            description=product.description[:120] + "...",
            price_cents=product.price_cents,
            rating_avg=product.rating_avg or 0,
            rating_count=product.rating_count or 0,
            in_stock=product.stock > 0,
            image_url=img
        )


class ConciergeOrchestrator:
    """Enterprise-grade concierge combining logic, voice-readiness, and semantic search."""

    def __init__(self, db: Session):
        self.db = db
        self.ai_engine = get_ai_engine()
        self.gift_engine = GiftConciergeEngine(db, self.ai_engine)

    def handle_request(
        self,
        user_id: int,
        message: str,
        conversation_id: Optional[str] = None,
        image_base64: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> ConciergeActionResponse:
        """Process a user message (text or voice-transcribed) and return an agentic response."""
        
        # 1. Session Setup
        if not conversation_id:
            conversation_id = str(uuid.uuid4())
        
        # 2. Semantic Intent Detection
        intent, confidence = self._detect_intent(message)
        entities = self._extract_entities(message)
        
        reasoning = [
            f"Detected primary intent: {intent.value} (conf: {confidence})",
            f"Extracted entities: {list(entities.keys())}"
        ]

        # 3. Phase 4: Gifting Special Handling
        if "gift" in message.lower() or intent == ConciergeAction.SEARCH:
            # Let the gift engine try to handle it if it smells like gifting
            if "for" in message.lower() and len(message.split()) > 4:
                return self.gift_engine.resolve_gift_intent(user_id, message, reasoning)

        # Standard Execution Path
        response = self._execute_intent(user_id, intent, message, entities, reasoning)
        
        # Metadata Enrichment
        response.conversation_id = conversation_id
        response.confidence_score = confidence
        response.reasoning_steps = reasoning
        response.timestamp = utc_now_iso()
        
        # Semantic Search Augmentation
        if intent == ConciergeAction.SEARCH and not response.suggested_products:
            response = self._trigger_semantic_fallback(message, response, reasoning)

        # Voice-First Charisma
        response.assistant_message = self._format_for_voice(response.assistant_message)
        
        return response

    def _detect_intent(self, message: str) -> Tuple[ConciergeAction, float]:
        """Hybrid intent detection logic."""
        msg = message.lower()
        
        patterns = {
            ConciergeAction.SEARCH: [r"find", r"search", r"looking for", r"show me", r"need a", r"want a", r"gift"],
            ConciergeAction.ADD_TO_CART: [r"add to cart", r"buy", r"purchase", r"order this"],
            ConciergeAction.COMPARE: [r"compare", r"vs", r"difference", r"better than"],
            ConciergeAction.QUERY_ORDER: [r"my order", r"track", r"where is my", r"status of"],
            ConciergeAction.SCHEDULE_DELIVERY: [r"schedule", r"deliver", r"weekly", r"monthly"]
        }
        
        for intent, regexes in patterns.items():
            for reg in regexes:
                if re.search(reg, msg):
                    return intent, 0.90
        
        if len(message.split()) > 3:
            return ConciergeAction.SEARCH, 0.70
            
        return ConciergeAction.ASK_GENERAL, 1.0

    def _extract_entities(self, message: str) -> Dict[str, Any]:
        """Extract prices, quantities, and keywords."""
        entities = {}
        msg = message.lower()
        
        # Price
        price_match = re.search(r"under \$?(\d+)", msg)
        if price_match:
            entities["max_price"] = float(price_match.group(1))
            
        # Keywords 
        entities["keywords"] = message
        
        return entities

    def _execute_intent(
        self, user_id: int, intent: ConciergeAction, message: str, entities: Dict, reasoning: List[str]
    ) -> ConciergeActionResponse:
        """Route to specialized executors."""
        if intent == ConciergeAction.SEARCH:
            return self._execute_semantic_search(message, entities, reasoning)
        elif intent == ConciergeAction.QUERY_ORDER:
            return self._execute_order_query(user_id, reasoning)
        elif intent == ConciergeAction.ADD_TO_CART:
            return self._execute_add_to_cart(message, entities, reasoning)
        
        return ConciergeActionResponse(
            action=ConciergeAction.ASK_GENERAL,
            assistant_message="Hello! I'm your Lumina Concierge. How can I assist with your shopping today?",
            reasoning="No specific actionable intent matched; showing greeting."
        )

    def _execute_semantic_search(self, query: str, entities: Dict, reasoning: List[str]) -> ConciergeActionResponse:
        """PHASE 2/4 CORE: Semantic Vector Discovery."""
        reasoning.append("Triggering Vector Search Bridge...")
        vector_results = self.ai_engine.search_products(query, limit=10)
        
        products = []
        for res in vector_results:
            p = self.db.query(Product).filter(Product.id == res["product_id"], Product.is_active == True).first()
            if not p: continue
            if "max_price" in entities and p.price_cents / 100 > entities["max_price"]: continue
            products.append(self._to_suggestion(p))
            
        if not products:
            return ConciergeActionResponse(
                action=ConciergeAction.SEARCH,
                assistant_message="I searched our catalog but couldn't find a perfect match. Could you try describing it differently?",
                reasoning="Semantic search returned 0 filtered results."
            )

        return ConciergeActionResponse(
            action=ConciergeAction.SEARCH,
            assistant_message=f"I found {len(products)} products that match your request based on our AI discovery.",
            suggested_products=products[:5],
            reasoning=f"Semantic discovery matched {len(products)} items."
        )

    def _execute_order_query(self, user_id: int, reasoning: List[str]) -> ConciergeActionResponse:
        """Execute order history retrieval."""
        orders = self.db.query(Order).filter(Order.customer_id == user_id).order_by(desc(Order.created_at)).limit(5).all()
        if not orders:
            return ConciergeActionResponse(
                action=ConciergeAction.QUERY_ORDER,
                assistant_message="You haven't placed any orders yet. Once you do, I'll track them for you here!",
                reasoning="Checked DB for orders; count is 0."
            )
        summaries = [OrderSummary(
            order_id=o.id,
            status=o.status.value if hasattr(o.status, 'value') else str(o.status),
            total_cents=o.total_cents,
            item_count=len(o.order_items) if hasattr(o, 'order_items') else 0,
            created_at=o.created_at.isoformat(),
            payment_status=o.payment_status.value if hasattr(o.payment_status, 'value') else str(o.payment_status)
        ) for o in orders]
        return ConciergeActionResponse(
            action=ConciergeAction.QUERY_ORDER,
            assistant_message=f"I found {len(summaries)} recent orders in your history.",
            order_results=summaries,
            reasoning=f"Retrieved {len(summaries)} orders from database."
        )

    def _execute_add_to_cart(self, message: str, entities: Dict, reasoning: List[str]) -> ConciergeActionResponse:
        """Combine search with intent to add."""
        search_res = self._execute_semantic_search(message, entities, reasoning)
        if not search_res.suggested_products: return search_res
        top_product = search_res.suggested_products[0]
        qty = entities.get("quantity", 1)
        return ConciergeActionResponse(
            action=ConciergeAction.ADD_TO_CART,
            product_id=top_product.product_id,
            quantity=qty,
            assistant_message=f"I've found the best match: **{top_product.name}**. Shall I add {qty} to your cart?",
            suggested_products=[top_product],
            reasoning=f"Matched '{top_product.name}' as best candidate for cart addition."
        )

    def _to_suggestion(self, product: Product) -> ProductSuggestion:
        img = None
        if product.image_urls:
            try:
                urls = json.loads(product.image_urls) if isinstance(product.image_urls, str) else product.image_urls
                img = urls[0] if urls else None
            except: pass
        return ProductSuggestion(
            product_id=product.id,
            name=product.name,
            description=product.description[:120] + "...",
            price_cents=product.price_cents,
            rating_avg=product.rating_avg or 0,
            rating_count=product.rating_count or 0,
            in_stock=product.stock > 0,
            image_url=img
        )

    def _format_for_voice(self, message: str) -> str:
        """Cleans up text for better text-to-speech results."""
        msg = message.replace("**", "").replace("__", "")
        return msg

    def _trigger_semantic_fallback(self, query: str, original_response: ConciergeActionResponse, reasoning: List[str]) -> ConciergeActionResponse:
        """Last-resort fallback to vector search."""
        reasoning.append("Primary match failed. Falling back to deep semantic bridge...")
        return self._execute_semantic_search(query, {}, reasoning)
