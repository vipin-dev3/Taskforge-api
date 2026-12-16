"""Repositories for organization-scoped Task and Comment persistence."""

import uuid
from datetime import datetime

from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.models.enums import TaskPriority, TaskStatus
from app.models.task import Comment, Task
from app.schemas.task import TaskListParams

_SORT_COLUMNS: dict[str, InstrumentedAttribute[object]] = {
    "created_at": Task.created_at,
    "updated_at": Task.updated_at,
    "due_date": Task.due_date,
    "priority": Task.priority,
    "status": Task.status,
    "title": Task.title,
}


class TaskRepository:
    """Data access for tasks, strictly scoped by organization_id."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        org_id: uuid.UUID,
        project_id: uuid.UUID,
        title: str,
        description: str | None,
        priority: TaskPriority,
        due_date: datetime | None,
        assignee_id: uuid.UUID | None,
        created_by: uuid.UUID,
    ) -> Task:
        task = Task(
            organization_id=org_id,
            project_id=project_id,
            title=title.strip(),
            description=description,
            status=TaskStatus.TODO,
            priority=priority,
            due_date=due_date,
            assignee_id=assignee_id,
            created_by=created_by,
        )
        self.session.add(task)
        await self.session.flush()
        await self.session.refresh(task)
        return task

    async def get_by_id(
        self,
        org_id: uuid.UUID,
        task_id: uuid.UUID,
        *,
        project_id: uuid.UUID | None = None,
    ) -> Task | None:
        filters = [
            Task.id == task_id,
            Task.organization_id == org_id,
            Task.deleted_at.is_(None),
        ]
        if project_id is not None:
            filters.append(Task.project_id == project_id)
        stmt = select(Task).where(*filters)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_tasks(
        self,
        org_id: uuid.UUID,
        params: TaskListParams,
        *,
        project_id: uuid.UUID | None = None,
    ) -> tuple[list[Task], int]:
        filters = [
            Task.organization_id == org_id,
            Task.deleted_at.is_(None),
        ]
        if project_id is not None:
            filters.append(Task.project_id == project_id)
        if params.status is not None:
            filters.append(Task.status == params.status)
        if params.priority is not None:
            filters.append(Task.priority == params.priority)
        if params.assignee_id is not None:
            filters.append(Task.assignee_id == params.assignee_id)
        if params.search:
            pattern = f"%{params.search.strip()}%"
            filters.append(
                or_(
                    Task.title.ilike(pattern),
                    Task.description.ilike(pattern),
                )
            )

        count_stmt = select(func.count(Task.id)).where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one())

        sort_col = _SORT_COLUMNS[params.sort_by]
        order_expr = asc(sort_col) if params.sort_order == "asc" else desc(sort_col)

        stmt = (
            select(Task)
            .where(*filters)
            .order_by(order_expr, Task.id.asc())
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all()), total

    async def soft_delete(self, task: Task, deleted_at: datetime) -> None:
        task.deleted_at = deleted_at
        await self.session.flush()


class CommentRepository:
    """Data access for task comments, strictly scoped by organization_id."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        org_id: uuid.UUID,
        task_id: uuid.UUID,
        author_id: uuid.UUID,
        body: str,
    ) -> Comment:
        comment = Comment(
            organization_id=org_id,
            task_id=task_id,
            author_id=author_id,
            body=body.strip(),
        )
        self.session.add(comment)
        await self.session.flush()
        await self.session.refresh(comment)
        return comment

    async def list_for_task(
        self, org_id: uuid.UUID, task_id: uuid.UUID
    ) -> list[Comment]:
        stmt = (
            select(Comment)
            .where(
                Comment.organization_id == org_id,
                Comment.task_id == task_id,
                Comment.deleted_at.is_(None),
            )
            .order_by(Comment.created_at.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id(
        self, org_id: uuid.UUID, task_id: uuid.UUID, comment_id: uuid.UUID
    ) -> Comment | None:
        stmt = select(Comment).where(
            Comment.id == comment_id,
            Comment.organization_id == org_id,
            Comment.task_id == task_id,
            Comment.deleted_at.is_(None),
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def soft_delete(self, comment: Comment, deleted_at: datetime) -> None:
        comment.deleted_at = deleted_at
        await self.session.flush()
