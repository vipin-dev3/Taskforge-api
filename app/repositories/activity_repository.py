"""Repository for organization- and project-scoped activity logs."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import ActivityLog


class ActivityRepository:
    """Data access methods for immutable audit activity logs."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        org_id: uuid.UUID,
        action: str,
        actor_id: uuid.UUID | None = None,
        project_id: uuid.UUID | None = None,
        task_id: uuid.UUID | None = None,
        details: dict[str, Any] | None = None,
    ) -> ActivityLog:
        entry = ActivityLog(
            organization_id=org_id,
            project_id=project_id,
            task_id=task_id,
            actor_id=actor_id,
            action=action,
            details=details or {},
        )
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def list_logs(
        self,
        org_id: uuid.UUID,
        *,
        project_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[ActivityLog], int]:
        filters = [ActivityLog.organization_id == org_id]
        if project_id is not None:
            filters.append(ActivityLog.project_id == project_id)

        total = int(
            (await self.session.execute(select(func.count(ActivityLog.id)).where(*filters)))
            .scalar_one()
        )
        stmt = (
            select(ActivityLog)
            .where(*filters)
            .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all()), total
