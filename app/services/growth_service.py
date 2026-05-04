"""Autonomous Growth Service — Phase 2: Behavioral Segmentation."""
import json
import logging
from datetime import timedelta
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.models import User, Order, UserBehavior
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)

class SegmentationTypes:
    NEW = "NEW"
    VALUED = "VALUED"
    VIP = "VIP"
    CHURN_RISK = "CHURN_RISK"
    INACTIVE = "INACTIVE"

class GrowthService:
    """Enterprise-grade service for user lifecycle management and autonomous growth."""

    def __init__(self, db: Session):
        self.db = db

    def sync_user_monetary_metrics(self, user_id: int) -> float:
        """Update the cached total spent for a user."""
        total = self.db.query(func.sum(Order.total_cents)).filter(
            Order.customer_id == user_id,
            Order.status == "paid"
        ).scalar() or 0
        
        user = self.db.query(User).filter(User.id == user_id).first()
        if user:
            user.total_spent_cents = total
            self.db.flush()

        return total

    def classify_user_segment(self, user_id: int) -> str:
        """
        Autonomous Segmentation Logic based on RFM (Recency, Frequency, Monetary).
        Classifies a user into growth-oriented segments.
        """
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user:
            return SegmentationTypes.NEW

        now = utc_now()
        
        # 1. Frequency: Count of successful orders
        order_count = self.db.query(Order).filter(Order.customer_id == user_id, Order.status == "paid").count()
        
        # 2. Recency: Last activity from UserBehavior or Order
        last_activity = self.db.query(func.max(UserBehavior.created_at)).filter(UserBehavior.user_id == user_id).scalar()
        if not last_activity:
            last_activity = user.created_at

        days_since_active = (now - last_activity).days

        # 3. Monetary is cached in total_spent_cents
        monetary = user.total_spent_cents

        # SEGMENATION HEURISTICS
        if monetary > 100000: # $1000+
            segment = SegmentationTypes.VIP
        elif order_count >= 3:
            segment = SegmentationTypes.VALUED
        elif days_since_active > 14 and order_count > 0:
            segment = SegmentationTypes.CHURN_RISK
        elif days_since_active > 30:
            segment = SegmentationTypes.INACTIVE
        else:
            segment = SegmentationTypes.NEW

        # Update the user record
        if user.customer_segment != segment:
            old_segment = user.customer_segment
            logger.info(f"User #{user_id} transitioned: {old_segment} -> {segment}")
            user.customer_segment = segment
            user.last_active_at = last_activity
            
            # Flush to ensure event has access to updated data if needed (though payload is enough)
            self.db.flush()
            
            # Emit SEGMENT_REASSIGNED event for automated retargeting
            from app.services.events import EventPublisher, EventTypes
            publisher = EventPublisher(self.db)
            publisher.publish(EventTypes.SEGMENT_REASSIGNED, {
                "user_id": user.id,
                "old_segment": old_segment,
                "new_segment": segment
            })
            
            self.db.flush()

            
        return segment

    def run_batch_segmentation(self, limit: int = 100) -> int:
        """Process multiple users for segmentation update."""
        # Find users who specifically need segmentation (flagged by events)
        # or haven't been updated in 24h (recency check)
        cutoff = utc_now() - timedelta(hours=24)
        users = self.db.query(User).filter(
            (User.needs_segmentation == True) | 
            (User.last_active_at < cutoff) | 
            (User.last_active_at == None)
        ).limit(limit).all()
        
        count = 0
        for user in users:
            self.sync_user_monetary_metrics(user.id)
            self.classify_user_segment(user.id)
            
            # Reset the flag after successful sync
            user.needs_segmentation = False
            self.db.flush()

            count += 1
            
        return count

    def get_growth_opportunities_for_seller(self, seller_id: int) -> List[Dict[str, Any]]:
        """
        Identifies high-potential users for a specific seller's store.
        (e.g., users who viewed products but haven't bought yet)
        """
        # Logic: Find users with 'add_to_cart' in last 7 days but no purchase of that product
        from app.models import Product
        
        cutoff = utc_now() - timedelta(days=7)
        opportunities = (
            self.db.query(User, Product)
            .join(UserBehavior, User.id == UserBehavior.user_id)
            .join(Product, UserBehavior.product_id == Product.id)
            .filter(
                Product.seller_id == seller_id,
                UserBehavior.event_type == "add_to_cart",
                UserBehavior.created_at >= cutoff
            )
            .all()
        )
        
        # Filter for those who actually haven't bought it (simplified for simulation)
        results = []
        for user, product in opportunities:
            results.append({
                "user_id": user.id,
                "user_name": user.full_name,
                "product_name": product.name,
                "potential_value_cents": product.price_cents,
                "recommendation": "SEND_COUPON" if user.customer_segment == "CHURN_RISK" else "NOTIFY_LOW_STOCK"
            })
            
        return results
