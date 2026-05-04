"""Domain models for Growth, Gamification, and AI-Powered Marketing."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Float,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.utils.datetime import utc_now


class Recommendation(Base):
    """Personalized AI recommendations based on vector similarity and behavioral scoring."""
    __tablename__ = "recommendations"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    clicked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)

    user = relationship("User", back_populates="recommendations")
    product = relationship("Product", back_populates="recommendations")


class LoyaltyPointTransaction(Base):
    """Ledger for customer loyalty rewards members."""
    __tablename__ = "loyalty_transactions"
    __table_args__ = (Index("idx_loyalty_user_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    order_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("orders.id"), nullable=True)
    points: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    user = relationship("User", backref="loyalty_ledger")


class RewardQuest(Base):
    """Gamified quests for engagement."""
    __tablename__ = "reward_quests"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    points_reward: Mapped[int] = mapped_column(Integer, nullable=False)
    requirement_type: Mapped[str] = mapped_column(String(100), nullable=False)
    requirement_value: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class GroupBuySession(Base):
    """Viral group purchase sessions for gamified discounts."""
    __tablename__ = "group_buy_sessions"
    
    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False)
    creator_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    target_participants: Mapped[int] = mapped_column(Integer, default=5)
    discount_percent: Mapped[int] = mapped_column(Integer, default=20)
    status: Mapped[str] = mapped_column(String(50), default="active")
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    
    product = relationship("Product")
    creator = relationship("User", foreign_keys=[creator_id])
    participants = relationship("GroupBuyParticipant", back_populates="session", cascade="all, delete-orphan")


class GroupBuyParticipant(Base):
    """Participants in active group buy viral quests."""
    __tablename__ = "group_buy_participants"
    __table_args__ = (UniqueConstraint("session_id", "user_id", name="uq_group_buy_user"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    session_id: Mapped[int] = mapped_column(Integer, ForeignKey("group_buy_sessions.id"), nullable=False)

    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    referrer_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    order_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("orders.id"), nullable=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    
    session = relationship("GroupBuySession", back_populates="participants")
    user = relationship("User", foreign_keys=[user_id])
    referrer = relationship("User", foreign_keys=[referrer_id])


class AffiliateLink(Base):
    """Affiliate tracking and commission links."""
    __tablename__ = "affiliate_links"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    creator_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    product_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("products.id"), nullable=True)
    commission_percent: Mapped[int] = mapped_column(Integer, default=10)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    creator = relationship("User", back_populates="affiliate_links")
