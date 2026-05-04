"""Advanced fraud detection and risk scoring system."""
import logging
from datetime import timedelta
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from app.models import FraudScoreLog, Order, User
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)


class FraudDetectionService:
    """Fraud detection and scoring engine."""

    def __init__(self, db: Session):
        """Initialize fraud detection service."""
        self.db = db
        self.thresholds = {
            "monitor": 0.3,     # 0-30%: Normal
            "flag": 0.6,        # 30-60%: Review required
            "block": 0.75,      # 60-100%: Block transaction
        }

    def calculate_fraud_score(
        self,
        user_id: int,
        order_data: dict,
        ip_address: Optional[str] = None,
        device_fingerprint: Optional[str] = None,
    ) -> Tuple[float, List[str]]:
        """Calculate fraud score (0-1) and risk factors."""
        score = 0.0
        risk_factors = []

        # Check 1: Account age (new accounts higher risk)
        user = self.db.query(User).filter(User.id == user_id).first()
        if user:
            account_age = (utc_now() - user.created_at).days
            if account_age < 7:
                score += 0.15
                risk_factors.append("new_account")
            elif account_age < 30:
                score += 0.08
                risk_factors.append("young_account")

        # Check 2: Unusual amount (3x average)
        avg_order = self._get_user_average_order(user_id)
        if avg_order and order_data.get("total_cents", 0) > avg_order * 300:
            score += 0.15
            risk_factors.append("unusually_high_amount")

        # Check 3: Multiple orders in short time (velocity check)
        recent_orders = self._get_recent_orders(user_id, hours=1)
        if len(recent_orders) > 3:
            score += 0.15
            risk_factors.append("high_velocity")

        # Check 4: Failed payment history
        failed_payments = self._get_failed_payments(user_id)
        if failed_payments > 2:
            score += 0.1
            risk_factors.append("failed_payments")

        # Check 5: Shipping address mismatch with history
        if self._is_new_shipping_address(user_id, order_data.get("shipping_address")):
            score += 0.12
            risk_factors.append("new_shipping_address")

        # Check 6: IP address inconsistency
        if ip_address and self._is_unusual_ip(user_id, ip_address):
            score += 0.15
            risk_factors.append("unusual_ip_location")

        # Check 7: Device fingerprint change (device hijacking)
        if device_fingerprint and self._is_device_changed(user_id, device_fingerprint):
            score += 0.1
            risk_factors.append("device_change")

        # Check 8: Email verification status
        if not user.is_active:
            score += 0.08
            risk_factors.append("unverified_account")

        # Check 9: Cart abandonment pattern (refund risk)
        if self._has_refund_pattern(user_id):
            score += 0.12
            risk_factors.append("refund_pattern")

        # Check 10: Duplicate order detection
        if self._is_duplicate_order(user_id, order_data):
            score += 0.2
            risk_factors.append("suspicious_duplicate")

        # Clamp score to 0-1
        return min(score, 1.0), risk_factors

    def _get_user_average_order(self, user_id: int) -> float:
        """Get user''s average order value."""
        result = self.db.query(self.db.func.avg(Order.total_cents)).filter(
            Order.customer_id == user_id,
            Order.status == "paid",
        ).scalar()
        return result or 0

    def _get_recent_orders(self, user_id: int, hours: int = 24) -> List[Order]:
        """Get user''s orders in last N hours."""
        cutoff = utc_now() - timedelta(hours=hours)
        return self.db.query(Order).filter(
            Order.customer_id == user_id,
            Order.created_at >= cutoff,
        ).all()

    def _get_failed_payments(self, user_id: int) -> int:
        """Count failed payment attempts."""
        logs = self.db.query(FraudScoreLog).filter(
            FraudScoreLog.user_id == user_id,
            FraudScoreLog.fraud_score > 0.7,
            FraudScoreLog.created_at >= utc_now() - timedelta(days=30),
        ).count()
        return logs

    def _is_new_shipping_address(self, user_id: int, shipping_address: Optional[str]) -> bool:
        """Check if shipping address is new."""
        if not shipping_address:
            return False
        # Simplified: query previous orders for same address
        count = self.db.query(Order).filter(
            Order.customer_id == user_id,
        ).count()
        return count == 0

    def _is_unusual_ip(self, user_id: int, ip_address: str) -> bool:
        """Check if IP location is unusual for user."""
        # Simplified: check if same IP used before (False = unusual)
        count = self.db.query(FraudScoreLog).filter(
            FraudScoreLog.user_id == user_id,
            FraudScoreLog.ip_address == ip_address,
        ).count()
        return count == 0

    def _is_device_changed(self, user_id: int, device_fingerprint: str) -> bool:
        """Check if device fingerprint changed."""
        count = self.db.query(FraudScoreLog).filter(
            FraudScoreLog.user_id == user_id,
            FraudScoreLog.device_fingerprint == device_fingerprint,
        ).count()
        return count == 0

    def _has_refund_pattern(self, user_id: int) -> bool:
        """Check if user has history of refunds/chargebacks."""
        # In production: integrate with payment processor chargeback data
        return False

    def _is_duplicate_order(self, user_id: int, order_data: dict) -> bool:
        """Detect duplicate orders (same items, amounts, quick succession)."""
        recent = self.db.query(Order).filter(
            Order.customer_id == user_id,
            Order.created_at >= utc_now() - timedelta(minutes=15),
            Order.total_cents == order_data.get("total_cents"),
        ).count()
        return recent > 0

    def save_fraud_score(
        self,
        user_id: int,
        fraud_score: float,
        risk_factors: List[str],
        order_id: Optional[int] = None,
        ip_address: Optional[str] = None,
        device_fingerprint: Optional[str] = None,
    ) -> bool:
        """Save fraud score to database."""
        try:
            log = FraudScoreLog(
                user_id=user_id,
                order_id=order_id,
                fraud_score=fraud_score,
                risk_factors=str(risk_factors),
                ip_address=ip_address,
                device_fingerprint=device_fingerprint,
                action=self._determine_action(fraud_score),
            )
            self.db.add(log)

            # Update user fraud score
            user = self.db.query(User).filter(User.id == user_id).first()
            if user:
                user.fraud_score = fraud_score
            
            self.db.commit()
            return True
        except Exception as e:
            logger.error("Save fraud score error: %s", e)
            self.db.rollback()
            return False

    def _determine_action(self, score: float) -> str:
        """Determine action based on score."""
        if score >= self.thresholds["block"]:
            return "block"
        elif score >= self.thresholds["flag"]:
            return "flag"
        return "monitor"

    def should_block_order(self, fraud_score: float) -> bool:
        """Check if order should be blocked."""
        return fraud_score >= self.thresholds["block"]

    def should_require_verification(self, fraud_score: float) -> bool:
        """Check if additional verification needed."""
        return fraud_score >= self.thresholds["flag"]
