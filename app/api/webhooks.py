"""Enterprise webhook handlers."""
import logging
import hmac
import hashlib
from typing import Any, Dict

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.services.payment_methods import MultiPaymentService, JazzCashProvider, EasypaisaProvider

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/webhooks", tags=["Webhooks"])




@router.post("/jazzcash", status_code=status.HTTP_200_OK)
async def jazzcash_webhook(
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
) -> dict:
    """Professional JazzCash webhook handler."""
    provider = JazzCashProvider()
    if not provider.verify_webhook(payload):
        raise HTTPException(status_code=401, detail="Invalid JazzCash signature")

    payment_service = MultiPaymentService(db)
    txn_id = payload.get("pp_TxnRefNo")
    response_code = payload.get("pp_ResponseCode")
    msg = payload.get("pp_ResponseMessage", "")

    try:
        if response_code == "000": # Success
            payment_service.process_webhook_success(txn_id, str(payload))
        else: # Failure
            payment_service.process_webhook_failure(txn_id, msg)
        
        return {"success": True}
    except Exception as e:
        logger.error("JazzCash Webhook error: %s", e)
        raise HTTPException(status_code=500, detail="Webhook processing failed")


@router.post("/easypaisa", status_code=status.HTTP_200_OK)
async def easypaisa_webhook(
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
) -> dict:
    """Professional Easypaisa webhook handler."""
    provider = EasypaisaProvider()
    if not provider.verify_webhook(payload):
        raise HTTPException(status_code=401, detail="Invalid Easypaisa signature")

    payment_service = MultiPaymentService(db)
    txn_id = payload.get("orderRefNum") # Match the provider's ref key
    status_code = payload.get("transactionStatus") 

    try:
        if status_code == "SUCCESS":
            payment_service.process_webhook_success(txn_id, str(payload))
        else:
            msg = payload.get("message", "Failed")
            payment_service.process_webhook_failure(txn_id, msg)
                
        return {"success": True}
    except Exception as e:
        logger.error("Easypaisa Webhook error: %s", e)
        raise HTTPException(status_code=500, detail="Webhook processing failed")


def _verify_signature(payload: Dict[str, Any], signature: str, secret: str | None) -> bool:
    """Verify webhook payload signature with shared HMAC secret."""
    if not secret:
        logger.error("Webhook secret not configured")
        return False

    sorted_payload = sorted(payload.items())
    payload_str = "".join([f"{k}={v}" for k, v in sorted_payload])
    computed = hmac.new(secret.encode(), payload_str.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, signature)
