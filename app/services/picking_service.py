"""Warehouse Picking Service — Phase 4: Logistics Productivity."""
import logging
from typing import List, Dict, Any
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import OrderItem, Product

logger = logging.getLogger(__name__)

class PickingService:
    """Consolidates pending order items into warehouse picking tasks."""

    def __init__(self, db: Session):
        self.db = db

    def generate_picking_list(self, seller_id: int) -> List[Dict[str, Any]]:
        """
        Aggregates items that are 'confirmed' but not yet 'packed'.
        Helps sellers pick items in bulk rather than order-by-order.
        """
        # Query for items that need picking
        results = (
            self.db.query(
                OrderItem.product_id,
                OrderItem.product_name_snapshot,
                func.sum(OrderItem.quantity).label("total_quantity"),
                func.count(OrderItem.id).label("order_count")
            )
            .filter(
                OrderItem.seller_id == seller_id,
                OrderItem.status == "confirmed"
            )
            .group_by(OrderItem.product_id, OrderItem.product_name_snapshot)
            .all()
        )

        picking_list = []
        for r in results:
            picking_list.append({
                "product_id": r.product_id,
                "name": r.product_name_snapshot,
                "total_to_pick": float(r.total_quantity),
                "number_of_orders": r.order_count
            })

        logger.info(f"Generated picking list for seller {seller_id}: {len(picking_list)} items.")
        return picking_list
