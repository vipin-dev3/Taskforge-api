"""Pydantic v2 schemas for in-app notifications."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationResponse(BaseModel):
    """In-app notification payload."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    type: str
    title: str
    message: str
    resource_type: str | None
    resource_id: uuid.UUID | None
    is_read: bool
    read_at: datetime | None
    created_at: datetime


class MarkAllReadResponse(BaseModel):
    """Result of marking notifications read in bulk."""

    updated_count: int
