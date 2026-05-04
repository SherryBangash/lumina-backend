"""Replenishment Intelligence — Phase 6: AI-Driven Inventory Forecasting."""
import logging
from datetime import timedelta
from typing import Dict, Any, List
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import OrderItem, Product
from app.services.inventory_forecast_service import InventoryForecastService
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)

class ReplenishmentService:
    """Predicts inventory needs based on sales velocity and trends."""

    def __init__(self, db: Session):
        self.db = db
        self.forecast_service = InventoryForecastService(db)

    def calculate_velocity(self, product_id: int, days: int = 30) -> float:
        """Calculates average units sold per day over a given window."""
        cutoff = utc_now() - timedelta(days=days)
        
        total_sold = (
            self.db.query(func.sum(OrderItem.quantity))
            .filter(
                OrderItem.product_id == product_id,
                OrderItem.status.in_(["confirmed", "packed", "shipped", "delivered"]),
                OrderItem.created_at >= cutoff
            )
            .scalar()
        ) or 0
        
        return float(total_sold) / days

    def get_forecasting_insight(self, product_id: int) -> Dict[str, Any]:
        """Returns predictive insights for a specific product."""
        product = self.db.query(Product).get(product_id)
        if not product:
            return {"error": "Product not found"}

        forecast_snapshot = self.forecast_service.forecast_demand(product_id, 30)
        velocity = self.calculate_velocity(product_id)
        current_stock = product.stock
        
        # Days of Cover (DOC)
        days_of_cover = current_stock / velocity if velocity > 0 else 999
        predicted_out_date = None
        if velocity > 0:
            predicted_out_date = (utc_now() + timedelta(days=days_of_cover)).isoformat()

        is_critical = days_of_cover < 7 # Alert if less than a week left
        
        # Phase 7 Polish: Add quest-style metadata for high-fidelity UI
        urgency = "CRITICAL" if is_critical else "LOW"
        predicted_demand = int(velocity * 30) # 30-day outlook
        if forecast_snapshot:
            predicted_demand = int(forecast_snapshot.get("predicted_demand", predicted_demand))
        recommended_restock = max(0, predicted_demand - current_stock + 10)
        potential_revenue_loss_cents = int(velocity * product.price_cents * 7) # 1 week loss risk
        confidence_score = float(forecast_snapshot.get("confidence_score", 0.45)) if forecast_snapshot else 0.45
        reason_summary = (
            forecast_snapshot.get("reason_summary")
            if forecast_snapshot
            else "Sales trend indicates replenishment need for next 30 days."
        )

        return {
            "product_id": product_id,
            "product_name": product.name,
            "units_per_day": round(velocity, 2),
            "current_stock": current_stock,
            "days_of_cover": round(days_of_cover, 1),
            "predicted_out_date": predicted_out_date,
            "is_critical": is_critical,
            "urgency": urgency,
            "predicted_demand": predicted_demand,
            "recommended_restock": recommended_restock,
            "potential_revenue_loss_cents": potential_revenue_loss_cents,
            "compliance_status": "CLEARED",
            "confidence_score": round(confidence_score, 2),
            "reason_summary": reason_summary,
            "driver_signals": forecast_snapshot.get("driver_signals", {}) if forecast_snapshot else {},
            "explanation": reason_summary,
        }

    def run_global_forecasting(self, seller_id: int) -> List[Dict[str, Any]]:
        """Scans all products for a seller and identifies replenishment risks."""
        products = self.db.query(Product).filter(Product.seller_id == seller_id).all()
        insights = []
        
        for p in products:
            insight = self.get_forecasting_insight(p.id)
            if insight.get("is_critical") or insight.get("units_per_day", 0) > 0:
                insights.append(insight)
                
        # Sort by urgency (low DOC first)
        return sorted(insights, key=lambda x: x.get("days_of_cover", 999))
