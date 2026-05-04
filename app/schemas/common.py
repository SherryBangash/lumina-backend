"""Common Pydantic schemas used across requests/responses."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class BaseResponse(BaseModel):
    """Base response model for all API endpoints."""

    success: bool = True
    message: Optional[str] = None


class PaginatedResponse(BaseResponse):
    """Paginated response wrapper."""

    total: int
    page: int
    page_size: int
    total_pages: int


class ErrorResponse(BaseModel):
    """Error response model."""

    detail: str
    status_code: int
