"""Validator models for admin endpoints."""
from pydantic import BaseModel, EmailStr, Field


class AdminCreateRequest(BaseModel):
    """Payload for creating admin users."""

    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(default="Platform Admin", min_length=2, max_length=120)
