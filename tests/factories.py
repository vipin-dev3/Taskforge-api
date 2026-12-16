"""Test factories and fake adapters for unit and integration tests."""

from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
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
