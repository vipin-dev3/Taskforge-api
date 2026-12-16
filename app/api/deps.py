"""FastAPI reusable dependencies for authentication, services, and authorization."""

import uuid

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.services.auth_service import AuthService
from app.services.email_dispatcher import EmailDispatcher, LoggingEmailDispatcher

bearer_scheme = HTTPBearer(auto_error=False)


def get_email_dispatcher() -> EmailDispatcher:
    """Provide the configured email dispatcher implementation."""
    return LoggingEmailDispatcher()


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
