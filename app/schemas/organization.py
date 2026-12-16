"""Pydantic v2 schemas for organizations, memberships, and invitations."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.enums import InvitationStatus, Role


class OrganizationCreate(BaseModel):
    """Payload to create a new organization."""

    name: str = Field(min_length=2, max_length=150, examples=["Acme Engineering"])
    slug: str | None = Field(
        default=None,
        min_length=2,
        max_length=160,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
        examples=["acme-engineering"],
    )


class OrganizationUpdate(BaseModel):
    """Payload to update organization metadata."""

    name: str = Field(min_length=2, max_length=150, examples=["Acme Platform"])


class OrganizationResponse(BaseModel):
    """Organization representation with optional caller role."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    created_by: uuid.UUID
    created_at: datetime
    role: Role | None = None


class MemberResponse(BaseModel):
    """Organization member summary including user profile fields."""

    id: uuid.UUID
    user_id: uuid.UUID
    email: EmailStr
    full_name: str
    role: Role
    joined_at: datetime


class UpdateMemberRoleRequest(BaseModel):
    """Payload to change a member's RBAC role."""

    role: Role = Field(examples=[Role.ADMIN])


class InvitationCreateRequest(BaseModel):
    """Payload to invite a user to an organization by email."""

    email: EmailStr = Field(examples=["bob@acme.io"])
    role: Role = Field(default=Role.MEMBER, examples=[Role.MEMBER])


class InvitationResponse(BaseModel):
    """Organization invitation details."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    email: EmailStr
    role: Role
    status: InvitationStatus
    invited_by: uuid.UUID
    expires_at: datetime
    accepted_at: datetime | None = None
    created_at: datetime


class AcceptInvitationRequest(BaseModel):
    """Payload to accept an organization invitation."""

    token: str = Field(min_length=10)
