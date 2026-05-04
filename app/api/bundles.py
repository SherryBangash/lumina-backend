"""Product bundles and volume discounts endpoints."""
import logging

from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import get_current_admin, get_current_customer
from app.db.session import get_db
from app.models import User
from app.schemas.bundle import (
    BundleCreate, BundleListResponse, BundleResponse, BundleSavingsResponse,
)
from app.services.bundling_service import BundlingService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/bundles", tags=["bundles"])


@router.post("", response_model=BundleResponse, status_code=201)
def create_bundle(
    bundle: BundleCreate,
    current_user: User = Depends(get_current_admin),
    db = Depends(get_db),
):
    """Create product bundle (admin only)."""
    try:
        service = BundlingService(db)
        new_bundle = service.create_bundle(
            bundle.name,
            bundle.description,
            bundle.product_ids,
            bundle.discount_percent,
            bundle.custom_price_cents,
        )
        if not new_bundle:
            raise HTTPException(status_code=400, detail="Failed to create bundle")

        return service.get_bundle_details(new_bundle.id)
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Create bundle error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to create bundle")


@router.get("", response_model=BundleListResponse)
def list_bundles(
    skip: int = 0,
    limit: int = 20,
    db = Depends(get_db),
):
    """List active bundles."""
    try:
        service = BundlingService(db)
        bundles = service.get_active_bundles(limit)
        return BundleListResponse(bundles=bundles, total=len(bundles))
    except HTTPException:
        raise
    except Exception as e:
        logger.error("List bundles error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to list bundles")


@router.get("/{bundle_id}", response_model=BundleResponse)
def get_bundle(
    bundle_id: int,
    db = Depends(get_db),
):
    """Get bundle details."""
    try:
        service = BundlingService(db)
        bundle = service.get_bundle_details(bundle_id)
        if not bundle:
            raise HTTPException(status_code=404, detail="Bundle not found")
        return bundle
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Get bundle error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to get bundle")
