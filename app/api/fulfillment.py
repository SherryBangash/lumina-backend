"""Fulfillment API — Phase 4: Warehouse Orchestration for Sellers."""
import logging
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import re
from app.core.dependencies import CurrentSeller
from app.db.session import get_db
from app.models import OrderItem, Order, IdempotentRequest, Shipment, ShipmentItem
from app.services.order_workflow import apply_order_item_transition, apply_order_item_transition_cascade, reconcile_order_status
from app.services.events import EventPublisher, EventTypes
from app.services.picking_service import PickingService
from app.services.shipment_service import shipment_service

CARRIER_REGISTRY = {
    "TCS": r"^\d{10,15}$",
    "Leopard": r"^[A-Z0-9]{8,12}$",
    "PostEx": r"^PX\d{10}$",
    "BlueEx": r"^\d{10}$",
    "Standard": r"^[A-Z0-9-]{3,30}$",
}

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/fulfillment", tags=["Fulfillment"])

class FulfillmentActionRequest(BaseModel):
    notes: Optional[str] = None
    tracking_number: Optional[str] = None
    carrier: Optional[str] = "Standard"
    tracking_url: Optional[str] = None
    quantity: Optional[int] = None # For partial ships/cancels

@router.post("/items/{item_id}/confirm")
def confirm_item(
    item_id: int,
    request: FulfillmentActionRequest,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    """Sellers accept a pending order item, permanently reducing inventory."""
    item = db.query(OrderItem).filter(OrderItem.id == item_id).first()
    if not item or item.seller_id != seller.id:
        raise HTTPException(status_code=404, detail="Order item not found")

    apply_order_item_transition(item, next_status="confirmed", fulfillment_notes=request.notes)
    
    order = db.query(Order).get(item.order_id)
    reconcile_order_status(order)
    
    db.commit()
    logger.info(f"Seller {seller.id} confirmed item {item_id}")
    return {"success": True, "status": item.status}

@router.post("/items/{item_id}/pack")
def pack_item(
    item_id: int,
    request: FulfillmentActionRequest,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    """Sellers mark an item as packed and ready for carrier pickup."""
    item = db.query(OrderItem).filter(OrderItem.id == item_id).first()
    if not item or item.seller_id != seller.id:
        raise HTTPException(status_code=404, detail="Order item not found")

    apply_order_item_transition(item, next_status="packed", fulfillment_notes=request.notes)
    
    order = db.query(Order).get(item.order_id)
    reconcile_order_status(order)
    
    db.commit()
    return {"success": True, "status": item.status}

@router.post("/items/{item_id}/ship")
def ship_item(
    item_id: int,
    request: FulfillmentActionRequest,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(None, alias="Idempotency-Key")
):
    """Sellers provide tracking info and mark item as shipped (supports partial)."""
    if not request.tracking_number:
        raise HTTPException(status_code=400, detail="Tracking number required for shipping")

    # 1. Carrier Validation
    pattern = CARRIER_REGISTRY.get(request.carrier, r"^[A-Z0-9-]{5,30}$")
    if not re.match(pattern, request.tracking_number):
         raise HTTPException(status_code=400, detail=f"Invalid tracking number format for carrier {request.carrier}")

    # 2. Idempotency Check
    if idempotency_key:
        from datetime import timedelta
        from app.utils.datetime import utc_now
        import json
        existing = db.query(IdempotentRequest).filter(
            IdempotentRequest.idempotency_key == idempotency_key,
            IdempotentRequest.user_id == seller.id
        ).first()
        if existing:
            return JSONResponse(content=json.loads(existing.response_body), status_code=existing.status_code)

    # 3. Fetch and Lock Order Item
    item = db.query(OrderItem).filter(OrderItem.id == item_id).with_for_update().first()
    if not item or item.seller_id != seller.id:
        raise HTTPException(status_code=404, detail="Order item not found")

    ship_qty = request.quantity or (item.quantity - item.shipped_quantity - item.cancelled_quantity)

    # 4. Apply Domain Transition (handles inventory and item status)
    apply_order_item_transition(
        item,
        next_status="shipped",
        fulfillment_notes=request.notes,
        tracking_number=request.tracking_number,
        tracking_carrier=request.carrier,
        tracking_url=request.tracking_url,
        quantity=ship_qty
    )
    
    # 5. Create Shipment Records
    shipment = Shipment(
        order_id=item.order_id,
        carrier=request.carrier,
        tracking_number=request.tracking_number,
        tracking_url=request.tracking_url,
        status="shipped"
    )
    db.add(shipment)
    db.flush() # Get shipment ID
    
    db.add(ShipmentItem(
        shipment_id=shipment.id,
        order_item_id=item.id,
        quantity=ship_qty
    ))
    
    order = db.get(Order, item.order_id)
    reconcile_order_status(order)
    
    # 6. Trigger Domain Events
    publisher = EventPublisher(db)
    event_type = EventTypes.ITEM_SHIPPED if item.status == "shipped" else EventTypes.ITEM_PARTIALLY_SHIPPED
    publisher.publish(event_type, {
        "order_id": order.id,
        "item_id": item.id,
        "quantity": ship_qty,
        "tracking": request.tracking_number,
        "carrier": request.carrier
    })
    
    # Also publish global order shipped if fully fulfilled (optional but good)
    if item.status == "shipped":
         publisher.publish(EventTypes.ORDER_SHIPPED, {"order_id": order.id})
    
    # 7. Save response for idempotency
    response_data = {"success": True, "status": item.status, "shipped_quantity": item.shipped_quantity}
    if idempotency_key:
        db.add(IdempotentRequest(
            idempotency_key=idempotency_key,
            user_id=seller.id,
            request_hash=f"ship_{item_id}_{ship_qty}",
            response_body=json.dumps(response_data),
            expires_at=utc_now() + timedelta(hours=24)
        ))

    db.commit()
    return response_data

@router.post("/items/{item_id}/cancel")
def cancel_item_units(
    item_id: int,
    request: FulfillmentActionRequest,
    seller: CurrentSeller,
    db: Session = Depends(get_db)
):
    """Sellers cancel specific units of an order item."""
    item = db.query(OrderItem).filter(OrderItem.id == item_id).with_for_update().first()
    if not item or item.seller_id != seller.id:
        raise HTTPException(status_code=404, detail="Order item not found")

    cancel_qty = request.quantity or (item.quantity - item.shipped_quantity - item.cancelled_quantity)
    
    apply_order_item_transition(
        item,
        next_status="cancelled",
        fulfillment_notes=request.notes,
        quantity=cancel_qty
    )
    
    order = db.get(Order, item.order_id)
    reconcile_order_status(order)
    db.commit()
    
    return {"success": True, "status": item.status, "cancelled_quantity": item.cancelled_quantity}

@router.get("/picking-list")
def get_picking_list(
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    """Returns a consolidated list of items to pick for the warehouse staff."""
    picker = PickingService(db)
    results = picker.generate_picking_list(seller.id)
    return {"success": True, "data": results}
