import logging
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import or_

from app.models import Product
from app.services.embeddings import get_embeddings_service
from app.services.vector_store import get_vector_store

logger = logging.getLogger(__name__)

class SemanticSearchService:
    """Enterprise-grade search combining SQL filters and Vector similarity."""

    def __init__(self, db: Session):
        self.db = db
        self.embeddings = get_embeddings_service()
        self.vector_store = get_vector_store()

    def search_products(
        self, 
        query: str, 
        limit: int = 12, 
        min_price: Optional[int] = None, 
        max_price: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """Hybrid search orchestration."""
        # 1. Semantic Search (Vector)
        embedding = self.embeddings.embed_text(query)
        vector_results = self.vector_store.search(embedding, limit=limit * 2)
        
        vector_ids = [r["product_id"] for r in vector_results]
        
        # 2. SQL Query for Hydration and Filtering
        sql_query = self.db.query(Product).filter(Product.id.in_(vector_ids))
        
        if min_price is not None:
            sql_query = sql_query.filter(Product.price >= min_price / 100)
        if max_price is not None:
            sql_query = sql_query.filter(Product.price <= max_price / 100)
            
        products = sql_query.all()
        
        # 3. Sort by Vector Similarity (original order)
        product_map = {p.id: p for p in products}
        sorted_results = []
        for vid in vector_ids:
            if vid in product_map:
                p = product_map[vid]
                sorted_results.append({
                    "id": p.id,
                    "name": p.name,
                    "description": p.description,
                    "price": float(p.price),
                    "image_url": p.image_url,
                    "rating": p.rating_avg,
                    "score": next((r["_additional"]["distance"] for r in vector_results if r["product_id"] == vid), 1.0)
                })
                
        # 4. Keyword Fallback (if vector search returned nothing or too few)
        if len(sorted_results) < limit / 2:
            keyword_results = self.db.query(Product).filter(
                or_(
                    Product.name.ilike(f"%{query}%"),
                    Product.description.ilike(f"%{query}%")
                )
            ).limit(limit).all()
            
            seen_ids = {r["id"] for r in sorted_results}
            for p in keyword_results:
                if p.id not in seen_ids:
                    sorted_results.append({
                        "id": p.id,
                        "name": p.name,
                        "description": p.description,
                        "price": float(p.price),
                        "image_url": p.image_url,
                        "rating": p.rating_avg,
                        "score": 1.0 # Lower priority
                    })

        return sorted_results[:limit]

    def index_product(self, product: Product):
        """Index a product into the vector store."""
        embedding = self.embeddings.embed_text(f"{product.name} {product.description}")
        self.vector_store.upsert(
            product_id=product.id,
            vector_id=str(product.id),
            name=product.name,
            description=product.description,
            price_cents=int(product.price * 100),
            embedding=embedding
        )

    def get_similar_products(self, product_id: int, limit: int = 5) -> List[Dict[str, Any]]:
        """Find visually or semantically similar products."""
        vector_results = self.vector_store.search_similar(str(product_id), limit=limit)
        product_ids = [r["product_id"] for r in vector_results]
        
        products = self.db.query(Product).filter(Product.id.in_(product_ids)).all()
        return [
            {
                "id": p.id,
                "name": p.name,
                "price": float(p.price),
                "image_url": p.image_url,
                "rating": p.rating_avg
            }
            for p in products
        ]
