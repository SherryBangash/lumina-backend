"""Pydantic schemas for Agentic Concierge – Persistent Action Assistant.

Strict JSON output format per specification:
  intent, user_context, plan, action, tool_call, execution_status,
  data, validation, confidence_score, alternatives, next_step, reasoning
"""
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ConciergeAction(str, Enum):
    """Supported concierge actions (maps to system API tools)."""
    ADD_TO_CART = "add_to_cart"
    COMPARE = "compare"
    SCHEDULE_DELIVERY = "schedule_delivery"
    QUERY_ORDER = "query_order"
    SEARCH = "search"
    APPLY_COUPON = "apply_coupon"
    ASK_GENERAL = "ask_general"


class ValidationStatus(str, Enum):
    """Validation gate result."""
    VALID = "valid"
    INVALID = "invalid"
    NEEDS_CLARIFICATION = "needs_clarification"


class ExecutionStatus(str, Enum):
    """Action execution status."""
    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"


class InputModality(str, Enum):
    """Input modality types."""
    TEXT = "text"
    VOICE = "voice"
    IMAGE = "image"


# ─── Request Schemas ───

class ConciergeRequest(BaseModel):
    """Primary concierge action request."""
    message: str = Field(..., min_length=1, max_length=5000, description="User natural language command")
    conversation_id: Optional[str] = Field(None, description="Existing session ID to continue")
    image_base64: Optional[str] = Field(None, description="Base64-encoded image for visual search")
    modality: InputModality = Field(default=InputModality.TEXT, description="Input modality used")


class ConciergeConfirmRequest(BaseModel):
    """Confirm a pending sensitive action."""
    conversation_id: str
    action_id: str = Field(..., description="ID of the pending action to confirm")
    confirmed: bool = Field(..., description="True to execute, False to cancel")


# ─── Response Sub-Schemas ───

class ProductSuggestion(BaseModel):
    """Product suggestion from concierge."""
    product_id: int
    name: str
    description: str
    price_cents: int
    rating_avg: float = 0.0
    rating_count: int = 0
    image_url: Optional[str] = None
    in_stock: bool = True

    model_config = ConfigDict(from_attributes=True)


class OrderSummary(BaseModel):
    """Order summary for query results."""
    order_id: int
    status: str
    total_cents: int
    item_count: int
    created_at: str
    payment_status: Optional[str] = None


class ComparisonRow(BaseModel):
    """Single row in a product comparison."""
    attribute: str
    values: List[str]


class ComparisonResult(BaseModel):
    """Side-by-side product comparison."""
    products: List[ProductSuggestion]
    rows: List[ComparisonRow]
    recommendation: Optional[str] = None


class ActionData(BaseModel):
    """Structured data payload for the resolved action."""
    product_id: Optional[int] = None
    quantity: int = 0
    query: Optional[str] = None
    schedule_date: Optional[str] = None
    order_count: Optional[int] = None
    coupon_code: Optional[str] = None
    product_ids: List[int] = Field(default_factory=list)


class ValidationResult(BaseModel):
    """Pre-execution validation gate."""
    status: ValidationStatus = ValidationStatus.VALID
    issues: List[str] = Field(default_factory=list)


class AlternativeAction(BaseModel):
    """A fallback / recovery option if primary action cannot be completed."""
    action: ConciergeAction
    description: str
    message_hint: str = ""


class ToolCall(BaseModel):
    """Structured tool invocation."""
    name: str = ""
    arguments: Dict[str, Any] = Field(default_factory=dict)


# ─── Primary Response Schema ───

class ConciergeActionResponse(BaseModel):
    """Strict JSON output from the agentic concierge.

    Matches the specification format:
      intent, plan, action, data, validation, confidence_score,
      alternatives, next_step, reasoning
    """
    # ── Core agent output ──
    intent: str = ""
    user_context: Dict[str, Any] = Field(default_factory=dict, description="Session preferences and history")
    plan: List[str] = Field(default_factory=list, description="Multi-step decomposed plan")
    action: ConciergeAction
    tool_call: ToolCall = Field(default_factory=ToolCall)
    execution_status: ExecutionStatus = ExecutionStatus.PENDING
    data: ActionData = Field(default_factory=ActionData)
    validation: ValidationResult = Field(default_factory=ValidationResult)
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0, description="0-1 confidence in classification")
    alternatives: List[AlternativeAction] = Field(default_factory=list)
    next_step: str = ""
    reasoning: str = ""

    # ── Confirmation gate ──
    requires_confirmation: bool = False
    action_id: Optional[str] = None

    # ── Rich UI data ──
    assistant_message: str = ""
    suggested_products: List[ProductSuggestion] = Field(default_factory=list)
    order_results: List[OrderSummary] = Field(default_factory=list)
    comparison: Optional[ComparisonResult] = None
    schedule_date: Optional[str] = None

    # ── Session / tracing ──
    conversation_id: str = ""
    reasoning_steps: List[str] = Field(default_factory=list, description="Step-by-step reasoning chain")
    tools_used: List[str] = Field(default_factory=list, description="System API tools invoked")
    timestamp: datetime = Field(default_factory=datetime.utcnow)

    @model_validator(mode='before')
    @classmethod
    def _normalize_compat_fields(cls, values: Any) -> Any:
        """Route backward-compat kwargs into spec-compliant fields."""
        if not isinstance(values, dict):
            return values
        # notes → reasoning
        if 'notes' in values:
            if not values.get('reasoning'):
                values['reasoning'] = values.pop('notes')
            else:
                values.pop('notes', None)
        # top-level product_id / quantity → data.*
        pid = values.pop('product_id', None)
        qty = values.pop('quantity', None)
        if pid is not None or qty is not None:
            data = values.get('data')
            if data is None:
                data = {}
            if isinstance(data, ActionData):
                data = data.model_dump()
            if isinstance(data, dict):
                if pid is not None:
                    data['product_id'] = pid
                if qty is not None:
                    data['quantity'] = qty
            values['data'] = data
        return values


class ConciergeSessionResponse(BaseModel):
    """Current session state."""
    conversation_id: str
    message_count: int = 0
    preferences: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[str] = None
    last_active: Optional[str] = None
