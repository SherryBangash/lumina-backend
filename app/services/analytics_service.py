"""Advanced user behavior analytics and insights service."""
import json
import logging
from datetime import timedelta
from typing import List, Optional

from sqlalchemy.orm import Session

from app.models import UserBehavior
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)


class AnalyticsService:
    """User behavior tracking and analytics."""

    def __init__(self, db: Session):
        """Initialize analytics service."""
        self.db = db

    def track_event(
        self,
        user_id: int,
        event_type: str,
        product_id: Optional[int] = None,
        session_id: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> bool:
        """Track user event."""
        try:
            payload = dict(metadata or {})
            if session_id:
                payload["session_id"] = session_id
            event = UserBehavior(
                user_id=user_id,
                product_id=product_id,
                event_type=event_type,
                metadata_json=json.dumps(payload) if payload else None,
            )
            self.db.add(event)
            self.db.flush() # Ensure object has an ID but don't commit yet
            return True

        except Exception as e:
            logger.error("Track event error: %s", e)
            return False

    def get_user_analytics(self, user_id: int, days: int = 30) -> Optional[dict]:
        """Get user analytics summary."""
        try:
            cutoff = utc_now() - timedelta(days=days)

            events = self.db.query(UserBehavior).filter(
                UserBehavior.user_id == user_id,
                UserBehavior.created_at >= cutoff,
            ).all()

            event_counts = {}
            for event in events:
                event_counts[event.event_type] = event_counts.get(event.event_type, 0) + 1

            session_ids: set[str] = set()
            for event in events:
                if not event.metadata_json:
                    continue
                try:
                    metadata_payload = json.loads(event.metadata_json)
                except Exception:
                    continue
                if isinstance(metadata_payload, dict):
                    sid = metadata_payload.get("session_id")
                    if isinstance(sid, str) and sid.strip():
                        session_ids.add(sid.strip())

            return {
                "user_id": user_id,
                "period_days": days,
                "total_events": len(events),
                "event_breakdown": event_counts,
                "unique_sessions": len(session_ids),
            }

        except Exception as e:
            logger.error("User analytics error: %s", e)
            return None

    def get_conversion_funnel(self, days: int = 30, seller_id: Optional[int] = None) -> dict:
        """Get conversion funnel analytics, optionally isolated by seller."""
        try:
            cutoff = utc_now() - timedelta(days=days)
            from app.models import Product, Order, OrderItem

            def build_query(event_type):
                q = self.db.query(UserBehavior).filter(
                    UserBehavior.event_type == event_type,
                    UserBehavior.created_at >= cutoff,
                )
                if seller_id:
                    q = q.join(Product).filter(Product.seller_id == seller_id)
                return q

            views = build_query("view").count()
            clicks = build_query("click").count()
            cart_adds = build_query("add_to_cart").count()

            if seller_id:
                purchases = (
                    self.db.query(OrderItem)
                    .join(Order)
                    .filter(
                        OrderItem.seller_id == seller_id,
                        Order.status == "paid",
                        Order.created_at >= cutoff
                    ).count()
                )
            else:
                purchases = self.db.query(Order).filter(
                    Order.status == "paid",
                    Order.created_at >= cutoff,
                ).count()

            return {
                "views": views,
                "clicks": clicks,
                "click_rate_percent": round((clicks / max(views, 1)) * 100, 2),
                "cart_adds": cart_adds,
                "cart_rate_percent": round((cart_adds / max(clicks, 1)) * 100, 2),
                "purchases": purchases,
                "conversion_rate_percent": round((purchases / max(views, 1)) * 100, 2),
            }

        except Exception as e:
            logger.error("Funnel error: %s", e)
            return {}

    def get_popular_products(self, days: int = 30, limit: int = 10, seller_id: Optional[int] = None) -> List[dict]:
        """Get most viewed products, optionally isolated by seller."""
        try:
            cutoff = utc_now() - timedelta(days=days)
            from app.models import Product

            popular_query = (
                self.db.query(Product, self.db.func.count(UserBehavior.id).label("view_count"))
                .outerjoin(UserBehavior, UserBehavior.product_id == Product.id)
                .filter(
                    UserBehavior.event_type == "view",
                    UserBehavior.created_at >= cutoff,
                )
            )
            
            if seller_id:
                popular_query = popular_query.filter(Product.seller_id == seller_id)
            
            popular = (
                popular_query
                .group_by(Product.id)
                .order_by(self.db.func.count(UserBehavior.id).desc())
                .limit(limit)
                .all()
            )

            return [
                {
                    "product_id": p.id,
                    "name": p.name,
                    "view_count": count or 0,
                    "rating": p.rating_avg,
                }
                for p, count in popular
            ]

        except Exception as e:
            logger.error("Popular products error: %s", e)
            return []
