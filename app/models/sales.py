"""Domain models for Sales, Orders, and Checkout processes."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    BigInteger,
    Numeric,
    Index,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.utils.datetime import utc_now


class Order(Base):
    """Core sales transaction."""

    __tablename__ = "orders"
    __table_args__ = (
        Index("idx_orders_customer_status", "customer_id", "status"),
        Index("idx_orders_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    customer_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False, index=True)  # pending, paid, processing, shipped, delivered, cancelled
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    
    @property
    def total_cents(self) -> int:
        """Compatibility property for legacy cents-based schemas."""
        return int(float(self.total_amount or 0) * 100)
    currency: Mapped[str] = mapped_column(String(10), default="PKR", nullable=False)
    
    # Shipping Snapshot
    shipping_first_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    shipping_last_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    shipping_address: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    shipping_address_line2: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    shipping_city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    shipping_state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    shipping_postal_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    shipping_country: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    shipping_phone_number: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    shipping_method: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    
    contact_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    stripe_payment_intent_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    
    payment_method: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    payment_status: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    payment_confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    payment_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    is_gift: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    gift_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    guest_tracking_token_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    guest_tracking_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)

    # Compliance & Concurrency (Phase 10/10)
    version_id: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    __mapper_args__ = {"version_id_col": version_id}

    # Relationships
    customer = relationship("User", back_populates="orders")
    order_items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan", lazy="selectin")
    payment_records = relationship("Payment", back_populates="order")
    reservations = relationship("InventoryReservation", back_populates="order")
    shipments = relationship("Shipment", back_populates="order", cascade="all, delete-orphan")
    returns = relationship("OrderReturn", back_populates="order", cascade="all, delete-orphan")
    status_logs = relationship("OrderStatusLog", back_populates="order", cascade="all, delete-orphan", order_by="OrderStatusLog.timestamp")

    def __repr__(self) -> str:
        return f"<Order(id={self.id}, customer_id={self.customer_id}, status={self.status})>"

    def can_be_cancelled(self) -> bool:
        """Business rule: Orders can only be cancelled if they are pending or processing."""
        return self.status in ("pending", "processing")
    
    def total_discounted_amount(self) -> float:
        return self.total_amount


class OrderItem(Base):
    """Line items for an order."""

    __tablename__ = "order_items"
    __table_args__ = (
        Index("idx_order_items_seller_status", "seller_id", "status"),
        Index("idx_order_items_order_product", "order_id", "product_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(Integer, ForeignKey("orders.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    seller_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    shipped_quantity: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    delivered_quantity: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    cancelled_quantity: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    unit_price: Mapped[Optional[float]] = mapped_column(Numeric(12, 2), nullable=True)
    
    @property
    def unit_price_cents(self) -> int:
        """Compatibility property for legacy cents-based schemas."""
        return int(float(self.unit_price or 0) * 100)
    
    # Snapshotting (Enterprise best practice)
    product_name_snapshot: Mapped[str] = mapped_column(String(255), nullable=False)
    product_image_url_snapshot: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    
    # State Machine & Logistics linkage
    status: Mapped[str] = mapped_column(String(50), server_default="pending", nullable=False, index=True)
    fulfillment_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    
    tracking_number: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    tracking_carrier: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    tracking_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    
    accepted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    packed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    shipped_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, server_default=func.now())
    
    # Concurrency
    version_id: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    __mapper_args__ = {"version_id_col": version_id}

    order = relationship("Order", back_populates="order_items")
    product = relationship("Product", back_populates="order_items")
    shipment_items = relationship("ShipmentItem", back_populates="order_item")
    return_items = relationship("OrderReturnItem", back_populates="order_item")


class OrderStatusLog(Base):
    """Tracking logs for order status changes."""

    __tablename__ = "order_status_logs"
    __table_args__ = (
        Index("idx_order_status_logs_order", "order_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(Integer, ForeignKey("orders.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    order = relationship("Order", back_populates="status_logs")


class Wishlist(Base):
    """Customer wishlist storage."""

    __tablename__ = "wishlist"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    user = relationship("User", back_populates="wishlist_items")
    product = relationship("Product", back_populates="wishlist_entries")


class OrderReturn(Base):
    """Customer-initiated return request."""

    __tablename__ = "order_returns"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(Integer, ForeignKey("orders.id"), nullable=False, index=True)
    customer_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False, index=True)  # pending, approved, rejected, received, completed
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)

    order = relationship("Order", back_populates="returns")
    items = relationship("OrderReturnItem", back_populates="order_return", cascade="all, delete-orphan")


class OrderReturnItem(Base):
    """Specific items within a return request."""

    __tablename__ = "order_return_items"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    order_return_id: Mapped[int] = mapped_column(Integer, ForeignKey("order_returns.id"), nullable=False, index=True)
    order_item_id: Mapped[int] = mapped_column(Integer, ForeignKey("order_items.id"), nullable=False, index=True)
    
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    
    order_return = relationship("OrderReturn", back_populates="items")
    order_item = relationship("OrderItem", back_populates="return_items")
