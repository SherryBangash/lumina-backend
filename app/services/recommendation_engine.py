import logging
from typing import List, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.models import Product, OrderItem, UserBehavior
from app.services.search_service import SemanticSearchService

logger = logging.getLogger(__name__)

class RecommendationEngine:
    """AI-driven recommendation engine."""

    def __init__(self, db: Session):
        self.db = db
        self.search_service = SemanticSearchService(db)

    def get_frequently_bought_together(self, product_id: int, limit: int = 4) -> List[Dict[str, Any]]:
        """Collaborative filtering: Products often appearing in the same order."""
        # Find order IDs containing the source product
        order_ids = (
            self.db.query(OrderItem.order_id)
            .filter(OrderItem.product_id == product_id)
            .subquery()
        )

        # Find other products in those orders
        other_products = (
            self.db.query(Product, func.count(OrderItem.id).label("freq"))
            .join(OrderItem, OrderItem.product_id == Product.id)
            .filter(OrderItem.order_id.in_(order_ids))
            .filter(Product.id != product_id)
            .group_by(Product.id)
            .order_by(func.count(OrderItem.id).desc())
            .limit(limit)
            .all()
        )

        return [
            {
                "id": p.id,
                "name": p.name,
                "price": float(p.price),
                "image_url": p.image_url,
                "frequency_score": freq
            }
            for p, freq in other_products
        ]

    def get_personal_recommendations(self, user_id: int, limit: int = 8) -> List[Dict[str, Any]]:
        """Content-based filtering: Recommendations based on user's recent views."""
        # 1. Get recent product views
        recent_views = (
            self.db.query(UserBehavior.product_id)
            .filter(UserBehavior.user_id == user_id, UserBehavior.event_type == "view")
            .order_by(UserBehavior.created_at.desc())
            .limit(3)
            .all()
        )
        
        if not recent_views:
            # Fallback to popular products
            popular = self.db.query(Product).order_by(Product.rating_avg.desc()).limit(limit).all()
            return [{"id": p.id, "name": p.name, "price": float(p.price), "image_url": p.image_url} for p in popular]

        # 2. Find similar products for the last viewed item
        last_product_id = recent_views[0][0]
        return self.search_service.get_similar_products(last_product_id, limit=limit)
