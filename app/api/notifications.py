"""Notification preference and alert endpoints."""
import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import CurrentUser
from app.models import UserNotificationPreference
from app.models.system import Notification
from app.db.session import get_db
from app.schemas.user import (
    NotificationPreferencesResponse,
    NotificationPreferencesUpdate,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/notifications", tags=["Notifications"])


def _get_or_create_preferences(
    db: Session,
    user_id: int,
) -> UserNotificationPreference:
    preferences = (
        db.query(UserNotificationPreference)
        .filter(UserNotificationPreference.user_id == user_id)
        .first()
    )

    if preferences:
        return preferences

    preferences = UserNotificationPreference(user_id=user_id)
    db.add(preferences)
    db.commit()
    db.refresh(preferences)
    return preferences


@router.get("", response_model=list[dict])
def list_notifications(
    current_user: CurrentUser,
    db: Session = Depends(get_db),
    limit: int = 20,
) -> list[dict]:
    """List in-app notifications for the current user."""
    try:
        notifications = (
            db.query(Notification)
            .filter(Notification.user_id == current_user.id)
            .order_by(Notification.created_at.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "id": n.id,
                "title": n.title,
                "content": n.content,
                "type": n.type,
                "is_read": n.is_read,
                "created_at": n.created_at.isoformat(),
            }
            for n in notifications
        ]
    except Exception as exc:
        return []
        
@router.get("/unread-count")
def get_unread_count(
    current_user: CurrentUser,
    db: Session = Depends(get_db),
):
    """Get count of unread notifications."""
    count = db.query(Notification).filter(
        Notification.user_id == current_user.id,
        Notification.is_read == False
    ).count()
    return {"count": count}


@router.post("/read-all")
def mark_all_read(
    current_user: CurrentUser,
    db: Session = Depends(get_db),
):
    """Mark all notifications as read."""
    try:
        db.query(Notification).filter(
            Notification.user_id == current_user.id,
            Notification.is_read == False
        ).update({"is_read": True})
        db.commit()
        return {"success": True}
    except Exception as exc:
        db.rollback()
        logger.error("Mark all read error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update notifications",
        )

@router.post("/{notification_id}/read")
def mark_single_read(
    notification_id: int,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
):
    """Mark a single notification as read."""
    try:
        notif = db.query(Notification).filter(
            Notification.id == notification_id,
            Notification.user_id == current_user.id
        ).first()
        if not notif:
            raise HTTPException(status_code=404, detail="Notification not found")
        
        notif.is_read = True
        db.commit()
        return {"success": True}
    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        logger.error("Mark single read error: %s", exc)
        raise HTTPException(status_code=500, detail="Failed to update notification")


@router.get("/preferences", response_model=NotificationPreferencesResponse)
def get_preferences(
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> NotificationPreferencesResponse:
    """Get notification preferences."""
    try:
        preferences = _get_or_create_preferences(db, current_user.id)
        return NotificationPreferencesResponse.model_validate(preferences)
    except Exception as exc:
        logger.error("Get preferences error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to load notification preferences",
        )


@router.api_route(
    "/preferences",
    methods=["PUT", "PATCH"],
    response_model=NotificationPreferencesResponse,
)
def update_preferences(
    preferences: NotificationPreferencesUpdate,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> NotificationPreferencesResponse:
    """Update notification preferences."""
    try:
        record = _get_or_create_preferences(db, current_user.id)
        for key, value in preferences.model_dump().items():
            if hasattr(record, key):
                setattr(record, key, value)
        db.commit()
        db.refresh(record)
        return NotificationPreferencesResponse.model_validate(record)
    except Exception as exc:
        db.rollback()
        logger.error("Update preferences error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update notification preferences",
        )
