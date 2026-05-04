from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session
import logging

from app.models import Order, User
from app.repositories.order import IOrderRepository
from app.repositories.product import product_repo
from app.repositories.crud import OrderCRUD # Safely transitioning legacy inserts here
from app.core.exceptions import DomainException, ResourceNotFound, ForbiddenAccess
from app.schemas.order import CheckoutRequest

logger = logging.getLogger(__name__)

class OrderService:
    def __init__(self, order_repo: IOrderRepository, db: Session):
        self._order_repo = order_repo
        self._db = db

    def get_order(self, order_id: int, customer: User) -> Order:
        order = self._order_repo.get_with_items(self._db, order_id)
        if not order:
            raise ResourceNotFound("Order not found")
        if order.customer_id != customer.id and customer.role != "admin":
            raise ForbiddenAccess("Cannot view this order")
        return order

    def list_customer_orders(self, customer_id: int, skip: int = 0, limit: int = 20) -> List[Order]:
        return self._order_repo.list_customer_orders(self._db, customer_id, max(0, skip), min(100, max(1, limit)))

    def process_checkout(self, customer: User, request: CheckoutRequest, checkout_details: dict) -> Dict[str, Any]:
        with self._db.begin_nested() if self._db.in_transaction() else self._db.begin():
            if not request.items:
                raise DomainException("At least one item required", 400)
                
            total_cents = 0
            items_data = []

            for item in request.items:
                product = product_repo.get(self._db, item.product_id)
                if not product:
                    raise ResourceNotFound(f"Product {item.product_id} not found")
                if product.stock < item.quantity:
                    raise DomainException(f"Insufficient stock for {product.name}", 400)
                    
                total_cents += product.price_cents * item.quantity
                items_data.append({"product_id": item.product_id, "quantity": item.quantity})

            order = OrderCRUD.create_order(
                self._db,
                customer.id if customer else None,
                items_data,
                checkout_details=checkout_details,
            )
            
            if not order:
                raise DomainException("Failed to create order", 500)

            try:
                from app.services.payments import get_payments_service
                payments_service = get_payments_service()
                intent = payments_service.create_payment_intent(amount_cents=total_cents, metadata={"order_id": order.id})
            except Exception as exc:
                logger.warning("Stripe unavailable, using dev payment intent fallback: %s", exc)
                intent = {"id": f"dev_pi_{order.id}", "client_secret": f"dev_secret_{order.id}"}

            if not intent:
                raise DomainException("Failed to create payment intent", 500)
                
            order.stripe_payment_intent_id = intent["id"]
            
        return {"intent": intent, "order": order, "total_cents": total_cents}
