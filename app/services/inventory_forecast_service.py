"""Inventory forecasting service with explainable demand prediction."""
import logging
from datetime import timedelta
from typing import List, Optional

from sqlalchemy.orm import Session

from app.models import InventoryForecast, Order, OrderItem, Product, UserBehavior
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)


class InventoryForecastService:
    """Inventory demand forecasting with explainability metadata."""

    def __init__(self, db: Session):
        """Initialize forecast service."""
        self.db = db
        self.lookback_days = 90  # Historical data window

    def _collect_daily_sales(self, product_id: int, days: int) -> list[int]:
        """Return daily sold quantities for the lookback window."""
        cutoff_date = utc_now() - timedelta(days=days)
        rows = (
            self.db.query(OrderItem.created_at, OrderItem.quantity)
            .join(Order, Order.id == OrderItem.order_id)
            .filter(
                OrderItem.product_id == product_id,
                OrderItem.created_at >= cutoff_date,
                Order.status.in_(["paid", "shipped", "delivered", "partially_shipped"]),
            )
            .all()
        )
        by_day: dict[str, int] = {}
        for created_at, quantity in rows:
            day_key = created_at.date().isoformat()
            by_day[day_key] = by_day.get(day_key, 0) + int(quantity or 0)
        timeline: list[int] = []
        for offset in range(days - 1, -1, -1):
            day = (utc_now() - timedelta(days=offset)).date().isoformat()
            timeline.append(by_day.get(day, 0))
        return timeline

    def _build_explanation(
        self,
        *,
        trend_pct_7d: float,
        confidence_score: float,
        current_stock: int,
        predicted_demand: int,
    ) -> str:
        """Create compact, human-readable restock explanation."""
        demand_text = (
            f"Demand increased by {abs(trend_pct_7d):.1f}% in last 7 days"
            if trend_pct_7d >= 0
            else f"Demand decreased by {abs(trend_pct_7d):.1f}% in last 7 days"
        )
        stock_text = (
            "stock is below projected need"
            if current_stock < predicted_demand
            else "stock currently covers projected demand"
        )
        return f"{demand_text}; {stock_text}; confidence {confidence_score:.2f}."

    def forecast_demand(self, product_id: int, forecast_days: int = 30) -> Optional[dict]:
        """Forecast product demand with confidence and driver signals."""
        try:
            product = self.db.query(Product).filter(Product.id == product_id).first()
            if not product:
                return None

            # Time-series baseline from daily sales history.
            series = self._collect_daily_sales(product_id, self.lookback_days)
            recent_sales = sum(series)
            last_7 = sum(series[-7:]) if len(series) >= 7 else recent_sales
            prev_7 = sum(series[-14:-7]) if len(series) >= 14 else max(last_7, 1)
            trend_pct_7d = ((last_7 - prev_7) / max(prev_7, 1)) * 100

            # Count views (engagement)
            cutoff_date = utc_now() - timedelta(days=self.lookback_days)
            recent_views = (
                self.db.query(UserBehavior)
                .filter(
                    UserBehavior.product_id == product_id,
                    UserBehavior.event_type == "view",
                    UserBehavior.created_at >= cutoff_date,
                )
                .count()
            )

            # Weighted trend-aware forecast.
            daily_sales = recent_sales / max(self.lookback_days, 1)
            trend_multiplier = 1 + (max(min(trend_pct_7d, 60), -60) / 100)
            view_conversion_rate = recent_sales / max(recent_views, 1) if recent_views > 0 else 0

            # Predict demand for forecast period
            predicted_demand = max(0, int(daily_sales * forecast_days * trend_multiplier))

            # Confidence improves with volume, activity, and signal consistency.
            volume_conf = min(recent_sales / max(forecast_days * 2, 1), 1.0)
            engagement_conf = min(recent_views / max(self.lookback_days * 5, 1), 1.0)
            consistency_penalty = min(abs(trend_pct_7d) / 100, 0.35)
            confidence_score = max(0.2, min((0.65 * volume_conf) + (0.35 * engagement_conf) - consistency_penalty, 0.98))

            # Determine recommended stock
            safety_buffer_units = max(5, int(predicted_demand * (1.2 - min(confidence_score, 0.9))))
            recommended_stock = max(predicted_demand + safety_buffer_units, product.stock)

            # Determine if alerts needed
            alert_low_stock = product.stock < predicted_demand
            alert_overstock = product.stock > (predicted_demand * 3)

            forecast = InventoryForecast(
                product_id=product_id,
                forecast_days=forecast_days,
                predicted_demand=predicted_demand,
                confidence_score=confidence_score,
                recommended_stock=int(recommended_stock),
                alert_low_stock=alert_low_stock,
                alert_overstock=alert_overstock,
            )
            self.db.add(forecast)
            self.db.commit()
            reason_summary = self._build_explanation(
                trend_pct_7d=trend_pct_7d,
                confidence_score=confidence_score,
                current_stock=product.stock,
                predicted_demand=predicted_demand,
            )
            driver_signals = {
                "trend_pct_7d": round(trend_pct_7d, 2),
                "last_7d_units": int(last_7),
                "prior_7d_units": int(prev_7),
                "view_conversion_rate": round(view_conversion_rate, 4),
                "lookback_days": self.lookback_days,
            }

            return {
                "product_id": product_id,
                "product_name": product.name,
                "current_stock": product.stock,
                "forecast_days": forecast_days,
                "predicted_demand": predicted_demand,
                "confidence_score": round(confidence_score, 2),
                "recommended_stock": int(recommended_stock),
                "spare_capacity": int(recommended_stock - product.stock),
                "alert_low_stock": alert_low_stock,
                "alert_overstock": alert_overstock,
                "daily_avg_sales": round(daily_sales, 1),
                "view_conversion_rate": round(view_conversion_rate, 3),
                "reason_summary": reason_summary,
                "driver_signals": driver_signals,
                "daily_forecast": [
                    max(0, int(daily_sales * trend_multiplier))
                    for _ in range(forecast_days)
                ],
                "model_version": "ts-lite-v1",
            }

        except Exception as e:
            logger.error("Forecast error: %s", e)
            return None

    def forecast_multiple_products(
        self,
        product_ids: List[int],
        forecast_days: int = 30,
    ) -> List[dict]:
        """Forecast demand for multiple products."""
        forecasts = []
        for product_id in product_ids:
            forecast = self.forecast_demand(product_id, forecast_days)
            if forecast:
                forecasts.append(forecast)
        return forecasts

    def get_low_stock_alerts(self) -> List[dict]:
        """Get products with low stock alerts."""
        try:
            alerts = (
                self.db.query(InventoryForecast)
                .filter(InventoryForecast.alert_low_stock.is_(True))
                .join(Product, Product.id == InventoryForecast.product_id)
                .order_by(InventoryForecast.updated_at.desc())
                .all()
            )

            return [
                {
                    "product_id": a.product_id,
                    "product_name": a.product.name,
                    "current_stock": a.product.stock,
                    "predicted_demand": a.predicted_demand,
                    "recommended_stock": a.recommended_stock,
                    "urgency": "critical" if a.product.stock < a.predicted_demand * 0.25 else "warning",
                }
                for a in alerts
            ]

        except Exception as e:
            logger.error("Get alerts error: %s", e)
            return []

    def get_overstock_alerts(self) -> List[dict]:
        """Get products with overstock alerts."""
        try:
            alerts = (
                self.db.query(InventoryForecast)
                .filter(InventoryForecast.alert_overstock.is_(True))
                .join(Product, Product.id == InventoryForecast.product_id)
                .all()
            )

            return [
                {
                    "product_id": a.product_id,
                    "product_name": a.product.name,
                    "current_stock": a.product.stock,
                    "predicted_demand": a.predicted_demand,
                    "excess_units": a.product.stock - a.predicted_demand,
                }
                for a in alerts
            ]

        except Exception as e:
            logger.error("Get overstock error: %s", e)
            return []

    def get_latest_forecast(self, product_id: int) -> Optional[dict]:
        """Get latest forecast for product."""
        try:
            forecast = (
                self.db.query(InventoryForecast)
                .filter(InventoryForecast.product_id == product_id)
                .order_by(InventoryForecast.created_at.desc())
                .first()
            )

            if not forecast:
                return None

            product = forecast.product
            return {
                "product_id": product_id,
                "product_name": product.name,
                "current_stock": product.stock,
                "predicted_demand": forecast.predicted_demand,
                "confidence_score": forecast.confidence_score,
                "recommended_stock": forecast.recommended_stock,
                "alert_low_stock": forecast.alert_low_stock,
                "alert_overstock": forecast.alert_overstock,
                "forecast_created_at": forecast.created_at.isoformat(),
                "model_version": "ts-lite-v1",
            }

        except Exception as e:
            logger.error("Get forecast error: %s", e)
            return None

    def update_forecasts_batch(self) -> int:
        """Update forecasts for all active products."""
        try:
            products = self.db.query(Product).filter(
                Product.is_active.is_(True)
            ).all()

            count = 0
            for product in products:
                forecast = self.forecast_demand(product.id)
                if forecast:
                    count += 1

            logger.info("Updated %s product forecasts", count)
            return count

        except Exception as e:
            logger.error("Batch update error: %s", e)
            return 0
