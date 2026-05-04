from typing import List, Optional
from pydantic import BaseModel

class BundleCreate(BaseModel):
    name: str
    description: str
    product_ids: List[int]
    discount_percent: Optional[float] = None
    custom_price_cents: Optional[int] = None

class BundleProductResponse(BaseModel):
    id: int
    name: str
    price_cents: int

class BundleResponse(BaseModel):
    id: int
    name: str
    description: str
    products: List[BundleProductResponse]
    discount_percent: float
    total_price_cents: int
    savings_cents: int

class BundleListResponse(BaseModel):
    bundles: List[BundleResponse]
    total: int

class BundleSavingsResponse(BaseModel):
    original_total_cents: int
    bundle_price_cents: int
    savings_cents: int
    savings_percent: float
