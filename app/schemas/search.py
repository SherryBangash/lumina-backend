"""AI search and chat schemas."""
from typing import List, Optional

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    """Semantic search request."""
    query: str = Field(..., min_length=1, max_length=500)
    limit: int = Field(default=10, ge=1, le=100)


class ProductSearchResult(BaseModel):
    """Single product search result."""
    product_id: int
    name: str
    description: str
    price_cents: int
    similarity_score: float = Field(..., ge=0.0, le=1.0)


class SearchResponse(BaseModel):
    """Search response."""
    results: List[ProductSearchResult]
    total: int
    query: str


class ChatMessage(BaseModel):
    """Chat message."""
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    """Chat request."""
    query: str = Field(..., min_length=1, max_length=500)
    include_products: bool = Field(default=True)


class ChatResponse(BaseModel):
    """Chat response."""
    response: str
    products: Optional[List[ProductSearchResult]] = None