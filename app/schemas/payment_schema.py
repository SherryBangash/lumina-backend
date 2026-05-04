"""APPEND TO backend/app/schemas/order.py"""

from enum import Enum
from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, Field


# Add these enums and schemas to order.py:

class PaymentMethodEnum(str, Enum):
    """Supported payment methods."""
    COD = "cod"
    JAZZCASH = "jazzcash"
    EASYPAISA = "easypaisa"


class PaymentStatusEnum(str, Enum):
    """Payment status lifecycle."""
    PENDING = "pending"
    PROCESSING = "processing"
    CONFIRMED = "confirmed"
    FAILED = "failed"
    REFUNDED = "refunded"


class CheckoutRequestWithPayment(BaseModel):
    """Extended checkout request with payment method selection."""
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


class OrderResponseWithPayment(BaseModel):
    """Extended order response with payment details."""
    id: int
    customer_id: Optional[int]
    total_cents: int
    status: str
    payment_method: Optional[PaymentMethodEnum]
    payment_status: Optional[PaymentStatusEnum]
    payment_confirmed_at: Optional[datetime]
    payment_notes: Optional[str]
    contact_email: Optional[str]
    # ... include all other fields from original OrderResponse
    
    model_config = ConfigDict(from_attributes=True)


class ConfirmPaymentRequest(BaseModel):
    """Admin/Seller confirms payment for COD orders."""
    transaction_id: Optional[str] = Field(None, max_length=255)
    notes: Optional[str] = Field(None, max_length=1000)


class PaymentIntentResponseWithMethod(BaseModel):
    """Payment intent response with method-specific details."""
    status: str
    order_id: int
    payment_method: PaymentMethodEnum
    amount_cents: int
    payment_link: Optional[str] = None
    transaction_id: Optional[str] = None
    message: str
