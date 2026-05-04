from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime

class LoyaltyStatusResponse(BaseModel):
    """User loyalty status."""
    loyalty_points: int
    customer_segment: str
    points_to_next_tier: int = 0
    tier_name: str = "Standard"

class RewardQuestResponse(BaseModel):
    """Progress on a reward quest."""
    id: int
    title: str
    desc: str
    points: int
    progress: int
    total: int

class RedeemPointsRequest(BaseModel):
    """Request to redeem points for a reward."""
    reward_id: int
    points: int

class RedeemPointsResponse(BaseModel):
    """Response after redeeming points."""
    success: bool
    message: str
    remaining_points: int
    coupon_code: Optional[str] = None
