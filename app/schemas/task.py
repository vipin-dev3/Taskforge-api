"""Pydantic v2 schemas for tasks and comments."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import TaskPriority, TaskStatus


class TaskCreate(BaseModel):
    """Payload to create a task inside a project."""

    title: str = Field(min_length=1, max_length=255, examples=["Implement JWT refresh rotation"])
    description: str | None = Field(default=None, max_length=10000)
    priority: TaskPriority = Field(default=TaskPriority.MEDIUM)
    due_date: datetime | None = Field(default=None)
    assignee_id: uuid.UUID | None = Field(default=None)


class TaskUpdate(BaseModel):
    """Payload to update task fields (excluding invalid workflow jumps)."""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=10000)
    priority: TaskPriority | None = Field(default=None)
    status: TaskStatus | None = Field(default=None)
    due_date: datetime | None = Field(default=None)
    assignee_id: uuid.UUID | None = Field(default=None)


class TaskStatusUpdate(BaseModel):
    """Payload for explicit task workflow status transition."""

    status: TaskStatus = Field(examples=[TaskStatus.IN_PROGRESS])


class TaskResponse(BaseModel):
    """Public task representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    title: str
    description: str | None
    status: TaskStatus
    priority: TaskPriority
    due_date: datetime | None
    assignee_id: uuid.UUID | None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class TaskListParams(BaseModel):
    """Validated query parameters for filtering, sorting, and paginating tasks."""

    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    assignee_id: uuid.UUID | None = None
    search: str | None = Field(default=None, max_length=200)
    sort_by: Literal["created_at", "updated_at", "due_date", "priority", "status", "title"] = (
        "created_at"
    )
    sort_order: Literal["asc", "desc"] = "desc"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class CommentCreate(BaseModel):
    """Payload to add a comment to a task."""

    body: str = Field(min_length=1, max_length=5000, examples=["Ready for code review!"])


class CommentResponse(BaseModel):
    """Task comment representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    task_id: uuid.UUID
    author_id: uuid.UUID
    body: str
    created_at: datetime
    updated_at: datetime
