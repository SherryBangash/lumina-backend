from typing import List, Optional, Dict
from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime

class ReviewCreate(BaseModel):
    product_id: int
    rating: int = Field(ge=1, le=5)
    title: Optional[str] = None
    content: Optional[str] = None

class ReviewResponse(BaseModel):
    id: int
    product_id: int
    author_id: int
    author_name: Optional[str] = None
    rating: int
    title: Optional[str] = None
    content: Optional[str] = None
    helpful_count: int = 0
    is_verified_purchase: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

class ReviewListResponse(BaseModel):
    reviews: List[ReviewResponse]
    total: int
    average_rating: float = 0.0
    rating_breakdown: Dict[int, int] = {}
