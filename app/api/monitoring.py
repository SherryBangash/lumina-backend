"""System Monitoring API — Phase 7: Health & DX Hardening."""
import logging
from typing import Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import func, text

from app.core.dependencies import require_permission, CurrentAdmin
from app.db.session import get_db
from app.models import OutboxEvent, Order, ConversationHistory, User
from app.utils.datetime import utc_now
from app.services.monitoring_service import MonitoringService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/monitoring", tags=["Monitoring"])

@router.get("/health-summary")
def get_system_health(
    admin: User = Depends(require_permission("dashboard:read")),
    db: Session = Depends(get_db),
):
    """Admin-only summary of system health across all phases."""
    from datetime import timedelta
    now = utc_now()
    one_hour_ago = now - timedelta(hours=1)
    
    monitoring = MonitoringService(db)
    db_health = monitoring.get_database_health()
    kpis = monitoring.get_business_kpis()
    alerts = monitoring.get_system_alerts()
    
    # 1. Outbox Health (Phase 1 Redesign)
    pending_events = db.query(OutboxEvent).filter(OutboxEvent.status == "pending").count()
    failed_events = db.query(OutboxEvent).filter(OutboxEvent.status == "failed").count()
    processing_events = db.query(OutboxEvent).filter(OutboxEvent.status == "processing").count()
    
    # 2. Fiscal Health (Phase 5)
    # SellerTransaction might be in another model, but let's assume it exists as per current code
    total_seller_balance = 0
    total_commission = 0
    try:
        from app.models import SellerTransaction
        total_seller_balance = db.query(func.sum(SellerTransaction.amount_cents)).scalar() or 0
        total_commission = db.query(func.sum(SellerTransaction.commission_cents)).scalar() or 0
    except ImportError:
        logger.warning("SellerTransaction model not found, skipping fiscal stats.")

    # 3. Order Health (Phase 4)
    active_orders = db.query(Order).filter(Order.status.in_(["paid", "shipped", "packed"])).count()
    
    # 4. AI Performance (Phase 2 Hardening)
    # Average response time from conversation history if we tracked it, 
    # but for now let's show conversational throughput
    recent_conv_count = (
        db.query(ConversationHistory)
        .filter(ConversationHistory.created_at > one_hour_ago)
        .count()
    )
    
    # 5. Throughput (Events/Hour)
    events_last_hour = db.query(OutboxEvent).filter(
        OutboxEvent.published_at > one_hour_ago,
        OutboxEvent.status == "published"
    ).count()
    
    return {
        "success": True,
        "outbox": {
            "pending": pending_events,
            "processing": processing_events,
            "failed_dlq": failed_events,
            "status": "danger" if failed_events > 0 else ("warning" if pending_events > 100 else "healthy")
        },
        "performance": {
            "events_per_hour": events_last_hour,
            "ai_interactions_last_hour": recent_conv_count,
        },
        "treasury": {
            "platform_liabilities_cents": total_seller_balance,
            "platform_commission_cents": total_commission,
            "total_volume_cents": total_seller_balance + total_commission,
            "currency": "PKR"
        },
        "logistics": {
            "items_in_fulfillment": active_orders
        },
        "system": {
            "database": db_health,
            "alerts": alerts
        },
        "business": kpis
    }

@router.get("/outbox-errors")
def get_outbox_errors(
    admin: User = Depends(require_permission("dashboard:read")),
    db: Session = Depends(get_db),
):
    """Retrieve details on dead-letter or struggling outbox events."""
    errors = (
        db.query(OutboxEvent)
        .filter(OutboxEvent.status.in_(["failed", "pending"]), OutboxEvent.retry_count > 0)
        .order_by(OutboxEvent.retry_count.desc())
        .limit(20)
        .all()
    )
    
    return {
        "success": True,
        "data": [
            {
                "id": e.id,
                "type": e.event_type,
                "status": e.status,
                "retries": e.retry_count,
                "error": e.error_message,
                "last_attempt": e.last_attempted_at.isoformat() if e.last_attempted_at else None,
                "created_at": e.created_at.isoformat()
            }
            for e in errors
        ]
    }

@router.post("/outbox/requeue")
def requeue_outbox_events(
    admin: CurrentAdmin,
    event_ids: list[int] | None = None,
    db: Session = Depends(get_db),
):
    """Manually move FAILED events back to PENDING for re-processing."""
    from app.services.events import OutboxProcessor
    count = OutboxProcessor(db).requeue_failed_events(event_ids)
    return {"success": True, "requeued_count": count}

@router.post("/outbox/cleanup")
def cleanup_outbox(
    admin: CurrentAdmin,
    days: int = 7,
    db: Session = Depends(get_db),
):
    """Delete old published events to maintain database performance."""
    from app.services.events import OutboxProcessor
    count = OutboxProcessor(db).cleanup_published_events(days)
    return {"success": True, "deleted_count": count}


