"""Secure order, checkout, and guest-tracking endpoints."""

import logging
from datetime import timedelta
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session, selectinload

from app.core.dependencies import CurrentCustomer, get_current_user
from app.core.security import create_refresh_token, hash_refresh_token
from app.db.session import get_db
from app.models import Order, OrderItem, User
from app.repositories.crud import OrderCRUD, ProductCRUD
from app.schemas.order import (
    CheckoutRequest,
    ConfirmPaymentRequest,
    GuestOrderLookupRequest,
    PaymentMethodEnum,
)
from app.services.audit import write_audit_log
from app.services.checkout_service import CheckoutOrchestrator
from app.services.payment_methods import MultiPaymentService
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/orders", tags=["Orders"])


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _build_checkout_details(
    request: CheckoutRequest,
    *,
    tracking_token_hash: str | None = None,
) -> dict:
    return {
        "contact_email": _clean_optional_text(request.contact_email),
        "shipping_first_name": _clean_optional_text(request.shipping_first_name),
        "shipping_last_name": _clean_optional_text(request.shipping_last_name),
        "shipping_address": _clean_optional_text(request.shipping_address),
        "shipping_address_line2": _clean_optional_text(request.shipping_address_line2),
        "shipping_city": _clean_optional_text(request.shipping_city),
        "shipping_state": _clean_optional_text(request.shipping_state),
        "shipping_postal_code": _clean_optional_text(request.shipping_postal_code),
        "shipping_country": _clean_optional_text(request.shipping_country),
        "shipping_phone_number": _clean_optional_text(request.shipping_phone_number),
        "shipping_method": _clean_optional_text(request.shipping_method) or "standard",
        "guest_tracking_token_hash": tracking_token_hash,
        "guest_tracking_expires_at": _guest_tracking_expiry() if tracking_token_hash else None,
        "session_id": "guest",
    }


def _serialize_order(
    order: Order,
    viewer: User | None = None,
    *,
    include_all_items: bool = False,
) -> dict:
    if include_all_items or viewer is None:
        visible_items = order.order_items
    elif viewer.has_role("admin") or order.customer_id == viewer.id:
        visible_items = order.order_items
    elif viewer.has_role("seller"):
        visible_items = [item for item in order.order_items if item.seller_id == viewer.id]
    else:
        visible_items = []

    items = [
        {
            "id": item.id,
            "product_id": item.product_id,
            "seller_id": item.seller_id,
            "product_name_snapshot": item.product_name_snapshot,
            "product_image_url_snapshot": item.product_image_url_snapshot,
            "quantity": item.quantity,
            "shipped_quantity": item.shipped_quantity,
            "delivered_quantity": item.delivered_quantity,
            "cancelled_quantity": item.cancelled_quantity,
            "price_cents": item.unit_price_cents,
            "status": item.status,
            "tracking_number": item.tracking_number,
            "tracking_carrier": item.tracking_carrier,
            "tracking_url": item.tracking_url,
        }
        for item in visible_items
    ]

    return {
        "id": order.id,
        "customer_id": order.customer_id,
        "total_cents": order.total_cents,
        "currency": order.currency,
        "status": order.status,
        "payment_method": order.payment_method,
        "payment_status": order.payment_status,
        "payment_confirmed_at": order.payment_confirmed_at.isoformat() if order.payment_confirmed_at else None,
        "payment_notes": order.payment_notes,
        "contact_email": order.contact_email,
        "shipping_first_name": order.shipping_first_name,
        "shipping_last_name": order.shipping_last_name,
        "shipping_address": order.shipping_address,
        "shipping_address_line2": order.shipping_address_line2,
        "shipping_city": order.shipping_city,
        "shipping_state": order.shipping_state,
        "shipping_postal_code": order.shipping_postal_code,
        "shipping_country": order.shipping_country,
        "shipping_phone_number": order.shipping_phone_number,
        "shipping_method": order.shipping_method,
        "order_items": items,
        "created_at": order.created_at.isoformat(),
        "updated_at": order.updated_at.isoformat(),
    }


def _guest_tracking_expiry():
    return utc_now().replace(microsecond=0) + timedelta(days=30)


