"""Domain models for Payment Processing and Seller Financials."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    BigInteger,
    Boolean,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.utils.datetime import utc_now


class Payment(Base):
    """Payment orchestration tracking (separate from Order)."""
    __tablename__ = "payments"
    __table_args__ = (Index("idx_payments_order_id", "order_id"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(Integer, ForeignKey("orders.id"), nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(50), nullable=False) 
    status: Mapped[str] = mapped_column(String(50), default="initiated", nullable=False)
    provider_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True) 
    currency: Mapped[str] = mapped_column(String(10), default="PKR", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)

    transactions = relationship("PaymentTransaction", back_populates="payment", cascade="all, delete-orphan")
    order = relationship("Order", back_populates="payment_records")


class PaymentTransaction(Base):
    """Immutable ledger of payment events (captures, refunds, failures)."""
    __tablename__ = "payment_transactions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    payment_id: Mapped[int] = mapped_column(Integer, ForeignKey("payments.id"), nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(50), nullable=False) 
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_response: Mapped[Optional[str]] = mapped_column(Text, nullable=True) 
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    payment = relationship("Payment", back_populates="transactions")


class SellerTransaction(Base):
    """Immutable fiscal ledger for seller earnings and payouts."""
    __tablename__ = "seller_transactions"
    __table_args__ = (
        Index("idx_seller_tx_seller_id", "seller_id"),
        Index("idx_seller_tx_order_item_id", "order_item_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    seller_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    order_item_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("order_items.id"), nullable=True)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False) 
    gross_amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    commission_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(50), nullable=False) 
    status: Mapped[str] = mapped_column(String(50), default="completed", nullable=False)
    reference_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True) 
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    # Relationships
    seller = relationship("User", backref="seller_transactions")
    order_item = relationship("OrderItem")


class Refund(Base):
    """Actual money movement for a return or cancellation."""

    __tablename__ = "refunds"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    payment_id: Mapped[int] = mapped_column(Integer, ForeignKey("payments.id"), nullable=False, index=True)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)  # pending, processing, completed, failed
    reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    
    provider_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)  # Provider's refund ID
    
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)

    payment = relationship("Payment")

