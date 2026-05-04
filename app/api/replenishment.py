"""Replenishment API — Phase 6: AI-Driven Supply Chain Insights."""
import logging
from typing import List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import CurrentSeller
from app.db.session import get_db
from app.services.replenishment_service import ReplenishmentService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/replenishment", tags=["Replenishment"])

@router.get("/insights")
def get_replenishment_insights(
    seller: CurrentSeller,
    horizon_days: int = 30,
    db: Session = Depends(get_db),
):
    """Sellers view predictive inventory insights and replenishment risks."""
    service = ReplenishmentService(db)
    insights = service.run_global_forecasting(seller.id)
    
    # Summary stats
    critical_count = sum(1 for i in insights if i["is_critical"])
    
    return {
        "success": True,
        "summary": {
            "total_items_monitored": len(insights),
            "critical_risks": critical_count,
            "horizon_days": horizon_days,
        },
        "meta": {"model_version": "ts-lite-v1"},
        "data": insights
    }

@router.get("/forecast/{product_id}")
def get_product_forecast(
    product_id: int,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    """Get deep-dive forecast for a specific product."""
    service = ReplenishmentService(db)
    insight = service.get_forecasting_insight(product_id)
    
    if "error" in insight:
        raise HTTPException(status_code=404, detail=insight["error"])
        
    return {"success": True, "data": insight}
