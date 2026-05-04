"""Rate limiting configuration for payment endpoints."""
from slowapi import Limiter
from slowapi.util import get_remote_address

# Initialize rate limiter
limiter = Limiter(key_func=get_remote_address)

# Rate limiting rules by endpoint
RATE_LIMITS = {
    "payment_checkout": "5 per minute",              # Prevent rapid order creation
    "payment_confirm": "10 per minute",              # Allow some retries
    "webhook_jazzcash": "30 per minute",             # Webhooks may retry
    "webhook_easypaisa": "30 per minute",            # Webhooks may retry
    "order_list": "20 per minute",                   # Read operations higher
    "order_details": "30 per minute",                # Read operations higher
}
