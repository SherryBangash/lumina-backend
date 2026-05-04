"""Agentic Concierge API endpoints — persistent action assistant.

Routes:
  POST /api/v1/concierge/action   — Process a natural language command
  GET  /api/v1/concierge/session  — Get current session state
  POST /api/v1/concierge/confirm  — Confirm/cancel a pending sensitive action
  DELETE /api/v1/concierge/session — Clear session preferences
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_customer
from app.db.session import get_db
from app.models import User
from app.schemas.concierge import (
    ConciergeActionResponse,
    ConciergeConfirmRequest,
    ConciergeRequest,
    ConciergeSessionResponse,
)
from app.services.concierge_service import ConciergeService
from app.services.multi_agent_router import get_multi_agent_router
from app.schemas.decision_schema import DecisionRequest, DecisionSummaryResponse
from app.services.decision_browser import DecisionBrowserService


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/concierge", tags=["Concierge"])


@router.post("/action", response_model=ConciergeActionResponse)
async def process_action(
    request: ConciergeRequest,
    current_user: User = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> ConciergeActionResponse:
    """
    Phase 3: Multi-Agent Concierge.
    Messages are routed through MultiAgentRouter to specialized agents:
      - PolicyAgent  → RAG-powered policy Q&A
      - SearchAgent  → Hybrid ES + Weaviate search
      - OrderAgent   → Order history & tracking
      - GiftAgent    → AI gift discovery
      - SupportAgent → General assistance
    """
    try:
        logger.info(
            "Concierge action from user %s: '%s' (modality=%s)",
            current_user.id,
            request.message[:80],
            request.modality.value,
        )

        # Phase 3: Route through MultiAgentRouter instead of direct ConciergeService
        router_svc = get_multi_agent_router(db)
        response = await router_svc.route(
            user_id=current_user.id,
            message=request.message,
            conversation_id=request.conversation_id,
            image_base64=request.image_base64,
        )

        logger.info(
            "Concierge result: action=%s, products=%d, agent=%s",
            response.action.value,
            len(response.suggested_products),
            response.reasoning[:50] if response.reasoning else "n/a",
        )

        return response

    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            "Concierge action error for user %s, message='%s': %s",
            current_user.id,
            request.message[:80],
            e,
            exc_info=True,
        )
        # Return a graceful fallback response instead of a raw 500 error.
        # This ensures the frontend always receives a valid ConciergeActionResponse.
        from app.schemas.concierge import (
            ConciergeActionResponse as _Resp,
            ConciergeAction as _Action,
            ValidationResult,
            ValidationStatus,
        )
        import uuid as _uuid
        fallback_conv = request.conversation_id or str(_uuid.uuid4())
        return _Resp(
            action=_Action.ASK_GENERAL,
            assistant_message=(
                "I'm sorry, I ran into a temporary issue processing your request. "
                "Please try again in a moment, or rephrase your question.\n\n"
                "Here are some things you can ask me:\n"
                "• \"Find me wireless headphones under Rs. 5000\"\n"
                "• \"Show my recent orders\"\n"
                "• \"Compare product #1 and product #2\""
            ),
            conversation_id=fallback_conv,
            reasoning="Internal error — graceful fallback response",
            reasoning_steps=["Error encountered", "Returning safe fallback message"],
            validation=ValidationResult(
                status=ValidationStatus.INVALID,
                issues=["Service temporarily unavailable"],
            ),
        )


@router.get("/session", response_model=ConciergeSessionResponse)
def get_session(
    conversation_id: str,
    current_user: User = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> ConciergeSessionResponse:
    """Get the current session state and preferences."""
    try:
        service = ConciergeService(db)
        session_data = service.get_session(current_user.id, conversation_id)

        if not session_data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found",
            )

        return ConciergeSessionResponse(**session_data)

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Get session error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve session",
        )


@router.post("/confirm", response_model=ConciergeActionResponse)
async def confirm_action(
    request: ConciergeConfirmRequest,
    current_user: User = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> ConciergeActionResponse:
    """Confirm or cancel a pending sensitive action.

    Security: Payment, order cancellation, and personal data changes
    always require explicit user confirmation before execution.
    """
    try:
        logger.info(
            "Concierge confirm from user %s: action_id=%s, confirmed=%s",
            current_user.id,
            request.action_id,
            request.confirmed,
        )

        service = ConciergeService(db)
        response = await service.confirm_action(
            user_id=current_user.id,
            conversation_id=request.conversation_id,
            action_id=request.action_id,
            confirmed=request.confirmed,
        )

        return response

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Concierge confirm error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process confirmation",
        )


@router.delete("/session", status_code=status.HTTP_204_NO_CONTENT)
def clear_session(
    conversation_id: str,
    current_user: User = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> None:
    """Clear session preferences without deleting conversation history."""
    try:
        service = ConciergeService(db)
        success = service.clear_session(current_user.id, conversation_id)

        if not success:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found",
            )

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Clear session error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to clear session",
        )

@router.post("/decision-summary", response_model=DecisionSummaryResponse)
def get_decision_summary(
    request: DecisionRequest,
    current_user: User = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> DecisionSummaryResponse:
    """Intelligently justify cart contents for higher checkout conversion."""
    try:
        service = DecisionBrowserService(db)
        return service.generate_decision_summary(request)
    except Exception as e:
        logger.error("Decision Summary error: %s", e)
        raise HTTPException(status_code=500, detail="Decision Summary generation failed")
