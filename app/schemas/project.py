"""Pydantic v2 schemas for projects."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ProjectCreate(BaseModel):
    """Payload to create a project in an organization."""

    name: str = Field(min_length=2, max_length=180, examples=["Backend Rewrite"])
    description: str | None = Field(
        default=None,
        max_length=5000,
        examples=["Core API services and PostgreSQL migrations."],
    )


class ProjectUpdate(BaseModel):
    """Payload to partially update a project."""

    name: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=5000)


class ProjectResponse(BaseModel):
    """Public project representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    description: str | None
    is_archived: bool
    archived_at: datetime | None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime
