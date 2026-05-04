"""Enterprise AI routes — Phase 1: Decision Browser + Phase 5+ AI features."""
import logging
from typing import Any, List, Optional
import json
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, status, Body, Header
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_customer, get_current_seller, get_optional_user, get_current_user, get_current_admin
from app.db.session import get_db
from app.models import User, Product, IdempotentRequest
from app.utils.datetime import utc_now
from app.services.concierge_orchestrator import ConciergeOrchestrator
from app.services.concierge_service import ConciergeService
from app.services.group_buy_service import GroupBuyService
from app.services.seller_ai_service import SellerAIService
from app.services.decision_browser import DecisionBrowserService
from app.services.control_engine import ControlEngineService
from app.services.replenishment_engine import ReplenishmentEngine
from app.schemas.decision_schema import DecisionRequest, SingleProductDecisionRequest
from app.validators.ai import GroupBuyCreateRequest
from app.controllers.group_buy_controller import create_group_buy_session

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/ai", tags=["AI Enterprise"])


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 1: DECISION BROWSER
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/decision/cart", summary="Generate cart-level Decision Browser summary")
def get_cart_decision(
    request: DecisionRequest,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
) -> dict:
    """
    Core Phase 1 feature: Generate a structured AI decision summary for the
    entire cart. Called just before checkout to show conversion-boosting
    decision intelligence.
    
    - Honest: all signals are data-grounded, no invented confidence
    - Fast: purely synchronous, no LLM calls
    - Structured: returns typed JSON consumed by frontend Decision Browser UI
    """
    try:
        service = DecisionBrowserService(db)
        user_id = current_user.id if current_user else None

        cart_items = [
            {"product_id": item.product_id, "quantity": item.quantity}
            for item in request.cart_items
        ]

        result = service.generate_cart_decision(cart_items, user_id=user_id)
        return {"success": True, "data": result}

    except Exception as exc:
        logger.error("Cart decision browser error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not generate decision summary",
        )


