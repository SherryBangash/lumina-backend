"""Admin-specific request schemas."""

from pydantic import BaseModel, Field


class FraudReviewUpdate(BaseModel):
    """Admin fraud-review action update."""

    action: str = Field(pattern="^(monitor|flag|block)$")
    cancel_linked_order: bool = False
