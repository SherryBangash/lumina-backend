from typing import List, Optional
from pydantic import BaseModel, ConfigDict
from datetime import datetime

class WishlistItemCreate(BaseModel):
    product_id: int

class WishlistItemResponse(BaseModel):
    id: int
    product_id: int
    product_name: str
    product_price_cents: int
    product_rating: Optional[float] = None
    product_image_url: Optional[str] = None
    added_at: datetime

    model_config = ConfigDict(from_attributes=True)

class WishlistResponse(BaseModel):
    items: List[WishlistItemResponse]
    total: int
