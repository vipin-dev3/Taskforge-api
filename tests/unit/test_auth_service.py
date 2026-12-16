"""Unit tests for AuthService and security primitives."""

from datetime import timedelta

import jwt
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import BadRequestError, ConflictError, UnauthorizedError
from app.core.security import create_access_token, decode_access_token, utc_now
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services.auth_service import AuthService
from tests.factories import FakeEmailDispatcher, create_user


@pytest.mark.asyncio
async def test_register_and_verify_email_flow(
    db_session: AsyncSession,
    test_settings: Settings,
    fake_email_dispatcher: FakeEmailDispatcher,
) -> None:
    service = AuthService(db_session, test_settings, fake_email_dispatcher)
    user = await service.register(
        RegisterRequest(email="Alice@Acme.io", password="Password!123", full_name="Alice")
    )
    assert user.email == "alice@acme.io"
    assert user.is_verified is False
    assert len(fake_email_dispatcher.sent) == 1
    token = fake_email_dispatcher.sent[0].payload["token"]

    await service.verify_email(token)
    await db_session.refresh(user)
    assert user.is_verified is True

    # Reusing the same single-use verification token fails
    with pytest.raises(BadRequestError):
        await service.verify_email(token)


@pytest.mark.asyncio
async def test_register_duplicate_email_raises_conflict(
    db_session: AsyncSession,
    test_settings: Settings,
    fake_email_dispatcher: FakeEmailDispatcher,
) -> None:
    await create_user(db_session, email="dup@acme.io")
    service = AuthService(db_session, test_settings, fake_email_dispatcher)

    with pytest.raises(ConflictError):
        await service.register(
            RegisterRequest(email="DUP@acme.io", password="Password!123", full_name="Dup")
        )


@pytest.mark.asyncio
async def test_refresh_token_rotation_and_reuse_protection(
    db_session: AsyncSession,
    test_settings: Settings,
    fake_email_dispatcher: FakeEmailDispatcher,
) -> None:
    await create_user(db_session, email="rot@acme.io", password="Password!123")
    service = AuthService(db_session, test_settings, fake_email_dispatcher)

    tokens_1 = await service.login(LoginRequest(email="rot@acme.io", password="Password!123"))
    tokens_2 = await service.refresh(tokens_1.refresh_token)
    assert tokens_2.refresh_token != tokens_1.refresh_token

    # Reusing old refresh token triggers reuse detection and revokes tokens_2 too
    with pytest.raises(UnauthorizedError):
        await service.refresh(tokens_1.refresh_token)
    with pytest.raises(UnauthorizedError):
        await service.refresh(tokens_2.refresh_token)


@pytest.mark.asyncio
async def test_password_reset_revokes_active_refresh_tokens(
    db_session: AsyncSession,
    test_settings: Settings,
    fake_email_dispatcher: FakeEmailDispatcher,
) -> None:
    await create_user(db_session, email="reset@acme.io", password="OldPassword!123")
    service = AuthService(db_session, test_settings, fake_email_dispatcher)

    session_tokens = await service.login(
        LoginRequest(email="reset@acme.io", password="OldPassword!123")
    )
    await service.forgot_password("reset@acme.io")
    # Unknown email is silently ignored without error
    await service.forgot_password("nobody@acme.io")

    assert len(fake_email_dispatcher.sent) == 1
    reset_token = fake_email_dispatcher.sent[0].payload["token"]
    await service.reset_password(reset_token, "NewPassword!456")

    # Old password fails, new password succeeds, old refresh token revoked
    with pytest.raises(UnauthorizedError):
        await service.login(LoginRequest(email="reset@acme.io", password="OldPassword!123"))
    with pytest.raises(UnauthorizedError):
        await service.refresh(session_tokens.refresh_token)

    new_tokens = await service.login(
        LoginRequest(email="reset@acme.io", password="NewPassword!456")
    )
    assert new_tokens.access_token


def test_expired_jwt_raises_unauthorized(test_settings: Settings) -> None:
    past = utc_now() - timedelta(minutes=30)
    expired = jwt.encode(
        {"sub": "123", "type": "access", "exp": int(past.timestamp())},
        test_settings.JWT_SECRET_KEY,
        algorithm=test_settings.JWT_ALGORITHM,
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(expired, test_settings)

    valid = create_access_token(
        __import__("uuid").uuid4(),
        test_settings,
        extra_claims={"role": "admin"},
    )
    decoded = decode_access_token(valid, test_settings)
    assert decoded["role"] == "admin"
