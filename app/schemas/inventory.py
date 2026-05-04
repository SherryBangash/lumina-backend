from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime, date

class InventoryForecastResponse(BaseModel):
    product_id: int
    forecast_days: int
    predicted_demand: int
    confidence_score: float
    recommended_stock: int
    predicted_stock_out_date: Optional[date] = None
    generated_at: datetime

class LowStockAlertResponse(BaseModel):
    product_id: int
    product_name: str
    current_stock: int
    predicted_stock_out_date: Optional[date] = None
    alert_level: str

class OverstockAlertResponse(BaseModel):
    product_id: int
    product_name: str
    current_stock: int
    recommended_stock: int
    excess_stock: int
