"""Seller dashboard and analytics service."""
import logging
from calendar import month_abbr
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from app.models import Order, OrderItem, Product, User
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)


class SellerService:
    """Seller dashboard analytics and management."""

    def __init__(self, db: Session):
        """Initialize seller service."""
        self.db = db

    def get_seller_dashboard(self, seller_id: int, days: int = 30) -> Optional[dict]:
        """Get comprehensive seller dashboard stats."""
        try:
            seller = self.db.query(User).filter(
                User.id == seller_id,
                User.role.in_(["seller", "admin"]),
            ).first()

            if not seller:
                return None

            cutoff_date = utc_now() - timedelta(days=days)

            # Get seller products
            products = self.db.query(Product).filter(
                Product.seller_id == seller_id
            ).all()

            # Calculate revenue and orders
            total_revenue_cents = 0
            orders = (
                self.db.query(Order)
                .join(OrderItem, OrderItem.order_id == Order.id)
                .join(Product, Product.id == OrderItem.product_id)
                .filter(
                    Product.seller_id == seller_id,
                    Order.status.in_(["paid", "shipped", "delivered", "partially_shipped"]),
                    Order.created_at >= cutoff_date,
                )
                .distinct()
                .all()
            )

            for order in orders:
                for item in order.order_items:
                    if item.seller_id == seller_id:
                        total_revenue_cents += item.unit_price_cents * item.quantity

            total_orders = len(orders)

            # Calculate average rating
            avg_rating = sum(p.rating_avg for p in products) / len(products) if products else 0
            total_reviews = sum(p.rating_count for p in products)

            # Best selling products
            best_sellers = self._get_best_selling_products(seller_id, days)

            return {
                "seller_id": seller_id,
                "seller_name": seller.full_name or seller.email,
                "total_products": len(products),
                "total_active_products": sum(1 for p in products if p.is_active),
                "total_stock": sum(p.stock for p in products),
                "total_revenue_cents": total_revenue_cents,
                "total_revenue_usd": round(total_revenue_cents / 100, 2),
                "total_orders": total_orders,
                "avg_order_value_cents": int(total_revenue_cents / max(total_orders, 1)),
                "avg_rating": round(avg_rating, 2),
                "total_reviews": total_reviews,
                "best_sellers": best_sellers,
                "period_days": days,
            }

        except Exception as e:
            logger.error("Dashboard error: %s", e)
            return None

    def _get_best_selling_products(self, seller_id: int, days: int = 30) -> List[dict]:
        """Get top selling products for seller."""
        try:
            cutoff_date = utc_now() - timedelta(days=days)

            best_sellers = (
                self.db.query(Product, func.sum(OrderItem.quantity).label("total_qty"))
                .join(OrderItem, OrderItem.product_id == Product.id)
                .join(Order, Order.id == OrderItem.order_id)
                .filter(
                    Product.seller_id == seller_id,
                    Order.status.in_(["paid", "delivered"]),
                    Order.created_at >= cutoff_date,
                )
                .group_by(Product.id)
                .order_by(func.sum(OrderItem.quantity).desc())
                .limit(5)
                .all()
            )

            return [
                {
                    "product_id": p.id,
                    "name": p.name,
                    "units_sold": qty or 0,
                    "revenue_cents": int((p.price_cents) * (qty or 0)),
                }
                for p, qty in best_sellers
            ]

        except Exception as e:
            logger.error("Best sellers error: %s", e)
            return []

    def get_inventory_alerts(self, seller_id: int) -> List[dict]:
        """Get inventory alerts for seller products."""
        try:
            products = self.db.query(Product).filter(
                Product.seller_id == seller_id,
                Product.is_active.is_(True),
            ).all()

            alerts = []
            for product in products:
                if product.stock < 10:
                    alerts.append({
                        "product_id": product.id,
                        "name": product.name,
                        "severity": "critical" if product.stock == 0 else "warning",
                        "current_stock": product.stock,
                        "message": "Out of stock" if product.stock == 0 else "Low stock - reorder soon",
                    })

            return alerts

        except Exception as e:
            logger.error("Alerts error: %s", e)
            return []

    def get_pending_orders(self, seller_id: int) -> List[dict]:
        """Get pending orders for seller products."""
        try:
            orders = (
                self.db.query(Order)
                .join(OrderItem, OrderItem.order_id == Order.id)
                .join(Product, Product.id == OrderItem.product_id)
                .filter(
                    Product.seller_id == seller_id,
                    Order.status.in_(["pending", "paid", "partially_shipped"]),
                )
                .distinct()
                .order_by(Order.created_at.desc())
                .limit(20)
                .all()
            )

            results = []
            for o in orders:
                subtotal = sum(oi.unit_price_cents * oi.quantity for oi in o.order_items if oi.seller_id == seller_id)
                results.append({
                    "order_id": o.id,
                    "status": o.status,
                    "total_cents": subtotal,
                    "created_at": o.created_at.isoformat(),
                    "item_count": sum(1 for oi in o.order_items if oi.seller_id == seller_id),
                })

            return results

        except Exception as e:
            logger.error("Pending orders error: %s", e)
            return []

    def list_seller_orders(self, seller_id: int, skip: int = 0, limit: int = 20) -> List[dict]:
        """List all orders containing products for this seller."""
        try:
            orders = (
                self.db.query(Order)
                .options(selectinload(Order.order_items))
                .join(OrderItem, OrderItem.order_id == Order.id)
                .filter(OrderItem.seller_id == seller_id)
                .distinct()
                .order_by(Order.created_at.desc())
                .offset(skip)
                .limit(limit)
                .all()
            )

            results = []
            for o in orders:
                # PII Masking Logic
                is_pii_available = (
                    o.status == "paid" or 
                    o.payment_method == "cod" or
                    o.status in ["shipped", "delivered", "partially_shipped", "partially_cancelled"]
                )

                # Scoped view of the order
                subtotal = sum(oi.unit_price_cents * oi.quantity for oi in o.order_items if oi.seller_id == seller_id)
                results.append({
                    "id": o.id,
                    "status": o.status,
                    "total_cents": subtotal,
                    "payment_method": o.payment_method,
                    "payment_status": o.payment_status,
                    "contact_email": o.contact_email if is_pii_available else "********@****.***",
                    "shipping_first_name": o.shipping_first_name,
                    "shipping_last_name": o.shipping_last_name,
                    "created_at": o.created_at.isoformat(),
                })
            return results
        except Exception as e:
            logger.error("List seller orders error: %s", e)
            return []

    def get_seller_order_detail(self, order_id: int, seller_id: int) -> Optional[dict]:
        """Get full order details but only including the items for this seller."""
        try:
            order = (
                self.db.query(Order)
                .options(selectinload(Order.order_items))
                .filter(Order.id == order_id)
                .first()
            )

            if not order:
                return None

            # Verify seller has items in this order
            seller_items = [oi for oi in order.order_items if oi.seller_id == seller_id]
            if not seller_items:
                return None

            # Subtotal for this seller
            subtotal = sum(oi.unit_price_cents * oi.quantity for oi in seller_items)

            # PII Masking Logic
            is_pii_available = (
                order.status == "paid" or 
                order.payment_method == "cod" or
                order.status in ["shipped", "delivered", "partially_shipped", "partially_cancelled"]
            )

            result = {
                "id": order.id,
                "customer_id": order.customer_id,
                "total_cents": subtotal,
                "status": order.status,
                "payment_method": order.payment_method,
                "payment_status": order.payment_status,
                "contact_email": order.contact_email if is_pii_available else "********@****.***",
                "shipping_first_name": order.shipping_first_name,
                "shipping_last_name": order.shipping_last_name,
                "shipping_address": order.shipping_address if is_pii_available else "MASKED: PAY TO UNLOCK ADDRESS",
                "shipping_city": order.shipping_city if is_pii_available else "****",
                "shipping_state": order.shipping_state if is_pii_available else "****",
                "shipping_postal_code": order.shipping_postal_code if is_pii_available else "****",
                "shipping_country": order.shipping_country,
                "shipping_phone_number": order.shipping_phone_number if is_pii_available else "**** **** ***",
                "order_items": [
                    {
                        "id": oi.id,
                        "product_id": oi.product_id,
                        "product_name_snapshot": oi.product_name_snapshot,
                        "product_image_url_snapshot": oi.product_image_url_snapshot,
                        "quantity": oi.quantity,
                        "price_cents": oi.unit_price_cents,
                        "status": oi.status,
                        "tracking_number": oi.tracking_number,
                        "tracking_carrier": oi.tracking_carrier,
                        "tracking_url": oi.tracking_url,
                    }
                    for oi in seller_items
                ],
                "created_at": order.created_at.isoformat(),
                "updated_at": order.updated_at.isoformat(),
            }
            return result
        except Exception as e:
            logger.error("Get seller order detail error: %s", e)
            return None
    def _last_n_calendar_months(self, n: int, ref: datetime) -> List[Tuple[int, int]]:
        """Return (year, month) tuples oldest-first covering the last n calendar months."""
        y, m = ref.year, ref.month
        raw: List[Tuple[int, int]] = []
        for _ in range(max(1, n)):
            raw.append((y, m))
            m -= 1
            if m == 0:
                m = 12
                y -= 1
        return list(reversed(raw))

    def get_performance_analytics(self, seller_id: int, months: int = 6) -> List[dict]:
        """Aggregate monthly revenue and order counts; fills missing months with zeros."""
        from sqlalchemy import extract, func

        try:
            ref = utc_now()
            month_keys = self._last_n_calendar_months(months, ref)
            start_year, start_month = month_keys[0]
            start_dt = datetime(start_year, start_month, 1)

            y_expr = extract("year", Order.created_at)
            m_expr = extract("month", Order.created_at)
            results = (
                self.db.query(
                    y_expr.label("y"),
                    m_expr.label("m"),
                    func.coalesce(
                        func.sum(OrderItem.unit_price * OrderItem.quantity), 0
                    ).label("revenue"),
                    func.count(func.distinct(Order.id)).label("order_count"),
                )
                .join(OrderItem, OrderItem.order_id == Order.id)
                .filter(
                    OrderItem.seller_id == seller_id,
                    Order.status.in_(["paid", "shipped", "delivered", "partially_shipped"]),
                    Order.created_at >= start_dt,
                )
                .group_by(y_expr, m_expr)
                .order_by(y_expr, m_expr)
                .all()
            )

            agg: dict[Tuple[int, int], dict] = {}
            for y, m, rev, oc in results:
                yi, mi = int(y), int(m)
                agg[(yi, mi)] = {
                    "revenue_cents": int((rev or 0) * 100),
                    "orders": int(oc or 0),
                }

            filled: List[dict] = []
            for y, m in month_keys:
                cell = agg.get((y, m), {"revenue_cents": 0, "orders": 0})
                rev_major = int(cell["revenue_cents"] / 100)
                label = f"{month_abbr[m]} {y}"
                filled.append(
                    {
                        "month": label,
                        "revenue": rev_major,
                        "orders": cell["orders"],
                    }
                )
            return filled
        except Exception as e:
            logger.error("Performance analytics error: %s", e)
            return []

    def get_category_distribution(self, seller_id: int) -> List[dict]:
        """Get product category distribution for unit volume mix."""
        from sqlalchemy import func
        from app.models import Category
        try:
            results = (
                self.db.query(
                    Category.name,
                    func.count(Product.id).label('count')
                )
                .join(Category, Category.id == Product.category_id)
                .filter(Product.seller_id == seller_id)
                .group_by(Category.name)
                .all()
            )
            
            total = sum(count for _, count in results) or 1
            return [
                {
                    "name": name,
                    "value": int((count / total) * 100)
                }
                for name, count in results
            ]
        except Exception as e:
            logger.error("Category distribution error: %s", e)
            return []
