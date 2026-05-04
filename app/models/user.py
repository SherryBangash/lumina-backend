"""Domain models for Users, Roles, and Authentication."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    BigInteger,
    Float,
    Numeric,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.utils.datetime import utc_now


class User(Base):
    """User model with roles."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    phone_number: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    role: Mapped[str] = mapped_column(String(50), default="customer", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    seller_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    suspended_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    suspension_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    affiliate_code: Mapped[Optional[str]] = mapped_column(String(50), unique=True, nullable=True)
    fraud_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    
    # Growth & Segmentation Enrichment
    last_active_at: Mapped[Optional[datetime]] = mapped_column(DateTime, default=utc_now)
    total_spent_cents: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    customer_segment: Mapped[str] = mapped_column(String(50), default="NEW", nullable=False)
    needs_segmentation: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    balance_cents: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    loyalty_points: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    
    # Compliance & Concurrency (Phase 10/10)
    version_id: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)

    __mapper_args__ = {"version_id_col": version_id}

    # Relationships
    products = relationship("Product", back_populates="seller", foreign_keys="Product.seller_id")
    orders = relationship("Order", back_populates="customer", foreign_keys="Order.customer_id")
    reviews = relationship("Review", back_populates="author", foreign_keys="Review.author_id")
    wishlist_items = relationship("Wishlist", back_populates="user", cascade="all, delete-orphan")
    conversations = relationship("ConversationHistory", back_populates="user", cascade="all, delete-orphan")
    behaviors = relationship("UserBehavior", back_populates="user", cascade="all, delete-orphan")
    email_logs = relationship("EmailLog", back_populates="user")
    affiliate_links = relationship("AffiliateLink", back_populates="creator")
    recommendations = relationship("Recommendation", back_populates="user", cascade="all, delete-orphan")
    addresses = relationship("UserAddress", back_populates="user", cascade="all, delete-orphan")
    notification_preferences = relationship("UserNotificationPreference", back_populates="user", uselist=False)
    roles = relationship("UserRole", back_populates="user", cascade="all, delete-orphan")
    auth_sessions = relationship("AuthSession", back_populates="user", cascade="all, delete-orphan")
    audit_logs = relationship("AuditLog", back_populates="actor")
    password_reset_tokens = relationship(
        "PasswordResetToken",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    notifications = relationship("Notification", back_populates="user", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<User(id={self.id}, email={self.email}, role={self.role})>"

    @property
    def role_names(self) -> list[str]:
        if self.roles:
            return sorted({role.role for role in self.roles})
        return [self.role]

    def has_role(self, role_name: str) -> bool:
        return role_name in self.role_names

    def has_any_role(self, roles: list[str] | set[str] | tuple[str, ...]) -> bool:
        role_set = set(roles)
        return any(role in role_set for role in self.role_names)

    def can_authenticate(self) -> bool:
        return self.is_active and not self.suspended_at

    def get_effective_status(self) -> str:
        if self.suspended_at:
            return "suspended"
        if not self.is_active:
            return "inactive"
        return "active"


class UserRole(Base):
    """Role membership for multi-role access control."""

    __tablename__ = "user_roles"
    __table_args__ = (UniqueConstraint("user_id", "role", name="uq_user_roles_user_id_role"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(50), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    user = relationship("User", back_populates="roles")


class AuthSession(Base):
    """Persistence for active user sessions."""

    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    token_family: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    refresh_token_hash: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    ip_address: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    previous_session_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("auth_sessions.id"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    user = relationship("User", back_populates="auth_sessions")
    previous_session = relationship("AuthSession", remote_side=[id])


class UserAddress(Base):
    """Customer shipping and billing addresses."""

    __tablename__ = "user_addresses"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(100), nullable=False, default="Address")
    recipient_name: Mapped[str] = mapped_column(String(255), nullable=False)
    line1: Mapped[str] = mapped_column(String(255), nullable=False)
    line2: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    postal_code: Mapped[str] = mapped_column(String(20), nullable=False)
    country: Mapped[str] = mapped_column(String(100), default="Pakistan", nullable=False)
    phone_number: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)

    user = relationship("User", back_populates="addresses")


class UserNotificationPreference(Base):
    """Customer-facing notification settings."""

    __tablename__ = "user_notification_preferences"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), unique=True, nullable=False, index=True)
    order_confirmations: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    shipping_updates: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    promotional_emails: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    new_product_alerts: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    price_drop_alerts: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    back_in_stock_alerts: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)

    user = relationship("User", back_populates="notification_preferences")


class PasswordResetToken(Base):
    """Storage for secure password reset workflows."""

    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    user = relationship("User", back_populates="password_reset_tokens")
