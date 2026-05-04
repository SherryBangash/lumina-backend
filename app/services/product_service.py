from typing import Optional, List, Dict, Any
from sqlalchemy.orm import Session
from fastapi import HTTPException, status
import logging

from app.models import Product
from app.repositories.product import product_repo
from app.schemas.product import ProductCreate, ProductUpdate
# Importing AI engine dynamically to match existing pattern or directly if possible
from app.services.ai_engine import get_ai_engine

logger = logging.getLogger(__name__)

class ProductService:
    """Service layer handling product business logic."""
    
    @staticmethod
    def search_products(db: Session, query: str, limit: int = 20) -> List[Product]:
        """Business logic for searching products."""
        query = query.strip()
        if not query:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Search query is required",
            )
        safe_limit = min(100, max(1, limit))
        return product_repo.search_active(db, query, safe_limit)

    @staticmethod
    def create_product(
        db: Session, 
        seller_id: int, 
        request: ProductCreate
    ) -> Product:
        """Create a new product and handle embeddings."""
        logger.info("Creating product: %s by seller %s", request.name, seller_id)
        
        # Mapping Pydantic to dict
        product_data = request.model_dump()
        product_data["seller_id"] = seller_id
        
        product = product_repo.create(db, obj_in=product_data)
        
        if not product:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create product",
            )
        
        try:
            ai_engine = get_ai_engine()
            vector_id = ai_engine.embed_product(
                product.id,
                product.name,
                product.description,
                product.price_cents,
            )
            if vector_id:
                product_repo.update(db, db_obj=product, obj_in={"vector_id": vector_id})
                logger.info("Product %s embedded", product.id)
        except Exception as e:
            logger.warning("Embedding failed: %s", e)
        
        return product

    @staticmethod
    def get_product_or_error(db: Session, product_id: int) -> Product:
        """Fetch product or raise 404."""
        product = product_repo.get(db, product_id)
        if not product or not product.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )
        return product

    @staticmethod
    def list_products(
        db: Session, 
        skip: int = 0, 
        limit: int = 20,
        category_id: Optional[int] = None,
        min_price: Optional[int] = None,
        max_price: Optional[int] = None,
        in_stock: Optional[bool] = None,
        sort_by: Optional[str] = "featured"
    ) -> List[Product]:
        """List active products with advanced filters."""
        skip = max(0, skip)
        safe_limit = min(100, max(1, limit))
        return product_repo.list_active(
            db, 
            skip=skip, 
            limit=safe_limit,
            category_id=category_id,
            min_price=min_price,
            max_price=max_price,
            in_stock=in_stock,
            sort_by=sort_by
        )

    @staticmethod
    def get_recommendations(db: Session, product_id: int, limit: int = 4) -> List[Product]:
        """Get product recommendations based on category."""
        product = ProductService.get_product_or_error(db, product_id)
        safe_limit = min(12, max(1, limit))
        return product_repo.get_related(db, product.id, product.category_id, safe_limit)

    @staticmethod
    def update_product(
        db: Session, 
        product_id: int, 
        seller_id: int, 
        seller_role: str,
        request: ProductUpdate
    ) -> Product:
        """Update a product with authorization check."""
        product = ProductService.get_product_or_error(db, product_id)
        
        if product.seller_id != seller_id and seller_role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Can only update your own products",
            )
            
        updated_product = product_repo.update(db, db_obj=product, obj_in=request)
        logger.info("Product %s updated", product_id)
        return updated_product

    @staticmethod
    def delete_product(
        db: Session, 
        product_id: int, 
        seller_id: int, 
        seller_role: str
    ) -> None:
        """Soft delete a product and remove embeddings."""
        product = ProductService.get_product_or_error(db, product_id)
        
        if product.seller_id != seller_id and seller_role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Can only delete your own products",
            )
            
        product_repo.update(db, db_obj=product, obj_in={"is_active": False})
        
        try:
            ai_engine = get_ai_engine()
            ai_engine.delete_product_embedding(product_id)
        except Exception:
            pass
        
        logger.info("Product %s deleted", product_id)

product_service = ProductService()
