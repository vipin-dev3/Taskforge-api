"""Service for querying organization and project activity feeds."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.repositories.activity_repository import ActivityRepository
from app.repositories.project_repository import ProjectRepository
from app.schemas.activity import ActivityLogResponse
from app.schemas.common import PaginatedResponse


class ActivityService:
    """Provides read access to organization and project activity streams."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.activities = ActivityRepository(session)
        self.projects = ProjectRepository(session)

    async def list_org_activity(
        self, org_id: uuid.UUID, *, page: int = 1, page_size: int = 20
    ) -> PaginatedResponse[ActivityLogResponse]:
        items, total = await self.activities.list_logs(
            org_id, page=page, page_size=page_size
        )
        return PaginatedResponse.create(
            items=[ActivityLogResponse.model_validate(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
        )

    async def list_project_activity(
        self,
        org_id: uuid.UUID,
        project_id: uuid.UUID,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> PaginatedResponse[ActivityLogResponse]:
        project = await self.projects.get_by_id(org_id, project_id)
        if project is None:
            raise NotFoundError("Project not found", code="project_not_found")
        items, total = await self.activities.list_logs(
            org_id, project_id=project_id, page=page, page_size=page_size
        )
        return PaginatedResponse.create(
            items=[ActivityLogResponse.model_validate(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
        )
