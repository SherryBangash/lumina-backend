from typing import Optional, List
from sqlalchemy.orm import Session, selectinload
from app.models import Order, OrderItem
from app.repositories.base import BaseRepository
from app.repositories.interfaces import IRepository
from abc import abstractmethod
from app.core.context import get_tenant_id

class IOrderRepository(IRepository):
    @abstractmethod
    def get_with_items(self, db: Session, order_id: int) -> Optional[Order]: pass
    
    @abstractmethod
    def list_customer_orders(self, db: Session, customer_id: int, skip: int, limit: int) -> List[Order]: pass

class OrderRepository(BaseRepository[Order], IOrderRepository):
    def __init__(self):
        super().__init__(Order)

    def get_with_items(self, db: Session, order_id: int) -> Optional[Order]:
        """Fetch order with items, enforcing seller isolation if applicable."""
        tenant_id = get_tenant_id()
        query = db.query(Order).options(selectinload(Order.order_items))
        
        if tenant_id is not None:
            # If seller is logged in, only allow fetching if they have items in this order
            query = query.join(Order.order_items).filter(
                Order.id == order_id,
                OrderItem.seller_id == tenant_id
            ).distinct()
        else:
            query = query.filter(Order.id == order_id)
            
        return query.first()

    def list_customer_orders(self, db: Session, customer_id: int, skip: int, limit: int) -> List[Order]:
        """List orders for a customer. Not affected by seller tenant_id."""
        return (
            db.query(Order)
            .options(selectinload(Order.order_items))
            .filter(Order.customer_id == customer_id)
            .order_by(Order.created_at.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

order_repo = OrderRepository()
