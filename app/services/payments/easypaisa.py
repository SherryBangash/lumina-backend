import hashlib
import hmac
import logging
import base64
from typing import Dict, Any
from app.core.config import settings

logger = logging.getLogger(__name__)

class EasypaisaProvider:
    """
    Professional Easypaisa Integration (Simulated).
    Implements the redirect-based flow logic.
    """
    
    def __init__(self):
        self.store_id = "12345"
        self.hash_key = "hash_key_123"
        self.post_url = "https://easypay.easypaisa.com.pk/easypay/Index.jsf"

    def generate_payment_request(self, order_id: int, amount_cents: int) -> Dict[str, Any]:
        """Generate the signed request for Easypaisa."""
        amount = f"{amount_cents / 100:.1f}"
        
        params = {
            "amount": amount,
            "orderRefNum": f"ORD{order_id}",
            "paymentMethod": "MA_PAYMENT_METHOD",
            "postBackURL": f"{settings.base_url}/api/v1/webhooks/easypaisa",
            "storeId": self.store_id,
            "timeStamp": "",
            "autoRedirect": "1",
        }
        
        from datetime import datetime
        params["timeStamp"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        # Easypaisa Hash Calculation (Simplified for demo, usually involves multiple steps)
        # Often: hash = AES_Encrypt(params, key)
        # For our "simulated" but "professional" approach, we use HMAC to prove the concept.
        params["auth_token"] = self._calculate_auth_token(params)
        
        return {
            "post_url": self.post_url,
            "params": params
        }

    def _calculate_auth_token(self, params: Dict[str, str]) -> str:
        msg = f"{params['amount']}|{params['orderRefNum']}|{params['storeId']}|{params['timeStamp']}"
        return hmac.new(
            self.hash_key.encode('utf-8'),
            msg.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()

    def verify_webhook(self, data: Dict[str, str]) -> bool:
        """Verify the signature of the incoming webhook."""
        # Easypaisa often sends an encrypted response or a hash.
        # We'll check the auth_token against our own calculation.
        received_token = data.get("auth_token")
        if not received_token:
            return False
        
        expected_token = self._calculate_auth_token(data)
        return hmac.compare_digest(received_token, expected_token)
