from typing import List, Optional
from datetime import timedelta
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from fastapi import HTTPException, status
import logging

from app.models import Product, InventoryReservation, Order
from app.utils.datetime import utc_now
from app.services.inventory_broadcast import broadcast_stock_update

logger = logging.getLogger(__name__)

class InventoryService:
    """Enterprise Inventory Management Service."""

    @staticmethod
    def reserve_stock(
        db: Session, 
        product_id: int, 
        quantity: int, 
        session_id: str, 
        expires_minutes: int = 15
    ) -> InventoryReservation:
        """Reserve stock for a checkout session with row-level locking."""
        # 1. Lock the product row
        product = db.query(Product).with_for_update(nowait=False).filter(Product.id == product_id).first()
        if not product:
            raise HTTPException(status_code=404, detail=f"Product {product_id} not found")

        # 2. Calculate available stock (Total - Active Reservations)
        active_res_qty = db.query(func.sum(InventoryReservation.quantity)).filter(
            InventoryReservation.product_id == product_id,
            InventoryReservation.status == "reserved",
            InventoryReservation.expires_at > utc_now()
        ).scalar() or 0
        
        available_stock = product.stock - active_res_qty
        
        if available_stock < quantity:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Insufficient stock for {product.name}. Available: {available_stock}, Requested: {quantity}"
            )

        # 3. Create Reservation
        reservation = InventoryReservation(
            product_id=product.id,
            session_id=session_id,
            quantity=quantity,
            expires_at=utc_now() + timedelta(minutes=expires_minutes),
            status="reserved"
        )
        db.add(reservation)
        db.flush()
        
        # 4. Broadcast Update (for real-time frontend sync)
        try:
            # We broadcast the NEW available stock
            import asyncio
            asyncio.create_task(broadcast_stock_update(product.id, available_stock - quantity))
        except Exception: pass
        
        return reservation

    @staticmethod
    def release_expired_reservations(db: Session) -> int:
        """Mark expired reservations as released. Should be run by a background worker."""
        expired = db.query(InventoryReservation).filter(
            InventoryReservation.status == "reserved",
            InventoryReservation.expires_at <= utc_now()
        ).all()
        
        count = 0
        for res in expired:
            res.status = "released"
            res.updated_at = utc_now()
            count += 1
            
        if count > 0:
            db.commit()
            logger.info(f"Released {count} expired inventory reservations.")
        return count

    @staticmethod
    def commit_reservation(db: Session, order_id: int):
        """Consume reservations and deduct physical stock upon successful order confirmation."""
        reservations = db.query(InventoryReservation).filter(
            InventoryReservation.order_id == order_id,
            InventoryReservation.status == "reserved"
        ).all()
        
        for res in reservations:
            res.status = "consumed"
            res.updated_at = utc_now()
            
            # Deduct physical stock
            product = db.query(Product).with_for_update().filter(Product.id == res.product_id).first()
            if product:
                product.stock -= res.quantity
                # Note: We should log this in an InventoryLedger if we had one
                from app.models.logistics import InventoryLedger
                ledger_entry = InventoryLedger(
                    product_id=product.id,
                    change_qty=-res.quantity,
                    action_type="DEDUCT",
                    reference_id=str(order_id)
                )
                db.add(ledger_entry)
                
        db.flush()

    @staticmethod
    def cancel_reservation(db: Session, order_id: int):
        """Release reservations if an order is cancelled."""
        reservations = db.query(InventoryReservation).filter(
            InventoryReservation.order_id == order_id,
            InventoryReservation.status.in_(["reserved", "consumed"])
        ).all()
        
        for res in reservations:
            if res.status == "consumed":
                # If already consumed, we must RESTOCK
                product = db.query(Product).with_for_update().filter(Product.id == res.product_id).first()
                if product:
                    product.stock += res.quantity
                    from app.models.logistics import InventoryLedger
                    ledger_entry = InventoryLedger(
                        product_id=product.id,
                        change_qty=res.quantity,
                        action_type="RESTOCK",
                        reference_id=str(order_id)
                    )
                    db.add(ledger_entry)
            
            res.status = "released"
            res.updated_at = utc_now()
            
        db.flush()

inventory_service = InventoryService()
