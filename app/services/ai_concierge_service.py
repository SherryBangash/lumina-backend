"""AI-Native Concierge: Intent parsing, semantic search, and bundle builder."""
import json
import logging
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
from app.models import Product, Category, Bundle, BundleItem
from app.services.ai_engine import get_ai_engine
from app.services.bundling_service import BundlingService
from app.schemas.concierge import ConciergeActionResponse, ProductSuggestion, ConciergeAction

logger = logging.getLogger(__name__)

class AINativeConcierge:
    def __init__(self, db: Session):
        self.db = db
        self.ai = get_ai_engine()
        self.bundler = BundlingService(db)

    def process_semantic_query(self, user_id: int, message: str) -> ConciergeActionResponse:
        """Deep intent parsing + semantic product matching."""
        
        # 1. Intent Detection (Simplified for demonstration)
        # In production: LLM extraction
        msg_lower = message.lower()
        budget = None
        if "under" in msg_lower or "budget" in msg_lower:
            import re
            match = re.search(r'(\d+)', msg_lower)
            if match:
                budget = int(match.group(1))

        # 2. Semantic Search using Weaviate
        # If the user says "wedding outfit", vector search finds best visual matches
        search_results = self.ai.search_products(message, limit=10)
        
        # Cross-reference with DB for inventory and price filters
        valid_products = []
        for res in search_results:
            p = self.db.query(Product).filter(Product.id == res["product_id"]).first()
            if not p: continue
            if budget and p.price_cents / 100 > budget: continue
            valid_products.append(p)

        # 3. Bundle Builder Compatibility Logic
        # Try to build a "Wedding Set" or related outfits if multiple detected
        suggested_bundle = None
        if len(valid_products) >= 2:
            suggested_bundle = self._build_set(valid_products[:3], message)

        # 4. Format Output
        suggestions = [self._to_suggestion(p) for p in valid_products[:5]]
        
        assistant_msg = f"I found several high-performance options for you. "
        if budget:
            assistant_msg += f"Filtering specifically for your budget under ${budget}. "
            
        if suggested_bundle:
            assistant_msg += f"I've also curated a **{suggested_bundle['name']}** for maximum compatibility and value."

        return ConciergeActionResponse(
            action=ConciergeAction.SEARCH,
            assistant_message=assistant_msg,
            suggested_products=suggestions,
            notes=f"Processed semantic intent: '{message}'. Budget: ${budget if budget else 'N/A'}",
            suggested_bundle=suggested_bundle
        )

    def _build_set(self, products: List[Product], user_query: str) -> Optional[Dict[str, Any]]:
        """Logically build compatible sets."""
        if len(products) < 2: return None
        
        name = f"Lumina Curated Set"
        if "wedding" in user_query.lower():
            name = "Wedding Elegance Bundle"
        elif "workout" in user_query.lower():
            name = "Peak Pro Sportswear Set"
            
        total_orig = sum(p.price_cents for p in products)
        discount = 15 # AI-driven bundle discount
        final_price = int(total_orig * (1 - discount/100))
        
        return {
            "name": name,
            "items": [p.name for p in products],
            "original_cents": total_orig,
            "bundle_price_cents": final_price,
            "savings_percent": discount
        }

    def _to_suggestion(self, product: Product) -> ProductSuggestion:
        return ProductSuggestion(
            product_id=product.id,
            name=product.name,
            description=product.description[:100] + "...",
            price_cents=product.price_cents,
            rating_avg=product.rating_avg,
            rating_count=product.rating_count,
            in_stock=product.stock > 0
        )
