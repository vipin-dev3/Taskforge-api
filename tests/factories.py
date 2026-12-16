"""Test factories and fake adapters for unit and integration tests."""

import uuid
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.models.enums import Role, TaskPriority, TaskStatus
from app.models.organization import Membership, Organization
from app.models.project import Project
from app.models.task import Task
from app.models.user import User


@dataclass
class RecordedEmail:
    """Captured email dispatch payload for assertions in tests."""

    template: str
    to_email: str
    payload: dict[str, str]


@dataclass
class FakeEmailDispatcher:
    """In-memory EmailDispatcher recording all dispatched emails."""

    sent: list[RecordedEmail] = field(default_factory=list)

    def send_verification_email(
        self, *, to_email: str, full_name: str, token: str
    ) -> None:
        self.sent.append(
            RecordedEmail(
                template="verification",
                to_email=to_email,
                payload={"full_name": full_name, "token": token},
            )
        )

    def send_password_reset_email(
        self, *, to_email: str, full_name: str, token: str
    ) -> None:
        self.sent.append(
            RecordedEmail(
                template="password_reset",
                to_email=to_email,
                payload={"full_name": full_name, "token": token},
            )
        )

    def send_invitation_email(
        self,
        *,
        to_email: str,
        organization_name: str,
        inviter_name: str,
        role: str,
        token: str,
    ) -> None:
        self.sent.append(
            RecordedEmail(
                template="invitation",
                to_email=to_email,
                payload={
                    "organization_name": organization_name,
                    "inviter_name": inviter_name,
                    "role": role,
                    "token": token,
                },
            )
        )

    def send_task_assigned_email(
        self,
        *,
        to_email: str,
        assignee_name: str,
        task_title: str,
        project_name: str,
        organization_name: str,
    ) -> None:
        self.sent.append(
            RecordedEmail(
                template="task_assigned",
                to_email=to_email,
                payload={
                    "assignee_name": assignee_name,
                    "task_title": task_title,
                    "project_name": project_name,
                    "organization_name": organization_name,
                },
            )
        )


async def create_user(
    session: AsyncSession,
    *,
    email: str = "user@example.com",
    password: str = "StrongPass!23",
    full_name: str = "Test User",
    is_active: bool = True,
    is_verified: bool = True,
) -> User:
    """Persist and return a User fixture entity."""
    user = User(
        email=email.lower(),
        hashed_password=hash_password(password),
        full_name=full_name,
        is_active=is_active,
        is_verified=is_verified,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def create_organization(
    session: AsyncSession,
    *,
    owner: User,
    name: str = "Acme Org",
    slug: str | None = None,
) -> Organization:
    """Persist and return an Organization with owner membership."""
    resolved_slug = slug or f"org-{uuid.uuid4().hex[:8]}"
    org = Organization(name=name, slug=resolved_slug, created_by=owner.id)
    session.add(org)
    await session.flush()
    membership = Membership(organization_id=org.id, user_id=owner.id, role=Role.OWNER)
    session.add(membership)
    await session.commit()
    await session.refresh(org)
    return org


async def add_membership(
    session: AsyncSession,
    *,
    org: Organization,
    user: User,
    role: Role = Role.MEMBER,
) -> Membership:
    """Attach an existing user to an organization with the given role."""
    membership = Membership(organization_id=org.id, user_id=user.id, role=role)
    session.add(membership)
    await session.commit()
    await session.refresh(membership)
    return membership


def auth_headers(user: User, settings: Settings) -> dict[str, str]:
    """Generate Authorization Bearer headers for a user."""
    token = create_access_token(user.id, settings)
    return {"Authorization": f"Bearer {token}"}


@dataclass
class FakeAsyncRedis:
    """In-memory async Redis test double supporting cache, rate limiting, and ping."""

    store: dict[str, str] = field(default_factory=dict)
    ttls: dict[str, int] = field(default_factory=dict)
    fail_ping: bool = False

    async def get(self, name: str) -> str | None:
        return self.store.get(name)

    async def set(self, name: str, value: str, ex: int | None = None) -> bool:
        self.store[name] = value
        if ex is not None:
            self.ttls[name] = ex
        return True

    async def incr(self, name: str) -> int:
        current = int(self.store.get(name, "0"))
        current += 1
        self.store[name] = str(current)
        return current

    async def expire(self, name: str, time: int) -> bool:
        self.ttls[name] = time
        return True

    async def ttl(self, name: str) -> int:
        return self.ttls.get(name, -1)

    async def ping(self) -> bool:
        if self.fail_ping:
            raise ConnectionError("Redis unavailable")
        return True

    async def aclose(self) -> None:
        return None


async def create_project(
    session: AsyncSession,
    *,
    org: Organization,
    created_by: User,
    name: str = "Core Project",
    description: str | None = "Project description",
) -> Project:
    """Persist and return a Project fixture."""
    project = Project(
        organization_id=org.id,
        name=name,
        description=description,
        created_by=created_by.id,
    )
    session.add(project)
    await session.commit()
    await session.refresh(project)
    return project


async def create_task(
    session: AsyncSession,
    *,
    org: Organization,
    project: Project,
    created_by: User,
    title: str = "Sample Task",
    priority: TaskPriority = TaskPriority.MEDIUM,
    status: TaskStatus = TaskStatus.TODO,
    assignee: User | None = None,
) -> Task:
    """Persist and return a Task fixture."""
    task = Task(
        organization_id=org.id,
        project_id=project.id,
        title=title,
        priority=priority,
        status=status,
        assignee_id=assignee.id if assignee else None,
        created_by=created_by.id,
    )
    session.add(task)
    await session.commit()
    await session.refresh(task)
    return task
