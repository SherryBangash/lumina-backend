"""Affiliate program management and tracking service."""
import logging
import secrets
from typing import List, Optional

from sqlalchemy.orm import Session

from app.models import AffiliateLink, Order, User

logger = logging.getLogger(__name__)


class AffiliateService:
    """Affiliate program engine with commission tracking."""

    def __init__(self, db: Session):
        """Initialize affiliate service."""
        self.db = db
        self.default_commission = 10  # 10% commission

    def create_affiliate_link(
        self,
        creator_id: int,
        product_id: Optional[int] = None,
        commission_percent: Optional[int] = None,
    ) -> Optional[AffiliateLink]:
        """Create affiliate link."""
        try:
            user = self.db.query(User).filter(User.id == creator_id).first()
            if not user:
                return None

            # Generate unique affiliate code
            code = self._generate_unique_code()

            # Set commission
            commission = commission_percent or self.default_commission

            link = AffiliateLink(
                creator_id=creator_id,
                product_id=product_id,
                code=code,
                commission_percent=min(commission, 100),
            )
            self.db.add(link)

            # Generate affiliate ID for user if not exist
            if not user.affiliate_code:
                user.affiliate_code = self._generate_unique_code()

            self.db.commit()
            logger.info("Created affiliate link: %s", code)
            return link

        except Exception as e:
            logger.error("Create affiliate link error: %s", e)
            self.db.rollback()
            return None

    def _generate_unique_code(self) -> str:
        """Generate unique affiliate code."""
        while True:
            code = f"aff_{secrets.token_hex(4)}".upper()
            if not self.db.query(AffiliateLink).filter(
                AffiliateLink.code == code
            ).first():
                return code

    def track_click(self, code: str) -> bool:
        """Track affiliate link click."""
        try:
            link = self.db.query(AffiliateLink).filter(
                AffiliateLink.code == code
            ).first()

            if link:
                link.clicks += 1
                self.db.commit()
                return True
            return False

        except Exception as e:
            logger.error("Track click error: %s", e)
            return False

    def track_conversion(self, code: str, order_id: int) -> bool:
        """Track conversion (purchase) from affiliate link."""
        try:
            link = self.db.query(AffiliateLink).filter(
                AffiliateLink.code == code
            ).first()

            if not link:
                return False

            link.conversions += 1

            # Get order amount and calculate commission
            order = self.db.query(Order).filter(Order.id == order_id).first()
            if order:
                commission_cents = int(order.total_cents * link.commission_percent / 100)
                link.total_commission_cents += commission_cents

                # Update order affiliate link
                order.affiliate_link_id = link.id

            self.db.commit()
            logger.info("Conversion tracked: %s -> $%s", code, commission_cents / 100)
            return True

        except Exception as e:
            logger.error("Track conversion error: %s", e)
            self.db.rollback()
            return False

    def get_affiliate_stats(self, user_id: int) -> Optional[dict]:
        """Get affiliate program stats for user."""
        try:
            links = self.db.query(AffiliateLink).filter(
                AffiliateLink.creator_id == user_id
            ).all()

            total_clicks = sum(l.clicks for l in links)
            total_conversions = sum(l.conversions for l in links)
            total_commission_cents = sum(l.total_commission_cents for l in links)
            conversion_rate = (total_conversions / total_clicks * 100) if total_clicks > 0 else 0

            return {
                "total_links": len(links),
                "total_clicks": total_clicks,
                "total_conversions": total_conversions,
                "conversion_rate_percent": round(conversion_rate, 2),
                "total_commission_cents": total_commission_cents,
                "total_commission_usd": round(total_commission_cents / 100, 2),
                "links": [
                    {
                        "code": l.code,
                        "product_id": l.product_id,
                        "clicks": l.clicks,
                        "conversions": l.conversions,
                        "commission_percent": l.commission_percent,
                        "commission_cents": l.total_commission_cents,
                    }
                    for l in links
                ],
            }

        except Exception as e:
            logger.error("Get stats error: %s", e)
            return None

    def get_affiliate_link(self, code: str) -> Optional[dict]:
        """Get affiliate link details."""
        try:
            link = self.db.query(AffiliateLink).filter(
                AffiliateLink.code == code,
                AffiliateLink.is_active.is_(True),
            ).first()

            if not link:
                return None

            return {
                "code": link.code,
                "creator_id": link.creator_id,
                "product_id": link.product_id,
                "commission_percent": link.commission_percent,
                "clicks": link.clicks,
                "conversions": link.conversions,
                "is_active": link.is_active,
            }

        except Exception as e:
            logger.error("Get link error: %s", e)
            return None

    def list_user_links(self, user_id: int) -> List[dict]:
        """List all affiliate links for user."""
        try:
            links = self.db.query(AffiliateLink).filter(
                AffiliateLink.creator_id == user_id
            ).all()

            return [
                {
                    "id": l.id,
                    "code": l.code,
                    "product_id": l.product_id,
                    "commission_percent": l.commission_percent,
                    "clicks": l.clicks,
                    "conversions": l.conversions,
                    "is_active": l.is_active,
                }
                for l in links
            ]

        except Exception as e:
            logger.error("List links error: %s", e)
            return []

    def deactivate_link(self, link_id: int) -> bool:
        """Deactivate affiliate link."""
        try:
            link = self.db.query(AffiliateLink).filter(
                AffiliateLink.id == link_id
            ).first()

            if link:
                link.is_active = False
                self.db.commit()
                return True
            return False

        except Exception as e:
            logger.error("Deactivate link error: %s", e)
            self.db.rollback()
            return False

    def payout_commissions(self, user_id: int) -> dict:
        """Calculate payout commission (placeholder for payment processing)."""
        try:
            links = self.db.query(AffiliateLink).filter(
                AffiliateLink.creator_id == user_id
            ).all()

            total_commission_cents = sum(l.total_commission_cents for l in links)
            payout_cents = int(total_commission_cents * 0.95)  # 5% platform fee

            return {
                "total_earned_cents": total_commission_cents,
                "payout_cents": payout_cents,
                "platform_fee_cents": total_commission_cents - payout_cents,
                "currency": "USD",
            }

        except Exception as e:
            logger.error("Payout error: %s", e)
            return {}
