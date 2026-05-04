"""Platform Commission Service — Phase 5: Fiscal Economics."""
import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)

class CommissionService:
    """Calculates platform fees and net seller payouts."""

    def __init__(self, commission_percent: float = 10.0):
        self.commission_percent = commission_percent

    def calculate_fees(self, gross_amount_cents: int) -> Dict[str, int]:
        """Bifurcates gross revenue into platform fee and seller net."""
        commission_cents = int(gross_amount_cents * (self.commission_percent / 100.0))
        net_seller_cents = gross_amount_cents - commission_cents
        
        return {
            "gross": gross_amount_cents,
            "commission": commission_cents,
            "net_seller": net_seller_cents
        }
