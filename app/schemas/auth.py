"""Pydantic v2 schemas for authentication and user accounts."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterRequest(BaseModel):
    """Payload to register a new user account."""

    email: EmailStr = Field(examples=["alice@acme.io"])
    password: str = Field(min_length=8, max_length=128, examples=["StrongPass!23"])
    full_name: str = Field(min_length=1, max_length=255, examples=["Alice Johnson"])


class LoginRequest(BaseModel):
    """Payload to authenticate with email and password."""

    email: EmailStr = Field(examples=["alice@acme.io"])
    password: str = Field(min_length=1, max_length=128, examples=["StrongPass!23"])


class RefreshRequest(BaseModel):
    """Payload to rotate a refresh token and obtain a new token pair."""

    refresh_token: str = Field(min_length=10)


class LogoutRequest(BaseModel):
    """Payload to revoke an active refresh token."""

    refresh_token: str = Field(min_length=10)


class VerifyEmailRequest(BaseModel):
    """Payload to verify a user's email address."""

    token: str = Field(min_length=10)


class ForgotPasswordRequest(BaseModel):
    """Payload to request a password reset email."""

    email: EmailStr = Field(examples=["alice@acme.io"])


class ResetPasswordRequest(BaseModel):
    """Payload to set a new password using a reset token."""

    token: str = Field(min_length=10)
    new_password: str = Field(min_length=8, max_length=128, examples=["NewStrongPass!45"])


class UserResponse(BaseModel):
    """Public user profile representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    is_active: bool
    is_verified: bool
    created_at: datetime


class TokenResponse(BaseModel):
    """JWT access and opaque refresh token pair."""

    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class RegisterResponse(BaseModel):
    """Response returned upon successful account registration."""

    user: UserResponse
    message: str


class MessageResponse(BaseModel):
    """Generic confirmation message response."""

    message: str
