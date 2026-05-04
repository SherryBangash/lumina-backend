"""Validator models for AI endpoints."""
from pydantic import BaseModel, Field


class GroupBuyCreateRequest(BaseModel):
    """Create group-buy request payload."""

    product_id: int = Field(..., ge=1)
    target: int = Field(default=5, ge=2, le=100)
    discount: int = Field(default=20, ge=1, le=90)
