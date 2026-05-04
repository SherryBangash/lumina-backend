from typing import List, Optional
from pydantic import BaseModel, ConfigDict
from datetime import datetime

class RecommendationResponse(BaseModel):
    product_id: int
    product_name: str
    score: float
    reason: str
    clicked: bool = False
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

class RecommendationsResponse(BaseModel):
    recommendations: List[RecommendationResponse]
    total: int
