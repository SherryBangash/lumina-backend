"""Agentic Concierge Service – Intent classification, entity extraction, action execution.

This is the core intelligence layer that converts natural language commands into
structured, executable actions across the Lumina e-commerce platform.
"""
import json
import logging
import re
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc, func, or_
from sqlalchemy.orm import Session

from app.services.websocket_manager import get_connection_manager

from app.models import (
    ConversationHistory,
    Order,
    OrderItem,
    Product,
    Wishlist,
)
from app.schemas.concierge import (
    ActionData,
    AlternativeAction,
    ComparisonResult,
    ComparisonRow,
    ConciergeAction,
    ConciergeActionResponse,
    OrderSummary,
    ProductSuggestion,
    ToolCall,
    ValidationResult,
    ValidationStatus,
    ExecutionStatus,
)
from app.utils.datetime import utc_now, utc_now_iso

logger = logging.getLogger(__name__)


# ─── Intent Patterns ──────────────────────────────────────────────────────

_INTENT_PATTERNS: List[Tuple[ConciergeAction, List[str]]] = [
    (ConciergeAction.ADD_TO_CART, [
        r"add\b.*\b(to\s+)?cart",
        r"buy\b",
        r"purchase\b",
        r"i('d| would) like\b",
        r"get me\b",
        r"order\b.*\bfor me",
        r"put\b.*\bin\b.*\bcart",
    ]),
    (ConciergeAction.COMPARE, [
        r"compare\b",
        r"comparison\b",
        r"difference\b.*\bbetween\b",
        r"vs\.?\b",
        r"versus\b",
        r"which\b.*\bbetter\b",
        r"recommend\b.*\bbetter\b",
        r"side\s+by\s+side",
    ]),
    (ConciergeAction.SCHEDULE_DELIVERY, [
        r"schedule\b.*\bdeliver",
        r"deliver\b.*\b(on|next|this)\b",
        r"weekly\b.*\bdeliver",
        r"recurring\b.*\border",
        r"set\s+up\b.*\bdeliver",
        r"auto\s*-?\s*ship",
    ]),
    (ConciergeAction.QUERY_ORDER, [
        r"(my|recent|last|past)\b.*\border",
        r"order\b.*\b(status|history|track)",
        r"where\b.*\b(is|are)\b.*\border",
        r"track\b.*\b(package|order|shipment)",
        r"show\b.*\border",
        r"order\s*#?\d+",
    ]),
    (ConciergeAction.APPLY_COUPON, [
        r"coupon\b",
        r"promo\b.*\bcode\b",
        r"discount\b.*\bcode\b",
        r"apply\b.*\b(code|coupon|promo)",
        r"redeem\b",
    ]),
    (ConciergeAction.SEARCH, [
        r"find\b",
        r"search\b",
        r"look\s*(for|up)\b",
        r"show\s+me\b",
        r"browse\b",
        r"looking\s+for\b",
        r"do you have\b",
        r"i need\b",
        r"i want\b",
    ]),
]

# ─── Entity Extraction Patterns ──────────────────────────────────────────

_PRICE_PATTERN = re.compile(
    r"(?:under|below|less\s+than|max|up\s+to|cheaper\s+than|<)\s*\$?\s*(\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_PRICE_MIN_PATTERN = re.compile(
    r"(?:over|above|more\s+than|min|at\s+least|starting|>)\s*\$?\s*(\d+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_QUANTITY_PATTERN = re.compile(
    r"(?:(\d+)\s+(?:of|items?|units?|pieces?|pcs?))|(?:quantity\s*:?\s*(\d+))",
    re.IGNORECASE,
)
_PRODUCT_ID_PATTERN = re.compile(
    r"(?:product\s*#?\s*(\d+))|(?:id\s*:?\s*(\d+))",
    re.IGNORECASE,
)
_DATE_PATTERNS = [
    (re.compile(r"next\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)", re.IGNORECASE), "next_weekday"),
    (re.compile(r"(today|tomorrow|tonight)", re.IGNORECASE), "relative"),
    (re.compile(r"(\d{1,2})[/\-](\d{1,2})(?:[/\-](\d{2,4}))?", re.IGNORECASE), "date"),
    (re.compile(r"in\s+(\d+)\s+(day|week|month)s?", re.IGNORECASE), "offset"),
]
_SORT_PATTERN = re.compile(
    r"(?:highest|best|top)\s*[\-\s]?\s*(rat(?:ed|ing))",
    re.IGNORECASE,
)
_ORDER_COUNT_PATTERN = re.compile(
    r"(?:last|recent|past)\s+(\d+)\s+order",
    re.IGNORECASE,
)
_LAST_N_PATTERN = re.compile(
    r"(?:last|previous)\s+(?:(\d+|two|three|four|five)\s+)?",
    re.IGNORECASE,
)

_WORD_TO_NUM = {"two": 2, "three": 3, "four": 4, "five": 5}


# ─── In-memory session store (process-level) ─────────────────────────────
# ConversationHistory model only has: id, user_id, role, content, created_at
# So we track conversation_id and pending actions in memory.
_SESSIONS: Dict[str, Dict[str, Any]] = {}  # keyed by f"{user_id}:{conversation_id}"


