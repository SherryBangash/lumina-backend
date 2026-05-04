"""Personalized recommendations endpoint."""
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import get_current_customer
from app.db.session import get_db
from app.models import User
from app.schemas.recommendation import RecommendationsResponse, RecommendationResponse
from app.services.recommendation_engine import RecommendationEngine

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/recommendations", tags=["recommendations"])


@router.get("", response_model=RecommendationsResponse)
def get_recommendations(
    limit: int = 10,
    current_user: User = Depends(get_current_customer),
    db = Depends(get_db),
):
    """Get personalized recommendations for current user."""
    try:
        engine = RecommendationEngine(db)
        recommendations = engine.get_recommendations(current_user.id, limit)
        engine.save_recommendations(current_user.id, recommendations)
        return RecommendationsResponse(
            recommendations=recommendations,
            total=len(recommendations),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Get recommendations error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to get recommendations")


@router.post("/track/{product_id}")
def track_recommendation_click(
    product_id: int,
    current_user: User = Depends(get_current_customer),
    db = Depends(get_db),
):
    """Track when user clicks on recommendation."""
    try:
        engine = RecommendationEngine(db)
        success = engine.track_recommendation_click(current_user.id, product_id)
        return {"success": success, "product_id": product_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Track recommendation error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to track recommendation click")


@router.get("/trending", response_model=RecommendationsResponse)
def get_trending_products(
    limit: int = 10,
    db = Depends(get_db),
):
    """Get trending products across platform."""
    try:
        engine = RecommendationEngine(db)
        trending = engine._get_trending_products(set(), limit)
        return RecommendationsResponse(
            recommendations=trending,
            total=len(trending),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Get trending error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to get trending products")
