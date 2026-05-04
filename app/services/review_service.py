import logging
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.models import Review, Product, Order, OrderItem
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)

class ReviewService:
    """Enterprise-grade product review and verified purchase orchestration."""

    @staticmethod
    def create_review(
        db: Session, 
        user_id: int, 
        product_id: int, 
        rating: int, 
        content: str, 
        title: Optional[str] = None
    ) -> Review:
        """Create a review with verified purchase check."""
        
        # 1. Verified Purchase Check
        is_verified = db.query(OrderItem).join(Order).filter(
            Order.customer_id == user_id,
            OrderItem.product_id == product_id,
            Order.status == "delivered"
        ).first() is not None

        # 2. Create Review
        review = Review(
            product_id=product_id,
            author_id=user_id,
            rating=rating,
            title=title,
            content=content,
            is_verified_purchase=is_verified
        )
        db.add(review)
        db.flush()

        # 3. Update Product Rating Aggregate
        ReviewService._update_product_rating(db, product_id)

        db.commit()
        db.refresh(review)
        return review

    @staticmethod
    def _update_product_rating(db: Session, product_id: int):
        """Re-calculate and sync product rating average."""
        stats = db.query(
            func.avg(Review.rating).label("avg_rating"),
            func.count(Review.id).label("count")
        ).filter(Review.product_id == product_id).first()

        product = db.query(Product).filter(Product.id == product_id).first()
        if product and stats:
            product.rating_avg = float(stats.avg_rating or 0.0)
            product.rating_count = int(stats.count or 0)
            logger.info(f"Updated product {product_id} rating: {product.rating_avg} ({product.rating_count} reviews)")

review_service = ReviewService()
