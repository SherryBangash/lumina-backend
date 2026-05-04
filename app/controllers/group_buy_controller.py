"""Group-buy controller helpers."""
from __future__ import annotations

from app.services.group_buy_service import GroupBuyService
from app.validators.ai import GroupBuyCreateRequest


def create_group_buy_session(
    service: GroupBuyService, *, request: GroupBuyCreateRequest, customer_id: int
) -> dict:
    """Create session and return stable response payload."""
    session = service.create_session(
        request.product_id,
        customer_id,
        request.target,
        request.discount,
    )
    return {"status": "active", "session_id": session.id, "expires_at": session.expires_at}
