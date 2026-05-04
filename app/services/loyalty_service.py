import logging
from sqlalchemy.orm import Session
from app.models import User, Order
from app.services.audit import write_audit_log

logger = logging.getLogger(__name__)

class LoyaltyService:
    """Enterprise Loyalty points and customer rewards engine."""

    POINTS_PER_RS_100 = 1  # 1 point for every 100 PKR spent
    REDEMPTION_RATE = 1.0  # 1 point = 1 PKR discount

    @staticmethod
    def award_points_for_order(db: Session, order: Order):
        """Award points to a customer when an order is completed/delivered."""
        if not order.customer_id:
            return

        user = db.query(User).filter(User.id == order.customer_id).first()
        if not user:
            return

        points_earned = int(order.total_amount / 100) * LoyaltyService.POINTS_PER_RS_100
        
        if points_earned > 0:
            user.loyalty_points += points_earned
            
            write_audit_log(
                db, 
                actor_id=None, 
                actor_role="system",
                action="loyalty_points_awarded",
                target_type="user",
                target_id=str(user.id),
                metadata={"order_id": order.id, "points": points_earned}
            )
            
            logger.info(f"Awarded {points_earned} points to user {user.id} for order {order.id}")
            db.commit()

    @staticmethod
    def redeem_points(db: Session, user_id: int, points: int) -> int:
        """Redeem points for a discount amount (in cents)."""
        user = db.query(User).filter(User.id == user_id).first()
        if not user or user.loyalty_points < points:
            return 0

        discount_amount_cents = int(points * LoyaltyService.REDEMPTION_RATE * 100)
        user.loyalty_points -= points
        
        write_audit_log(
            db, 
            actor_id=user_id, 
            actor_role="customer",
            action="loyalty_points_redeemed",
            target_type="user",
            target_id=str(user.id),
            metadata={"points_redeemed": points, "discount_cents": discount_amount_cents}
        )
        
        db.commit()
        return discount_amount_cents

loyalty_service = LoyaltyService()
