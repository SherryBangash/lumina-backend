"""Growth and rewards endpoints for seller insights and customer loyalty."""

import logging
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, status, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.dependencies import CurrentSeller, CurrentUser
from app.db.session import get_db
from app.services.growth_service import GrowthService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/growth", tags=["Growth & Intelligence"])


def _profile_completion_progress(user) -> tuple[int, int]:
    fields = [user.full_name, user.phone_number]
    completed = sum(1 for value in fields if value)
    total = len(fields) or 1
    return completed, total


def _quest_progress(db: Session, user, quest) -> tuple[int, int]:
    from app.models import Order, Review

    quest_name = (quest.title or "").lower()
    quest_type = (quest.requirement_type or "").upper()

    if "REVIEW" in quest_type or "curator" in quest_name:
        total = quest.requirement_value or 3
        progress = (
            db.query(func.count(Review.id))
            .filter(Review.author_id == user.id)
            .scalar()
            or 0
        )
        return min(progress, total), total

    if "ORDER" in quest_type or "adopter" in quest_name:
        total = quest.requirement_value or 5
        progress = (
            db.query(func.count(Order.id))
            .filter(
                Order.customer_id == user.id,
                Order.status.in_(["paid", "shipped", "delivered"]),
            )
            .scalar()
            or 0
        )
        return min(progress, total), total

    if "PROFILE" in quest_type or "profile" in quest_name:
        progress, default_total = _profile_completion_progress(user)
        total = quest.requirement_value or default_total
        return min(progress, total), total

    total = quest.requirement_value or 1
    return 0, total


@router.get("/loyalty", status_code=status.HTTP_200_OK)
def get_loyalty_status(current_user: CurrentUser) -> Dict[str, Any]:
    """Return the authenticated user's loyalty balance and segment."""
    return {
        "loyalty_points": current_user.loyalty_points,
        "customer_segment": current_user.customer_segment,
    }


@router.get("/quests", status_code=status.HTTP_200_OK)
def get_reward_quests(
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """Return active reward quests for the authenticated user."""
    from app.models import RewardQuest

    quests = (
        db.query(RewardQuest)
        .filter(RewardQuest.is_active.is_(True))
        .order_by(RewardQuest.created_at.desc(), RewardQuest.id.desc())
        .all()
    )

    serialized: list[dict[str, Any]] = []
    for quest in quests:
        progress, total = _quest_progress(db, current_user, quest)
        serialized.append(
            {
                "id": quest.id,
                "title": quest.title,
                "desc": quest.description,
                "points": quest.points_reward,
                "progress": progress,
                "total": total,
            }
        )
    return serialized


@router.get("/opportunities", status_code=status.HTTP_200_OK)
def get_growth_opportunities(
    seller: CurrentSeller,
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """Get AI-driven growth opportunities for the seller's storefront."""
    growth_svc = GrowthService(db)
    return growth_svc.get_growth_opportunities_for_seller(seller.id)


@router.get("/user-segments", status_code=status.HTTP_200_OK)
def get_user_segment_stats(
    seller: CurrentSeller,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Provide a breakdown of the seller's customer base segments."""
    from app.models import Order, OrderItem, User

    stats = (
        db.query(User.customer_segment, func.count(func.distinct(User.id)))
        .join(Order, User.id == Order.customer_id)
        .join(OrderItem, Order.id == OrderItem.order_id)
        .filter(OrderItem.seller_id == seller.id)
        .group_by(User.customer_segment)
        .all()
    )

    return {segment: count for segment, count in stats}



@router.post("/refresh-all", status_code=status.HTTP_202_ACCEPTED)
def trigger_segmentation_refresh(
    seller: CurrentSeller,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Manually trigger a batch segmentation refresh."""
    growth_svc = GrowthService(db)
    count = growth_svc.run_batch_segmentation(limit=100)
    return {"status": "success", "processed_users": count}


@router.post("/redeem", status_code=status.HTTP_200_OK)
def redeem_loyalty_points(
    payload: Dict[str, Any],
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Redeem loyalty points for store credit or coupons."""
    points_to_redeem = payload.get("points", 0)
    if points_to_redeem <= 0:
        raise HTTPException(status_code=400, detail="Invalid points amount")
    
    if current_user.loyalty_points < points_to_redeem:
        raise HTTPException(status_code=400, detail="Insufficient loyalty points")

    # Simple logic: 100 points = Rs. 10 balance
    credit_amount_cents = (points_to_redeem // 100) * 1000 # 100 points = 1000 cents (Rs 10)
    
    if credit_amount_cents <= 0:
        raise HTTPException(status_code=400, detail="Minimum 100 points required for redemption")

    try:
        from app.models import LoyaltyPointTransaction
        
        # Deduct points
        current_user.loyalty_points -= points_to_redeem
        # Add balance
        current_user.balance_cents += credit_amount_cents
        
        # Record transaction
        tx = LoyaltyPointTransaction(
            user_id=current_user.id,
            points=-points_to_redeem,
            reason=f"Redeemed for Rs. {credit_amount_cents/100} credit"
        )
        db.add(tx)
        db.commit()
        
        return {
            "success": True,
            "message": f"Successfully redeemed {points_to_redeem} points for Rs. {credit_amount_cents/100} store credit.",
            "remaining_points": current_user.loyalty_points,
            "new_balance_cents": current_user.balance_cents
        }
    except Exception as e:
        db.rollback()
        logger.error("Redemption error: %s", e)
        raise HTTPException(status_code=500, detail="Redemption failed")

@router.post("/group-buy/create", status_code=status.HTTP_201_CREATED)
def create_group_buy(
    payload: Dict[str, Any],
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Start a new viral group-buy session."""
    from app.services.group_buy_service import GroupBuyService
    
    product_id = payload.get("product_id")
    target = payload.get("target_participants", 5)
    discount = payload.get("discount_percent", 20)
    
    if not product_id:
        raise HTTPException(status_code=400, detail="Product ID is required")
        
    svc = GroupBuyService(db)
    session = svc.create_session(product_id, current_user.id, target, discount)
    
    return {
        "success": True,
        "session_id": session.id,
        "share_link": f"/products/{product_id}?group_buy={session.id}&ref={current_user.id}"
    }

@router.post("/group-buy/join", status_code=status.HTTP_200_OK)
def join_group_buy(
    payload: Dict[str, Any],
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Join an active group-buy session with referral tracking."""
    from app.services.group_buy_service import GroupBuyService
    
    session_id = payload.get("session_id")
    referrer_id = payload.get("referrer_id")
    
    if not session_id:
        raise HTTPException(status_code=400, detail="Session ID is required")
        
    svc = GroupBuyService(db)
    success = svc.join_session(session_id, current_user.id, referrer_id)
    
    if not success:
        raise HTTPException(status_code=400, detail="Could not join session. It may be expired or full.")
        
    return {"success": True, "message": "Joined group-buy session successfully!"}
