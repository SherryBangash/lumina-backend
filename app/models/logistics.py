"""Domain models for Fulfillment, Shipments, and Inventory Control."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Date,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.utils.datetime import utc_now


class Shipment(Base):
    """Enterprise Shipment model for multi-carrier logistics."""
    __tablename__ = "shipments"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(Integer, ForeignKey("orders.id"), nullable=False)
    carrier: Mapped[str] = mapped_column(String(100), nullable=False)  # TCS, Leopard, BlueEx, etc.
    tracking_number: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    tracking_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="created", nullable=False) # created, picked_up, in_transit, delivered
    shipped_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    # Relationships
    order = relationship("Order", back_populates="shipments")
    items = relationship("ShipmentItem", back_populates="shipment", cascade="all, delete-orphan")
    timeline = relationship("ShipmentTimeline", back_populates="shipment", cascade="all, delete-orphan")


class ShipmentItem(Base):
    """Bridge between shipments and order items for partial fulfillment."""
    __tablename__ = "shipment_items"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    shipment_id: Mapped[int] = mapped_column(Integer, ForeignKey("shipments.id"), nullable=False)
    order_item_id: Mapped[int] = mapped_column(Integer, ForeignKey("order_items.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)

    # Relationships
    shipment = relationship("Shipment", back_populates="items")
    order_item = relationship("OrderItem", back_populates="shipment_items")


class ShipmentTimeline(Base):
    """High-fidelity event log for a specific shipment."""
    __tablename__ = "shipment_timeline"
    __table_args__ = (Index("idx_timeline_shipment_id", "shipment_id"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    shipment_id: Mapped[int] = mapped_column(Integer, ForeignKey("shipments.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(100), nullable=False) # e.g., "Arrived at Hub"
    location: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    message: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    occured_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    shipment = relationship("Shipment", back_populates="timeline")


class InventoryReservation(Base):
    """Temporary stock lock during checkout to prevent overselling."""
    __tablename__ = "inventory_reservations"
    __table_args__ = (
        Index("idx_reservations_product_id", "product_id"),
        Index("idx_reservations_order_id", "order_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False)
    order_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("orders.id"), nullable=True)
    session_id: Mapped[str] = mapped_column(String(255), nullable=False) # Link to user/session
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="reserved", nullable=False) # reserved, consumed, released
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)
    
    product = relationship("Product", back_populates="reservations")
    order = relationship("Order", back_populates="reservations")


class InventoryLedger(Base):
    """Immutable audit trail for every stock movement."""
    __tablename__ = "inventory_ledger"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False)
    change_qty: Mapped[int] = mapped_column(Integer, nullable=False) # Negative for sales, positive for restock
    action_type: Mapped[str] = mapped_column(String(50), nullable=False) # RESERVE, DEDUCT, RESTOCK, CANCEL_RELEASE
    reference_id: Mapped[str] = mapped_column(String(100), nullable=False) # order_id or tx_id
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    # Relationships
    product = relationship("Product", backref="ledger_entries")


class InventoryForecast(Base):
    """ML-based inventory forecasting and demand prediction."""

    __tablename__ = "inventory_forecasts"
    __table_args__ = (Index("idx_inventory_forecasts_product_id", "product_id"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False)
    forecast_days: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_demand: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    predicted_stock_out_date: Mapped[Optional[datetime]] = mapped_column(Date, nullable=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    recommended_stock: Mapped[int] = mapped_column(Integer, nullable=False)
    alert_low_stock: Mapped[bool] = mapped_column(Boolean, default=False)
    alert_overstock: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)
