import logging
import time
from typing import Dict, Any, List
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.models import Order, OutboxEvent, UserBehavior
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)

class MonitoringService:
    """Enterprise-grade platform health and performance monitoring."""

    def __init__(self, db: Session):
        self.db = db

    def get_database_health(self) -> Dict[str, Any]:
        """Check database connectivity and pool health."""
        start_time = time.time()
        try:
            self.db.execute(text("SELECT 1"))
            latency_ms = (time.time() - start_time) * 1000
            
            # Get pool info from engine
            from app.db.session import engine
            pool = engine.pool
            
            return {
                "status": "healthy",
                "latency_ms": round(latency_ms, 2),
                "pool": {
                    "size": pool.size(),
                    "checkedin": pool.checkedin(),
                    "checkedout": pool.checkedout(),
                    "overflow": pool.overflow()
                }
            }
        except Exception as e:
            logger.error(f"Database health check failed: {e}")
            return {"status": "unhealthy", "error": str(e)}

    def get_business_kpis(self) -> Dict[str, Any]:
        """Track core marketplace business metrics."""
        from datetime import timedelta
        now = utc_now()
        hour_ago = now - timedelta(hours=1)
        
        orders_last_hour = self.db.query(Order).filter(Order.created_at >= hour_ago).count()
        revenue_last_hour = self.db.query(Order).filter(
            Order.created_at >= hour_ago, 
            Order.status == "paid"
        ).count() # Simplified, should be sum of total_amount
        
        return {
            "orders_per_hour": orders_last_hour,
            "paid_orders_last_hour": revenue_last_hour,
            "conversion_rate": self._calculate_conversion_rate(hour_ago)
        }

    def _calculate_conversion_rate(self, since) -> float:
        """Calculate sitewide conversion rate."""
        views = self.db.query(UserBehavior).filter(
            UserBehavior.event_type == "view",
            UserBehavior.created_at >= since
        ).count()
        
        buys = self.db.query(Order).filter(
            Order.created_at >= since,
            Order.status == "paid"
        ).count()
        
        if views == 0: return 0.0
        return round((buys / views) * 100, 2)

    def get_system_alerts(self) -> List[Dict[str, Any]]:
        """Identify critical system issues requiring intervention."""
        alerts = []
        
        # 1. Failed Outbox Events
        failed_outbox = self.db.query(OutboxEvent).filter(OutboxEvent.status == "failed").count()
        if failed_outbox > 0:
            alerts.append({
                "severity": "CRITICAL",
                "type": "OUTBOX_FAILURE",
                "message": f"{failed_outbox} events in DLQ (Dead Letter Queue)"
            })
            
        # 2. High Latency (Mock Check)
        # In real life, we'd query Prometheus/CloudWatch
        
        return alerts
