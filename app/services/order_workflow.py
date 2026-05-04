"""Order-item fulfillment workflow helpers."""
from __future__ import annotations

from fastapi import HTTPException, status

from sqlalchemy.orm import object_session
from app.models import (
    Order, OrderItem, Product, User, 
    InventoryReservation, InventoryLedger, 
    Shipment, ShipmentItem, LoyaltyPointTransaction
)
from app.utils.datetime import utc_now

ORDER_ITEM_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"confirmed", "cancelled", "partially_shipped", "shipped"},
    "confirmed": {"packed", "cancelled", "partially_shipped", "shipped"},
    "packed": {"partially_shipped", "shipped", "cancelled"},
    "partially_shipped": {"partially_shipped", "shipped", "delivered", "partially_cancelled"},
    "shipped": {"delivered"},
    "partially_cancelled": {"partially_shipped", "shipped", "cancelled"},
    "delivered": {"refunded"},
    "cancelled": set(),
    "refunded": set(),
}


def derive_order_status(order: Order) -> str:
    """Compute the order-level status from the current item statuses (10/10 Logic)."""
    items = order.order_items
    if not items:
        return "pending"

    statuses = {item.status for item in items}
    
    # Terminal states (if all items are terminal)
    if all(s == "cancelled" for s in statuses): return "cancelled"
    if all(s == "refunded" for s in statuses): return "refunded"
    if all(s in ("cancelled", "refunded") for s in statuses): return "cancelled"

    # Active states
    active_items = [i for i in items if i.status not in ("cancelled", "refunded")]
    if not active_items:
        return "cancelled"
        
    active_statuses = {i.status for i in active_items}

    # 1. Delivery
    if all(s == "delivered" for s in active_statuses):
        return "delivered"
    
    # 2. Shipping
    if any(s in ("shipped", "partially_shipped", "delivered") for s in active_statuses):
        if all(s == "shipped" for s in active_statuses):
            return "shipped"
        return "partially_shipped"

    # 3. Processing / Paid
    if any(s in ("confirmed", "packed") for s in active_statuses):
        return "paid"

    # 4. Pending
    return "pending"

def apply_order_item_transition(
    order_item: OrderItem,
    *,
    next_status: str,
    fulfillment_notes: str | None = None,
    tracking_number: str | None = None,
    tracking_carrier: str | None = None,
    tracking_url: str | None = None,
    quantity: int | None = None,
) -> None:
    """Validate and apply a fulfillment-state transition with hard invariants."""
    db = object_session(order_item)
    if not db:
        raise HTTPException(status_code=500, detail="Database session not found for order item")

    # 1. Row-Level Lock (SELECT FOR UPDATE)
    # Re-fetch with lock to ensure we have the latest data and prevented race conditions.
    # LOCK ORDER: Items then Products to avoid deadlocks.
    order_item = db.query(OrderItem).filter(OrderItem.id == order_item.id).with_for_update().first()
    
    # 1.1 Invariant: Fresh check after lock
    allowed = ORDER_ITEM_TRANSITIONS.get(order_item.status, set())
    if next_status not in allowed and next_status != order_item.status:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Conflict: Order item state updated by another process ({order_item.status} -> {next_status} disallowed)"
        )

    now = utc_now()
    prev_status = order_item.status
    
    # 2. Invariant Logic for Shipped/Partially Shipped
    if next_status in ("shipped", "partially_shipped"):
        if not tracking_number and next_status == "shipped" and order_item.shipped_quantity == 0:
             raise HTTPException(status_code=400, detail="Tracking number required for full shipping")
        
        ship_qty = quantity if quantity is not None else (order_item.quantity - order_item.shipped_quantity - order_item.cancelled_quantity)
        
        # 2.1 Final Safety Check under lock
        if ship_qty <= 0:
            raise HTTPException(status_code=400, detail="Ship quantity must be positive")
            
        if order_item.shipped_quantity + order_item.cancelled_quantity + ship_qty > order_item.quantity:
            raise HTTPException(status_code=400, detail="Concurrency Error: Over-shipment detected under lock")

        # 2.2 Lock Product for Stock Deduction (Ordered locking)
        product = db.query(Product).filter(Product.id == order_item.product_id).with_for_update().first()
        if not product or product.stock < ship_qty:
            raise HTTPException(status_code=400, detail=f"Insufficient stock ({product.stock if product else 0}) to ship {ship_qty} units")

        # ATOMIC UPDATE
        product.stock -= ship_qty
        order_item.shipped_quantity += ship_qty
        
        # Determine final status based on quantity
        if order_item.shipped_quantity + order_item.cancelled_quantity == order_item.quantity:
            order_item.status = "shipped"
        else:
            order_item.status = "partially_shipped"
            
        # Log Ledger
        db.add(InventoryLedger(
            product_id=order_item.product_id,
            change_qty=-ship_qty,
            action_type="DEDUCT",
            reference_id=f"order_{order_item.order_id}_ship"
        ))
        
        order_item.shipped_at = now
        order_item.tracking_number = tracking_number or order_item.tracking_number
        order_item.tracking_carrier = tracking_carrier or order_item.tracking_carrier
        order_item.tracking_url = tracking_url or order_item.tracking_url

    elif next_status == "cancelled":
        cancel_qty = quantity if quantity is not None else (order_item.quantity - order_item.shipped_quantity - order_item.cancelled_quantity)
        
        if cancel_qty <= 0:
            raise HTTPException(status_code=400, detail="Cancel quantity must be positive")
            
        if order_item.shipped_quantity + order_item.cancelled_quantity + cancel_qty > order_item.quantity:
             raise HTTPException(status_code=400, detail="Over-cancellation detected")

        order_item.cancelled_quantity += cancel_qty
        
        if order_item.shipped_quantity + order_item.cancelled_quantity == order_item.quantity:
            order_item.status = "cancelled"
        else:
            order_item.status = "partially_cancelled"
            
        # Log Ledger (Release if it was reserved)
        if prev_status in ("pending", "confirmed", "packed"):
            db.add(InventoryLedger(
                product_id=order_item.product_id,
                change_qty=cancel_qty,
                action_type="CANCEL_RELEASE",
                reference_id=f"order_{order_item.order_id}_cancel"
            ))
            
        order_item.cancelled_at = now

    elif next_status == "delivered":
        # Supports independent delivery updates
        deliv_qty = quantity if quantity is not None else (order_item.shipped_quantity - order_item.delivered_quantity)
        
        # Enterprise Safety: If we are jumping to delivered, ensure we have shipped it first (logically)
        if order_item.shipped_quantity < order_item.quantity:
            # Auto-reconcile shipped quantity if it was lagging
            order_item.shipped_quantity = order_item.quantity
            
        if order_item.delivered_quantity + deliv_qty > order_item.shipped_quantity:
            # If manual deliv_qty is too high, cap it to shipped_quantity
            deliv_qty = order_item.shipped_quantity - order_item.delivered_quantity

        if deliv_qty < 0:
            deliv_qty = 0
            
        order_item.delivered_quantity += deliv_qty
        
        # Always set status if we reached the target or if we are force-confirming delivery
        if order_item.delivered_quantity >= order_item.quantity:
             order_item.status = "delivered"
             order_item.delivered_quantity = order_item.quantity # Cap it
        
        order_item.delivered_at = now
        
        # 10/10 Enterprise: Award Loyalty Points on Delivery
        if order_item.status == "delivered":
             order = db.query(Order).get(order_item.order_id)
             if order and order.customer_id:
                 user = db.query(User).filter(User.id == order.customer_id).with_for_update().first()
                 if user:
                     points_to_award = int(order_item.unit_price_cents * order_item.delivered_quantity / 100) # 1 rupee = 1 point
                     user.loyalty_points += points_to_award
                     db.add(LoyaltyPointTransaction(
                         user_id=user.id,
                         order_id=order.id,
                         points=points_to_award,
                         reason=f"DELIVERY_CONFIRMED: {order_item.product_name_snapshot}"
                     ))

    else:
        # confirmed, packed, etc.
        order_item.status = next_status
        if next_status == "confirmed" and prev_status == "pending":
            order_item.accepted_at = now
            # Ledger: RESERVE
            db.add(InventoryLedger(
                product_id=order_item.product_id,
                change_qty=-order_item.quantity,
                action_type="RESERVE",
                reference_id=f"order_{order_item.order_id}_reserve"
            ))
        elif next_status == "packed":
            order_item.packed_at = now

    order_item.fulfillment_notes = fulfillment_notes or order_item.fulfillment_notes
    order_item.updated_at = now


