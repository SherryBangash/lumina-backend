"""Enterprise Multi-payment system: COD, JazzCash, Easypaisa orchestration."""
import logging
from datetime import datetime
from typing import Optional
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from app.models import Order, Payment, PaymentTransaction
from app.core.state_machines import PaymentStateMachine, PaymentState, OrderStateMachine, OrderState
from app.utils.datetime import utc_now
from app.services.audit import write_audit_log
from app.schemas.order import PaymentMethodEnum as PaymentMethod

import hmac
import hashlib
import time

# Providers are implemented below in this module

logger = logging.getLogger(__name__)


class MultiPaymentService:
    """Enterprise Payment Integrations & Orchestration."""

    def __init__(self, db: Session):
        self.db = db

    def _get_or_create_payment(self, order: Order, payment_method: str, amount_cents: int) -> Payment:
        payment = self.db.query(Payment).filter(Payment.order_id == order.id, Payment.payment_method == payment_method).first()
        if not payment:
            payment = Payment(
                order_id=order.id,
                amount_cents=amount_cents,
                payment_method=payment_method,
                status=PaymentState.PENDING.value,
            )
            self.db.add(payment)
            self.db.flush()
        return payment

    def _record_transaction(self, payment_id: int, txn_type: str, amount_cents: int, status: str, response: Optional[str] = None):
        txn = PaymentTransaction(
            payment_id=payment_id,
            transaction_type=txn_type,
            amount_cents=amount_cents,
            status=status,
            provider_response=response
        )
        self.db.add(txn)
        self.db.flush()

    def create_payment_intent(
        self,
        order: Order,
        payment_method: str,
        actor_user_id: Optional[int] = None,
        actor_role: str = "system",
    ) -> dict:
        """Create payment intent securely."""
        try:
            payment = self._get_or_create_payment(order, payment_method, order.total_cents)
            
            # Transition payment state
            next_payment_state = PaymentStateMachine.transition(payment.status, PaymentState.PENDING.value)
            payment.status = next_payment_state
            
            # Transition order state
            next_order_state = OrderStateMachine.transition(order.status, OrderState.PENDING_PAYMENT.value)
            order.status = next_order_state
            order.payment_method = payment_method

            self.db.flush()
            
            if payment_method == "cod":
                res = self._handle_cod(order, payment)
            elif payment_method == "jazzcash":
                res = self._handle_jazzcash(order, payment)
            elif payment_method == "easypaisa":
                res = self._handle_easypaisa(order, payment)
            elif payment_method == "wallet":
                res = self._handle_wallet(order, payment, actor_user_id)
            else:
                raise ValueError(f"Unsupported payment method: {payment_method}")

            write_audit_log(
                self.db, actor_id=actor_user_id, actor_role=actor_role,
                action=f"payment_intent_created", target_type="payment", target_id=str(payment.id),
                metadata={"method": payment_method, "amount": order.total_cents}
            )
            self.db.commit()
            return res
        except Exception as e:
            self.db.rollback()
            raise HTTPException(status_code=400, detail=str(e))

    def _handle_cod(self, order: Order, payment: Payment) -> dict:
        self._record_transaction(payment.id, "initiate", payment.amount_cents, PaymentState.PENDING.value)
        return {
            "status": "success",
            "payment_method": "cod",
            "order_id": order.id,
            "amount_cents": order.total_cents,
            "message": "Payment pending COD collection.",
        }

    def _handle_jazzcash(self, order: Order, payment: Payment) -> dict:
        provider = JazzCashProvider()
        req = provider.generate_payment_request(
            order_id=order.id, 
            amount_cents=payment.amount_cents, 
            description=f"Order #{order.id} payment"
        )
        
        payment.provider_id = req["params"]["pp_TxnRefNo"]
        self._record_transaction(payment.id, "initiate", payment.amount_cents, PaymentState.PENDING.value)
        
        return {
            "status": "success",
            "payment_method": "jazzcash",
            "order_id": order.id,
            "amount_cents": order.total_cents,
            "post_url": req["post_url"],
            "params": req["params"],
            "message": "Redirecting to JazzCash...",
        }

    def _handle_easypaisa(self, order: Order, payment: Payment) -> dict:
        provider = EasypaisaProvider()
        req = provider.generate_payment_request(
            order_id=order.id, 
            amount_cents=payment.amount_cents
        )
        
        payment.provider_id = req["params"]["orderRefNum"]
        self._record_transaction(payment.id, "initiate", payment.amount_cents, PaymentState.PENDING.value)
        
        return {
            "status": "success",
            "payment_method": "easypaisa",
            "order_id": order.id,
            "amount_cents": order.total_cents,
            "post_url": req["post_url"],
            "params": req["params"],
            "message": "Redirecting to Easypaisa...",
        }

    def _handle_wallet(self, order: Order, payment: Payment, user_id: Optional[int]) -> dict:
        """Handle payment using user's store credit balance."""
        if not user_id:
            raise ValueError("Authenticated user required for wallet payment")
            
        from app.models import User
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user:
            raise ValueError("User not found")
            
        if user.balance_cents < payment.amount_cents:
            raise ValueError(f"Insufficient balance. Available: Rs. {user.balance_cents/100}, Required: Rs. {payment.amount_cents/100}")
            
        # Deduct balance
        user.balance_cents -= payment.amount_cents
        
        # Mark payment as success
        payment.status = PaymentStateMachine.transition(payment.status, PaymentState.SUCCESS.value)
        payment.provider_id = f"WL-{order.id}-{int(time.time())}"
        
        # Mark order as paid
        order.status = OrderStateMachine.transition(order.status, OrderState.PAID.value)
        order.payment_confirmed_at = utc_now()
        order.payment_status = PaymentState.SUCCESS.value
        
        self._record_transaction(payment.id, "capture", payment.amount_cents, PaymentState.SUCCESS.value, response="Wallet balance deduction")
        
        from app.services.checkout_service import CheckoutOrchestrator
        CheckoutOrchestrator(self.db).confirm_consumption(order.id)
        
        return {
            "status": "success",
            "payment_method": "wallet",
            "order_id": order.id,
            "amount_cents": order.total_cents,
            "message": "Payment successful using Lumina wallet balance.",
        }

    def process_webhook_success(self, provider_txt_id: str, raw_payload: str) -> dict:
        """Idempotent webhook handler to confirm online payment."""
        payment = self.db.query(Payment).filter(Payment.provider_id == provider_txt_id).first()
        if not payment:
            raise HTTPException(status_code=404, detail="Payment not found for Txn ID")

        # Idempotency check
        if payment.status == PaymentState.SUCCESS.value:
            return {"status": "success", "message": "Already processed idempotent"}

        payment.status = PaymentStateMachine.transition(payment.status, PaymentState.SUCCESS.value)
        
        # Order transition
        order = payment.order
        order.status = OrderStateMachine.transition(order.status, OrderState.PAID.value)
        order.payment_confirmed_at = utc_now()
        order.payment_status = PaymentState.SUCCESS.value

        self._record_transaction(payment.id, "capture", payment.amount_cents, PaymentState.SUCCESS.value, response=raw_payload)
        
        write_audit_log(
            self.db, actor_id=None, actor_role="system",
            action="payment_webhook_success", target_type="payment", target_id=str(payment.id),
            metadata={"transaction_id": provider_txt_id}
        )
        
        from app.services.events import EventPublisher, EventTypes
        from app.services.checkout_service import CheckoutOrchestrator
        CheckoutOrchestrator(self.db).confirm_consumption(order.id)


        EventPublisher(self.db).publish(EventTypes.PAYMENT_SUCCESS, {
            "order_id": order.id, 
            "transaction_id": provider_txt_id
        })
        
        self.db.commit()
        return {"status": "success", "order_id": order.id}

    def confirm_payment(
        self,
        order: Order,
        payment_method: PaymentMethod,
        transaction_id: Optional[str] = None,
        actor_user_id: Optional[int] = None,
        actor_role: str = "system",
    ) -> dict:
        """Manually confirm a payment (e.g., COD)."""
        payment = self.db.query(Payment).filter(
            Payment.order_id == order.id, 
            Payment.payment_method == payment_method.value
        ).first()

        if not payment:
            # Fallback for dynamic payments if not explicitly created yet
            payment = self._get_or_create_payment(order, payment_method.value, order.total_cents)

        # Idempotency check 
        if payment.status == PaymentState.SUCCESS.value:
            return {"status": "success", "message": "Payment already confirmed."}

        # Transitions
        payment.status = PaymentStateMachine.transition(payment.status, PaymentState.SUCCESS.value)
        if transaction_id:
            payment.provider_id = transaction_id

        order.status = OrderStateMachine.transition(order.status, OrderState.PAID.value)
        order.payment_confirmed_at = utc_now()
        order.payment_status = PaymentState.SUCCESS.value

        self._record_transaction(
            payment.id, "capture", payment.amount_cents, 
            PaymentState.SUCCESS.value, response=f"Manual confirmation by {actor_role}:{actor_user_id}"
        )

        from app.services.events import EventPublisher, EventTypes
        from app.services.checkout_service import CheckoutOrchestrator
        CheckoutOrchestrator(self.db).confirm_consumption(order.id)


        EventPublisher(self.db).publish(EventTypes.PAYMENT_SUCCESS, {
            "order_id": order.id,
            "transaction_id": transaction_id
        })

        write_audit_log(
            self.db, actor_id=actor_user_id, actor_role=actor_role,
            action="manual_payment_confirmation", target_type="payment", target_id=str(payment.id),
            metadata={"transaction_id": transaction_id}
        )

        self.db.commit()
        return {"status": "success", "order_id": order.id, "message": "Payment confirmed successfully."}

    def process_webhook_failure(self, provider_txt_id: str, reason: str) -> dict:
        payment = self.db.query(Payment).filter(Payment.provider_id == provider_txt_id).first()
        if not payment:
            raise HTTPException(status_code=404, detail="Payment not found")

        if payment.status == PaymentState.FAILED.value:
            return {"status": "success", "message": "Already processed idempotent"}

        payment.status = PaymentStateMachine.transition(payment.status, PaymentState.FAILED.value)
        
        order = payment.order
        order.status = OrderStateMachine.transition(order.status, OrderState.CANCELLED.value)
        order.payment_notes = reason
        order.payment_status = PaymentState.FAILED.value

        self._record_transaction(payment.id, "fail", payment.amount_cents, PaymentState.FAILED.value, response=reason)
        
        # NOTE: Inventory reservation release is orchestrated by the Checkout Service or Event Listeners
        
        write_audit_log(
            self.db, actor_id=None, actor_role="system",
            action="payment_webhook_failed", target_type="payment", target_id=str(payment.id),
            metadata={"transaction_id": provider_txt_id, "reason": reason}
        )
        
        from app.services.events import EventPublisher, EventTypes
        from app.services.checkout_service import CheckoutOrchestrator
        CheckoutOrchestrator(self.db).release_inventory(order.id)

        EventPublisher(self.db).publish(EventTypes.PAYMENT_FAILED, {
            "order_id": order.id, 
            "transaction_id": provider_txt_id, 
            "reason": reason
        })
        
        self.db.commit()
        return {"status": "failed", "order_id": order.id}




