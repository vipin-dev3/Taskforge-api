"""Task and comment domain service with workflow, activity feed, and notifications."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    BadRequestError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)
from app.core.redis import CacheService
from app.core.security import utc_now
from app.models.enums import (
    ALLOWED_TASK_TRANSITIONS,
    ROLE_HIERARCHY,
    ActivityAction,
    Role,
    TaskStatus,
)
from app.models.organization import Membership
from app.models.project import Project
from app.models.task import Comment, Task
from app.repositories.activity_repository import ActivityRepository
from app.repositories.notification_repository import NotificationRepository
from app.repositories.organization_repository import (
    MembershipRepository,
    OrganizationRepository,
)
from app.repositories.project_repository import ProjectRepository
from app.repositories.task_repository import CommentRepository, TaskRepository
from app.repositories.user_repository import UserRepository
from app.schemas.common import PaginatedResponse
from app.schemas.task import (
    CommentCreate,
    TaskCreate,
    TaskListParams,
    TaskResponse,
    TaskUpdate,
)
from app.services.email_dispatcher import EmailDispatcher, LoggingEmailDispatcher


class TaskService:
    """Handles task CRUD, workflow transitions, activity logging, and notifications."""

    def __init__(
        self,
        session: AsyncSession,
        email_dispatcher: EmailDispatcher | None = None,
        cache: CacheService | None = None,
    ) -> None:
        self.session = session
        self.projects = ProjectRepository(session)
        self.tasks = TaskRepository(session)
        self.comments = CommentRepository(session)
        self.memberships = MembershipRepository(session)
        self.orgs = OrganizationRepository(session)
        self.users = UserRepository(session)
        self.activities = ActivityRepository(session)
        self.notifications = NotificationRepository(session)
        self.email_dispatcher: EmailDispatcher = email_dispatcher or LoggingEmailDispatcher()
        self.cache = cache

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

    async def _record_assignment_notification(
        self,
        *,
        org_id: uuid.UUID,
        project: Project,
        task: Task,
        assignee_id: uuid.UUID,
        actor_id: uuid.UUID | None,
    ) -> tuple[str, str, str] | None:
        assignee = await self.users.get_by_id(assignee_id)
        org = await self.orgs.get_by_id(org_id)
        if assignee is None or org is None:
            return None

        await self.notifications.create(
            org_id=org_id,
            user_id=assignee.id,
            notification_type="task.assigned",
            title=f"Assigned to task: {task.title}",
            message=f"You were assigned to '{task.title}' in project '{project.name}'.",
            resource_type="task",
            resource_id=task.id,
        )
        await self.activities.create(
            org_id=org_id,
            project_id=project.id,
            task_id=task.id,
            actor_id=actor_id,
            action=ActivityAction.TASK_ASSIGNED.value,
            details={"assignee_id": str(assignee.id), "title": task.title},
        )
        return (assignee.email, assignee.full_name, org.name)

    async def create_task(
        self,
        *,
        org_id: uuid.UUID,
        project_id: uuid.UUID,
        actor_id: uuid.UUID,
        payload: TaskCreate,
    ) -> Task:
        """Create a task inside an active project."""
        project = await self._require_active_project(org_id, project_id, allow_archived=False)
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
        await self.activities.create(
            org_id=org_id,
            project_id=project.id,
            task_id=task.id,
            actor_id=actor_id,
            action=ActivityAction.TASK_CREATED.value,
            details={"title": task.title, "priority": task.priority.value},
        )

        email_target: tuple[str, str, str] | None = None
        if payload.assignee_id is not None:
            email_target = await self._record_assignment_notification(
                org_id=org_id,
                project=project,
                task=task,
                assignee_id=payload.assignee_id,
                actor_id=actor_id,
            )

        await self.session.commit()
        if self.cache is not None:
            await self.cache.invalidate_org(org_id)

        if email_target is not None:
            to_email, assignee_name, org_name = email_target
            self.email_dispatcher.send_task_assigned_email(
                to_email=to_email,
                assignee_name=assignee_name,
                task_title=task.title,
                project_name=project.name,
                organization_name=org_name,
            )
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

        cache_key: str | None = None
        if self.cache is not None:
            cache_key = await self.cache.build_org_key(
                org_id,
                "tasks",
                project_id=str(project_id) if project_id else "all",
                params=params.model_dump(mode="json"),
            )
            cached = await self.cache.get_json(cache_key)
            if cached is not None:
                return PaginatedResponse[TaskResponse].model_validate(cached)

        items, total = await self.tasks.list_tasks(org_id, params, project_id=project_id)
        result = PaginatedResponse.create(
            items=[TaskResponse.model_validate(task) for task in items],
            total=total,
            page=params.page,
            page_size=params.page_size,
        )
        if self.cache is not None and cache_key is not None:
            await self.cache.set_json(cache_key, result.model_dump(mode="json"))
        return result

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
        actor_id: uuid.UUID | None = None,
    ) -> Task:
        """Update task fields, validating assignee and workflow transitions."""
        task = await self.get_task(org_id, task_id)
        project = await self._require_active_project(org_id, task.project_id, allow_archived=False)

        fields = payload.model_fields_set
        previous_assignee = task.assignee_id
        previous_status = task.status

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

        if task.status != previous_status:
            await self.activities.create(
                org_id=org_id,
                project_id=task.project_id,
                task_id=task.id,
                actor_id=actor_id,
                action=ActivityAction.TASK_STATUS_CHANGED.value,
                details={
                    "from": previous_status.value,
                    "to": task.status.value,
                    "title": task.title,
                },
            )
        else:
            await self.activities.create(
                org_id=org_id,
                project_id=task.project_id,
                task_id=task.id,
                actor_id=actor_id,
                action=ActivityAction.TASK_UPDATED.value,
                details={"title": task.title},
            )

        email_target: tuple[str, str, str] | None = None
        if (
            "assignee_id" in fields
            and task.assignee_id is not None
            and task.assignee_id != previous_assignee
        ):
            email_target = await self._record_assignment_notification(
                org_id=org_id,
                project=project,
                task=task,
                assignee_id=task.assignee_id,
                actor_id=actor_id,
            )

        await self.session.refresh(task)
        await self.session.commit()
        if self.cache is not None:
            await self.cache.invalidate_org(org_id)

        if email_target is not None:
            to_email, assignee_name, org_name = email_target
            self.email_dispatcher.send_task_assigned_email(
                to_email=to_email,
                assignee_name=assignee_name,
                task_title=task.title,
                project_name=project.name,
                organization_name=org_name,
            )
        return task

    async def transition_status(
        self,
        *,
        org_id: uuid.UUID,
        task_id: uuid.UUID,
        target_status: TaskStatus,
        actor_id: uuid.UUID | None = None,
    ) -> Task:
        """Move a task to the next allowed workflow status."""
        task = await self.get_task(org_id, task_id)
        await self._require_active_project(org_id, task.project_id, allow_archived=False)
        previous_status = task.status
        self._validate_status_transition(previous_status, target_status)

        task.status = target_status
        await self.activities.create(
            org_id=org_id,
            project_id=task.project_id,
            task_id=task.id,
            actor_id=actor_id,
            action=ActivityAction.TASK_STATUS_CHANGED.value,
            details={
                "from": previous_status.value,
                "to": target_status.value,
                "title": task.title,
            },
        )
        await self.session.flush()
        await self.session.refresh(task)
        await self.session.commit()
        if self.cache is not None:
            await self.cache.invalidate_org(org_id)
        return task

    async def delete_task(
        self,
        org_id: uuid.UUID,
        task_id: uuid.UUID,
        *,
        actor_id: uuid.UUID | None = None,
    ) -> None:
        """Soft-delete a task."""
        task = await self.get_task(org_id, task_id)
        await self._require_active_project(org_id, task.project_id, allow_archived=False)
        await self.tasks.soft_delete(task, utc_now())
        await self.activities.create(
            org_id=org_id,
            project_id=task.project_id,
            task_id=task.id,
            actor_id=actor_id,
            action=ActivityAction.TASK_DELETED.value,
            details={"title": task.title},
        )
        await self.session.commit()
        if self.cache is not None:
            await self.cache.invalidate_org(org_id)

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
        await self.activities.create(
            org_id=org_id,
            project_id=task.project_id,
            task_id=task.id,
            actor_id=author_id,
            action=ActivityAction.COMMENT_ADDED.value,
            details={"comment_id": str(comment.id)},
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
