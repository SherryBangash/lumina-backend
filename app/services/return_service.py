from typing import List, Optional
from sqlalchemy.orm import Session
from fastapi import HTTPException, status
import logging

from app.models import Order, OrderItem, OrderReturn, OrderReturnItem, Refund, Payment
from app.utils.datetime import utc_now
from app.services.order_workflow import reconcile_order_status
from app.services.events import EventPublisher, EventTypes

logger = logging.getLogger(__name__)

class ReturnService:
    """Service handling product returns and refunds."""

    @staticmethod
    def request_return(
        db: Session, 
        customer_id: int, 
        order_id: int, 
        items: List[dict], 
        reason: str
    ) -> OrderReturn:
        """Create a new return request."""
        order = db.query(Order).filter(Order.id == order_id, Order.customer_id == customer_id).first()
        if not order:
            raise HTTPException(status_code=404, detail="Order not found")

        if order.status != "delivered":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only delivered orders can be returned"
            )

        order_return = OrderReturn(
            order_id=order_id,
            customer_id=customer_id,
            reason=reason,
            status="pending"
        )
        db.add(order_return)
        db.flush()

        for item_data in items:
            order_item_id = item_data["order_item_id"]
            qty = item_data["quantity"]

            order_item = db.query(OrderItem).filter(
                OrderItem.id == order_item_id, 
                OrderItem.order_id == order_id
            ).first()

            if not order_item or order_item.delivered_quantity < qty:
                raise HTTPException(status_code=400, detail=f"Invalid return quantity for item {order_item_id}")

            return_item = OrderReturnItem(
                order_return_id=order_return.id,
                order_item_id=order_item_id,
                quantity=qty,
                status="pending"
            )
            db.add(return_item)

        db.commit()
        db.refresh(order_return)
        
        # Publish Event
        publisher = EventPublisher(db)
        publisher.publish(EventTypes.ORDER_RETURN_REQUESTED, {
            "order_id": order_id,
            "customer_id": customer_id,
            "return_id": order_return.id
        })
        
        return order_return

    @staticmethod
    def approve_return(db: Session, return_id: int, seller_id: int) -> OrderReturn:
        """Sellers approve a return request for their items."""
        order_return = db.query(OrderReturn).filter(OrderReturn.id == return_id).first()
        if not order_return:
            raise HTTPException(status_code=404, detail="Return request not found")

        # Verify items belong to seller
        for item in order_return.items:
            if item.order_item.seller_id == seller_id:
                item.status = "approved"
        
        # If all items are approved/rejected, update overall status
        if all(item.status != "pending" for item in order_return.items):
            order_return.status = "approved"
            order_return.updated_at = utc_now()

        db.commit()
        
        # Publish Event if fully approved
        if order_return.status == "approved":
            publisher = EventPublisher(db)
            publisher.publish(EventTypes.ORDER_RETURN_APPROVED, {
                "order_id": order_return.order_id,
                "customer_id": order_return.customer_id,
                "return_id": order_return.id
            })

        return order_return

    @staticmethod
    def reject_return(db: Session, return_id: int, seller_id: int, notes: str = None) -> OrderReturn:
        """Sellers reject a return request for their items."""
        order_return = db.query(OrderReturn).filter(OrderReturn.id == return_id).first()
        if not order_return:
            raise HTTPException(status_code=404, detail="Return request not found")

        # Verify items belong to seller
        for item in order_return.items:
            if item.order_item.seller_id == seller_id:
                item.status = "rejected"
        
        # If all items are approved/rejected, update overall status
        if all(item.status != "pending" for item in order_return.items):
            order_return.status = "rejected"
            order_return.notes = notes
            order_return.updated_at = utc_now()

        db.commit()
        
        # Publish Event if fully rejected
        if order_return.status == "rejected":
            publisher = EventPublisher(db)
            publisher.publish(EventTypes.ORDER_RETURN_REJECTED, {
                "order_id": order_return.order_id,
                "customer_id": order_return.customer_id,
                "return_id": order_return.id
            })

        return order_return

    @staticmethod
    def process_refund(db: Session, return_id: int) -> Refund:
        """Process the actual refund once items are received."""
        order_return = db.query(OrderReturn).filter(OrderReturn.id == return_id).first()
        if not order_return or order_return.status != "received":
             # In a real flow, it might be 'approved' or 'received'
             pass

        order = order_return.order
        payment = db.query(Payment).filter(Payment.order_id == order.id).first()
        
        if not payment:
            raise HTTPException(status_code=404, detail="Original payment not found")

        # Calculate refund amount
        refund_amount_cents = 0
        for item in order_return.items:
            if item.status == "received":
                refund_amount_cents += item.order_item.unit_price_cents * item.quantity
                # Deduct from seller balance
                seller = item.order_item.product.seller
                seller.balance_cents -= item.order_item.unit_price_cents * item.quantity

        refund = Refund(
            payment_id=payment.id,
            amount_cents=refund_amount_cents,
            status="completed",
            reason=f"Return #{return_id}: {order_return.reason}"
        )
        db.add(refund)
        
        order_return.status = "completed"
        
        # Restock items? Usually returns are checked for quality first
        # But for this demo, we'll restock
        for item in order_return.items:
            if item.status == "received":
                item.order_item.product.stock += item.quantity
        
        db.commit()
        return refund

return_service = ReturnService()
