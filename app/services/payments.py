"""Payments service for Stripe integration."""
import logging
from typing import Optional

import stripe

from app.core.config import settings

logger = logging.getLogger(__name__)

# Configure Stripe
stripe.api_key = settings.stripe_secret_key

LOCAL_STRIPE_PLACEHOLDERS = {
    "",
    "sk_test_local",
    "sk_test_local_dev",
    "sk_test_your_stripe_test_key",
    "sk_test_your_stripe_test_key_here",
}


def _use_local_payment_fallback() -> bool:
    secret_key = settings.stripe_secret_key.strip()
    return (
        secret_key in LOCAL_STRIPE_PLACEHOLDERS
        or "your_stripe_test_key" in secret_key
    )


class PaymentsService:
    """Stripe payment handling."""

    @staticmethod
    def create_payment_intent(
        amount_cents: int,
        currency: str = "usd",
        metadata: Optional[dict] = None,
    ) -> Optional[dict]:
        """Create a Stripe PaymentIntent."""
        if _use_local_payment_fallback():
            order_id = (metadata or {}).get("order_id", "local")
            logger.info(
                "Using local payment intent fallback for order %s",
                order_id,
            )
            return {
                "id": f"dev_pi_{order_id}",
                "client_secret": f"dev_secret_{order_id}",
                "status": "requires_confirmation",
                "amount": amount_cents,
            }

        try:
            intent = stripe.PaymentIntent.create(
                amount=amount_cents,
                currency=currency,
                metadata=metadata or {},
            )
            logger.info("Created PaymentIntent: %s", intent.id)
            return {
                "id": intent.id,
                "client_secret": intent.client_secret,
                "status": intent.status,
                "amount": intent.amount,
            }
        except stripe.error.StripeError as e:
            logger.error("Stripe error: %s", e)
            return None

    @staticmethod
    def verify_webhook(payload: bytes, sig_header: str) -> Optional[dict]:
        """Verify and parse Stripe webhook."""
        try:
            event = stripe.Webhook.construct_event(
                payload,
                sig_header,
                settings.stripe_webhook_secret,
            )
            logger.info("Verified webhook: %s", event["type"])
            return event
        except ValueError:
            logger.error("Invalid webhook payload")
            return None
        except stripe.error.SignatureVerificationError:
            logger.error("Invalid webhook signature")
            return None


# Global instance
def get_payments_service() -> PaymentsService:
    """Get payments service."""
    return PaymentsService()
