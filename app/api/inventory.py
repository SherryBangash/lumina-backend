"""Inventory forecast endpoints."""
import logging

from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import get_current_seller
from app.db.session import get_db
from app.models import User
from app.schemas.inventory import InventoryForecastResponse, LowStockAlertResponse, OverstockAlertResponse
from app.services.inventory_forecast_service import InventoryForecastService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/inventory", tags=["inventory"])


@router.get("/forecast/{product_id}", response_model=InventoryForecastResponse)
def get_forecast(
    product_id: int,
    days: int = 30,
    db = Depends(get_db),
):
    """Get inventory forecast for product."""
    try:
        service = InventoryForecastService(db)
        forecast = service.forecast_demand(product_id, days)
        if not forecast:
            raise HTTPException(status_code=404, detail="Forecast not available")
        return forecast
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Get forecast error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to get forecast")


@router.get("/alerts/low-stock", response_model=list)
def get_low_stock_alerts(
    current_user: User = Depends(get_current_seller),
    db = Depends(get_db),
):
    """Get low stock alerts."""
    try:
        service = InventoryForecastService(db)
        alerts = service.get_low_stock_alerts()
        return alerts
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Get alerts error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to get low-stock alerts")


@router.get("/alerts/overstock", response_model=list)
def get_overstock_alerts(
    current_user: User = Depends(get_current_seller),
    db = Depends(get_db),
):
    """Get overstock alerts."""
    try:
        service = InventoryForecastService(db)
        alerts = service.get_overstock_alerts()
        return alerts
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Get overstock error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to get overstock alerts")
