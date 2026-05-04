"""Seller dashboard and fulfillment endpoints."""
import logging
from typing import Literal, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from app.core.dependencies import CurrentSeller, get_current_seller
from app.models import Order, OrderItem, Product, User
from app.db.session import get_db
from app.schemas.order import OrderItemResponse, OrderItemStatusUpdate
from app.schemas.seller import SellerDashboardResponse
from app.services.audit import write_audit_log
from app.services.order_workflow import apply_order_item_transition_cascade, reconcile_order_status
from app.services.seller_service import SellerService
from app.services.events import EventPublisher, EventTypes
from app.services.financial_service import FinancialService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/seller", tags=["seller"])


@router.get("/dashboard", response_model=SellerDashboardResponse)
def get_seller_dashboard(
    days: int = 30,
    current_user: User = Depends(get_current_seller),
    db = Depends(get_db),
):
    """Get seller dashboard."""
    try:
        service = SellerService(db)
        dashboard = service.get_seller_dashboard(current_user.id, days)
        if not dashboard:
            raise HTTPException(status_code=500, detail="Failed to get dashboard")
        return dashboard
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Dashboard error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to get seller dashboard")


@router.get("/inventory-alerts", response_model=list)
def get_inventory_alerts(
    current_user: User = Depends(get_current_seller),
    db = Depends(get_db),
):
    """Get seller inventory alerts."""
    try:
        service = SellerService(db)
        alerts = service.get_inventory_alerts(current_user.id)
        return alerts
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Get alerts error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to get inventory alerts")


@router.get("/orders/pending", response_model=list)
def get_pending_orders(
    current_user: User = Depends(get_current_seller),
    db = Depends(get_db),
):
    """Get pending orders for seller."""
    try:
        service = SellerService(db)
        orders = service.get_pending_orders(current_user.id)
        return orders
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Get orders error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to get pending orders")


