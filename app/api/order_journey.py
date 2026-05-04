"""Real-Time Delivery Journey System API."""
import logging
from typing import List, Optional
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sales import Order, OrderStatusLog
# CurrentUser and CurrentAdmin removed as they are unused
from app.services.websocket_manager import get_connection_manager
from app.utils.datetime import utc_now, utc_now_iso

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/journey", tags=["Journey"])

manager = get_connection_manager()

# Pydantic Schemas
class OrderStatusLogOut(BaseModel):
    id: int
    order_id: int
    status: str
    timestamp: datetime
    note: Optional[str]

    model_config = ConfigDict(from_attributes=True)

class OrderItemOut(BaseModel):
    id: int
    product_name_snapshot: str
    status: str
    quantity: int
    price_cents: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)

class OrderJourneyResponse(BaseModel):
    id: int
    status: str
    shipping_first_name: Optional[str]
    shipping_last_name: Optional[str]
    shipping_address: Optional[str]
    shipping_address_line2: Optional[str]
    shipping_city: Optional[str]
    shipping_state: Optional[str]
    shipping_postal_code: Optional[str]
    eta: Optional[datetime]
    logs: List[OrderStatusLogOut]
    order_items: List[OrderItemOut]
    total_cents: int

class StatusUpdateRequest(BaseModel):
    status: str
    note: Optional[str] = None

# Helper to broadcast update
async def _broadcast_order_update(order_id: int, status: str, log: OrderStatusLog, customer_id: Optional[int]):
    payload = {
        "type": "order_journey_update",
        "order_id": order_id,
        "status": status,
        "log": {
            "id": log.id,
            "status": log.status,
            "timestamp": log.timestamp.isoformat() if log.timestamp else utc_now_iso(),
            "note": log.note,
        }
    }
    
    # Broadcast to customer channel directly
    if customer_id:
        await manager.broadcast_to_user(str(customer_id), payload)
    
    # Broadcast to admin/seller orders channel
    await manager.broadcast_to_channel("orders", payload)

def _calculate_eta(status: str, current_time: datetime) -> Optional[datetime]:
    if status == "SHIPPED":
        return current_time + timedelta(hours=24)
    elif status == "OUT_FOR_DELIVERY":
        return current_time + timedelta(hours=2)
    elif status == "DELIVERED":
        return current_time
    elif status == "PREPARED":
        return current_time + timedelta(hours=48)
    elif status in ["CONFIRMED", "PAYMENT_VERIFIED"]:
        return current_time + timedelta(hours=72)
    return None

@router.get("/order/{order_id}", response_model=OrderJourneyResponse)
def get_order_journey(
    order_id: int,
    db: Session = Depends(get_db)
):
    """Customer: Get order journey and details."""
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
        
    eta = _calculate_eta(order.status, utc_now())

    return {
        "id": order.id,
        "status": order.status,
        "shipping_first_name": order.shipping_first_name,
        "shipping_last_name": order.shipping_last_name,
        "shipping_address": order.shipping_address,
        "shipping_address_line2": order.shipping_address_line2,
        "shipping_city": order.shipping_city,
        "shipping_state": order.shipping_state,
        "shipping_postal_code": order.shipping_postal_code,
        "eta": eta,
        "logs": order.status_logs,
        "order_items": [
            {
                "id": i.id,
                "product_name_snapshot": i.product_name_snapshot,
                "status": i.status,
                "quantity": i.quantity,
                "price_cents": getattr(i, 'price_cents', None) or int(float(i.unit_price or 0) * 100)
            }
            for i in order.order_items
        ],
        "total_cents": order.total_cents
    }

@router.get("/track/{order_id}", response_model=OrderJourneyResponse)
def track_order_journey(
    order_id: int,
    db: Session = Depends(get_db)
):
    """Alias for tracking, public or authenticated depending on requirements."""
    return get_order_journey(order_id, db)

async def _update_order_status(db: Session, order_id: int, status: str, note: Optional[str] = None):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    order.status = status
    
    log = OrderStatusLog(
        order_id=order.id,
        status=status,
        note=note,
        timestamp=utc_now()
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    
    await _broadcast_order_update(order.id, status, log, order.customer_id)
    return {"success": True, "status": status}

@router.post("/order/{order_id}/prepare")
async def seller_prepare_order(
    order_id: int,
    db: Session = Depends(get_db)
):
    """Seller: Mark order as prepared."""
    # Note: In real app, we verify seller owns this order
    return await _update_order_status(db, order_id, "PREPARED", "Order is prepared by seller.")

@router.post("/order/{order_id}/ship")
async def seller_ship_order(
    order_id: int,
    db: Session = Depends(get_db)
):
    """Seller: Mark order as shipped."""
    return await _update_order_status(db, order_id, "SHIPPED", "Order has been handed over to courier.")

@router.post("/order/{order_id}/status")
async def admin_update_status(
    order_id: int,
    request: StatusUpdateRequest,
    db: Session = Depends(get_db)
):
    """Admin: Override order status."""
    return await _update_order_status(db, order_id, request.status, request.note or "Admin manually updated status.")
