from abc import ABC, abstractmethod
from typing import Optional, List, Any
from sqlalchemy.orm import Session
from app.models import User, AuthSession, Product, Order

class IRepository(ABC):
    @abstractmethod
    def get(self, db: Session, id: Any) -> Optional[Any]: pass
    
    @abstractmethod
    def create(self, db: Session, obj_in: Any) -> Any: pass
    
    @abstractmethod
    def update(self, db: Session, db_obj: Any, obj_in: Any) -> Any: pass
    
    @abstractmethod
    def remove(self, db: Session, id: Any) -> Optional[Any]: pass

class IUserRepository(IRepository):
    @abstractmethod
    def get_by_email(self, db: Session, email: str) -> Optional[User]: pass
    
    @abstractmethod
    def get_by_reset_token_hash(self, db: Session, token_hash: str) -> Optional[Any]: pass

class IAuthSessionRepository(IRepository):
    @abstractmethod
    def get_by_hash(self, db: Session, token_hash: str) -> Optional[AuthSession]: pass
    
    @abstractmethod
    def get_active_session(self, db: Session, session_id: int) -> Optional[AuthSession]: pass

class IOrderRepository(IRepository):
    @abstractmethod
    def get_with_items(self, db: Session, order_id: int) -> Optional[Order]: pass
    
    @abstractmethod
    def list_customer_orders(self, db: Session, customer_id: int, skip: int, limit: int) -> List[Order]: pass