@router.get("/products")
def list_seller_products(
    current_user: User = Depends(get_current_seller),
    skip: int = 0,
    limit: int = 20,
    q: str | None = None,
    is_active: bool | None = None,
    stock_state: Literal["in_stock", "out_of_stock", "low_stock"] | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """List products owned by the current seller with moderation-style filters."""
    try:
        skip = max(0, skip)
        limit = min(100, max(1, limit))

        query = db.query(Product).filter(Product.seller_id == current_user.id)

        if q:
            search_term = f"%{q.strip()}%"
            query = query.filter(
                or_(
                    Product.name.ilike(search_term),
                    Product.description.ilike(search_term),
                )
            )

        if is_active is not None:
            query = query.filter(Product.is_active == is_active)

        if stock_state == "in_stock":
            query = query.filter(Product.stock > 0)
        elif stock_state == "out_of_stock":
            query = query.filter(Product.stock <= 0)
        elif stock_state == "low_stock":
            query = query.filter(Product.stock > 0, Product.stock <= 5)

        products = (
            query.order_by(Product.updated_at.desc(), Product.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

        # Serialize explicitly to avoid runtime schema drift issues.
        serialized = [
            {
                "id": product.id,
                "seller_id": product.seller_id,
                "category_id": product.category_id,
                "name": product.name,
                "description": product.description,
                "price_cents": product.price_cents,
                "stock": product.stock,
                "vector_id": product.vector_id,
                "image_urls": product.image_urls,
                "is_active": product.is_active,
                "rating_avg": product.rating_avg,
                "rating_count": product.rating_count,
                "created_at": product.created_at.isoformat() if product.created_at else None,
                "updated_at": product.updated_at.isoformat() if product.updated_at else None,
            }
            for product in products
        ]

        return {"success": True, "data": serialized}
    except Exception as e:
        logger.error("Seller products error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list seller products",
        )


@router.get("/order-items")
def list_seller_order_items(
    current_user: CurrentSeller,
    status_filter: Literal["pending", "confirmed", "packed", "shipped", "delivered", "cancelled"] | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """List fulfillment-scoped order items owned by the current seller."""
    query = (
        db.query(OrderItem)
        .options(selectinload(OrderItem.order))
        .filter(OrderItem.seller_id == current_user.id)
    )
    if status_filter:
        query = query.filter(OrderItem.status == status_filter)

    items = query.order_by(OrderItem.created_at.desc(), OrderItem.id.desc()).all()
    return {
        "success": True,
        "data": [OrderItemResponse.model_validate(item) for item in items],
    }


@router.get("/orders")
def list_seller_orders(
    current_user: CurrentSeller,
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
) -> dict:
    """List orders containing products owned by the current seller."""
    try:
        service = SellerService(db)
        orders = service.list_seller_orders(current_user.id, skip, limit)
        return {
            "success": True,
            "data": orders,
        }
    except Exception as e:
        logger.error("List seller orders error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to list seller orders")


@router.get("/orders/{order_id}")
def get_seller_order(
    order_id: int,
    current_user: CurrentSeller,
    db: Session = Depends(get_db),
) -> dict:
    """Get full order details, but scoped to the seller's items."""
    try:
        service = SellerService(db)
        order_data = service.get_seller_order_detail(order_id, current_user.id)
        if not order_data:
            raise HTTPException(status_code=404, detail="Order not found or access denied")
        return {
            "success": True,
            "data": order_data,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Get seller order error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to get order details")


@router.patch("/order-items/{order_item_id}")
def update_seller_order_item(
    order_item_id: int,
    payload: OrderItemStatusUpdate,
    current_user: CurrentSeller,
    db: Session = Depends(get_db),
) -> dict:
    """Apply a fulfillment transition to a seller-owned order item."""
    order_item = (
        db.query(OrderItem)
        .options(selectinload(OrderItem.order))
        .filter(OrderItem.id == order_item_id, OrderItem.seller_id == current_user.id)
        .first()
    )
    if not order_item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order item not found",
        )

    apply_order_item_transition_cascade(
        order_item,
        next_status=payload.status,
        fulfillment_notes=payload.fulfillment_notes,
        tracking_number=payload.tracking_number,
        tracking_carrier=payload.tracking_carrier,
        tracking_url=payload.tracking_url,
        quantity=payload.quantity,
    )
    reconcile_order_status(order_item.order)
    
    # Audit log the actual result
    write_audit_log(
        db,
        actor_id=current_user.id,
        actor_role="seller",
        action="seller.fulfillment_updated",
        target_type="order_item",
        target_id=order_item.id,
        metadata={"requested_status": payload.status, "actual_status": order_item.status},
    )
    
    # Phase 2 & 5: Event and Settlement Integration
    publisher = EventPublisher(db)
    if order_item.status == "shipped":
        publisher.publish(EventTypes.ORDER_SHIPPED, {
            "order_id": order_item.order_id,
            "item_id": order_item.id,
            "customer_id": order_item.order.customer_id
        })
    elif order_item.status == "delivered":
        publisher.publish(EventTypes.ORDER_DELIVERED, {
            "order_id": order_item.order_id,
            "item_id": order_item.id,
            "customer_id": order_item.order.customer_id
        })
        # Trigger actual financial crediting
        fin_svc = FinancialService(db)
        fin_svc.settle_item_funds(order_item.id)
    elif order_item.status == "refunded":
         # Trigger clawback
        fin_svc = FinancialService(db)
        fin_svc.refund_item_funds(order_item.id)

    db.commit()
    db.refresh(order_item)

    return {
        "success": True,
        "data": OrderItemResponse.model_validate(order_item),
    }
@router.get("/dashboard/analytics-performance")
def get_analytics_performance(
    months: int = 6,
    seller: User = Depends(get_current_seller),
    db: Session = Depends(get_db),
) -> Any:
    """Get monthly performance analytics for charts."""
    service = SellerService(db)
    return {"success": True, "data": service.get_performance_analytics(seller.id, months)}


@router.get("/dashboard/analytics-categories")
def get_analytics_categories(
    seller: User = Depends(get_current_seller),
    db: Session = Depends(get_db),
) -> Any:
    """Get category distribution for pie charts."""
    service = SellerService(db)
    return {"success": True, "data": service.get_category_distribution(seller.id)}
