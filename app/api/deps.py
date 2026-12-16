"""FastAPI reusable dependencies for authentication, services, and authorization."""

import uuid
from collections.abc import Awaitable, Callable

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import ForbiddenError, NotFoundError, UnauthorizedError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.enums import ROLE_HIERARCHY, Role
from app.models.organization import Membership
from app.models.user import User
from app.repositories.organization_repository import MembershipRepository, OrganizationRepository
from app.repositories.user_repository import UserRepository
from app.services.activity_service import ActivityService
from app.services.auth_service import AuthService
from app.services.email_dispatcher import CeleryEmailDispatcher, EmailDispatcher
from app.services.notification_service import NotificationService
from app.services.organization_service import OrganizationService
from app.services.project_service import ProjectService
from app.services.task_service import TaskService

bearer_scheme = HTTPBearer(auto_error=False)


def get_email_dispatcher() -> EmailDispatcher:
    """Provide the production Celery-backed email dispatcher."""
    return CeleryEmailDispatcher()


def get_auth_service(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    email_dispatcher: EmailDispatcher = Depends(get_email_dispatcher),
) -> AuthService:
    """Provide AuthService wired with DB session, settings, and email dispatcher."""
    return AuthService(session=db, settings=settings, email_dispatcher=email_dispatcher)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    """Authenticate the Bearer JWT access token and load the current active user."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Authentication credentials were not provided")

    payload = decode_access_token(credentials.credentials, settings)
    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except ValueError as exc:
        raise UnauthorizedError("Invalid token subject", code="invalid_token") from exc

    user = await UserRepository(db).get_by_id(user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("User account not found or inactive")
    return user


async def get_current_verified_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Ensure the authenticated user has verified their email address."""
    if not current_user.is_verified:
        raise ForbiddenError("Email address must be verified", code="email_not_verified")
    return current_user


def get_organization_service(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    email_dispatcher: EmailDispatcher = Depends(get_email_dispatcher),
) -> OrganizationService:
    """Provide OrganizationService wired with DB session, settings, and email dispatcher."""
    return OrganizationService(session=db, settings=settings, email_dispatcher=email_dispatcher)


def get_project_service(db: AsyncSession = Depends(get_db)) -> ProjectService:
    """Provide ProjectService wired with DB session."""
    return ProjectService(session=db)


def get_task_service(
    db: AsyncSession = Depends(get_db),
    email_dispatcher: EmailDispatcher = Depends(get_email_dispatcher),
) -> TaskService:
    """Provide TaskService wired with DB session and email dispatcher."""
    return TaskService(session=db, email_dispatcher=email_dispatcher)


def get_activity_service(db: AsyncSession = Depends(get_db)) -> ActivityService:
    """Provide ActivityService wired with DB session."""
    return ActivityService(session=db)


def get_notification_service(db: AsyncSession = Depends(get_db)) -> NotificationService:
    """Provide NotificationService wired with DB session."""
    return NotificationService(session=db)


async def get_current_membership(
    org_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Membership:
    """Verify organization exists and caller is a member; return Membership."""
    org = await OrganizationRepository(db).get_by_id(org_id)
    if org is None:
        raise NotFoundError("Organization not found", code="organization_not_found")
    membership = await MembershipRepository(db).get_membership(org_id, current_user.id)
    if membership is None:
        raise ForbiddenError(
            "You do not have access to this organization",
            code="not_organization_member",
        )
    return membership


def require_role(min_role: Role | str) -> Callable[..., Awaitable[Membership]]:
    """FastAPI dependency factory enforcing minimum RBAC role in an organization."""
    required = Role(min_role)

    async def _role_guard(
        membership: Membership = Depends(get_current_membership),
    ) -> Membership:
        if ROLE_HIERARCHY[membership.role] < ROLE_HIERARCHY[required]:
            raise ForbiddenError(
                f"Requires at least '{required.value}' role",
                code="insufficient_permissions",
            )
        return membership

    return _role_guard
