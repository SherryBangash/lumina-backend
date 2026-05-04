"""Affiliate program endpoints."""
import logging

from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import get_current_customer, get_current_seller
from app.db.session import get_db
from app.models import User
from app.schemas.affiliate import (
    AffiliateLinkCreate, AffiliateLinkResponse, AffiliatePayoutResponse, AffiliateStatsResponse,
)
from app.services.affiliate_service import AffiliateService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/affiliate", tags=["affiliate"])


@router.post("/links", status_code=201)
def create_affiliate_link(
    link: AffiliateLinkCreate,
    current_user: User = Depends(get_current_seller),
    db = Depends(get_db),
):
    """Create affiliate link."""
    try:
        service = AffiliateService(db)
        new_link = service.create_affiliate_link(
            current_user.id,
            link.product_id,
            link.commission_percent,
        )
        if not new_link:
            raise HTTPException(status_code=400, detail="Failed to create link")

        return {"code": new_link.code, "commission_percent": new_link.commission_percent}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Create affiliate link error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to create affiliate link")


@router.get("/links", response_model=list)
def list_affiliate_links(
    current_user: User = Depends(get_current_seller),
    db = Depends(get_db),
):
    """List user''s affiliate links."""
    try:
        service = AffiliateService(db)
        links = service.list_user_links(current_user.id)
        return links
    except HTTPException:
        raise
    except Exception as e:
        logger.error("List links error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to list affiliate links")


@router.get("/stats", response_model=AffiliateStatsResponse)
def get_affiliate_stats(
    current_user: User = Depends(get_current_seller),
    db = Depends(get_db),
):
    """Get affiliate program stats."""
    try:
        service = AffiliateService(db)
        stats = service.get_affiliate_stats(current_user.id)
        if not stats:
            raise HTTPException(status_code=500, detail="Failed to get stats")
        return stats
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Get stats error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to get affiliate stats")


@router.get("/payout", response_model=AffiliatePayoutResponse)
def get_payout_info(
    current_user: User = Depends(get_current_seller),
    db = Depends(get_db),
):
    """Get payout information."""
    try:
        service = AffiliateService(db)
        payout = service.payout_commissions(current_user.id)
        return payout
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Get payout error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to get payout information")
