"""SEO endpoints."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Response

from app.core.dependencies import get_current_admin
from app.db.session import get_db
from app.models import User
from app.schemas.seo import SEOMetadataResponse, SEOMetadataUpdate
from app.services.seo_service import SEOService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/seo", tags=["seo"])


@router.get("/product/{product_id}", response_model=SEOMetadataResponse)
def get_seo_metadata(
    product_id: int,
    db = Depends(get_db),
):
    """Get SEO metadata for product."""
    try:
        service = SEOService(db)
        metadata = service.get_seo_metadata(product_id)
        if not metadata:
            raise HTTPException(status_code=404, detail="Metadata not found")
        return metadata
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Get metadata error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to get SEO metadata")


@router.get("/sitemap.xml", response_class=Response)
def get_sitemap(
    db = Depends(get_db),
):
    """Get XML sitemap."""
    try:
        service = SEOService(db)
        sitemap = service.generate_sitemap()
        return Response(content=sitemap, media_type="application/xml")
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Generate sitemap error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to generate sitemap")
