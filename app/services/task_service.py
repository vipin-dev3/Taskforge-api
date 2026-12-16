"""Task and comment domain service with workflow and tenant-scoping rules."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    BadRequestError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)
from app.core.security import utc_now
from app.models.enums import ALLOWED_TASK_TRANSITIONS, ROLE_HIERARCHY, Role, TaskStatus
from app.models.organization import Membership
from app.models.project import Project
from app.models.task import Comment, Task
from app.repositories.organization_repository import MembershipRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.task_repository import CommentRepository, TaskRepository
from app.schemas.common import PaginatedResponse
from app.schemas.task import (
    CommentCreate,
    TaskCreate,
    TaskListParams,
    TaskResponse,
    TaskUpdate,
)


class TaskService:
    """Handles task CRUD, status workflow transitions, filtering, and comments."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.projects = ProjectRepository(session)
        self.tasks = TaskRepository(session)
        self.comments = CommentRepository(session)
        self.memberships = MembershipRepository(session)

    async def _require_active_project(
        self, org_id: uuid.UUID, project_id: uuid.UUID, *, allow_archived: bool = False
    ) -> Project:
        project = await self.projects.get_by_id(org_id, project_id)
        if project is None:
            raise NotFoundError("Project not found", code="project_not_found")
        if not allow_archived and project.is_archived:
            raise BadRequestError(
                "Cannot modify tasks in an archived project",
                code="project_archived",
            )
        return project

    async def _validate_assignee(
        self, org_id: uuid.UUID, assignee_id: uuid.UUID | None
    ) -> None:
        if assignee_id is None:
            return
        membership = await self.memberships.get_membership(org_id, assignee_id)
        if membership is None:
            raise BadRequestError(
                "Assignee must be a member of the organization",
                code="invalid_assignee",
            )

    @staticmethod
    def _validate_status_transition(current: TaskStatus, target: TaskStatus) -> None:
        if current == target:
            return
        allowed = ALLOWED_TASK_TRANSITIONS.get(current, set())
        if target not in allowed:
            raise ValidationAppError(
                f"Invalid status transition from '{current.value}' to '{target.value}'",
                code="invalid_status_transition",
            )

    async def create_task(
        self,
        *,
        org_id: uuid.UUID,
        project_id: uuid.UUID,
        actor_id: uuid.UUID,
        payload: TaskCreate,
    ) -> Task:
        """Create a task inside an active project."""
        await self._require_active_project(org_id, project_id, allow_archived=False)
        await self._validate_assignee(org_id, payload.assignee_id)

        task = await self.tasks.create(
            org_id=org_id,
            project_id=project_id,
            title=payload.title,
            description=payload.description,
            priority=payload.priority,
            due_date=payload.due_date,
            assignee_id=payload.assignee_id,
            created_by=actor_id,
        )
        await self.session.commit()
        return task

    async def list_tasks(
        self,
        *,
        org_id: uuid.UUID,
        params: TaskListParams,
        project_id: uuid.UUID | None = None,
    ) -> PaginatedResponse[TaskResponse]:
        """List tasks for a project or across an organization with filtering and sorting."""
        if project_id is not None:
            await self._require_active_project(org_id, project_id, allow_archived=True)

        items, total = await self.tasks.list_tasks(org_id, params, project_id=project_id)
        return PaginatedResponse.create(
            items=[TaskResponse.model_validate(task) for task in items],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )

    async def get_task(
        self,
        org_id: uuid.UUID,
        task_id: uuid.UUID,
        *,
        project_id: uuid.UUID | None = None,
    ) -> Task:
        """Fetch a task strictly scoped to the organization."""
        task = await self.tasks.get_by_id(org_id, task_id, project_id=project_id)
        if task is None:
            raise NotFoundError("Task not found", code="task_not_found")
        return task

    async def update_task(
        self,
        *,
        org_id: uuid.UUID,
        task_id: uuid.UUID,
        payload: TaskUpdate,
    ) -> Task:
        """Update task fields, validating assignee and workflow transitions."""
        task = await self.get_task(org_id, task_id)
        await self._require_active_project(org_id, task.project_id, allow_archived=False)

        fields = payload.model_fields_set
        if "assignee_id" in fields:
            await self._validate_assignee(org_id, payload.assignee_id)
            task.assignee_id = payload.assignee_id
        if "status" in fields and payload.status is not None:
            self._validate_status_transition(task.status, payload.status)
            task.status = payload.status
        if "title" in fields and payload.title is not None:
            task.title = payload.title.strip()
        if "description" in fields:
            task.description = payload.description
        if "priority" in fields and payload.priority is not None:
            task.priority = payload.priority
        if "due_date" in fields:
            task.due_date = payload.due_date
            task.reminder_sent_at = None

        await self.session.flush()
        await self.session.refresh(task)
        await self.session.commit()
        return task

    async def transition_status(
        self,
        *,
        org_id: uuid.UUID,
        task_id: uuid.UUID,
        target_status: TaskStatus,
    ) -> Task:
        """Move a task to the next allowed workflow status."""
        task = await self.get_task(org_id, task_id)
        await self._require_active_project(org_id, task.project_id, allow_archived=False)
        self._validate_status_transition(task.status, target_status)

        task.status = target_status
        await self.session.flush()
        await self.session.refresh(task)
        await self.session.commit()
        return task

    async def delete_task(self, org_id: uuid.UUID, task_id: uuid.UUID) -> None:
        """Soft-delete a task."""
        task = await self.get_task(org_id, task_id)
        await self._require_active_project(org_id, task.project_id, allow_archived=False)
        await self.tasks.soft_delete(task, utc_now())
        await self.session.commit()

    async def add_comment(
        self,
        *,
        org_id: uuid.UUID,
        task_id: uuid.UUID,
        author_id: uuid.UUID,
        payload: CommentCreate,
    ) -> Comment:
        """Add a comment to a task inside an active project."""
        task = await self.get_task(org_id, task_id)
        await self._require_active_project(org_id, task.project_id, allow_archived=False)
        comment = await self.comments.create(
            org_id=org_id,
            task_id=task.id,
            author_id=author_id,
            body=payload.body,
        )
        await self.session.commit()
        return comment

    async def list_comments(self, org_id: uuid.UUID, task_id: uuid.UUID) -> list[Comment]:
        """List non-deleted comments for a task."""
        await self.get_task(org_id, task_id)
        return await self.comments.list_for_task(org_id, task_id)

    async def delete_comment(
        self,
        *,
        org_id: uuid.UUID,
        task_id: uuid.UUID,
        comment_id: uuid.UUID,
        actor_membership: Membership,
    ) -> None:
        """Soft-delete a comment if caller is author or Admin+."""
        await self.get_task(org_id, task_id)
        comment = await self.comments.get_by_id(org_id, task_id, comment_id)
        if comment is None:
            raise NotFoundError("Comment not found", code="comment_not_found")

        is_author = comment.author_id == actor_membership.user_id
        is_admin = ROLE_HIERARCHY[actor_membership.role] >= ROLE_HIERARCHY[Role.ADMIN]
        if not is_author and not is_admin:
            raise ForbiddenError(
                "Only the comment author or an admin can delete this comment",
                code="insufficient_permissions",
            )

        await self.comments.soft_delete(comment, utc_now())
        await self.session.commit()