@router.post("/checkout", status_code=status.HTTP_201_CREATED)
async def checkout(
    request: CheckoutRequest,
    customer: CurrentCustomer,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> dict:
    """Authenticated checkout with idempotency and inventory locking."""
    resolved_idempotency_key = idempotency_key or request.idempotency_key or f"checkout_{uuid4().hex}"
    logger.info(
        "Attempting checkout: customer=%s, items=%s, payment=%s",
        customer.id,
        len(request.items),
        request.payment_method,
    )

    orchestrator = CheckoutOrchestrator(db)
    items = [{"product_id": item.product_id, "quantity": item.quantity} for item in request.items]
    
    checkout_details = _build_checkout_details(request)
    if not checkout_details.get("contact_email"):
        checkout_details["contact_email"] = customer.email
    
    result = await orchestrator.process_checkout(
        customer=customer,
        items=items,
        payment_method=request.payment_method,
        checkout_details=checkout_details,
        idempotency_key=resolved_idempotency_key
    )
    return result


@router.post("/guest-checkout", status_code=status.HTTP_201_CREATED)
async def guest_checkout(
    request: CheckoutRequest,
    db: Session = Depends(get_db),
) -> dict:
    """Guest checkout entrypoint with public-safe tracking token."""
    if not request.contact_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Contact email is required for guest checkout",
        )

    tracking_token = create_refresh_token()
    tracking_token_hash = hash_refresh_token(tracking_token)
    checkout_details = _build_checkout_details(request, tracking_token_hash=tracking_token_hash)

    for item in request.items:
        product = ProductCRUD.get_product(db, item.product_id)
        if not product:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Product {item.product_id} not found",
            )
        if product.stock < item.quantity:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Insufficient stock for {product.name}",
            )

    items_data = [{"product_id": item.product_id, "quantity": item.quantity} for item in request.items]
    
    orchestrator = CheckoutOrchestrator(db)
    idempotency_key = request.idempotency_key or f"guest_checkout_{uuid4().hex}"
    
    # Needs to be awaited
    result = await orchestrator.process_checkout(
        customer=None,
        items=items_data,
        payment_method=request.payment_method,
        checkout_details=checkout_details,
        idempotency_key=idempotency_key
    )
    
    payload = result.get("data", result)
    return {
        "order_id": payload["order_id"],
        "amount_cents": payload.get("total_cents", 0),
        "currency": "PKR",
        "tracking_token": tracking_token,
        "payment_method": request.payment_method.value,
        "payment_details": payload.get("payment_details"),
        "message": payload.get("message", "Guest checkout created."),
    }


@router.post("/track", status_code=status.HTTP_200_OK)
def track_guest_order(
    payload: GuestOrderLookupRequest,
    db: Session = Depends(get_db),
) -> dict:
    """Public-safe guest order tracking lookup."""
    order = (
        db.query(Order)
        .options(selectinload(Order.order_items))
        .filter(Order.id == payload.order_id)
        .first()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    if order.customer_id is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tracked order belongs to an account. Sign in to view it.",
        )

    if (order.contact_email or "").strip().lower() != payload.contact_email.strip().lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tracking details do not match this order",
        )

    if order.guest_tracking_token_hash != hash_refresh_token(payload.tracking_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tracking details do not match this order",
        )

    if order.guest_tracking_expires_at and order.guest_tracking_expires_at <= utc_now():
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Tracking token has expired",
        )

    return {"success": True, "data": _serialize_order(order, include_all_items=True)}


@router.post("/{order_id}/confirm-payment", status_code=status.HTTP_200_OK)
def confirm_payment(
    order_id: int,
    request: ConfirmPaymentRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Allow admins or sellers to confirm a pending payment."""
    order = (
        db.query(Order)
        .options(selectinload(Order.order_items))
        .filter(Order.id == order_id)
        .first()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    if user.has_role("admin"):
        pass
    elif user.has_role("seller"):
        seller_product_ids = {
            res[0]
            for res in db.query(OrderItem.product_id).filter(OrderItem.seller_id == user.id).all()
        }
        order_product_ids = {oi.product_id for oi in order.order_items}
        if not order_product_ids.issubset(seller_product_ids):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Can only confirm orders for your products",
            )
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admin and sellers can confirm payments",
        )

    payment_service = MultiPaymentService(db)
    return payment_service.confirm_payment(
        order=order,
        payment_method=PaymentMethodEnum(order.payment_method),
        transaction_id=request.transaction_id,
        actor_user_id=user.id,
        actor_role=user.role,
    )


@router.get("/{order_id}", status_code=status.HTTP_200_OK)
def get_order(
    order_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Get a single order with RBAC filtering."""
    order = (
        db.query(Order)
        .options(selectinload(Order.order_items))
        .filter(Order.id == order_id)
        .first()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    if user.has_role("admin"):
        pass
    elif user.has_role("seller"):
        seller_ids = {item.seller_id for item in order.order_items}
        if user.id not in seller_ids:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot view this order")
    elif order.customer_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot view this order")

    write_audit_log(
        db,
        actor_id=user.id,
        actor_role=user.role,
        action="view_order",
        target_type="order",
        target_id=str(order.id),
        metadata={},
    )

    return {"success": True, "data": _serialize_order(order, user)}


@router.get("/", status_code=status.HTTP_200_OK)
def list_orders(
    user: User = Depends(get_current_user),
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
) -> dict:
    """List orders with RBAC filtering."""
    if user.has_role("admin"):
        orders = (
            db.query(Order)
            .options(selectinload(Order.order_items))
            .order_by(Order.created_at.desc(), Order.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
    elif user.has_role("seller"):
        orders = (
            db.query(Order)
            .join(OrderItem)
            .filter(OrderItem.seller_id == user.id)
            .options(selectinload(Order.order_items))
            .distinct()
            .order_by(Order.created_at.desc(), Order.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
    else:
        orders = (
            db.query(Order)
            .filter(Order.customer_id == user.id)
            .options(selectinload(Order.order_items))
            .order_by(Order.created_at.desc(), Order.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

    return {"success": True, "data": [_serialize_order(order, user) for order in orders]}