class JazzCashProvider:
    """Professional JazzCash Integration Provider."""
    
    def __init__(self):
        from app.core.config import settings
        self.merchant_id = "M_ID_MOCK" # settings.jazzcash_merchant_id
        self.password = "PASS_MOCK" # settings.jazzcash_password
        self.salt = "SALT_MOCK" # settings.jazzcash_salt
        self.post_url = "https://sandbox.jazzcash.com.pk/CustomerPortal/transaction/Checkout"

    def generate_payment_request(self, order_id: int, amount_cents: int, description: str) -> dict:
        pp_Amount = str(amount_cents)
        pp_BillReference = f"BILL{order_id}"
        pp_Description = description
        pp_Language = "EN"
        pp_MerchantID = self.merchant_id
        pp_Password = self.password
        pp_TxnCurrency = "PKR"
        pp_TxnDateTime = datetime.now().strftime("%Y%m%d%H%M%S")
        pp_TxnExpiryDateTime = (datetime.now()).strftime("%Y%m%d%H%M%S")
        pp_TxnRefNo = f"T{order_id}X{int(time.time())}"
        pp_Version = "1.1"

        params = {
            "pp_Version": pp_Version,
            "pp_TxnType": "MWALLET",
            "pp_Language": pp_Language,
            "pp_MerchantID": pp_MerchantID,
            "pp_Password": pp_Password,
            "pp_TxnRefNo": pp_TxnRefNo,
            "pp_Amount": pp_Amount,
            "pp_TxnCurrency": pp_TxnCurrency,
            "pp_TxnDateTime": pp_TxnDateTime,
            "pp_BillReference": pp_BillReference,
            "pp_Description": pp_Description,
            "pp_TxnExpiryDateTime": pp_TxnExpiryDateTime,
            "pp_SecureHash": "",
        }

        # Generate Secure Hash
        sorted_params = sorted(params.items())
        hash_str = self.salt + "&" + "&".join([v for k, v in sorted_params if v])
        params["pp_SecureHash"] = hmac.new(self.salt.encode(), hash_str.encode(), hashlib.sha256).hexdigest().upper()
        
        return {"post_url": self.post_url, "params": params}

    def verify_webhook(self, payload: dict) -> bool:
        received_hash = payload.get("pp_SecureHash")
        if not received_hash: return False
        
        # Verify logic would go here, matching Salt + Payload
        return True # Mocked for now

class EasypaisaProvider:
    """Professional Easypaisa Integration Provider."""
    
    def __init__(self):
        self.post_url = "https://easypay.easypaisa.com.pk/easypay/Index.jsf"

    def generate_payment_request(self, order_id: int, amount_cents: int) -> dict:
        params = {
            "amount": str(amount_cents / 100),
            "orderRefNum": f"EP{order_id}X{int(time.time())}",
            "paymentMethod": "MA_PAYMENT_METHOD",
            "postBackURL": "http://localhost:8000/api/v1/webhooks/easypaisa",
        }
        return {"post_url": self.post_url, "params": params}

    def verify_webhook(self, payload: dict) -> bool:
        return True # Mocked for now
