"""Centralized audit logging helpers."""
import json
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog, User


def write_audit_log(
    db: Session,
    *,
    actor_id: int | None = None,
    actor_role: str | None = None,
    action: str,
    target_type: str,
    target_id: str | int | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist a privileged-action audit event."""
    payload = dict(metadata or {})
    if actor_role:
        payload.setdefault("actor_role", actor_role)

    record = AuditLog(
        actor_id=actor_id,
        action=action,
        resource_type=target_type,
        resource_id=str(target_id) if target_id is not None else None,
        payload=json.dumps(payload),
    )
    db.add(record)
    return record
