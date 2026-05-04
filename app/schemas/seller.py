from typing import List, Optional, Any
from pydantic import BaseModel, Field
from datetime import datetime

class BestSellerItem(BaseModel):
    product_id: int
    name: str
    units_sold: int
    revenue_cents: int

class SellerDashboardResponse(BaseModel):
    seller_id: int
    seller_name: str
    total_products: int
    total_active_products: int
    total_stock: int
    total_revenue_cents: int
    total_revenue_usd: float
    total_orders: int
    avg_order_value_cents: int
    avg_rating: float
    total_reviews: int
    best_sellers: List[dict] = []
    period_days: int
    
    # Legacy/Extended fields for compatibility
    alerts: List[dict] = []
    performance_chart: List[dict] = []
    category_distribution: List[dict] = []
    recent_orders: List[dict] = []

class SellerOnboardingUpdate(BaseModel):
    store_name: str
    store_description: Optional[str] = None
    tax_id: Optional[str] = None
    payout_method: str
