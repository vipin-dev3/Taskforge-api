"""Idempotent database seed script creating a demo organization, users, projects, and tasks."""

import asyncio
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import configure_logging, get_logger
from app.core.security import hash_password, utc_now
from app.db.session import get_async_session_factory
from app.models.activity import ActivityLog
from app.models.enums import ActivityAction, Role, TaskPriority, TaskStatus
from app.models.notification import Notification
from app.models.organization import Membership, Organization
from app.models.project import Project
from app.models.task import Comment, Task
from app.models.user import User

logger = get_logger(__name__)

DEMO_PASSWORD = "DemoPassword!123"


async def _get_or_create_user(
    session: AsyncSession, *, email: str, full_name: str
) -> User:
    stmt = select(User).where(User.email == email)
    user = (await session.execute(stmt)).scalar_one_or_none()
    if user is None:
        user = User(
            email=email,
            hashed_password=hash_password(DEMO_PASSWORD),
            full_name=full_name,
            is_active=True,
            is_verified=True,
        )
        session.add(user)
        await session.flush()
    return user


async def seed_demo_data(session: AsyncSession) -> None:
    """Populate idempotent demo data for local development and evaluation."""
    owner = await _get_or_create_user(
        session, email="owner@acme.io", full_name="Alice Owner"
    )
    admin = await _get_or_create_user(
        session, email="admin@acme.io", full_name="Bob Admin"
    )
    member = await _get_or_create_user(
        session, email="member@acme.io", full_name="Charlie Member"
    )
    viewer = await _get_or_create_user(
        session, email="viewer@acme.io", full_name="Dana Viewer"
    )

    org_stmt = select(Organization).where(Organization.slug == "acme-engineering")
    org = (await session.execute(org_stmt)).scalar_one_or_none()
    if org is None:
        org = Organization(
            name="Acme Engineering",
            slug="acme-engineering",
            created_by=owner.id,
        )
        session.add(org)
        await session.flush()

        for user, role in [
            (owner, Role.OWNER),
            (admin, Role.ADMIN),
            (member, Role.MEMBER),
            (viewer, Role.VIEWER),
        ]:
            session.add(
                Membership(organization_id=org.id, user_id=user.id, role=role)
            )

        api_project = Project(
            organization_id=org.id,
            name="Core API Platform",
            description="Multi-tenant FastAPI backend and Celery workers.",
            created_by=owner.id,
        )
        web_project = Project(
            organization_id=org.id,
            name="Web Workspace UI",
            description="Frontend integration and design system.",
            created_by=admin.id,
        )
        session.add_all([api_project, web_project])
        await session.flush()

        now = utc_now()
        tasks = [
            Task(
                organization_id=org.id,
                project_id=api_project.id,
                title="Harden JWT refresh rotation",
                description="Verify reuse detection revokes all active tokens.",
                status=TaskStatus.DONE,
                priority=TaskPriority.HIGH,
                due_date=now - timedelta(days=1),
                assignee_id=admin.id,
                created_by=owner.id,
            ),
            Task(
                organization_id=org.id,
                project_id=api_project.id,
                title="Benchmark Redis task cache",
                description="Ensure O(1) org-version invalidation on writes.",
                status=TaskStatus.REVIEW,
                priority=TaskPriority.MEDIUM,
                due_date=now + timedelta(hours=12),
                assignee_id=member.id,
                created_by=admin.id,
            ),
            Task(
                organization_id=org.id,
                project_id=api_project.id,
                title="Configure production SMTP relay",
                description="Verify MailHog locally and TLS relay in staging.",
                status=TaskStatus.IN_PROGRESS,
                priority=TaskPriority.URGENT,
                due_date=now + timedelta(days=2),
                assignee_id=member.id,
                created_by=owner.id,
            ),
            Task(
                organization_id=org.id,
                project_id=web_project.id,
                title="Wire Kanban drag-and-drop transitions",
                description="Enforce todo -> in_progress -> review -> done.",
                status=TaskStatus.TODO,
                priority=TaskPriority.LOW,
                due_date=now + timedelta(days=5),
                assignee_id=None,
                created_by=admin.id,
            ),
        ]
        session.add_all(tasks)
        await session.flush()

        session.add(
            Comment(
                organization_id=org.id,
                task_id=tasks[1].id,
                author_id=member.id,
                body="Cache hit ratio looks great in local testing.",
            )
        )
        session.add(
            ActivityLog(
                organization_id=org.id,
                project_id=api_project.id,
                task_id=tasks[1].id,
                actor_id=admin.id,
                action=ActivityAction.TASK_CREATED.value,
                details={"title": tasks[1].title},
            )
        )
        session.add(
            Notification(
                organization_id=org.id,
                user_id=member.id,
                type="task.assigned",
                title=f"Assigned to task: {tasks[1].title}",
                message=f"You were assigned to '{tasks[1].title}' in '{api_project.name}'.",
                resource_type="task",
                resource_id=tasks[1].id,
                is_read=False,
            )
        )

    await session.commit()
    logger.info("demo_seed_completed", org_slug="acme-engineering")


async def _main() -> None:
    configure_logging("INFO")
    factory = get_async_session_factory()
    async with factory() as session:
        await seed_demo_data(session)


if __name__ == "__main__":
    asyncio.run(_main())
