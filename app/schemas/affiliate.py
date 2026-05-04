from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime

class AffiliateLinkCreate(BaseModel):
    product_id: int

class AffiliateLinkResponse(BaseModel):
    id: int
    affiliate_id: int
    product_id: int
    referral_code: str
    click_count: int
    commission_earned_cents: int
    created_at: datetime

class AffiliateStatsResponse(BaseModel):
    total_clicks: int
    total_commissions_cents: int
    active_links_count: int

class AffiliatePayoutResponse(BaseModel):
    id: int
    amount_cents: int
    status: str
    processed_at: Optional[datetime] = None
