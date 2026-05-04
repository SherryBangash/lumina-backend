"""Product-related Pydantic schemas."""
from datetime import datetime
from typing import Optional, Any, List
import json

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CategoryCreate(BaseModel):
    """Category creation request."""

    name: str = Field(..., min_length=1)
    description: Optional[str] = None
    parent_id: Optional[int] = None


class CategoryUpdate(BaseModel):
    """Category update request."""

    name: Optional[str] = Field(default=None, min_length=1)
    description: Optional[str] = None
    parent_id: Optional[int] = None


class CategoryResponse(BaseModel):
    """Category response."""

    id: int
    name: str
    description: Optional[str] = None
    parent_id: Optional[int] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProductCreate(BaseModel):
    """Product creation request (seller only)."""

    name: str = Field(..., min_length=1)
    description: str = Field(..., min_length=10)
    price_cents: int = Field(..., gt=0, description="Price in cents")
    stock: int = Field(default=0, ge=0)
    category_id: int
    image_urls: Optional[list[str] | str] = None


class ProductUpdate(BaseModel):
    """Product update request."""

    name: Optional[str] = None
    description: Optional[str] = None
    price_cents: Optional[int] = None
    stock: Optional[int] = None
    category_id: Optional[int] = None
    image_urls: Optional[list[str] | str] = None
    is_active: Optional[bool] = None


class ProductModerationUpdate(BaseModel):
    """Admin moderation update for a product."""

    is_active: bool


class ProductResponse(BaseModel):
    """Product response."""

    id: int
    seller_id: int
    category_id: int
    name: str
    description: str
    price_cents: int
    stock: int
    vector_id: Optional[str] = None
    image_urls: Optional[list[str]] = None
    is_active: bool
    rating_avg: float = 0.0
    rating_count: int = 0
    ai_sentiment_summary: Optional[str] = None
    ai_key_features_snapshot: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    tags: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

    @field_validator("image_urls", mode="before")
    @classmethod
    def parse_image_urls(cls, v: Any) -> Optional[list[str]]:
        if v is None:
            return None
        if isinstance(v, list):
            return v
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                if isinstance(parsed, list):
                    return parsed
                return [v]
            except json.JSONDecodeError:
                return [v]
        return None


class ProductSearchRequest(BaseModel):
    """Product search request (natural language query)."""

    query: str = Field(..., min_length=1, description="Search query")
    limit: int = Field(default=10, ge=1, le=100)


class ProductSearchResult(BaseModel):
    """Single search result with similarity score."""

    product: ProductResponse
    similarity_score: float = Field(..., ge=0.0, le=1.0)
