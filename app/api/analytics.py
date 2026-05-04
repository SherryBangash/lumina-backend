"""Analytics and user tracking endpoints."""
import logging

from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models import User
from app.schemas.analytics import ConversionFunnelResponse, PopularProductResponse, UserAnalyticsResponse
from app.services.analytics_service import AnalyticsService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


@router.get("/funnel", response_model=ConversionFunnelResponse)
def get_conversion_funnel(
    days: int = 30,
    current_user: User = Depends(get_current_user),
    db = Depends(get_db),
):
    """Get conversion funnel analytics (Admin global, Seller isolated)."""
    try:
        service = AnalyticsService(db)
        seller_id = current_user.id if current_user.has_role("seller") else None
        
        # If not admin or seller, deny access
        if not current_user.has_role("admin") and not current_user.has_role("seller"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")

        funnel = service.get_conversion_funnel(days, seller_id=seller_id)
        return funnel
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Funnel analytics error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to fetch conversion funnel")


@router.get("/popular-products", response_model=list)
def get_popular_products(
    days: int = 30,
    limit: int = 10,
    current_user: User = Depends(get_current_user),
    db = Depends(get_db),
):
    """Get popular products (Admin global, Seller isolated)."""
    try:
        service = AnalyticsService(db)
        seller_id = current_user.id if current_user.has_role("seller") else None
        
        products = service.get_popular_products(days, limit, seller_id=seller_id)
        return products
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Popular products error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to fetch popular products")
