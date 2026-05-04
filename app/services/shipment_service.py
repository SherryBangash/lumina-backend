import logging
import random
import string
from typing import List, Optional
from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.models import Order, OrderItem, Shipment, ShipmentItem
from app.services.order_workflow import apply_order_item_transition, reconcile_order_status
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)

class ShipmentService:
    """Enterprise Shipment Orchestration."""

    CARRIERS = ["TCS", "Leopard", "PostEx", "BlueEx"]

    @staticmethod
    def create_shipment(
        db: Session, 
        order_id: int, 
        seller_id: int, 
        item_ids: List[int], 
        carrier: str = "TCS"
    ) -> Shipment:
        """Create a shipment for specific items in an order."""
        if carrier not in ShipmentService.CARRIERS:
            carrier = "Standard"

        order = db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise HTTPException(status_code=404, detail="Order not found")

        # Generate a mock tracking number
        tracking_number = ShipmentService._generate_tracking(carrier)
        
        shipment = Shipment(
            order_id=order_id,
            carrier=carrier,
            tracking_number=tracking_number,
            status="shipped",
            shipped_at=utc_now()
        )
        db.add(shipment)
        db.flush()

        for item_id in item_ids:
            item = db.query(OrderItem).filter(
                OrderItem.id == item_id, 
                OrderItem.seller_id == seller_id
            ).first()
            
            if not item:
                continue

            # Transition item to shipped
            apply_order_item_transition(
                item, 
                next_status="shipped", 
                tracking_number=tracking_number,
                tracking_carrier=carrier
            )

            # Link to shipment
            db.add(ShipmentItem(
                shipment_id=shipment.id,
                order_item_id=item.id,
                quantity=item.quantity # Assuming full shipment for now
            ))

        reconcile_order_status(order)
        db.commit()
        db.refresh(shipment)
        
        logger.info(f"Created shipment {shipment.id} with tracking {tracking_number}")
        return shipment

    @staticmethod
    def _generate_tracking(carrier: str) -> str:
        """Mock tracking number generator for Pakistani carriers."""
        prefix = carrier[:2].upper()
        suffix = ''.join(random.choices(string.digits, k=10))
        return f"{prefix}{suffix}"

    @staticmethod
    def update_shipment_status(db: Session, shipment_id: int, status: str) -> Shipment:
        """Update shipment status and propagate to order items."""
        shipment = db.query(Shipment).filter(Shipment.id == shipment_id).first()
        if not shipment:
            raise HTTPException(status_code=404, detail="Shipment not found")

        shipment.status = status
        shipment.updated_at = utc_now()

        if status == "delivered":
            shipment.delivered_at = utc_now()
            # Transition all items in this shipment to delivered
            for si in shipment.shipment_items:
                apply_order_item_transition(si.order_item, next_status="delivered")

        reconcile_order_status(shipment.order)
        db.commit()
        return shipment

shipment_service = ShipmentService()