@router.post("/decision/product", summary="Generate single-product Decision Browser summary")
def get_product_decision(
    request: SingleProductDecisionRequest,
    db: Session = Depends(get_db),
) -> dict:
    """
    Generates a concise decision summary for a single product.
    Used on the product detail page to show why-buy reasoning.
    """
    try:
        product = db.query(Product).filter(
            Product.id == request.product_id,
            Product.is_active == True
        ).first()

        if not product:
            raise HTTPException(status_code=404, detail="Product not found")

        service = DecisionBrowserService(db)
        result = service.generate_product_decision(product, quantity=request.quantity)
        return {"success": True, "data": result}

    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Product decision browser error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not generate decision summary",
        )


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 2+: AI CONCIERGE
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/concierge/semantic", summary="AI semantic concierge")
def process_semantic_action(
    message: str = Body(..., embed=True),
    customer: User = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> Any:
    """AI-Native Concierge for deep intent search and bundle building."""
    service = ConciergeOrchestrator(db)
    return service.handle_request(customer.id, message)


@router.post("/concierge", summary="AI concierge standard entry")
def post_concierge(
    message: str = Body(..., embed=True),
    customer: User = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> Any:
    """Standard entry point for AI Concierge."""
    service = ConciergeOrchestrator(db)
    return service.handle_request(customer.id, message)


@router.post("/concierge/confirm", summary="Confirm AI concierge action")
def confirm_concierge_action(
    action_id: str = Body(...),
    conversation_id: str = Body(...),
    confirmed: bool = Body(...),
    customer: User = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> Any:
    """Confirm or cancel a pending AI action."""
    service = ConciergeService(db)
    return service.confirm_action(customer.id, conversation_id, action_id, confirmed)


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 4: GROUP BUY
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/group-buy/create", summary="Create group buy session")
def create_group_buy(
    request: GroupBuyCreateRequest,
    customer: User = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> Any:
    """Create a viral group purchase session."""
    service = GroupBuyService(db)
    return create_group_buy_session(service, request=request, customer_id=customer.id)


@router.post("/group-buy/join/{session_id}", summary="Join group buy session")
def join_group_buy(
    session_id: int,
    customer: User = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> Any:
    """Join an active group buy session."""
    service = GroupBuyService(db)
    success = service.join_session(session_id, customer.id)
    if not success:
        raise HTTPException(status_code=400, detail="Cannot join session")
    return {"status": "joined", "session_id": session_id}


@router.get("/group-buy/active", summary="List active group buy sessions")
def list_active_group_buys(
    product_id: Optional[int] = None,
    db: Session = Depends(get_db),
) -> Any:
    """Return active sessions for optional product filter."""
    service = GroupBuyService(db)
    sessions = service.get_active_sessions(product_id=product_id)
    return {
        "success": True,
        "data": [
            {
                "id": s.id,
                "product_id": s.product_id,
                "creator_id": s.creator_id,
                "target_participants": s.target_participants,
                "discount_percent": s.discount_percent,
                "expires_at": s.expires_at,
                "status": s.status,
            }
            for s in sessions
        ],
    }


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 3: SELLER AI SUITE
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/seller/listing-enhance", summary="AI listing enhancement from one photo")
def enhance_listing(
    image_base64: str = Body(..., embed=True),
    tone: str = Body("professional", embed=True),
    seller: User = Depends(get_current_seller),
    db: Session = Depends(get_db),
) -> Any:
    """AI vision enhancement for product listings."""
    service = SellerAIService(db)
    result = service.generate_listing_from_photo(seller.id, image_base64, tone=tone)
    return {"success": True, "data": result}


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 6: GLOBAL SCALE (REPLENISHMENT & COMPLIANCE)
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/seller/replenishment-quests", summary="Autonomous restock quests")
def get_replenishment_quests(
    seller: User = Depends(get_current_seller),
    db: Session = Depends(get_db),
) -> Any:
    """Enterprise Logistics: Get AI-restock quests based on demand forecasts."""
    from app.services.replenishment_service import ReplenishmentService
    service = ReplenishmentService(db)
    return {"success": True, "data": service.run_global_forecasting(seller.id)}


@router.post("/seller/replenishment-restock", summary="Execute AI restock recommendation")
def seller_restock(
    product_id: int = Body(..., embed=True),
    quantity: int = Body(..., embed=True),
    seller: User = Depends(get_current_seller),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
) -> Any:
    """Apply restock action from replenishment panel."""
    if quantity <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be positive")

    if idempotency_key:
        existing = db.query(IdempotentRequest).filter(
            IdempotentRequest.idempotency_key == idempotency_key,
            IdempotentRequest.user_id == seller.id,
        ).first()
        if existing:
            return json.loads(existing.response_body)

    service = ReplenishmentEngine(db)
    success = service.trigger_auto_restock(product_id, quantity)
    if not success:
        raise HTTPException(status_code=404, detail="Product not found")

    payload = {
        "success": True,
        "data": {
            "product_id": product_id,
            "restocked_units": quantity,
            "status": "restock_queued",
        },
    }
    if idempotency_key:
        db.add(
            IdempotentRequest(
                idempotency_key=idempotency_key,
                user_id=seller.id,
                request_hash=f"restock_{product_id}_{quantity}",
                response_body=json.dumps(payload),
                status_code=200,
                expires_at=utc_now() + timedelta(hours=24),
            )
        )
    db.commit()
    return payload


@router.get("/logistics/compliance/{product_id}", summary="Global compliance check")
def check_shipping_compliance(
    product_id: int,
    country: str = "US",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    """Autonomous Logistics: Check if item is shippable to a destination."""
    service = ReplenishmentEngine(db)
    return service.check_global_compliance(product_id, country)


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 5: CONTROL ENGINE (ADMIN OVERSIGHT)
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/admin/health", summary="Marketplace Health Dashboard")
def get_admin_health(
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> Any:
    """Enterprise Control Center: Get platform-wide health KPIs."""
    service = ControlEngineService(db)
    return service.get_marketplace_health()


@router.get("/admin/risk-alerts", summary="Admin risk alerts")
def get_risk_alerts(
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> Any:
    """Get active risk alerts from the fraud detection engine."""
    service = ControlEngineService(db)
    return service.get_recent_risk_alerts()


@router.post("/admin/intervene", summary="Admin intervention tool")
def admin_intervene(
    target_user_id: int = Body(...),
    action: str = Body(...), # suspend, unsuspend, clear_risk
    reason: str = Body(...),
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> Any:
    """Platform Control: Intervene on a specific user's state."""
    service = ControlEngineService(db)
    success = service.intervene_on_user(admin.id, target_user_id, action, reason)
    return {"success": success, "action": action, "target_user_id": target_user_id}
