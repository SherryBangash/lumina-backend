"""User-related Pydantic schemas."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreate(BaseModel):
    """User creation request."""

    email: EmailStr
    password: str = Field(..., min_length=8, description="Minimum 8 characters")
    full_name: str = Field(..., min_length=1)
    role: str = Field(default="customer", pattern="^(admin|seller|customer)$")


class UserLogin(BaseModel):
    """User login request."""

    email: EmailStr
    password: str


class UserResponse(BaseModel):
    """User response (safe to send to client)."""

    id: int
    email: str
    full_name: Optional[str] = None
    phone_number: Optional[str] = None
    role: str
    roles: list[str] = Field(default_factory=list)
    is_active: bool
    seller_status: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserProfileUpdate(BaseModel):
    """Profile update request for the current user."""

    full_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    phone_number: Optional[str] = Field(default=None, min_length=7, max_length=30)


class UserAddressBase(BaseModel):
    """Shared address book fields."""

    label: str = Field(default="Address", min_length=1, max_length=100)
    recipient_name: str = Field(..., min_length=1, max_length=255)
    line1: str = Field(..., min_length=3, max_length=255)
    line2: Optional[str] = Field(default=None, max_length=255)
    city: str = Field(..., min_length=1, max_length=100)
    state: str = Field(..., min_length=1, max_length=100)
    postal_code: str = Field(..., min_length=2, max_length=20)
    country: str = Field(..., min_length=2, max_length=100)
    phone_number: Optional[str] = Field(default=None, min_length=7, max_length=30)
    is_default: bool = False


class UserAddressCreate(UserAddressBase):
    """Create a new saved address."""


class UserAddressUpdate(BaseModel):
    """Update a saved address."""

    label: Optional[str] = Field(default=None, min_length=1, max_length=100)
    recipient_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    line1: Optional[str] = Field(default=None, min_length=3, max_length=255)
    line2: Optional[str] = Field(default=None, max_length=255)
    city: Optional[str] = Field(default=None, min_length=1, max_length=100)
    state: Optional[str] = Field(default=None, min_length=1, max_length=100)
    postal_code: Optional[str] = Field(default=None, min_length=2, max_length=20)
    country: Optional[str] = Field(default=None, min_length=2, max_length=100)
    phone_number: Optional[str] = Field(default=None, min_length=7, max_length=30)
    is_default: Optional[bool] = None


class UserAddressResponse(UserAddressBase):
    """Saved address response."""

    id: int
    user_id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class NotificationPreferencesBase(BaseModel):
    """Notification and email preference fields."""

    order_confirmations: bool = True
    shipping_updates: bool = True
    promotional_emails: bool = True
    new_product_alerts: bool = False
    price_drop_alerts: bool = False
    back_in_stock_alerts: bool = False


class NotificationPreferencesUpdate(NotificationPreferencesBase):
    """Update notification preferences for the current user."""


class NotificationPreferencesResponse(NotificationPreferencesBase):
    """Notification preferences response."""

    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    """Auth token response."""

    access_token: str
    token_type: str = "bearer"
    user: UserResponse
    expires_in_seconds: int


class PasswordResetRequest(BaseModel):
    """Request a password reset link or token."""

    email: EmailStr


class PasswordResetConfirm(BaseModel):
    """Complete password reset with a one-time token."""

    token: str = Field(..., min_length=20)
    password: str = Field(..., min_length=8, description="Minimum 8 characters")


class UserStatusUpdate(BaseModel):
    """Admin user activation/suspension update."""

    is_active: bool
    suspension_reason: Optional[str] = Field(default=None, max_length=1000)



class SellerApprovalUpdate(BaseModel):
    """Admin seller approval update."""

    seller_status: str = Field(pattern="^(pending|approved|rejected|suspended)$")


class UserPasswordChange(BaseModel):
    """Authenticated user password update request."""

    current_password: str
    new_password: str = Field(..., min_length=8, description="Minimum 8 characters")
