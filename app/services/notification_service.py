"""Service for listing and acknowledging in-app user notifications."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.core.security import utc_now
from app.models.notification import Notification
from app.repositories.notification_repository import NotificationRepository
from app.schemas.common import PaginatedResponse
from app.schemas.notification import NotificationResponse


class NotificationService:
    """Manages user-scoped in-app notifications."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.notifications = NotificationRepository(session)

    async def list_notifications(
        self,
        user_id: uuid.UUID,
        *,
        org_id: uuid.UUID | None = None,
        unread_only: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> PaginatedResponse[NotificationResponse]:
        items, total = await self.notifications.list_for_user(
            user_id,
            org_id=org_id,
            unread_only=unread_only,
            page=page,
            page_size=page_size,
        )
        return PaginatedResponse.create(
            items=[NotificationResponse.model_validate(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
        )

    async def mark_as_read(
        self, notification_id: uuid.UUID, user_id: uuid.UUID
    ) -> Notification:
        notification = await self.notifications.get_by_id_for_user(
            notification_id, user_id
        )
        if notification is None:
            raise NotFoundError("Notification not found", code="notification_not_found")
        updated = await self.notifications.mark_read(notification, utc_now())
        await self.session.commit()
        return updated

    async def mark_all_as_read(
        self, user_id: uuid.UUID, *, org_id: uuid.UUID | None = None
    ) -> int:
        count = await self.notifications.mark_all_read(
            user_id, utc_now(), org_id=org_id
        )
        await self.session.commit()
        return count
