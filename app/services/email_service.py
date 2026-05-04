"""Email notification service for order confirmations, shipping, promotions."""
import logging
from typing import List, Optional

from sqlalchemy.orm import Session

from app.models import EmailLog, User
from app.core.config import settings
from app.utils.datetime import utc_now
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

logger = logging.getLogger(__name__)


class EmailService:
    """Email notification sender and tracking."""

    def __init__(self, db: Session, smtp_config: dict = None):
        """Initialize email service."""
        self.db = db
        self.smtp_config = smtp_config or {}
        self.templates = {
            "order_confirmation": self._load_template("order_confirmation"),
            "shipping_update": self._load_template("shipping_update"),
            "order_delivered": self._load_template("order_delivered"),
            "promotional": self._load_template("promotional"),
            "review_request": self._load_template("review_request"),
            "price_drop": self._load_template("price_drop"),
            "back_in_stock": self._load_template("back_in_stock"),
            "vip_welcome": self._load_template("vip_welcome"),
            "win_back_offer": self._load_template("win_back_offer"),
            "seller_new_order": self._load_template("seller_new_order"),
            "payment_failed": self._load_template("payment_failed"),
        }

    def _load_template(self, template_name: str) -> str:
        """Load email template."""
        templates = {
            "order_confirmation": "Thank you for your order! Order ID: {order_id}. Total: ${total}",
            "shipping_update": "Your order is on the way! Tracking: {tracking_id}",
            "order_delivered": "Good news! Your order #{order_id} has been delivered. Enjoy your purchase!",
            "promotional": "Exclusive offer just for you! {offer}",
            "review_request": "Please review your purchase: {product_name}",
            "price_drop": "Price dropped! {product_name} is now ${new_price}",
            "back_in_stock": "{product_name} is back in stock!",
            "vip_welcome": "Congratulations {name}! You've reached VIP status at Lumina. Enjoy exclusive early access and zero service fees.",
            "win_back_offer": "We miss you, {name}! Here is {discount} to use on your next purchase. Come back and see what's new!",
            "seller_new_order": "Hello Seller! You have a NEW ORDER #{order_id}. Total: Rs. {total}. Please prepare for fulfillment.",
            "payment_failed": "Unfortunately, the payment for your order #{order_id} has failed. Reason: {reason}. Please try again.",
        }
        return templates.get(template_name, "")

    def _build_html_template(self, title: str, content: str, cta_text: str = None, cta_url: str = None) -> str:
        """Standard LUMINA rich HTML email wrapper."""
        cta_section = ""
        if cta_text and cta_url:
            cta_section = f"""
            <div style="text-align: center; margin: 30px 0;">
                <a href="{cta_url}" style="background-color: #7C3AED; color: white; padding: 12px 24px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block;">
                    {cta_text}
                </a>
            </div>
            """
            
        return f"""
        <html>
            <body style="font-family: 'Inter', Arial, sans-serif; line-height: 1.6; color: #1F2937; margin: 0; padding: 0; background-color: #F9FAFB;">
                <div style="max-width: 600px; margin: 20px auto; background: white; border: 1px solid #E5E7EB; border-radius: 12px; overflow: hidden; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1);">
                    <div style="background-color: #111827; padding: 24px; text-align: center;">
                        <h1 style="color: white; margin: 0; font-size: 24px; letter-spacing: 1px; text-transform: uppercase;">LUMINA</h1>
                    </div>
                    <div style="padding: 32px;">
                        <h2 style="color: #111827; margin-top: 0;">{title}</h2>
                        <div style="color: #4B5563; font-size: 16px;">
                            {content}
                        </div>
                        {cta_section}
                    </div>
                    <div style="padding: 24px; background-color: #F3F4F6; text-align: center; font-size: 12px; color: #6B7280;">
                        &copy; 2026 Lumina Global Marketplace. All rights reserved.<br>
                        This is a transactional email related to your account activity.
                    </div>
                </div>
            </body>
        </html>
        """

    def send_order_confirmation(self, user_id: int, order_id: int, total_cents: int) -> bool:
        """Send order confirmation email."""
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user or not user.email:
            return False

        # Check notification preference
        if not self._check_preference(user_id, "order_confirmations"):
            return True  # Silently skip if preference disabled

        subject = "Order Confirmation"
        body = self.templates["order_confirmation"].format(
            order_id=order_id,
            total=total_cents / 100,
        )

        return self._send_email(user.email, subject, body, "order_confirmation", user_id, order_id)

    def send_shipping_update(self, user_id: int, order_id: int, tracking_id: str) -> bool:
        """Send shipping update email."""
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user or not user.email:
            return False

        if not self._check_preference(user_id, "shipping_updates"):
            return True

        subject = "Your Order Has Shipped"
        body = self.templates["shipping_update"].format(tracking_id=tracking_id)

        return self._send_email(user.email, subject, body, "shipping_update", user_id, order_id)

    def send_promotional_email(self, user_id: int, offer: str) -> bool:
        """Send promotional/marketing email."""
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user or not user.email:
            return False

        if not self._check_preference(user_id, "promotional_emails"):
            return True

        subject = "Exclusive Offer Just For You"
        body = self.templates["promotional"].format(offer=offer)

        return self._send_email(user.email, subject, body, "promotional", user_id)

    def send_review_request(self, user_id: int, product_id: int, product_name: str) -> bool:
        """Send review request email."""
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user or not user.email:
            return False

        subject = f"Please Review: {product_name}"
        body = self.templates["review_request"].format(product_name=product_name)

        return self._send_email(user.email, subject, body, "review_request", user_id)

    def send_price_drop_alert(self, user_id: int, product_name: str, new_price: float) -> bool:
        """Send price drop alert email."""
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user or not user.email:
            return False

        if not self._check_preference(user_id, "price_drop_alerts"):
            return True

        subject = f"Price Drop: {product_name}"
        body = self.templates["price_drop"].format(
            product_name=product_name,
            new_price=new_price,
        )

        return self._send_email(user.email, subject, body, "price_drop", user_id)

    def send_back_in_stock_alert(self, user_id: int, product_name: str) -> bool:
        """Send back-in-stock alert email."""
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user or not user.email:
            return False

        if not self._check_preference(user_id, "back_in_stock_alerts"):
            return True

        subject = f"Back in Stock: {product_name}"
        body = self.templates["back_in_stock"].format(product_name=product_name)

        return self._send_email(user.email, subject, body, "back_in_stock", user_id)

    def send_seller_order_alert(self, seller_id: int, order_id: int, total_cents: int) -> bool:
        """Notify a seller that a new paid order has arrived."""
        seller = self.db.query(User).filter(User.id == seller_id).first()
        if not seller or not seller.email:
            return False

        subject = f"Action Required: New Order #{order_id} Received"
        body = self.templates["seller_new_order"].format(
            order_id=order_id,
            total=total_cents / 100,
        )

        return self._send_email(seller.email, subject, body, "seller_new_order", seller_id, order_id)

    def send_transactional_email(self, template_name: str, user: User, subject: str, context: dict) -> bool:
        """Generic sender for new transactional templates."""
        if template_name not in self.templates:
            logger.error(f"Template {template_name} not found")
            return False
            
        body = self.templates[template_name].format(**context)
        return self._send_email(user.email, subject, body, template_name, user.id)

    def _send_email(
        self,
        recipient: str,
        subject: str,
        body: str,
        email_type: str,
        user_id: int,
        order_id: Optional[int] = None,
    ) -> bool:
        """Send email and log to database."""
        try:
            # 1. Prepare HTML Content
            html_body = self._build_html_template(
                title=subject,
                content=body,
                cta_url=f"{settings.frontend_url}/orders" if order_id else f"{settings.frontend_url}/profile",
                cta_text="View Order" if order_id else "My Profile"
            )

            # 2. Real Sending Logic
            if settings.email_enabled:
                msg = MIMEMultipart('alternative')
                msg['From'] = f"{settings.smtp_from_name} <{settings.smtp_user}>"
                msg['To'] = recipient
                msg['Subject'] = subject
                msg.attach(MIMEText(html_body, 'html'))
                
                with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
                    server.starttls()
                    server.login(settings.smtp_user, settings.smtp_password)
                    server.sendmail(settings.smtp_user, recipient, msg.as_string())
                
                logger.info("Email sent to %s: %s", recipient, subject)
            else:
                logger.info("[MOCK EMAIL] To: %s | Subject: %s", recipient, subject)

            # 3. Log email
            email_log = EmailLog(
                user_id=user_id,
                email_type=email_type,
                recipient=recipient,
                subject=subject,
                status="sent",
                created_at=utc_now()
            )
            self.db.add(email_log)
            self.db.commit()
            return True

        except Exception as e:
            logger.error("Email send error: %s", e)
            self.db.rollback()
            try:
                email_log = EmailLog(
                    user_id=user_id,
                    email_type=email_type,
                    recipient=recipient,
                    subject=subject,
                    status="failed",
                    error_message=str(e),
                    created_at=utc_now()
                )
                self.db.add(email_log)
                self.db.commit()
            except Exception as log_error:
                self.db.rollback()
                logger.warning("Failed to log email failure: %s", log_error)
            return False

    def _check_preference(self, user_id: int, preference_key: str) -> bool:
        """Check email notification preference."""
        from app.models import UserNotificationPreference

        prefs = self.db.query(UserNotificationPreference).filter(
            UserNotificationPreference.user_id == user_id
        ).first()

        if not prefs:
            # Create default preferences if not exist
            prefs = UserNotificationPreference(user_id=user_id)
            self.db.add(prefs)
            self.db.commit()

        return getattr(prefs, preference_key, True)

    def bulk_send_promotional(self, user_ids: List[int], offer: str) -> int:
        """Send promotional email to multiple users."""
        sent_count = 0
        for user_id in user_ids:
            if self.send_promotional_email(user_id, offer):
                sent_count += 1
        return sent_count

    def get_email_logs(self, user_id: int, limit: int = 20) -> List[dict]:
        """Get email history for user."""
        logs = self.db.query(EmailLog).filter(
            EmailLog.user_id == user_id
        ).order_by(EmailLog.created_at.desc()).limit(limit).all()

        return [
            {
                "type": log.email_type,
                "recipient": log.recipient,
                "subject": log.subject,
                "status": log.status,
                "sent_at": log.created_at.isoformat(),
            }
            for log in logs
        ]
