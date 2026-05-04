"""Financial Service — Phase 5: Seller Settlements & Ledger."""
import logging
from app.utils.datetime import utc_now
import json
from typing import Optional
from sqlalchemy.orm import Session

from app.models import User, OrderItem, SellerTransaction, Order
from app.utils.datetime import utc_now
from app.services.commission_service import CommissionService

logger = logging.getLogger(__name__)

class FinancialService:
    """Manages seller wallets and the immutable fiscal ledger."""

    def __init__(self, db: Session):
        self.db = db
        self.commission_svc = CommissionService()

    def settle_item_funds(self, item_id: int) -> Optional[SellerTransaction]:
        """
        Credits the seller for a delivered item. 
        Implements the logic: Balance is only updated upon successful final delivery.
        """
        item = self.db.query(OrderItem).get(item_id)
        if not item or item.status != "delivered":
            logger.warning(f"Settlement blocked for item {item_id}: Status is {item.status}")
            return None

        # Idempotency check: Has this item already been settled?
        existing = self.db.query(SellerTransaction).filter(
            SellerTransaction.order_item_id == item_id,
            SellerTransaction.transaction_type == "CREDIT"
        ).first()
        if existing:
            logger.info(f"Item {item_id} already settled in Tx {existing.id}")
            return existing

        # Calculate breakdown
        gross = int(float(item.unit_price or 0) * 100) * item.quantity
        breakdown = self.commission_svc.calculate_fees(gross)

        # 1. Update Seller Balance
        seller = self.db.query(User).get(item.seller_id)
        if not seller:
            logger.error(f"Seller not found for settlement of item {item_id}")
            return None
        
        seller.balance_cents += breakdown["net_seller"]

        # 2. Create Ledger Entry
        tx = SellerTransaction(
            seller_id=item.seller_id,
            order_item_id=item_id,
            amount_cents=breakdown["net_seller"],
            gross_amount_cents=gross,
            commission_cents=breakdown["commission"],
            transaction_type="CREDIT",
            status="completed",
            metadata_json=json.dumps({
                "product_name": item.product_name_snapshot,
                "quantity": item.quantity,
                "unit_price": float(item.unit_price or 0),
                "commission_rate": self.commission_svc.commission_percent
            })
        )
        self.db.add(tx)
        self.db.flush()


        logger.info(f"Settlement Complete: Credited Seller {item.seller_id} {breakdown['net_seller']} cents for item {item_id}")
        return tx

    def refund_item_funds(self, item_id: int) -> Optional[SellerTransaction]:
        """
        Claws back funds from the seller wallet when an item is refunded.
        Matches the standard 'Negative balance + hold on future payouts' strategy.
        """
        item = self.db.query(OrderItem).get(item_id)
        if not item or item.status != "refunded":
             logger.warning(f"Refund blocked for item {item_id}: Status is {item.status}")
             return None

        # 1. Verify a previous CREDIT settlement exists
        settlement = self.db.query(SellerTransaction).filter(
            SellerTransaction.order_item_id == item_id,
            SellerTransaction.transaction_type == "CREDIT",
            SellerTransaction.status == "completed"
        ).first()

        if not settlement:
            logger.info(f"No settlement to claw back for item {item_id}. Refund transition recorded but no funds moved.")
            return None

        # 2. Debit Seller Balance
        seller = self.db.query(User).get(item.seller_id)
        seller.balance_cents -= settlement.amount_cents # Full original pay-out clawback

        # 3. Create DEBIT Ledger Entry
        tx = SellerTransaction(
            seller_id=item.seller_id,
            order_item_id=item_id,
            amount_cents=-settlement.amount_cents,
            gross_amount_cents=-settlement.gross_amount_cents,
            commission_cents=-settlement.commission_cents,
            transaction_type="DEBIT",
            status="completed",
            metadata_json=json.dumps({
                "reason": "customer_refund",
                "original_tx_id": settlement.id,
                "refunded_at": utc_now().isoformat()
            })
        )
        self.db.add(tx)
        self.db.flush()


        logger.info(f"Refund Complete: Debited Seller {item.seller_id} {settlement.amount_cents} cents for item {item_id}")
        return tx
    def confirm_cod_payment(self, order_id: int, admin_id: int) -> bool:
        """
        Allows an admin to manually confirm that cash was received for a COD order.
        Transitions the order to 'paid' state, unblocking seller fulfillment.
        """
        order = self.db.query(Order).get(order_id)
        if not order:
            return False
            
        if order.payment_method.upper() != "COD":
            logger.warning(f"Manual confirm blocked: Order {order_id} is not COD (Method: {order.payment_method})")
            return False

        if order.payment_status == "paid":
            return True

        # 1. Update Order State
        order.payment_status = "paid"
        order.status = "paid" # Direct flip as items are currently 'pending' or 'confirmed'
        
        # 2. Add Audit Data
        from app.services.audit import write_audit_log
        write_audit_log(
            self.db,
            actor_id=admin_id,
            actor_role="admin",
            action="admin.cod_payment_confirmed",
            target_type="order",
            target_id=order.id,
            metadata={"confirmation_type": "manual_cod"}
        )
        
        self.db.flush()

        logger.info(f"Admin {admin_id} confirmed COD payment for Order {order_id}")
        return True
