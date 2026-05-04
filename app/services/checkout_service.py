"""Enterprise Checkout Orchestration Service."""

import logging
from datetime import timedelta
from typing import List, Dict, Any
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from app.models import Order, OrderItem, Product, InventoryReservation, User
from app.core.state_machines import OrderStateMachine, OrderState
from app.utils.datetime import utc_now
from app.services.payment_methods import MultiPaymentService
from app.services.inventory_service import inventory_service

logger = logging.getLogger(__name__)

class CheckoutOrchestrator:
    """Handles creating reservations, drafting orders, and failing gracefully."""
    
    def __init__(self, db: Session):
        self.db = db
        self.payment_service = MultiPaymentService(db)

    async def _reserve_inventory(self, items: List[Dict[str, Any]], session_identifier: str) -> List[InventoryReservation]:
        reservations = []
        for item in items:
            res = inventory_service.reserve_stock(
                self.db, 
                product_id=item["product_id"], 
                quantity=item["quantity"], 
                session_id=session_identifier
            )
            reservations.append(res)
        return reservations

    def release_inventory(self, order_id: int):
        """Release reservations if order is cancelled or payment fails."""
        inventory_service.cancel_reservation(self.db, order_id)
        logger.info(f"Released inventory reservations for order {order_id}")

    def confirm_consumption(self, order_id: int):
        """Consume reservations and deduct physical stock upon successful order confirmation."""
        inventory_service.commit_reservation(self.db, order_id)
        logger.info(f"Consumed reservations and deducted stock for order {order_id}")

    async def process_checkout(
        self,
        customer: User,
        items: List[Dict[str, Any]],
        payment_method: str,
        checkout_details: Dict[str, Any],
        idempotency_key: str
    ) -> Dict[str, Any]:
        """Orchestrates checkout, inventory locking, and payment initiation."""
        
        # 1. Idempotency Check
        existing_order = self.db.query(Order).filter(Order.idempotency_key == idempotency_key).first()
        if existing_order:
            logger.info("Idempotency hit for checkout %s", idempotency_key)
            # return existing order details to avoid duplicates
            return {
                "success": True,
                "data": {
                    "order_id": existing_order.id,
                    "status": existing_order.status,
                    "total_cents": existing_order.total_cents,
                    "message": "Already processed"
                }
            }
        
        try:
            # 2. Inventory Reservation
            customer_id = getattr(customer, "id", "guest")
            session_identifier = f"customer_{customer_id}_{idempotency_key}"
            reservations = await self._reserve_inventory(items, session_identifier)
            
            # 3. Create Draft Order
            total_cents = 0
            # Clean up keys for Order model
            shipping_data = {
                "contact_email": checkout_details.get("contact_email"),
                "shipping_first_name": checkout_details.get("shipping_first_name"),
                "shipping_last_name": checkout_details.get("shipping_last_name"),
                "shipping_address": checkout_details.get("shipping_address"),
                "shipping_address_line2": checkout_details.get("shipping_address_line2"),
                "shipping_city": checkout_details.get("shipping_city"),
                "shipping_state": checkout_details.get("shipping_state"),
                "shipping_postal_code": checkout_details.get("shipping_postal_code"),
                "shipping_country": checkout_details.get("shipping_country"),
                "shipping_phone_number": checkout_details.get("shipping_phone_number"),
                "shipping_method": checkout_details.get("shipping_method", "standard"),
                "guest_tracking_token_hash": checkout_details.get("guest_tracking_token_hash"),
                "guest_tracking_expires_at": checkout_details.get("guest_tracking_expires_at"),
            }

            order = Order(
                customer_id=customer.id if getattr(customer, "id", None) else None,
                status=OrderState.DRAFT.value,
                idempotency_key=idempotency_key,
                total_amount=0.0,
                payment_method=payment_method,
                **shipping_data
            )
            self.db.add(order)
            self.db.flush()
            
            # 4. Attach Items and Link Reservations
            for index, item in enumerate(items):
                res = reservations[index]
                res.order_id = order.id
                
                product = res.product
                item_total = product.price_cents * item["quantity"]
                total_cents += item_total
                
                order_item = OrderItem(
                    order_id=order.id,
                    product_id=product.id,
                    seller_id=product.seller_id,
                    product_name_snapshot=product.name,
                    quantity=item["quantity"],
                    unit_price=product.price_cents / 100.0,
                    status="pending"
                )
                self.db.add(order_item)
                
            order.total_amount = total_cents / 100.0
            self.db.flush()

            # 5. Transition to RESERVED
            order.status = OrderStateMachine.transition(order.status, OrderState.RESERVED.value)
            self.db.flush()
            
            # 6. Payment Initiation
            # Note: This might transition to PENDING_PAYMENT or PAID (for some methods)
            actor_id = getattr(customer, "id", None)
            actor_role = getattr(customer, "role", "guest")
            
            payment_response = self.payment_service.create_payment_intent(
                order=order,
                payment_method=payment_method,
                actor_user_id=actor_id,
                actor_role=actor_role
            )
            
            # 7. Finalize and Audit
            from app.services.audit import write_audit_log
            write_audit_log(
                self.db, actor_id=actor_id, actor_role=actor_role,
                action="order_created", target_type="order", target_id=str(order.id),
                metadata={"total_cents": order.total_cents, "items_count": len(items)}
            )

            from app.services.events import EventPublisher, EventTypes
            EventPublisher(self.db).publish(EventTypes.ORDER_CREATED, {
                "order_id": order.id,
                "customer_id": actor_id,
                "total_cents": order.total_cents
            })
            
            self.db.commit()
            
            return {
                "success": True,
                "data": {
                    "order_id": order.id,
                    "status": order.status,
                    "total_cents": order.total_cents,
                    "payment_details": payment_response,
                    "message": payment_response.get("message", "Order reserved and awaiting payment.")
                }
            }
            
        except Exception as e:
            self.db.rollback()
            logger.error("Checkout orchestration failed: %s", e)
            if isinstance(e, HTTPException):
                raise e
            raise HTTPException(status_code=500, detail=f"Checkout failed: {str(e)}")
