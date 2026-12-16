"""Repository for in-app user notifications."""

import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification


class NotificationRepository:
    """Data access methods for user notifications."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        org_id: uuid.UUID,
        user_id: uuid.UUID,
        notification_type: str,
        title: str,
        message: str,
        resource_type: str | None = None,
        resource_id: uuid.UUID | None = None,
    ) -> Notification:
        notification = Notification(
            organization_id=org_id,
            user_id=user_id,
            type=notification_type,
            title=title,
            message=message,
            resource_type=resource_type,
            resource_id=resource_id,
            is_read=False,
        )
        self.session.add(notification)
        await self.session.flush()
        return notification

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        *,
        org_id: uuid.UUID | None = None,
        unread_only: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Notification], int]:
        filters = [Notification.user_id == user_id]
        if org_id is not None:
            filters.append(Notification.organization_id == org_id)
        if unread_only:
            filters.append(Notification.is_read.is_(False))

        total = int(
            (await self.session.execute(select(func.count(Notification.id)).where(*filters)))
            .scalar_one()
        )
        stmt = (
            select(Notification)
            .where(*filters)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all()), total

    async def get_by_id_for_user(
        self, notification_id: uuid.UUID, user_id: uuid.UUID
    ) -> Notification | None:
        stmt = select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def mark_read(
        self, notification: Notification, read_at: datetime
    ) -> Notification:
        if not notification.is_read:
            notification.is_read = True
            notification.read_at = read_at
            await self.session.flush()
            await self.session.refresh(notification)
        return notification

    async def mark_all_read(
        self,
        user_id: uuid.UUID,
        read_at: datetime,
        *,
        org_id: uuid.UUID | None = None,
    ) -> int:
        filters = [
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        ]
        if org_id is not None:
            filters.append(Notification.organization_id == org_id)
        stmt = (
            update(Notification)
            .where(*filters)
            .values(is_read=True, read_at=read_at)
        )
        result = await self.session.execute(stmt)
        await self.session.flush()
        return int(getattr(result, "rowcount", 0) or 0)
