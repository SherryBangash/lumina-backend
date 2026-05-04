"""
Multi-Agent Concierge Router — Phase 3
=======================================
Routes user messages to specialized agents:
  ┌──────────────────────────────────────────────┐
  │              MultiAgentRouter                │
  │                                              │
  │  ┌──────────────┐  ┌──────────────────────┐  │
  │  │ PolicyAgent  │  │    SearchAgent       │  │
  │  │  (RAG Q&A)   │  │  (ES+Weaviate+RRF)  │  │
  │  └──────────────┘  └──────────────────────┘  │
  │  ┌──────────────┐  ┌──────────────────────┐  │
  │  │  OrderAgent  │  │     GiftAgent        │  │
  │  │ (DB queries) │  │  (Semantic gifting)  │  │
  │  └──────────────┘  └──────────────────────┘  │
  │  ┌──────────────────────────────────────────┐ │
  │  │   SupportAgent (fallback + general)      │ │
  │  └──────────────────────────────────────────┘ │
  └──────────────────────────────────────────────┘

Each agent returns a ConciergeActionResponse enriched with:
  - agent_name: which agent handled the request
  - routing_reason: why this agent was selected
"""
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.schemas.concierge import (
    ConciergeAction,
    ConciergeActionResponse,
    ValidationResult,
    ValidationStatus,
)
from app.services.policy_rag_agent import get_policy_agent
from app.utils.datetime import utc_now_iso

logger = logging.getLogger(__name__)


# ── Agent routing signals ──────────────────────────────────────────────────

_POLICY_SIGNALS = [
    r"return", r"refund", r"money back", r"shipping\b", r"delivery time",
    r"payment method", r"how (do|can) (i|we) pay", r"warranty", r"guarantee",
    r"cancel\b.*order", r"privacy", r"my data", r"seller policy", r"commission",
    r"defect", r"broken.*item", r"damaged.*package",
]

_ORDER_SIGNALS = [
    r"(my|recent|last|past)\b.*(order|purchase)",
    r"order\b.*\b(status|history|track|number|#\d+)",
    r"where\b.*\b(is|are)\b.*\b(order|package|parcel)",
    r"track\b.*\b(package|order|shipment|parcel)",
    r"return\b.*order\s*#?\d+",
]

_GIFT_SIGNALS = [
    r"gift\b.*(for|idea|suggest)",
    r"present\b.*(for|idea)",
    r"(birthday|anniversary|wedding)\b.*gift",
    r"gift\b.*under",
    r"surprise\b.*for",
]

_SEARCH_SIGNALS = [
    r"find\b", r"search\b", r"look(ing)?\b.*(for|up)",
    r"show\b.*me\b", r"browse\b", r"do you have\b",
    r"i\b.*(need|want)\b", r"recommend\b", r"suggest\b",
    r"buy\b", r"purchase\b", r"add\b.*cart",
    r"compare\b", r"vs\.?\b", r"versus\b",
]


def _match_signals(msg_lower: str, signals: List[str]) -> int:
    return sum(1 for sig in signals if re.search(sig, msg_lower))


def _route_message(message: str) -> Tuple[str, str]:
    """
    Classify a message into an agent name and routing reason.
    Returns (agent_name, routing_reason).
    """
    msg_lower = message.lower()

    policy_score = _match_signals(msg_lower, _POLICY_SIGNALS)
    order_score  = _match_signals(msg_lower, _ORDER_SIGNALS)
    gift_score   = _match_signals(msg_lower, _GIFT_SIGNALS)
    search_score = _match_signals(msg_lower, _SEARCH_SIGNALS)

    scores = {
        "PolicyAgent": policy_score,
        "OrderAgent":  order_score,
        "GiftAgent":   gift_score,
        "SearchAgent": search_score,
    }

    best_agent = max(scores, key=lambda k: scores[k])
    best_score = scores[best_agent]

    if best_score == 0:
        return "SupportAgent", "No strong signal — routing to general support"

    reason = (
        f"{best_agent} matched {best_score} signal(s) "
        f"[scores: {', '.join(f'{k}={v}' for k,v in scores.items())}]"
    )
    return best_agent, reason


# ── MultiAgentRouter ───────────────────────────────────────────────────────

class MultiAgentRouter:
    """
    Top-level orchestrator. Selects the right specialist agent for each
    user message before delegating to ConciergeService.
    """

    def __init__(self, db: Session):
        self.db = db
        self._policy_agent = get_policy_agent()

    async def route(
        self,
        user_id: int,
        message: str,
        conversation_id: Optional[str] = None,
        image_base64: Optional[str] = None,
    ) -> ConciergeActionResponse:
        """Route the message to the best agent and return enriched response."""

        agent_name, routing_reason = _route_message(message)

        logger.info(
            f"[MultiAgentRouter] user={user_id} → {agent_name} | {routing_reason[:80]}"
        )

        # ── 1. PolicyAgent: RAG answer for store policies ──────────────────
        if agent_name == "PolicyAgent":
            result = self._policy_agent.answer(message)
            if result:
                resp = ConciergeActionResponse(
                    action=ConciergeAction.ASK_GENERAL,
                    assistant_message=result["answer"],
                    reasoning=f"[PolicyAgent] Retrieved '{result['policy']}' (conf={result['confidence']:.0%})",
                    reasoning_steps=[
                        f"[Router] Classified as PolicyAgent ({routing_reason})",
                        f"[PolicyAgent] KB lookup matched: '{result['policy']}'",
                        f"[PolicyAgent] Confidence: {result['confidence']:.0%}",
                    ],
                    confidence_score=result["confidence"],
                    validation=ValidationResult(status=ValidationStatus.VALID, issues=[]),
                    conversation_id=conversation_id or "",
                )
                resp.intent = f"Policy Query: {result['policy']}"
                resp.plan = [
                    "[Router] Detect policy intent",
                    "[PolicyAgent] Retrieve matching KB entry",
                    "[PolicyAgent] Format structured policy answer",
                ]
                resp.next_step = "Ask if the customer needs anything else or wants to act on this policy"
                resp.tools_used = ["policy_rag_retriever"]
                # Tag for frontend
                resp.notes = f"agent:{agent_name}"  # type: ignore[attr-defined]
                return resp

        # ── 2. All other agents → delegate to ConciergeService ────────────
        from app.services.concierge_service import ConciergeService
        svc = ConciergeService(self.db)
        resp = await svc.process_message(
            user_id=user_id,
            message=message,
            conversation_id=conversation_id,
            image_base64=image_base64,
        )

        # ── 3. Enrich response with agent metadata ─────────────────────────
        agent_step = f"[Router] Routed to {agent_name}: {routing_reason}"
        if resp.reasoning_steps:
            resp.reasoning_steps.insert(0, agent_step)
        else:
            resp.reasoning_steps = [agent_step]

        resp.tools_used = list(set(resp.tools_used or []) | {
            "search_agent_hybrid" if agent_name == "SearchAgent" else "",
            "order_agent_db" if agent_name == "OrderAgent" else "",
            "gift_agent_semantic" if agent_name == "GiftAgent" else "",
            "support_agent_fallback" if agent_name == "SupportAgent" else "",
        } - {""})

        # Inject agent name into reasoning for frontend display
        if not resp.reasoning:
            resp.reasoning = agent_step
        else:
            resp.reasoning = f"[{agent_name}] {resp.reasoning}"

        return resp


# ── Factory ─────────────────────────────────────────────────────────────────

def get_multi_agent_router(db: Session) -> MultiAgentRouter:
    return MultiAgentRouter(db)
