from typing import List, Optional, Dict
from pydantic import BaseModel

class ConversionFunnelStep(BaseModel):
    step_name: str
    count: int
    conversion_rate: float

class ConversionFunnelResponse(BaseModel):
    steps: List[ConversionFunnelStep]
    overall_conversion_rate: float

class PopularProductResponse(BaseModel):
    product_id: int
    product_name: str
    view_count: int
    purchase_count: int

class UserAnalyticsResponse(BaseModel):
    user_id: int
    total_views: int
    total_purchases: int
    total_spent_cents: int