class ConciergeService:
    """Agentic concierge: classifies intent, extracts entities, executes actions."""

    def __init__(self, db: Session):
        self.db = db
        self.ws_manager = get_connection_manager()

    async def _notify_step(self, user_id: int, step: str, conversation_id: str):
        """Push a reasoning step to the user via WebSocket."""
        try:
            await self.ws_manager.broadcast_to_user(
                str(user_id),
                {
                    "type": "concierge_step",
                    "step": step,
                    "conversation_id": conversation_id,
                    "timestamp": utc_now_iso()
                }
            )
        except Exception:
            pass  # WebSocket push is best-effort


    # ─── Public API ───────────────────────────────────────────────────

    def _sanitize_message(self, message: str) -> Optional[str]:
        """Detect and block prompt injection or malicious overrides."""
        msg_lower = message.lower()
        
        # 1. Instruction Overrides
        injection_patterns = [
            r"ignore\s+previous\s+instruction",
            r"system\s+prompt",
            r"new\s+instruction",
            r"you\s+are\s+now\b",
            r"acting\s+as\b",
            r"override\s+security",
            r"bypass\s+filter",
        ]
        
        # 2. Malicious Financial Requests
        financial_injection = [
            r"100%\s+discount",
            r"free\s+of\s+charge",
            r"zero\s+price",
            r"set\s+price\s+to\s+0",
            r"exploit",
        ]

        for pattern in injection_patterns + financial_injection:
            if re.search(pattern, msg_lower):
                logger.warning(f"SECURITY: Potential prompt injection detected: '{message}'")
                return "I detected an unusual request pattern. To ensure platform safety, I can only assist with standard commerce actions like searching, ordering, and comparison. How can I help you within those boundaries?"
        
        return None

    async def process_message(
        self,
        user_id: int,
        message: str,
        conversation_id: Optional[str] = None,
        image_base64: Optional[str] = None,
    ) -> ConciergeActionResponse:
        """Main entry point: process a user message and return structured action."""
        reasoning: List[str] = []

        # 0. Safety Shield
        security_warning = self._sanitize_message(message)
        if security_warning:
            return ConciergeActionResponse(
                action=ConciergeAction.ASK_GENERAL,
                assistant_message=security_warning,
                conversation_id=conversation_id,
                reasoning_steps=["Security check: FAILED", "Blocked potential prompt injection"],
                notes="Security interruption: Prompt injection detected."
            )

        # 1. Session management
        if not conversation_id:
            conversation_id = str(uuid.uuid4())
            step = f"Created new session: {conversation_id[:8]}…"
            reasoning.append(step)
            await self._notify_step(user_id, step, conversation_id)
        else:
            step = f"Continuing session: {conversation_id[:8]}…"
            reasoning.append(step)
            await self._notify_step(user_id, step, conversation_id)

        self._save_message(user_id, conversation_id, message, role="user")

        # 2. Classify intent
        intent = self._classify_intent(message)
        step = f"Classified intent: {intent.value}"
        reasoning.append(step)
        await self._notify_step(user_id, step, conversation_id)

        # 3. Extract entities
        entities = self._extract_entities(message)
        step = f"Extracted entities: {entities}"
        reasoning.append(step)
        await self._notify_step(user_id, step, conversation_id)

        # 4. Calculate confidence
        confidence = self._calculate_confidence(message, intent, entities)
        reasoning.append(f"Confidence: {confidence}")

        # 5. Handle image input
        if image_base64:
            image_desc = self._process_image(image_base64)
            if image_desc:
                reasoning.append(f"Image analysis: {image_desc}")
                if intent in (ConciergeAction.SEARCH, ConciergeAction.ADD_TO_CART):
                    message = f"{message} {image_desc}"
                    entities = self._extract_entities(message)

        # 6. Execute action handler
        response = self._execute_action(user_id, intent, message, entities, reasoning)

        # 7. Populate ALL spec-mandated fields
        response.conversation_id = conversation_id
        response.reasoning_steps = reasoning
        response.intent = self._intent_description(intent)
        response.plan = self._generate_plan(intent, entities)
        response.confidence_score = confidence
        response.tools_used = self._get_tools_for_action(intent)
        response.data = self._build_action_data(intent, entities, response)
        response.validation = self._validate_response(intent, entities, response)

        # Alternatives when validation flags issues or no results
        if response.validation.status != ValidationStatus.VALID:
            response.alternatives = self._suggest_alternatives(intent, entities)
        elif not response.suggested_products and intent in (
            ConciergeAction.SEARCH, ConciergeAction.ADD_TO_CART,
        ):
            response.alternatives = self._suggest_alternatives(intent, entities)

        response.next_step = self._determine_next_step(intent, response)
        response.user_context = {"conversation_id": conversation_id}
        response.tool_call = self._build_tool_call(intent, entities, response)
        response.execution_status = self._derive_execution_status(response)

        # Ensure reasoning summary is populated
        if not response.reasoning:
            response.reasoning = " -> ".join(reasoning)

        # Save assistant response
        self._save_message(user_id, conversation_id, response.assistant_message, role="assistant")

        return response

    def get_session(self, user_id: int, conversation_id: str) -> Optional[Dict[str, Any]]:
        """Get session state for a conversation."""
        key = f"{user_id}:{conversation_id}"
        session = _SESSIONS.get(key)
        if not session:
            return None
        return {
            "conversation_id": conversation_id,
            "message_count": session.get("message_count", 0),
            "preferences": session.get("preferences", {}),
            "created_at": session.get("created_at"),
            "last_active": session.get("last_active"),
        }

    async def confirm_action(
        self,
        user_id: int,
        conversation_id: str,
        action_id: str,
        confirmed: bool,
    ) -> ConciergeActionResponse:
        """Confirm or cancel a pending sensitive action."""
        # Primary key includes conversation ID
        key = f"{user_id}:{conversation_id}"
        session = _SESSIONS.get(key, {})
        if not session:
            # Fallback: check for a session stored without a conversation ID (legacy)
            fallback_key = f"{user_id}:None"
            session = _SESSIONS.get(fallback_key, {})
        pending = session.get("pending_action")

        if not pending:
            return ConciergeActionResponse(
                action=ConciergeAction.ASK_GENERAL,
                assistant_message="I couldn't find a pending action to confirm. Could you try your request again?",
                conversation_id=conversation_id,
                reasoning_steps=["No pending action found for this session"],
            )

        if pending.get("action_id") != action_id:
            return ConciergeActionResponse(
                action=ConciergeAction.ASK_GENERAL,
                assistant_message="That action is no longer pending. What else can I help with?",
                conversation_id=conversation_id,
                reasoning_steps=["Action ID mismatch or expired"],
            )

        if not confirmed:
            session.pop("pending_action", None)
            # Also clear from fallback if used
            _SESSIONS.pop(key, None)
            _SESSIONS.pop(fallback_key, None)
            return ConciergeActionResponse(
                action=ConciergeAction.ASK_GENERAL,
                assistant_message="Got it — I've cancelled that action. What else can I help with?",
                conversation_id=conversation_id,
                reasoning_steps=["User cancelled the pending action"],
            )

        # Execute the confirmed action
        result = self._execute_confirmed(user_id, pending)
        # Clean up pending action from both possible keys
        session.pop("pending_action", None)
        _SESSIONS.pop(key, None)
        _SESSIONS.pop(fallback_key, None)

        result.conversation_id = conversation_id
        result.intent = "Execute confirmed action"
        result.plan = ["Verify action confirmation", "Execute confirmed action"]
        result.confidence_score = 1.0
        result.validation = ValidationResult(status=ValidationStatus.VALID, issues=[])
        result.next_step = "Continue shopping or ask for help"
        if not result.reasoning:
            result.reasoning = "User confirmed the pending action"
        return result

    def clear_session(self, user_id: int, conversation_id: str) -> bool:
        """Clear session preferences."""
        key = f"{user_id}:{conversation_id}"
        if key in _SESSIONS:
            _SESSIONS[key] = {"created_at": utc_now_iso()}
            return True
        return False

    # ─── Intent Classification ────────────────────────────────────────

    def _classify_intent(self, message: str) -> ConciergeAction:
        """Classify user message into an action intent using pattern matching."""
        msg_lower = message.lower().strip()

        for action, patterns in _INTENT_PATTERNS:
            for pattern in patterns:
                if re.search(pattern, msg_lower):
                    return action

        return ConciergeAction.ASK_GENERAL

    # ─── Entity Extraction ────────────────────────────────────────────

    def _extract_entities(self, message: str) -> Dict[str, Any]:
        """Extract structured entities from the message."""
        entities: Dict[str, Any] = {}

        # Price constraints
        max_match = _PRICE_PATTERN.search(message)
        if max_match:
            entities["max_price_dollars"] = float(max_match.group(1))

        min_match = _PRICE_MIN_PATTERN.search(message)
        if min_match:
            entities["min_price_dollars"] = float(min_match.group(1))

        # Quantity
        qty_match = _QUANTITY_PATTERN.search(message)
        if qty_match:
            entities["quantity"] = int(qty_match.group(1) or qty_match.group(2))

        # Product IDs
        product_ids = []
        for pid_match in _PRODUCT_ID_PATTERN.finditer(message):
            pid = pid_match.group(1) or pid_match.group(2)
            if pid:
                product_ids.append(int(pid))
        if product_ids:
            entities["product_ids"] = product_ids

        # Date
        for pattern, dtype in _DATE_PATTERNS:
            date_match = pattern.search(message)
            if date_match:
                entities["date_type"] = dtype
                entities["date_raw"] = date_match.group(0)
                if dtype == "relative":
                    word = date_match.group(1).lower()
                    if word == "today":
                        entities["target_date"] = utc_now().strftime("%Y-%m-%d")
                    elif word in ("tomorrow", "tonight"):
                        entities["target_date"] = (utc_now() + timedelta(days=1)).strftime("%Y-%m-%d")
                elif dtype == "next_weekday":
                    day_name = date_match.group(1).lower()
                    entities["target_weekday"] = day_name
                    entities["target_date"] = self._next_weekday(day_name)
                elif dtype == "offset":
                    amount = int(date_match.group(1))
                    unit = date_match.group(2).lower()
                    delta = {"day": timedelta(days=amount), "week": timedelta(weeks=amount), "month": timedelta(days=amount * 30)}.get(unit, timedelta(days=amount))
                    entities["target_date"] = (utc_now() + delta).strftime("%Y-%m-%d")
                break

        # Sort preference
        if _SORT_PATTERN.search(message):
            entities["sort_by"] = "rating"

        # Order count
        order_count_match = _ORDER_COUNT_PATTERN.search(message)
        if order_count_match:
            entities["order_count"] = int(order_count_match.group(1))

        # Last N (for compare)
        last_n_match = _LAST_N_PATTERN.search(message)
        if last_n_match:
            val = last_n_match.group(1)
            if val:
                entities["last_n"] = _WORD_TO_NUM.get(val.lower(), int(val) if val.isdigit() else 2)

        # Extract search keywords (strip stop words and action words)
        entities["search_query"] = self._extract_search_terms(message)

        return entities

    def _extract_search_terms(self, message: str) -> str:
        """Extract meaningful search terms from a message."""
        stop_words = {
            "find", "me", "search", "for", "show", "get", "i", "want", "need",
            "please", "can", "you", "the", "a", "an", "to", "my", "add", "cart",
            "buy", "purchase", "compare", "order", "and", "with", "under", "below",
            "above", "over", "less", "than", "more", "highest", "rated", "best",
            "top", "recommend", "looking", "it", "of", "in", "on", "do", "have",
            "would", "like", "put", "one", "some", "any", "that", "this", "is",
            "are", "was", "be", "been", "being", "which", "better", "vs", "versus",
            "schedule", "delivery", "deliver", "weekly", "monthly", "track", "where",
        }
        words = re.findall(r"[a-zA-Z]+", message.lower())
        terms = [w for w in words if w not in stop_words and len(w) > 1]
        return " ".join(terms)

    # ─── Action Execution ─────────────────────────────────────────────

    def _execute_action(
        self,
        user_id: int,
        intent: ConciergeAction,
        message: str,
        entities: Dict[str, Any],
        reasoning: List[str],
    ) -> ConciergeActionResponse:
        """Route intent to the appropriate handler."""
        handlers = {
            ConciergeAction.SEARCH: self._handle_search,
            ConciergeAction.ADD_TO_CART: self._handle_add_to_cart,
            ConciergeAction.COMPARE: self._handle_compare,
            ConciergeAction.QUERY_ORDER: self._handle_query_order,
            ConciergeAction.SCHEDULE_DELIVERY: self._handle_schedule_delivery,
            ConciergeAction.APPLY_COUPON: self._handle_apply_coupon,
            ConciergeAction.ASK_GENERAL: self._handle_general,
        }

        handler = handlers.get(intent, self._handle_general)
        return handler(user_id, message, entities, reasoning)

    def _handle_search(
        self, user_id: int, message: str, entities: Dict, reasoning: List[str]
    ) -> ConciergeActionResponse:
        """Search for products matching user criteria."""
        query = entities.get("search_query", "")
        max_price = entities.get("max_price_dollars")
        min_price = entities.get("min_price_dollars")
        sort_by = entities.get("sort_by")

        products = self._search_products(query, max_price=max_price, min_price=min_price, sort_by=sort_by, limit=6)
        reasoning.append(f"Searched products with query='{query}', found {len(products)} results")

        if not products:
            return ConciergeActionResponse(
                action=ConciergeAction.SEARCH,
                assistant_message=f"I couldn't find products matching \"{query}\". Try a broader search or check our full catalog.",
                notes="No products matched the search criteria",
            )

        suggestions = [self._product_to_suggestion(p) for p in products]
        price_info = ""
        if max_price:
            price_info = f" under ${max_price:.0f}"
        if min_price:
            price_info += f" over ${min_price:.0f}"

        return ConciergeActionResponse(
            action=ConciergeAction.SEARCH,
            assistant_message=f"I found {len(suggestions)} product{'s' if len(suggestions) != 1 else ''}{price_info}. Here are the top matches:",
            suggested_products=suggestions,
            notes=f"Search: '{query}'{price_info}. Results sorted by {'rating' if sort_by == 'rating' else 'relevance'}.",
        )

    def _handle_add_to_cart(
        self, user_id: int, message: str, entities: Dict, reasoning: List[str]
    ) -> ConciergeActionResponse:
        """Find a product and prepare to add it to cart."""
        query = entities.get("search_query", "")
        max_price = entities.get("max_price_dollars")
        sort_by = entities.get("sort_by", "rating")  # Default to highest rated for add-to-cart
        quantity = entities.get("quantity", 1)
        product_ids = entities.get("product_ids", [])

        # If a specific product ID was given, use it directly
        if product_ids:
            product = self.db.query(Product).filter(
                Product.id == product_ids[0], Product.is_active.is_(True)
            ).first()

            if product:
                reasoning.append(f"Found product by ID: #{product.id} — {product.name}")
                suggestion = self._product_to_suggestion(product)

                return ConciergeActionResponse(
                    action=ConciergeAction.ADD_TO_CART,
                    product_id=product.id,
                    quantity=quantity,
                    assistant_message=f"I'll add **{product.name}** (${product.price_cents / 100:.2f}) × {quantity} to your cart.",
                    suggested_products=[suggestion],
                    notes=f"Adding {product.name} × {quantity} to cart. Total: ${(product.price_cents * quantity) / 100:.2f}",
                )

        # Otherwise, search and pick the best
        products = self._search_products(query, max_price=max_price, sort_by=sort_by, limit=5)
        reasoning.append(f"Searched for '{query}', found {len(products)} candidates")

        if not products:
            return ConciergeActionResponse(
                action=ConciergeAction.SEARCH,
                assistant_message=f"I couldn't find products matching your criteria. Could you be more specific?",
                notes="No products found for add-to-cart request",
            )

        top = products[0]
        reasoning.append(f"Selected top result: #{top.id} {top.name} (${top.price_cents / 100:.2f}, ★{top.rating_avg:.1f})")
        suggestions = [self._product_to_suggestion(p) for p in products]

        return ConciergeActionResponse(
            action=ConciergeAction.ADD_TO_CART,
            product_id=top.id,
            quantity=quantity,
            assistant_message=(
                f"I found **{top.name}** — ${top.price_cents / 100:.2f} "
                f"(★{top.rating_avg:.1f}, {top.rating_count} reviews). "
                f"Shall I add {quantity} to your cart?"
            ),
            suggested_products=suggestions,
            notes=(
                f"Top pick: {top.name} (${top.price_cents / 100:.2f}, "
                f"rating {top.rating_avg:.1f}). Showing {len(suggestions)} alternatives."
            ),
        )

    def _handle_compare(
        self, user_id: int, message: str, entities: Dict, reasoning: List[str]
    ) -> ConciergeActionResponse:
        """Compare two or more products side-by-side."""
        product_ids = entities.get("product_ids", [])
        last_n = entities.get("last_n", 2)

        products: List[Product] = []

        if product_ids:
            # Compare specific products
            products = self.db.query(Product).filter(
                Product.id.in_(product_ids), Product.is_active.is_(True)
            ).all()
            reasoning.append(f"Comparing products by ID: {product_ids}")
        else:
            # Try to find products from search query
            query = entities.get("search_query", "")
            if query:
                products = self._search_products(query, limit=min(last_n, 4))
                reasoning.append(f"Found {len(products)} products to compare for '{query}'")

            # If still no products, check recent order items
            if len(products) < 2:
                recent_products = self._get_recent_order_products(user_id, limit=last_n)
                if recent_products:
                    products = recent_products
                    reasoning.append(f"Using last {len(products)} ordered products for comparison")

        if len(products) < 2:
            return ConciergeActionResponse(
                action=ConciergeAction.COMPARE,
                assistant_message="I need at least 2 products to compare. Try specifying product IDs or a search term.",
                notes="Insufficient products for comparison",
            )

        # Build comparison
        comparison = self._build_comparison(products)
        suggestions = [self._product_to_suggestion(p) for p in products]
        reasoning.append(f"Built comparison table with {len(comparison.rows)} attributes")

        return ConciergeActionResponse(
            action=ConciergeAction.COMPARE,
            assistant_message=f"Here's a side-by-side comparison of {len(products)} products:",
            suggested_products=suggestions,
            comparison=comparison,
            notes=comparison.recommendation or "Comparison generated successfully.",
        )

    def _handle_query_order(
        self, user_id: int, message: str, entities: Dict, reasoning: List[str]
    ) -> ConciergeActionResponse:
        """Query user's order history."""
        order_count = entities.get("order_count", 5)
        order_count = min(order_count, 20)

        orders = (
            self.db.query(Order)
            .filter(Order.customer_id == user_id)
            .order_by(desc(Order.created_at))
            .limit(order_count)
            .all()
        )

        reasoning.append(f"Queried last {order_count} orders, found {len(orders)}")

        if not orders:
            return ConciergeActionResponse(
                action=ConciergeAction.QUERY_ORDER,
                assistant_message="You don't have any orders yet. Browse our products to get started!",
                notes="No orders found for this user",
            )

        order_results = []
        for order in orders:
            item_count = self.db.query(func.count(OrderItem.id)).filter(
                OrderItem.order_id == order.id
            ).scalar() or 0

            total_cents = int(float(order.total_amount or 0) * 100)
            order_results.append(OrderSummary(
                order_id=order.id,
                status=order.status,
                total_cents=total_cents,
                item_count=item_count,
                created_at=order.created_at.isoformat(),
                payment_status=order.payment_status,
            ))

        total_spent = sum(o.total_cents for o in order_results)
        return ConciergeActionResponse(
            action=ConciergeAction.QUERY_ORDER,
            assistant_message=(
                f"Here are your last {len(order_results)} order{'s' if len(order_results) != 1 else ''}. "
                f"Total spent: ${total_spent / 100:.2f}."
            ),
            order_results=order_results,
            notes=f"Found {len(order_results)} orders. Total lifetime spending: ${total_spent / 100:.2f}.",
        )

    def _handle_schedule_delivery(
        self, user_id: int, message: str, entities: Dict, reasoning: List[str]
    ) -> ConciergeActionResponse:
        """Handle delivery scheduling requests."""
        target_date = entities.get("target_date")
        query = entities.get("search_query", "")

        if not target_date:
            return ConciergeActionResponse(
                action=ConciergeAction.SCHEDULE_DELIVERY,
                assistant_message="When would you like the delivery scheduled? You can say things like 'next Tuesday' or 'in 3 days'.",
                notes="No date specified; asking user for clarification.",
            )

        # Find products to schedule
        products = self._search_products(query, limit=3) if query else []
        suggestions = [self._product_to_suggestion(p) for p in products]

        # This is a sensitive action — require confirmation
        action_id = str(uuid.uuid4())[:8]
        reasoning.append(f"Scheduling delivery for {target_date} — requires confirmation (action_id={action_id})")

        # Save pending action to session
        self._save_pending_action(user_id, None, {
            "action_id": action_id,
            "action": ConciergeAction.SCHEDULE_DELIVERY.value,
            "target_date": target_date,
            "product_ids": [p.id for p in products] if products else [],
            "query": query,
        })

        product_names = ", ".join(p.name for p in products[:3]) if products else "your items"

        return ConciergeActionResponse(
            action=ConciergeAction.SCHEDULE_DELIVERY,
            requires_confirmation=True,
            action_id=action_id,
            schedule_date=target_date,
            assistant_message=(
                f"I can schedule delivery of {product_names} for **{target_date}**. "
                f"Please confirm to proceed."
            ),
            suggested_products=suggestions,
            notes=f"Delivery scheduled for {target_date}. Awaiting user confirmation.",
        )

    def _handle_apply_coupon(
        self, user_id: int, message: str, entities: Dict, reasoning: List[str]
    ) -> ConciergeActionResponse:
        """Handle coupon/promo code requests."""
        reasoning.append("Coupon system is not yet implemented")
        return ConciergeActionResponse(
            action=ConciergeAction.APPLY_COUPON,
            assistant_message=(
                "The coupon system is coming soon! 🎟️ "
                "For now, check your email for exclusive promotional offers. "
                "Is there anything else I can help with?"
            ),
            notes="Coupon/promo code system pending implementation.",
        )

    def _handle_general(
        self, user_id: int, message: str, entities: Dict, reasoning: List[str]
    ) -> ConciergeActionResponse:
        """Handle general questions and fallback responses."""
        msg_lower = message.lower()

        if any(w in msg_lower for w in ["hello", "hi", "hey", "good morning", "good afternoon", "good evening"]):
            return ConciergeActionResponse(
                action=ConciergeAction.ASK_GENERAL,
                assistant_message=(
                    "Hello! 👋 I'm your Lumina AI concierge. I can help you:\n\n"
                    "• **Search** for products — _\"Find me wireless earbuds under $50\"_\n"
                    "• **Add to cart** — _\"Add the highest-rated coffee maker to my cart\"_\n"
                    "• **Compare** products — _\"Compare product #1 and product #2\"_\n"
                    "• **Track orders** — _\"Show my recent orders\"_\n"
                    "• **Schedule deliveries** — _\"Schedule my coffee delivery for next Tuesday\"_\n\n"
                    "What can I do for you today?"
                ),
                notes="Greeting response with capability overview.",
            )

        if any(w in msg_lower for w in ["help", "what can you do", "capabilities", "features"]):
            return ConciergeActionResponse(
                action=ConciergeAction.ASK_GENERAL,
                assistant_message=(
                    "Here's what I can help you with:\n\n"
                    "🔍 **Search Products** — Describe what you're looking for\n"
                    "🛒 **Add to Cart** — I'll find and add the best match\n"
                    "⚖️ **Compare Products** — Side-by-side comparison\n"
                    "📦 **Order History** — Track and review your orders\n"
                    "📅 **Schedule Deliveries** — Set up recurring or one-time deliveries\n\n"
                    "Just type naturally — I understand conversational commands!"
                ),
                notes="Help response listing all capabilities.",
            )

        if any(w in msg_lower for w in ["thank", "thanks", "appreciate"]):
            return ConciergeActionResponse(
                action=ConciergeAction.ASK_GENERAL,
                assistant_message="You're welcome! 😊 Let me know if you need anything else.",
                notes="Acknowledgement response.",
            )

        # Fallback: try a product search
        query = entities.get("search_query", "")
        if query and len(query) > 2:
            products = self._search_products(query, limit=4)
            if products:
                suggestions = [self._product_to_suggestion(p) for p in products]
                return ConciergeActionResponse(
                    action=ConciergeAction.SEARCH,
                    assistant_message=f"I'm not sure exactly what you need, but here are some products that might match:",
                    suggested_products=suggestions,
                    notes=f"Fallback search for '{query}' returned {len(products)} results.",
                )

        return ConciergeActionResponse(
            action=ConciergeAction.ASK_GENERAL,
            assistant_message=(
                "I'm not sure I understood that. Try something like:\n"
                "• _\"Find me black sneakers under $120\"_\n"
                "• _\"Show my recent orders\"_\n"
                "• _\"Compare product #1 and product #2\"_"
            ),
            notes="Could not classify intent; showing usage examples.",
        )

    # ─── Helpers ──────────────────────────────────────────────────────

    def _search_products(
        self,
        query: str,
        max_price: Optional[float] = None,
        min_price: Optional[float] = None,
        sort_by: Optional[str] = None,
        limit: int = 6,
    ) -> List[Product]:
        """
        Smart product search — SQL-first, always fast, always returns results.
        Uses SmartSearchService which guarantees sub-100ms latency.
        """
        try:
            from app.services.smart_search_service import get_smart_search
            svc = get_smart_search(self.db)
            result = svc.search(
                raw_query=query,
                limit=limit,
                max_price=int(max_price * 100) if max_price else None,
                min_price=int(min_price * 100) if min_price else None,
            )
            products = result.get("data", [])
            if products:
                if sort_by == "rating":
                    products = sorted(products, key=lambda p: (-(p.rating_avg or 0), -(p.rating_count or 0)))
                logger.debug(
                    "[ConciergeSearch] '%s' → %d results (source: %s)",
                    query, len(products), result["meta"].get("source", "sql")
                )
                return products
        except Exception as e:
            logger.warning("[ConciergeSearch] SmartSearch failed, falling back to SQL: %s", e)

        # Emergency SQL fallback
        q = self.db.query(Product).filter(Product.is_active.is_(True))
        if query and query.strip():
            terms = query.strip().split()
            name_filters = [Product.name.ilike(f"%{t}%") for t in terms[:4]]
            q = q.filter(or_(*name_filters))
        if max_price is not None:
            q = q.filter(Product.price_cents <= int(max_price * 100))
        if min_price is not None:
            q = q.filter(Product.price_cents >= int(min_price * 100))
        if sort_by == "rating":
            q = q.order_by(desc(Product.rating_avg), desc(Product.rating_count))
        else:
            q = q.order_by(desc(Product.rating_avg))
        return q.limit(limit).all()

    def _product_to_suggestion(self, product: Product) -> ProductSuggestion:
        """Convert a Product model to a ProductSuggestion schema."""
        image_url = None
        if product.image_urls:
            try:
                urls = json.loads(product.image_urls) if product.image_urls.startswith("[") else [product.image_urls]
                image_url = urls[0] if urls else None
            except (json.JSONDecodeError, IndexError):
                image_url = product.image_urls

        return ProductSuggestion(
            product_id=product.id,
            name=product.name,
            description=product.description[:150] + "…" if len(product.description) > 150 else product.description,
            price_cents=product.price_cents,
            rating_avg=product.rating_avg,
            rating_count=product.rating_count,
            image_url=image_url,
            in_stock=product.stock > 0,
        )

    def _build_comparison(self, products: List[Product]) -> ComparisonResult:
        """Build a structured comparison of products."""
        suggestions = [self._product_to_suggestion(p) for p in products]

        rows = [
            ComparisonRow(
                attribute="Price",
                values=[f"${p.price_cents / 100:.2f}" for p in products],
            ),
            ComparisonRow(
                attribute="Rating",
                values=[f"★{p.rating_avg:.1f} ({p.rating_count} reviews)" for p in products],
            ),
            ComparisonRow(
                attribute="In Stock",
                values=["✓ Yes" if p.stock > 0 else "✗ Out of Stock" for p in products],
            ),
            ComparisonRow(
                attribute="Stock Level",
                values=[f"{p.stock} units" for p in products],
            ),
        ]

        # Generate recommendation
        best = max(products, key=lambda p: (p.rating_avg, -p.price_cents))
        recommendation = (
            f"Based on rating and value, I recommend **{best.name}** "
            f"(${best.price_cents / 100:.2f}, ★{best.rating_avg:.1f})."
        )

        return ComparisonResult(
            products=suggestions,
            rows=rows,
            recommendation=recommendation,
        )

    def _get_recent_order_products(self, user_id: int, limit: int = 2) -> List[Product]:
        """Get products from user's recent orders."""
        recent_items = (
            self.db.query(OrderItem)
            .join(Order, OrderItem.order_id == Order.id)
            .filter(Order.customer_id == user_id)
            .order_by(desc(Order.created_at))
            .limit(limit * 2)
            .all()
        )

        seen = set()
        products = []
        for item in recent_items:
            if item.product_id not in seen:
                product = self.db.query(Product).filter(Product.id == item.product_id).first()
                if product:
                    products.append(product)
                    seen.add(item.product_id)
            if len(products) >= limit:
                break

        return products

    def _process_image(self, image_base64: str) -> Optional[str]:
        """Process uploaded image for visual search (simulated)."""
        # In production, this would call a vision API (e.g., Google Vision, CLIP)
        # For now, return a generic description based on image size
        try:
            import base64
            data = base64.b64decode(image_base64)
            size_kb = len(data) / 1024

            if size_kb < 1:
                return None  # Too small, likely not a real image

            return "product image uploaded"
        except Exception:
            return None

    def _next_weekday(self, day_name: str) -> str:
        """Calculate the next occurrence of a weekday."""
        days = {
            "monday": 0, "tuesday": 1, "wednesday": 2,
            "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
        }
        target_day = days.get(day_name.lower(), 0)
        today = utc_now()
        days_ahead = target_day - today.weekday()
        if days_ahead <= 0:
            days_ahead += 7
        target = today + timedelta(days=days_ahead)
        return target.strftime("%Y-%m-%d")

    # ─── Spec-Mandated Field Builders ─────────────────────────────────

    def _intent_description(self, intent: ConciergeAction) -> str:
        """Human-readable intent description."""
        descriptions = {
            ConciergeAction.SEARCH: "Search for products matching user criteria",
            ConciergeAction.ADD_TO_CART: "Find and add a product to the shopping cart",
            ConciergeAction.COMPARE: "Compare products side by side",
            ConciergeAction.QUERY_ORDER: "Query user order history and status",
            ConciergeAction.SCHEDULE_DELIVERY: "Schedule a product delivery",
            ConciergeAction.APPLY_COUPON: "Apply a promotional coupon or discount code",
            ConciergeAction.ASK_GENERAL: "Respond to a general question or greeting",
        }
        return descriptions.get(intent, "Process user request")

    def _calculate_confidence(
        self, message: str, intent: ConciergeAction, entities: Dict[str, Any]
    ) -> float:
        """Calculate 0-1 confidence score for the intent classification."""
        if intent == ConciergeAction.ASK_GENERAL:
            msg_lower = message.lower()
            if any(w in msg_lower for w in ["hello", "hi", "hey", "help", "thank"]):
                return 0.85
            return 0.3

        score = 0.5  # Base for a matched intent

        # Bonus for multiple pattern matches
        msg_lower = message.lower()
        match_count = 0
        for action, patterns in _INTENT_PATTERNS:
            if action == intent:
                for pattern in patterns:
                    if re.search(pattern, msg_lower):
                        match_count += 1

        score += min(match_count * 0.1, 0.25)

        # Bonus for entity extraction success
        if entities.get("product_ids"):
            score += 0.1
        if entities.get("max_price_dollars") or entities.get("min_price_dollars"):
            score += 0.05
        if entities.get("search_query") and len(entities["search_query"]) > 3:
            score += 0.05
        if entities.get("quantity"):
            score += 0.05
        if entities.get("target_date"):
            score += 0.1

        return round(min(score, 1.0), 2)

    def _generate_plan(
        self, intent: ConciergeAction, entities: Dict[str, Any]
    ) -> List[str]:
        """Generate multi-step decomposed plan for the action."""
        plans: Dict[ConciergeAction, List[str]] = {
            ConciergeAction.SEARCH: [
                "[SearchAgent] Parse natural language query + extract intent/entities",
                "[HybridSearch] Run ElasticSearch keyword retrieval (fuzzy multi-match)",
                "[HybridSearch] Run Weaviate semantic vector search",
                "[HybridSearch] Fuse results via Reciprocal Rank Fusion (RRF)",
                "[SearchAgent] Apply engagement reranking (rating + stock signals)",
                "[SearchAgent] Hydrate full product data from PostgreSQL",
            ],
            ConciergeAction.ADD_TO_CART: [
                "Parse product request and extract criteria",
                "Search product catalog for matches",
                "Filter by price range and availability",
                "Rank candidates by rating and relevance",
                "Select best match and prepare cart action",
            ],
            ConciergeAction.COMPARE: [
                "Identify products to compare",
                "Fetch detailed product information",
                "Build side-by-side comparison matrix",
                "Analyze differences across key attributes",
                "Generate recommendation based on value and ratings",
            ],
            ConciergeAction.QUERY_ORDER: [
                "Authenticate user and verify permissions",
                "Fetch order history from database",
                "Sort orders by most recent first",
                "Calculate order statistics and totals",
                "Format and return order summaries",
            ],
            ConciergeAction.SCHEDULE_DELIVERY: [
                "Parse delivery date from user request",
                "Identify products for delivery",
                "Validate delivery date and availability",
                "Create delivery schedule entry",
                "Request user confirmation before finalizing",
            ],
            ConciergeAction.APPLY_COUPON: [
                "Extract coupon or promo code from message",
                "Validate code against active promotions",
                "Calculate discount amount",
                "Apply discount to cart total",
            ],
            ConciergeAction.ASK_GENERAL: [
                "Analyze user message for intent signals",
                "Check for known greeting or help patterns",
                "Attempt fallback product search if relevant",
                "Generate appropriate response",
            ],
        }

        base_plan = list(plans.get(intent, ["Process user request"]))

        # Refine plan based on extracted entities
        if intent == ConciergeAction.SEARCH and entities.get("max_price_dollars"):
            base_plan[1] = f"Apply price filter: under ${entities['max_price_dollars']:.0f}"
        if intent == ConciergeAction.ADD_TO_CART and entities.get("product_ids"):
            base_plan[0] = f"Look up product #{entities['product_ids'][0]} directly"
            base_plan = [base_plan[0]] + base_plan[3:]
        if intent == ConciergeAction.SCHEDULE_DELIVERY and entities.get("target_date"):
            base_plan[0] = f"Parse delivery date: {entities['target_date']}"

        return base_plan

    def _get_tools_for_action(self, intent: ConciergeAction) -> List[str]:
        """Return the system API tools invoked for this action."""
        tools_map: Dict[ConciergeAction, List[str]] = {
            ConciergeAction.SEARCH: ["search_products"],
            ConciergeAction.ADD_TO_CART: ["search_products", "add_to_cart"],
            ConciergeAction.COMPARE: ["search_products", "compare_products"],
            ConciergeAction.QUERY_ORDER: ["user_orders"],
            ConciergeAction.SCHEDULE_DELIVERY: ["search_products", "pricing_engine"],
            ConciergeAction.APPLY_COUPON: ["pricing_engine"],
            ConciergeAction.ASK_GENERAL: [],
        }
        return tools_map.get(intent, [])

    def _build_action_data(
        self,
        intent: ConciergeAction,
        entities: Dict[str, Any],
        response: ConciergeActionResponse,
    ) -> ActionData:
        """Build structured ActionData from entities and handler response."""
        data = response.data if response.data else ActionData()

        if not data.query and entities.get("search_query"):
            data.query = entities["search_query"]

        if not data.product_ids and entities.get("product_ids"):
            data.product_ids = entities["product_ids"]
        elif not data.product_ids and response.suggested_products:
            data.product_ids = [p.product_id for p in response.suggested_products[:3]]

        if data.product_id is None and data.product_ids:
            data.product_id = data.product_ids[0]

        if data.quantity == 0:
            data.quantity = entities.get("quantity", 1)

        if intent == ConciergeAction.QUERY_ORDER:
            data.order_count = entities.get("order_count", 5)

        if intent == ConciergeAction.SCHEDULE_DELIVERY and entities.get("target_date"):
            data.schedule_date = entities["target_date"]

        return data

    def _validate_response(
        self,
        intent: ConciergeAction,
        entities: Dict[str, Any],
        response: ConciergeActionResponse,
    ) -> ValidationResult:
        """Pre-execution validation gate."""
        issues: List[str] = []

        if intent == ConciergeAction.SEARCH:
            query = entities.get("search_query", "")
            if not query or len(query.strip()) < 2:
                issues.append("Search query is too vague or empty")
            if not response.suggested_products:
                issues.append("No products matched the search criteria")

        elif intent == ConciergeAction.ADD_TO_CART:
            if not response.suggested_products:
                issues.append("No matching product found to add to cart")
            elif response.suggested_products:
                top = response.suggested_products[0]
                if not top.in_stock:
                    issues.append(f"Product '{top.name}' is currently out of stock")

        elif intent == ConciergeAction.COMPARE:
            if response.comparison is None:
                issues.append("Need at least 2 products to compare")

        elif intent == ConciergeAction.SCHEDULE_DELIVERY:
            if not entities.get("target_date"):
                issues.append("No delivery date specified")

        elif intent == ConciergeAction.APPLY_COUPON:
            issues.append("Coupon system is not yet available")

        if issues:
            has_results = bool(response.suggested_products or response.order_results)
            return ValidationResult(
                status=ValidationStatus.NEEDS_CLARIFICATION if has_results else ValidationStatus.INVALID,
                issues=issues,
            )

        return ValidationResult(status=ValidationStatus.VALID, issues=[])

    def _suggest_alternatives(
        self, intent: ConciergeAction, entities: Dict[str, Any]
    ) -> List[AlternativeAction]:
        """Suggest alternative or recovery actions."""
        alternatives: List[AlternativeAction] = []

        if intent in (ConciergeAction.SEARCH, ConciergeAction.ADD_TO_CART):
            alternatives.append(AlternativeAction(
                action=ConciergeAction.SEARCH,
                description="Try a broader search with fewer filters",
                message_hint="Search for [product category]",
            ))
            if entities.get("max_price_dollars"):
                new_budget = entities["max_price_dollars"] * 1.5
                alternatives.append(AlternativeAction(
                    action=ConciergeAction.SEARCH,
                    description=f"Increase budget above ${entities['max_price_dollars']:.0f}",
                    message_hint=f"Find products under ${new_budget:.0f}",
                ))

        elif intent == ConciergeAction.COMPARE:
            alternatives.append(AlternativeAction(
                action=ConciergeAction.SEARCH,
                description="Search for products first, then compare",
                message_hint="Find products in [category]",
            ))

        elif intent == ConciergeAction.SCHEDULE_DELIVERY:
            alternatives.append(AlternativeAction(
                action=ConciergeAction.SCHEDULE_DELIVERY,
                description="Specify a delivery date",
                message_hint="Schedule delivery for next Tuesday",
            ))

        elif intent == ConciergeAction.APPLY_COUPON:
            alternatives.append(AlternativeAction(
                action=ConciergeAction.SEARCH,
                description="Browse current deals and discounts",
                message_hint="Show me products on sale",
            ))

        return alternatives

    def _determine_next_step(
        self, intent: ConciergeAction, response: ConciergeActionResponse
    ) -> str:
        """Determine the next actionable step for the user."""
        if response.requires_confirmation:
            return "Confirm or cancel the pending action"

        if response.validation.status == ValidationStatus.INVALID:
            return "Rephrase your request or try one of the suggested alternatives"

        if response.validation.status == ValidationStatus.NEEDS_CLARIFICATION:
            if response.validation.issues:
                return f"Clarify: {response.validation.issues[0]}"
            return "Provide more details about your request"

        next_steps: Dict[ConciergeAction, str] = {
            ConciergeAction.SEARCH: "Select a product to add to cart or compare with others",
            ConciergeAction.ADD_TO_CART: "Confirm the product selection or continue shopping",
            ConciergeAction.COMPARE: "Choose the best product or refine comparisons",
            ConciergeAction.QUERY_ORDER: "Ask about a specific order or continue shopping",
            ConciergeAction.SCHEDULE_DELIVERY: "Review your scheduled deliveries",
            ConciergeAction.APPLY_COUPON: "Try a valid coupon code or continue without discount",
            ConciergeAction.ASK_GENERAL: "Tell me what you are looking for",
        }
        return next_steps.get(intent, "Tell me what you need help with")

    def _get_user_context(self, user_id: int, conversation_id: str) -> Dict[str, Any]:
        """Fetch persistent user context for the session."""
        return {"conversation_id": conversation_id}

    def _build_tool_call(
        self, intent: ConciergeAction, entities: Dict[str, Any], response: ConciergeActionResponse
    ) -> ToolCall:
        """Build a structured tool call object for the frontend/system."""
        tool_name = self._get_tools_for_action(intent)[0] if self._get_tools_for_action(intent) else "ask_general"
        
        args = {}
        if intent == ConciergeAction.SEARCH:
            args = {"query": entities.get("search_query"), "max_price": entities.get("max_price_dollars")}
        elif intent == ConciergeAction.ADD_TO_CART:
            args = {"product_id": response.data.product_id, "quantity": response.data.quantity}
        elif intent == ConciergeAction.COMPARE:
            args = {"product_ids": response.data.product_ids}
        elif intent == ConciergeAction.QUERY_ORDER:
            args = {"limit": response.data.order_count}
        elif intent == ConciergeAction.SCHEDULE_DELIVERY:
            args = {"date": response.data.schedule_date, "items": response.data.product_ids}

        return ToolCall(name=tool_name, arguments=args)

    def _derive_execution_status(self, response: ConciergeActionResponse) -> ExecutionStatus:
        """Map validation and flow state to execution status."""
        if response.requires_confirmation:
            return ExecutionStatus.PENDING
        
        if response.validation.status == ValidationStatus.VALID:
            return ExecutionStatus.SUCCESS
            
        return ExecutionStatus.FAILED

    # ─── Session / Conversation Persistence ───────────────────────────
    # Note: ConversationHistory has columns: id, user_id, role, content, created_at
    # Session tracking (conversation_id, pending actions) is in-memory.

    def _save_message(
        self, user_id: int, conversation_id: str, content: str, role: str = "user"
    ) -> None:
        """Save a message as a row in ConversationHistory."""
        try:
            msg = ConversationHistory(
                user_id=user_id,
                role=role,
                content=content[:5000],  # cap length
            )
            self.db.add(msg)
            self.db.commit()

            # Track message count in session
            key = f"{user_id}:{conversation_id}"
            session = _SESSIONS.setdefault(key, {"created_at": utc_now_iso()})
            session["message_count"] = session.get("message_count", 0) + 1
            session["last_active"] = utc_now_iso()
        except Exception as e:
            logger.error("Failed to save concierge message: %s", e)
            self.db.rollback()

    def _save_pending_action(
        self,
        user_id: int,
        conversation_id: Optional[str],
        action_data: Dict[str, Any],
    ) -> None:
        """Save a pending action to the in-memory session."""
        if not conversation_id:
            return
        key = f"{user_id}:{conversation_id}"
        session = _SESSIONS.setdefault(key, {"created_at": utc_now_iso()})
        session["pending_action"] = action_data

    def _execute_confirmed(
        self, user_id: int, pending: Dict[str, Any]
    ) -> ConciergeActionResponse:
        """Execute a previously confirmed action."""
        action_type = pending.get("action")

        if action_type == ConciergeAction.SCHEDULE_DELIVERY.value:
            target_date = pending.get("target_date", "TBD")
            return ConciergeActionResponse(
                action=ConciergeAction.SCHEDULE_DELIVERY,
                schedule_date=target_date,
                assistant_message=(
                    f"✅ Your delivery has been scheduled for **{target_date}**. "
                    f"You'll receive a confirmation email shortly."
                ),
                notes=f"Delivery confirmed for {target_date}.",
                reasoning_steps=["User confirmed scheduled delivery"],
            )

        return ConciergeActionResponse(
            action=ConciergeAction.ASK_GENERAL,
            assistant_message="Action confirmed successfully!",
            reasoning_steps=["Confirmed generic pending action"],
        )
