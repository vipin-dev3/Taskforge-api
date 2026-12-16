"""Repository for User, RefreshToken, and AuthToken persistence."""

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import AuthTokenType
from app.models.user import AuthToken, RefreshToken, User


class UserRepository:
    """Data access methods for user accounts."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        """Fetch an active (non-soft-deleted) user by ID."""
        stmt = select(User).where(User.id == user_id, User.deleted_at.is_(None))
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        """Fetch a non-soft-deleted user by normalized lowercase email."""
        normalized = email.strip().lower()
        stmt = select(User).where(User.email == normalized, User.deleted_at.is_(None))
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create(
        self,
        *,
        email: str,
        hashed_password: str,
        full_name: str,
        is_verified: bool = False,
    ) -> User:
        """Persist a new User record and flush to assign its ID."""
        user = User(
            email=email.strip().lower(),
            hashed_password=hashed_password,
            full_name=full_name.strip(),
            is_active=True,
            is_verified=is_verified,
        )
        self.session.add(user)
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def mark_verified(self, user: User) -> User:
        """Mark user's email address as verified."""
        user.is_verified = True
        await self.session.flush()
        return user

    async def update_password(self, user: User, hashed_password: str) -> User:
        """Update the user's hashed password."""
        user.hashed_password = hashed_password
        await self.session.flush()
        return user


class TokenRepository:
    """Data access methods for refresh tokens and single-use auth tokens."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_refresh_token(
        self,
        *,
        user_id: uuid.UUID,
        token_hash: str,
        expires_at: datetime,
    ) -> RefreshToken:
        """Persist a hashed refresh token."""
        token = RefreshToken(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        self.session.add(token)
        await self.session.flush()
        return token

    async def get_refresh_token_by_hash(self, token_hash: str) -> RefreshToken | None:
        """Fetch a refresh token record by its SHA-256 hash."""
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def revoke_refresh_token(self, token: RefreshToken, revoked_at: datetime) -> None:
        """Mark a single refresh token as revoked."""
        token.revoked_at = revoked_at
        await self.session.flush()

    async def revoke_all_user_refresh_tokens(
        self, user_id: uuid.UUID, revoked_at: datetime
    ) -> None:
        """Revoke all currently active refresh tokens belonging to a user."""
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=revoked_at)
        )
        await self.session.execute(stmt)
        await self.session.flush()

    async def create_auth_token(
        self,
        *,
        user_id: uuid.UUID,
        token_type: AuthTokenType,
        token_hash: str,
        expires_at: datetime,
    ) -> AuthToken:
        """Persist a single-use verification or password-reset token."""
        token = AuthToken(
            user_id=user_id,
            token_type=token_type,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        self.session.add(token)
        await self.session.flush()
        return token

    async def get_auth_token_by_hash(
        self, token_hash: str, token_type: AuthTokenType
    ) -> AuthToken | None:
        """Fetch a single-use auth token by hash and purpose."""
        stmt = select(AuthToken).where(
            AuthToken.token_hash == token_hash,
            AuthToken.token_type == token_type,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def mark_auth_token_used(self, token: AuthToken, used_at: datetime) -> None:
        """Mark a single-use auth token as consumed."""
        token.used_at = used_at
        await self.session.flush()
