import hashlib
import hmac
import logging
from typing import Dict, Any
from app.core.config import settings

logger = logging.getLogger(__name__)

class JazzCashProvider:
    """
    Professional JazzCash Integration (Simulated).
    Implements the HMAC-SHA256 signature algorithm.
    """
    
    def __init__(self):
        self.merchant_id = "MC12345" # settings.jazzcash_merchant_id
        self.password = "pass123"    # settings.jazzcash_password
        self.salt = "salt123"        # settings.jazzcash_salt
        self.post_url = "https://sandbox.jazzcash.com.pk/CustomerPortal/transactionmanagement/merchantform"

    def generate_payment_request(self, order_id: int, amount_cents: int, description: str) -> Dict[str, Any]:
        """Generate the signed request for the frontend to post to JazzCash."""
        params = {
            "pp_Version": "1.1",
            "pp_TxnType": "MWALLET",
            "pp_Language": "EN",
            "pp_MerchantID": self.merchant_id,
            "pp_SubMerchantID": "",
            "pp_Password": self.password,
            "pp_BankID": "TBANK",
            "pp_ProductID": "RETAIL",
            "pp_TxnRefNo": f"T{order_id}X{int(hashlib.md5(str(order_id).encode()).hexdigest()[:5], 16)}",
            "pp_Amount": str(amount_cents),
            "pp_TxnCurrency": "PKR",
            "pp_TxnDateTime": hmac.new(b"date", b"now", hashlib.sha256).hexdigest()[:14], # Placeholder
            "pp_BillReference": f"BILL{order_id}",
            "pp_Description": description[:100],
            "pp_TxnExpiryDateTime": "",
            "pp_ReturnURL": f"{settings.base_url}/api/v1/webhooks/jazzcash",
            "pp_SecureHash": "",
            "ppmpf_1": "custom_data",
        }
        
        # In a real implementation, pp_TxnDateTime would be YYYYMMDDHHMMSS
        from datetime import datetime
        params["pp_TxnDateTime"] = datetime.now().strftime("%Y%m%d%H%M%S")
        
        # Calculate Secure Hash
        params["pp_SecureHash"] = self._calculate_hash(params)
        
        return {
            "post_url": self.post_url,
            "params": params
        }

    def _calculate_hash(self, params: Dict[str, str]) -> str:
        """Alphabetic sort and HMAC-SHA256."""
        sorted_keys = sorted(params.keys())
        msg = self.salt
        for key in sorted_keys:
            if params[key] != "" and key != "pp_SecureHash":
                msg += "&" + params[key]
        
        return hmac.new(
            self.salt.encode('utf-8'), 
            msg.encode('utf-8'), 
            hashlib.sha256
        ).hexdigest().upper()

    def verify_webhook(self, data: Dict[str, str]) -> bool:
        """Verify the signature of the incoming webhook."""
        received_hash = data.get("pp_SecureHash")
        if not received_hash:
            return False
        
        expected_hash = self._calculate_hash(data)
        return hmac.compare_digest(received_hash, expected_hash)
