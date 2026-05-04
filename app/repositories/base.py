from typing import TypeVar, Generic, Type, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.core.context import get_tenant_id

ModelType = TypeVar("ModelType")

class BaseRepository(Generic[ModelType]):
    """Base repository with common CRUD operations and multi-tenancy support."""
    
    def __init__(self, model: Type[ModelType]):
        self.model = model
    
    def get(self, db: Session, id: Any) -> Optional[ModelType]:
        """Get a single record by ID, respecting tenant isolation."""
        tenant_id = get_tenant_id()
        query = db.query(self.model).filter(self.model.id == id)
        
        if tenant_id is not None and hasattr(self.model, "seller_id"):
            query = query.filter(self.model.seller_id == tenant_id)
            
        return query.first()
    
    def get_multi(self, db: Session, *, skip: int = 0, limit: int = 100) -> list[ModelType]:
        """Get multiple records, respecting tenant isolation."""
        tenant_id = get_tenant_id()
        query = db.query(self.model)
        
        if tenant_id is not None and hasattr(self.model, "seller_id"):
            query = query.filter(self.model.seller_id == tenant_id)
            
        return query.offset(skip).limit(limit).all()
    
    def create(self, db: Session, *, obj_in: Any) -> ModelType:
        """Create a new record, automatically injecting tenant_id if applicable."""
        obj_data = obj_in if isinstance(obj_in, dict) else obj_in.model_dump()
        
        # Inject tenant_id if it's set in context and model has seller_id
        tenant_id = get_tenant_id()
        if tenant_id is not None and hasattr(self.model, "seller_id") and "seller_id" not in obj_data:
            obj_data["seller_id"] = tenant_id
            
        db_obj = self.model(**obj_data)
        db.add(db_obj)
        db.commit()
        db.refresh(db_obj)
        return db_obj
        
    def update(self, db: Session, *, db_obj: ModelType, obj_in: Any | dict[str, Any]) -> ModelType:
        """Update an existing record."""
        obj_data = obj_in if isinstance(obj_in, dict) else obj_in.model_dump(exclude_unset=True)
        for field, value in obj_data.items():
            if hasattr(db_obj, field):
                setattr(db_obj, field, value)
        
        db.add(db_obj)
        db.commit()
        db.refresh(db_obj)
        return db_obj

    def remove(self, db: Session, *, id: int) -> Optional[ModelType]:
        """Delete a record."""
        obj = db.get(self.model, id)
        if obj:
            db.delete(obj)
            db.commit()
        return obj
