import hmac
import hashlib
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import Order
from app.services.payment_methods import MultiPaymentService, PaymentMethod
from app.core.config import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks-payment"])


@router.post("/jazzcash/confirm", status_code=status.HTTP_200_OK)
async def jazzcash_payment_confirm(
    payload: dict,
    signature: str | None = Header(default=None, alias="X-JazzCash-Signature"),
    db: Session = Depends(get_db),
):
    """
    JazzCash payment confirmation webhook.
    
    Called by JazzCash API when payment is completed.
    Verifies signature and marks order as paid.
    """
    try:
        if not signature:
            raise HTTPException(status_code=401, detail="Missing signature")
        if not _verify_jazzcash_signature(payload, signature):
            raise HTTPException(status_code=401, detail="Invalid signature")
        
        transaction_id = payload.get("transaction_id")
        order_id = _extract_order_id_from_txn(transaction_id)
        status_code = payload.get("status")
        
        if not order_id:
            raise HTTPException(status_code=400, detail="Invalid transaction ID")
        
        order = db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise HTTPException(status_code=404, detail="Order not found")
        
        if status_code == "success":
            # Confirm payment
            payment_service = MultiPaymentService(db)
            payment_service.confirm_payment(
                order=order,
                payment_method=PaymentMethod.JAZZCASH,
                transaction_id=transaction_id,
                actor_role="system",
            )
            
            logger.info("JazzCash payment confirmed for order %s", order_id)
            return {"status": "success", "order_id": order_id}
        
        elif status_code == "failed":
            # Mark payment as failed
            payment_service = MultiPaymentService(db)
            payment_service.process_webhook_failure(
                provider_txt_id=transaction_id,
                reason=f"JazzCash payment failed: {payload.get('error_message', 'Unknown error')}",
            )
            
            logger.warning("JazzCash payment failed for order %s", order_id)
            return {"status": "failed", "order_id": order_id}
        
        else:
            return {"status": "pending", "order_id": order_id}
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("JazzCash webhook error: %s", e)
        raise HTTPException(status_code=500, detail="Webhook processing failed")


@router.post("/easypaisa/confirm", status_code=status.HTTP_200_OK)
async def easypaisa_payment_confirm(
    payload: dict,
    signature: str | None = Header(default=None, alias="X-Easypaisa-Signature"),
    db: Session = Depends(get_db),
):
    """
    Easypaisa payment confirmation webhook.
    
    Called by Easypaisa API when payment is completed.
    Verifies signature and marks order as paid.
    """
    try:
        if not signature:
            raise HTTPException(status_code=401, detail="Missing signature")
        if not _verify_easypaisa_signature(payload, signature):
            raise HTTPException(status_code=401, detail="Invalid signature")
        
        transaction_id = payload.get("transaction_id")
        order_id = _extract_order_id_from_txn(transaction_id)
        status_code = payload.get("status")
        
        if not order_id:
            raise HTTPException(status_code=400, detail="Invalid transaction ID")
        
        order = db.query(Order).filter(Order.id == order_id).first()
        if not order:
            raise HTTPException(status_code=404, detail="Order not found")
        
        if status_code == "success":
            # Confirm payment
            payment_service = MultiPaymentService(db)
            payment_service.confirm_payment(
                order=order,
                payment_method=PaymentMethod.EASYPAISA,
                transaction_id=transaction_id,
                actor_role="system",
            )
            
            logger.info("Easypaisa payment confirmed for order %s", order_id)
            return {"status": "success", "order_id": order_id}
        
        elif status_code == "failed":
            # Mark payment as failed
            payment_service = MultiPaymentService(db)
            payment_service.process_webhook_failure(
                provider_txt_id=transaction_id,
                reason=f"Easypaisa payment failed: {payload.get('error_message', 'Unknown error')}",
            )
            
            logger.warning("Easypaisa payment failed for order %s", order_id)
            return {"status": "failed", "order_id": order_id}
        
        else:
            return {"status": "pending", "order_id": order_id}
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Easypaisa webhook error: %s", e)
        raise HTTPException(status_code=500, detail="Webhook processing failed")


def _extract_order_id_from_txn(transaction_id: str) -> int | None:
    """
    Extract order ID from transaction ID.
    
    Format: JAZZ_{order_id}_{timestamp} or EASY_{order_id}_{timestamp}
    """
    if not transaction_id:
        return None
    
    try:
        parts = transaction_id.split("_")
        if len(parts) >= 2:
            return int(parts[1])
    except (ValueError, IndexError):
        pass
    
    return None


def _verify_jazzcash_signature(payload: dict, signature: str) -> bool:
    """
    Verify JazzCash webhook signature using HMAC-SHA256 and production secret.
    """
    hmac_key = settings.jazzcash_webhook_secret
    if not hmac_key:
        logger.error("JazzCash webhook secret is not configured.")
        return False
        
    # Standard implementation: sort payload keys, concat, and HMAC
    sorted_payload = sorted(payload.items())
    payload_str = "".join([f"{k}={v}" for k, v in sorted_payload])
    
    computed_signature = hmac.new(
        hmac_key.encode(),
        payload_str.encode(),
        hashlib.sha256
    ).hexdigest()
    
    return hmac.compare_digest(computed_signature, signature)


def _verify_easypaisa_signature(payload: dict, signature: str) -> bool:
    """
    Verify Easypaisa webhook signature using HMAC-SHA256 and production secret.
    """
    hmac_key = settings.easypaisa_webhook_secret
    if not hmac_key:
        logger.error("Easypaisa webhook secret is not configured.")
        return False
        
    sorted_payload = sorted(payload.items())
    payload_str = "".join([f"{k}={v}" for k, v in sorted_payload])
    
    computed_signature = hmac.new(
        hmac_key.encode(),
        payload_str.encode(),
        hashlib.sha256
    ).hexdigest()
    
    return hmac.compare_digest(computed_signature, signature)
