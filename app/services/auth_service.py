"""Authentication and account lifecycle service."""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import BadRequestError, ConflictError, UnauthorizedError
from app.core.security import (
    create_access_token,
    ensure_utc,
    generate_opaque_token,
    hash_password,
    hash_token,
    utc_now,
    verify_password,
)
from app.models.enums import AuthTokenType
from app.models.user import User
from app.repositories.user_repository import TokenRepository, UserRepository
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.services.email_dispatcher import EmailDispatcher, LoggingEmailDispatcher


class AuthService:
    """Handles user registration, JWT/refresh issuance, verification, and resets."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        email_dispatcher: EmailDispatcher | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.users = UserRepository(session)
        self.tokens = TokenRepository(session)
        self.email_dispatcher: EmailDispatcher = email_dispatcher or LoggingEmailDispatcher()

    async def register(self, payload: RegisterRequest) -> User:
        """Create a new user account and dispatch an email verification token."""
        existing = await self.users.get_by_email(payload.email)
        if existing is not None:
            raise ConflictError(
                "An account with this email already exists",
                code="email_already_exists",
            )

        user = await self.users.create(
            email=payload.email,
            hashed_password=hash_password(payload.password),
            full_name=payload.full_name,
            is_verified=False,
        )

        raw_token = generate_opaque_token()
        expires_at = utc_now() + timedelta(hours=self.settings.EMAIL_VERIFICATION_EXPIRE_HOURS)
        await self.tokens.create_auth_token(
            user_id=user.id,
            token_type=AuthTokenType.EMAIL_VERIFICATION,
            token_hash=hash_token(raw_token),
            expires_at=expires_at,
        )
        await self.session.commit()

        self.email_dispatcher.send_verification_email(
            to_email=user.email,
            full_name=user.full_name,
            token=raw_token,
        )
        return user

    async def login(self, payload: LoginRequest) -> TokenResponse:
        """Authenticate credentials and issue access + refresh tokens."""
        user = await self.users.get_by_email(payload.email)
        if user is None or not verify_password(payload.password, user.hashed_password):
            raise UnauthorizedError(
                "Invalid email or password",
                code="invalid_credentials",
            )
        if not user.is_active:
            raise UnauthorizedError("Account is disabled", code="account_disabled")

        return await self._issue_token_pair(user)

    async def refresh(self, raw_refresh_token: str) -> TokenResponse:
        """Validate and rotate an opaque refresh token."""
        stored = await self.tokens.get_refresh_token_by_hash(hash_token(raw_refresh_token))
        if stored is None:
            raise UnauthorizedError("Invalid refresh token", code="invalid_refresh_token")

        now = utc_now()
        if stored.revoked_at is not None:
            # Refresh token reuse detected: revoke all active sessions for safety.
            await self.tokens.revoke_all_user_refresh_tokens(stored.user_id, now)
            await self.session.commit()
            raise UnauthorizedError(
                "Refresh token has been revoked",
                code="refresh_token_revoked",
            )

        if ensure_utc(stored.expires_at) <= now:
            raise UnauthorizedError("Refresh token has expired", code="refresh_token_expired")

        user = await self.users.get_by_id(stored.user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("User account is inactive", code="account_disabled")

        await self.tokens.revoke_refresh_token(stored, now)
        return await self._issue_token_pair(user)

    async def logout(self, raw_refresh_token: str) -> None:
        """Revoke the provided refresh token so it can no longer be rotated."""
        stored = await self.tokens.get_refresh_token_by_hash(hash_token(raw_refresh_token))
        if stored is None or stored.revoked_at is not None:
            raise UnauthorizedError(
                "Invalid or already revoked refresh token",
                code="invalid_token",
            )
        await self.tokens.revoke_refresh_token(stored, utc_now())
        await self.session.commit()

    async def verify_email(self, raw_token: str) -> None:
        """Verify a user's email address using a single-use verification token."""
        token = await self.tokens.get_auth_token_by_hash(
            hash_token(raw_token),
            AuthTokenType.EMAIL_VERIFICATION,
        )
        now = utc_now()
        if token is None or token.used_at is not None or ensure_utc(token.expires_at) <= now:
            raise BadRequestError(
                "Invalid or expired verification token",
                code="invalid_verification_token",
            )

        user = await self.users.get_by_id(token.user_id)
        if user is None:
            raise BadRequestError(
                "User account no longer exists",
                code="invalid_verification_token",
            )

        await self.users.mark_verified(user)
        await self.tokens.mark_auth_token_used(token, now)
        await self.session.commit()

    async def forgot_password(self, email: str) -> None:
        """Generate a password reset token and email it if the account exists."""
        user = await self.users.get_by_email(email)
        if user is None or not user.is_active:
            return

        raw_token = generate_opaque_token()
        expires_at = utc_now() + timedelta(minutes=self.settings.PASSWORD_RESET_EXPIRE_MINUTES)
        await self.tokens.create_auth_token(
            user_id=user.id,
            token_type=AuthTokenType.PASSWORD_RESET,
            token_hash=hash_token(raw_token),
            expires_at=expires_at,
        )
        await self.session.commit()

        self.email_dispatcher.send_password_reset_email(
            to_email=user.email,
            full_name=user.full_name,
            token=raw_token,
        )

    async def reset_password(self, raw_token: str, new_password: str) -> None:
        """Consume a password reset token, update password, and revoke active sessions."""
        token = await self.tokens.get_auth_token_by_hash(
            hash_token(raw_token),
            AuthTokenType.PASSWORD_RESET,
        )
        now = utc_now()
        if token is None or token.used_at is not None or ensure_utc(token.expires_at) <= now:
            raise BadRequestError(
                "Invalid or expired password reset token",
                code="invalid_reset_token",
            )

        user = await self.users.get_by_id(token.user_id)
        if user is None or not user.is_active:
            raise BadRequestError("User account is unavailable", code="invalid_reset_token")

        await self.users.update_password(user, hash_password(new_password))
        await self.tokens.mark_auth_token_used(token, now)
        await self.tokens.revoke_all_user_refresh_tokens(user.id, now)
        await self.session.commit()

    async def _issue_token_pair(self, user: User) -> TokenResponse:
        access_token = create_access_token(user.id, self.settings)
        raw_refresh = generate_opaque_token()
        refresh_expires = utc_now() + timedelta(days=self.settings.REFRESH_TOKEN_EXPIRE_DAYS)
        await self.tokens.create_refresh_token(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            expires_at=refresh_expires,
        )
        await self.session.commit()
        return TokenResponse(
            access_token=access_token,
            refresh_token=raw_refresh,
            expires_in=self.settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )
