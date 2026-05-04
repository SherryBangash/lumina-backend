"""Decision Browser API schemas — Phase 1."""

from pydantic import BaseModel, ConfigDict, Field
from typing import List, Optional


class CartItemInput(BaseModel):
    product_id: int
    quantity: int = Field(..., ge=1)


class DecisionRequest(BaseModel):
    """Input parameters for AI Decision Browser."""
    cart_items: List[CartItemInput]
    user_behavior_context: Optional[str] = None


class RatingSignal(BaseModel):
    level: str  # excellent, good, new
    label: str
    detail: str


class UrgencySignal(BaseModel):
    level: str  # critical, low, trending, available, out_of_stock
    label: str
    detail: str


class DeliveryOption(BaseModel):
    label: str
    eta: str
    cost: str


class DeliveryEstimate(BaseModel):
    standard: DeliveryOption
    express: DeliveryOption


class PriceAnalysis(BaseModel):
    unit_price: float
    total_price: float
    detail: str


class ReturnPolicy(BaseModel):
    window: str
    condition: str
    note: str


class ProductDecisionNode(BaseModel):
    """Structured decision matrix for a single product."""
    product_id: int
    product_name: str
    confidence_score: float
    rating_signal: RatingSignal
    price_analysis: PriceAnalysis
    urgency: UrgencySignal
    delivery: DeliveryEstimate
    why_buy: List[str]
    return_policy: ReturnPolicy
    summary: str

    model_config = ConfigDict(from_attributes=True)


class CartDelivery(BaseModel):
    standard_eta: str
    express_eta: str


class BundleSuggestion(BaseModel):
    message: str
    discount_hint: str


class DecisionSummaryResponse(BaseModel):
    """Full cart-level decision summary returned to the frontend."""
    overall_confidence: float
    total_items: int
    has_stock_risk: bool
    product_decisions: List[dict]  # mix of ProductDecisionNode or error dict
    bundle_suggestion: Optional[BundleSuggestion] = None
    cart_delivery: CartDelivery
    checkout_advice: str

    model_config = ConfigDict(from_attributes=True)


class SingleProductDecisionRequest(BaseModel):
    """Request for decision summary on a single product page."""
    product_id: int
    quantity: int = Field(default=1, ge=1)
