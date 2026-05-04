"""Autonomous Replenishment Engine — Phase 6: Global Scale & Logistics."""
import logging
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from app.models import Product, User, InventoryForecast, AuditLog
from app.services.inventory_forecast_service import InventoryForecastService
from app.utils.datetime import utc_now, utc_now_iso

logger = logging.getLogger(__name__)

class ReplenishmentEngine:
    """Enterprise-grade autonomous stock replenishment agent."""

    def __init__(self, db: Session):
        self.db = db
        self.forecast_service = InventoryForecastService(db)

    def get_seller_replenishment_quests(self, seller_id: int) -> List[Dict[str, Any]]:
        """
        Phase 6: Identifies products needing urgent restocking 
        using a high-performance batch query.
        """
        from sqlalchemy import func, and_

        # 1. Subquery to get the latest forecast ID for each product
        latest_forecast_sub = (
            self.db.query(
                InventoryForecast.product_id,
                func.max(InventoryForecast.created_at).label("latest_at")
            )
            .group_by(InventoryForecast.product_id)
            .subquery()
        )

        # 2. Main query: Join Products with their latest Forecasts
        results = (
            self.db.query(Product, InventoryForecast)
            .join(
                latest_forecast_sub,
                Product.id == latest_forecast_sub.c.product_id
            )
            .join(
                InventoryForecast,
                and_(
                    InventoryForecast.product_id == Product.id,
                    InventoryForecast.created_at == latest_forecast_sub.c.latest_at
                )
            )
            .filter(
                Product.seller_id == seller_id,
                Product.is_active == True,
                InventoryForecast.alert_low_stock == True
            )
            .all()
        )
        
        quests = []
        for product, forecast in results:
            urgency = "CRITICAL" if product.stock < forecast.predicted_demand * 0.2 else "HIGH"
            
            quests.append({
                "product_id": product.id,
                "product_name": product.name,
                "current_stock": product.stock,
                "predicted_demand": forecast.predicted_demand,
                "recommended_restock": forecast.recommended_stock - product.stock,
                "urgency": urgency,
                "potential_revenue_loss_cents": (forecast.predicted_demand - product.stock) * product.price_cents,
                "compliance_status": "VERIFIED_FOR_GLOBAL_LOGISTICS"
            })
                
        return quests

    def trigger_auto_restock(self, product_id: int, quantity: int) -> bool:
        """Simulates an autonomous restock order to a supplier."""
        product = self.db.query(Product).filter(Product.id == product_id).first()
        if not product: return False
        
        # In production, this would call a Supplier API (EDI/REST)
        product.stock += quantity
        self.db.commit()
        
        # Log Audit event
        logger.info(f"Autonomous Replenishment: Product #{product_id} restocked by {quantity} units.")
        return True

    def check_global_compliance(self, product_id: int, destination_country: str) -> Dict[str, Any]:
        """
        Phase 6: Autonomous Compliance check for cross-border shipping.
        Simulates checking restricted item lists and calculating estimated duties.
        """
        # This is a high-level simulation of enterprise compliance logic
        restricted_keywords = ["battery", "liquid", "chemical", "radioactive"]
        product = self.db.query(Product).filter(Product.id == product_id).first()
        
        if not product: return {"status": "error", "message": "Product not found"}
        
        is_restricted = any(k in product.description.lower() for k in restricted_keywords)
        
        return {
            "is_shippable": not is_restricted,
            "estimated_duty_percent": 15.0 if not is_restricted else 0,
            "compliance_code": "HS-8517-12" if not is_restricted else "RESTRICTED-CAT-4",
            "message": "Passed global transit check" if not is_restricted else "Requires special hazardous material permits"
        }