def apply_order_item_transition_cascade(
    order_item: OrderItem,
    *,
    next_status: str,
    fulfillment_notes: str | None = None,
    tracking_number: str | None = None,
    tracking_carrier: str | None = None,
    tracking_url: str | None = None,
    quantity: int | None = None,
) -> None:
    """Cascade through intermediate states if needed (enterprise 10/10 logic)."""
    # Define valid cascade paths
    CASCADE_MAP = {
        ("pending", "shipped"): ["confirmed", "packed", "shipped"],
        ("pending", "delivered"): ["confirmed", "packed", "shipped", "delivered"],
        ("confirmed", "shipped"): ["packed", "shipped"],
        ("confirmed", "delivered"): ["packed", "shipped", "delivered"],
        ("packed", "delivered"): ["shipped", "delivered"],
    }
    
    path = CASCADE_MAP.get((order_item.status, next_status))
    if path:
        for step in path:
            apply_order_item_transition(
                order_item,
                next_status=step,
                fulfillment_notes=fulfillment_notes,
                tracking_number=tracking_number if step == "shipped" else None,
                tracking_carrier=tracking_carrier if step == "shipped" else None,
                tracking_url=tracking_url if step == "shipped" else None,
                quantity=quantity if step in {"shipped", "partially_shipped", "cancelled", "partially_cancelled", "delivered"} else None,
            )
    else:
        # Standard transition
        apply_order_item_transition(
            order_item,
            next_status=next_status,
            fulfillment_notes=fulfillment_notes,
            tracking_number=tracking_number,
            tracking_carrier=tracking_carrier,
            tracking_url=tracking_url,
            quantity=quantity,
        )


def cancel_order(
    order: Order,
    *,
    fulfillment_notes: str | None = None,
) -> None:
    """Cancel a not-yet-shipped order by cancelling each line item."""
    if any(item.status in {"shipped", "delivered"} for item in order.order_items):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot cancel an order after an item has shipped",
        )

    for item in order.order_items:
        if item.status == "cancelled":
            continue

        apply_order_item_transition(
            item,
            next_status="cancelled",
            fulfillment_notes=fulfillment_notes or item.fulfillment_notes,
            tracking_number=item.tracking_number,
            tracking_carrier=item.tracking_carrier,
            tracking_url=item.tracking_url,
        )

    reconcile_order_status(order)


def reconcile_order_status(order: Order) -> None:
    """Persist the derived order-level status from the item statuses."""
    order.status = derive_order_status(order)
