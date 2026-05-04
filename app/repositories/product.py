from typing import Optional, List, Any
from sqlalchemy.orm import Session
from sqlalchemy import or_
import logging
import json

from app.models import Product
from app.repositories.base import BaseRepository

logger = logging.getLogger(__name__)

class ProductRepository(BaseRepository[Product]):
    """Product repository handling database access only."""
    
    def __init__(self):
        super().__init__(Product)
        
    def create(self, db: Session, *, obj_in: Any | dict) -> Product:
        obj_data = obj_in if isinstance(obj_in, dict) else obj_in.model_dump()
        if "price_cents" in obj_data and obj_data["price_cents"] is not None:
            obj_data["price"] = float(obj_data.pop("price_cents")) / 100.0
        if "image_urls" in obj_data and isinstance(obj_data["image_urls"], list):
            obj_data["image_urls"] = json.dumps(obj_data["image_urls"])
            
        db_obj = self.model(**obj_data)
        db.add(db_obj)
        db.commit()
        db.refresh(db_obj)
        return db_obj

    def update(self, db: Session, *, db_obj: Product, obj_in: Any | dict[str, Any]) -> Product:
        obj_data = obj_in if isinstance(obj_in, dict) else obj_in.model_dump(exclude_unset=True)
        if "price_cents" in obj_data and obj_data["price_cents"] is not None:
            obj_data["price"] = float(obj_data.pop("price_cents")) / 100.0
        if "image_urls" in obj_data and isinstance(obj_data["image_urls"], list):
            obj_data["image_urls"] = json.dumps(obj_data["image_urls"])
            
        for field, value in obj_data.items():
            if hasattr(db_obj, field):
                setattr(db_obj, field, value)
        
        db.add(db_obj)
        db.commit()
        db.refresh(db_obj)
        return db_obj
        
    def search_active(
        self, 
        db: Session, 
        query: str, 
        limit: int = 20
    ) -> List[Product]:
        """Search active products by name or description."""
        search_term = f"%{query}%"
        return (
            db.query(Product)
            .filter(
                Product.is_active.is_(True),
                or_(
                    Product.name.ilike(search_term),
                    Product.description.ilike(search_term),
                ),
            )
            .order_by(Product.rating_avg.desc(), Product.rating_count.desc())
            .limit(limit)
            .all()
        )
        
    def list_active(
        self, 
        db: Session, 
        skip: int = 0, 
        limit: int = 20, 
        seller_id: Optional[int] = None,
        category_id: Optional[int] = None,
        min_price: Optional[int] = None,
        max_price: Optional[int] = None,
        in_stock: Optional[bool] = None,
        sort_by: Optional[str] = "featured"
    ) -> List[Product]:
        """List active products with advanced filtering and sorting."""
        query = db.query(Product).filter(Product.is_active.is_(True))
        if seller_id is not None:
            query = query.filter(Product.seller_id == seller_id)
        if category_id is not None:
            query = query.filter(Product.category_id == category_id)
        if min_price is not None:
            # min_price is units, so compare with price column
            query = query.filter(Product.price >= min_price)
        if max_price is not None:
            query = query.filter(Product.price <= max_price)
        if in_stock is True:
            query = query.filter(Product.stock > 0)
        elif in_stock is False:
            query = query.filter(Product.stock == 0)
            
        if sort_by == "price_asc":
            query = query.order_by(Product.price.asc())
        elif sort_by == "price_desc":
            query = query.order_by(Product.price.desc())
        elif sort_by == "newest":
            query = query.order_by(Product.created_at.desc())
        elif sort_by == "rating":
            query = query.order_by(Product.rating_avg.desc(), Product.rating_count.desc())
        else: # featured (default)
            query = query.order_by(Product.rating_avg.desc(), Product.created_at.desc())
            
        return query.offset(skip).limit(limit).all()

    def get_related(
        self, 
        db: Session, 
        product_id: int, 
        category_id: int, 
        limit: int = 4
    ) -> List[Product]:
        """Get related products in the same category."""
        return (
            db.query(Product)
            .filter(
                Product.is_active.is_(True),
                Product.id != product_id,
                Product.category_id == category_id,
            )
            .order_by(Product.rating_avg.desc(), Product.rating_count.desc())
            .limit(limit)
            .all()
        )

# Global singleton
product_repo = ProductRepository()
