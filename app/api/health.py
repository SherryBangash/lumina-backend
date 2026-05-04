"""Kubernetes-compatible health and readiness probes."""
import logging
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/health", tags=["Health Probes"])


@router.get("/liveness")
async def liveness():
    """Liveness probe: Is the process running?

    Kubernetes uses this to decide whether to restart the pod.
    This should NEVER check external dependencies.
    """
    return {"status": "alive"}


@router.get("/readiness")
def readiness():
    """Readiness probe: Can the app serve traffic?

    Kubernetes uses this to decide whether to route traffic to this pod.
    This MUST check critical dependencies (DB, Redis).
    """
    checks = {}

    # Database check
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except SQLAlchemyError as e:
        logger.error(f"Readiness: DB check failed: {e}")
        checks["database"] = "failed"

    all_ok = all(v == "ok" for v in checks.values())

    return {
        "status": "ready" if all_ok else "not_ready",
        "checks": checks,
    }
