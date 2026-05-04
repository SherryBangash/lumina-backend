"""Order-related Pydantic schemas."""
from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class OrderStateEnum(str, Enum):
    """Order lifecycle states."""
    DRAFT = "draft"
    RESERVED = "reserved"
    PENDING_PAYMENT = "pending_payment"
    PAID = "paid"
    CONFIRMED = "confirmed"
    PACKED = "packed"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


class PaymentMethodEnum(str, Enum):
    """Supported payment methods."""
    COD = "cod"
    JAZZCASH = "jazzcash"
    EASYPAISA = "easypaisa"
    WALLET = "wallet"


class PaymentStatusEnum(str, Enum):
    """Payment status lifecycle."""
    PENDING = "pending"
    PROCESSING = "processing"
    SUCCESS = "success"
    FAILED = "failed"
    REFUNDED = "refunded"


class OrderItemCreate(BaseModel):
    """Order item for checkout."""

    product_id: int
    quantity: int = Field(..., ge=1)


class CheckoutRequest(BaseModel):
    """Checkout request."""

    items: List[OrderItemCreate] = Field(..., min_length=1)
    payment_method: PaymentMethodEnum = Field(default=PaymentMethodEnum.COD)
    contact_email: Optional[str] = Field(default=None, min_length=3, max_length=255)
    shipping_first_name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    shipping_last_name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    shipping_address: Optional[str] = Field(default=None, min_length=3, max_length=255)
    shipping_address_line2: Optional[str] = Field(default=None, min_length=1, max_length=255)
    shipping_city: Optional[str] = Field(default=None, min_length=1, max_length=100)
    shipping_state: Optional[str] = Field(default=None, min_length=1, max_length=100)
    shipping_postal_code: Optional[str] = Field(default=None, min_length=2, max_length=20)
    shipping_country: Optional[str] = Field(default=None, min_length=2, max_length=100)
    shipping_phone_number: Optional[str] = Field(default=None, min_length=3, max_length=30)
    shipping_method: Optional[str] = Field(default="standard", min_length=3, max_length=50)
    idempotency_key: Optional[str] = Field(default=None, max_length=255)


class GuestOrderLookupRequest(BaseModel):
    """Public-safe guest order tracking request."""

    order_id: int
    contact_email: str = Field(..., min_length=3, max_length=255)
    tracking_token: str = Field(..., min_length=20, max_length=255)


class OrderItemResponse(BaseModel):
    """Order item response."""

    id: int
    order_id: int
    product_id: int
    seller_id: int
    product_name_snapshot: str
    product_image_url_snapshot: Optional[str] = None
    quantity: int
    shipped_quantity: int
    delivered_quantity: int
    cancelled_quantity: int
    unit_price_cents: int
    status: str
    fulfillment_notes: Optional[str] = None
    tracking_number: Optional[str] = None
    tracking_carrier: Optional[str] = None
    tracking_url: Optional[str] = None
    accepted_at: Optional[datetime] = None
    packed_at: Optional[datetime] = None
    shipped_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrderResponse(BaseModel):
    """Order response."""

    id: int
    customer_id: Optional[int]
    total_cents: int
    status: OrderStateEnum
    payment_method: Optional[PaymentMethodEnum]
    payment_status: Optional[PaymentStatusEnum]
    payment_confirmed_at: Optional[datetime]
    payment_notes: Optional[str] = None
    idempotency_key: Optional[str] = None
    stripe_payment_intent_id: Optional[str] = None
    contact_email: Optional[str] = None
    shipping_first_name: Optional[str] = None
    shipping_last_name: Optional[str] = None
    shipping_address: Optional[str] = None
    shipping_address_line2: Optional[str] = None
    shipping_city: Optional[str] = None
    shipping_state: Optional[str] = None
    shipping_postal_code: Optional[str] = None
    shipping_country: Optional[str] = None
    shipping_phone_number: Optional[str] = None
    shipping_method: Optional[str] = None
    guest_tracking_expires_at: Optional[datetime] = None
    order_items: List[OrderItemResponse]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrderStatusUpdate(BaseModel):
    """Admin order status update request."""

    status: OrderStateEnum


class OrderItemStatusUpdate(BaseModel):
    """Seller or admin fulfillment status update."""

    status: str = Field(
        pattern="^(pending|confirmed|packed|shipped|partially_shipped|delivered|cancelled|partially_cancelled|refunded)$"
    )
    fulfillment_notes: Optional[str] = Field(default=None, max_length=1000)
    tracking_number: Optional[str] = Field(default=None, max_length=100)
    tracking_carrier: Optional[str] = Field(default=None, max_length=100)
    tracking_url: Optional[str] = Field(default=None, max_length=500)
    quantity: Optional[int] = Field(default=None, ge=1)


class ConfirmPaymentRequest(BaseModel):
    """Admin/Seller confirms payment for COD orders."""
    transaction_id: Optional[str] = Field(None, max_length=255)
    notes: Optional[str] = Field(None, max_length=1000)


class PaymentIntentResponse(BaseModel):
    """PaymentIntent response with method-specific details."""
    status: str
    order_id: int
    payment_method: PaymentMethodEnum
    amount_cents: int
    client_secret: Optional[str] = None
    payment_link: Optional[str] = None
    transaction_id: Optional[str] = None
    message: str
    tracking_token: Optional[str] = None

class OrderReturnItemResponse(BaseModel):
    id: int
    order_item_id: int
    quantity: int
    status: str
    model_config = ConfigDict(from_attributes=True)

class OrderReturnResponse(BaseModel):
    id: int
    order_id: int
    customer_id: int
    status: str
    reason: str
    items: List[OrderReturnItemResponse]
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)
