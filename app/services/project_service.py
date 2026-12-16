"""Project domain service scoped to an organization."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.redis import CacheService
from app.core.security import utc_now
from app.models.enums import ActivityAction
from app.models.project import Project
from app.repositories.activity_repository import ActivityRepository
from app.repositories.project_repository import ProjectRepository
from app.schemas.common import PaginatedResponse
from app.schemas.project import ProjectCreate, ProjectResponse, ProjectUpdate


class ProjectService:
    """Manages project CRUD, archiving/restoring, and soft deletion."""

    def __init__(self, session: AsyncSession, cache: CacheService | None = None) -> None:
        self.session = session
        self.projects = ProjectRepository(session)
        self.activities = ActivityRepository(session)
        self.cache = cache

    async def create_project(
        self,
        *,
        org_id: uuid.UUID,
        actor_id: uuid.UUID,
        payload: ProjectCreate,
    ) -> Project:
        """Create a new project inside the organization."""
        project = await self.projects.create(
            org_id=org_id,
            name=payload.name,
            description=payload.description,
            created_by=actor_id,
        )
        await self.activities.create(
            org_id=org_id,
            project_id=project.id,
            actor_id=actor_id,
            action=ActivityAction.PROJECT_CREATED.value,
            details={"name": project.name},
        )
        await self.session.commit()
        if self.cache is not None:
            await self.cache.invalidate_org(org_id)
        return project

    async def list_projects(
        self,
        org_id: uuid.UUID,
        *,
        include_archived: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> PaginatedResponse[ProjectResponse]:
        """List projects belonging to the organization."""
        cache_key: str | None = None
        if self.cache is not None:
            cache_key = await self.cache.build_org_key(
                org_id,
                "projects",
                include_archived=include_archived,
                page=page,
                page_size=page_size,
            )
            cached = await self.cache.get_json(cache_key)
            if cached is not None:
                return PaginatedResponse[ProjectResponse].model_validate(cached)

        items, total = await self.projects.list_for_org(
            org_id,
            include_archived=include_archived,
            page=page,
            page_size=page_size,
        )
        result = PaginatedResponse.create(
            items=[ProjectResponse.model_validate(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
        )
        if self.cache is not None and cache_key is not None:
            await self.cache.set_json(cache_key, result.model_dump(mode="json"))
        return result

    async def get_project(self, org_id: uuid.UUID, project_id: uuid.UUID) -> Project:
        """Fetch an active project scoped to the organization."""
        project = await self.projects.get_by_id(org_id, project_id)
        if project is None:
            raise NotFoundError("Project not found", code="project_not_found")
        return project

    async def update_project(
        self,
        *,
        org_id: uuid.UUID,
        project_id: uuid.UUID,
        payload: ProjectUpdate,
        actor_id: uuid.UUID | None = None,
    ) -> Project:
        """Update project name and/or description."""
        project = await self.get_project(org_id, project_id)
        updated = await self.projects.update(
            project,
            name=payload.name,
            description=payload.description,
            description_provided="description" in payload.model_fields_set,
        )
        await self.activities.create(
            org_id=org_id,
            project_id=updated.id,
            actor_id=actor_id,
            action=ActivityAction.PROJECT_UPDATED.value,
            details={"name": updated.name},
        )
        await self.session.commit()
        if self.cache is not None:
            await self.cache.invalidate_org(org_id)
        return updated

    async def archive_project(
        self,
        org_id: uuid.UUID,
        project_id: uuid.UUID,
        *,
        actor_id: uuid.UUID | None = None,
    ) -> Project:
        """Archive an active project."""
        project = await self.get_project(org_id, project_id)
        if project.is_archived:
            raise BadRequestError("Project is already archived", code="already_archived")
        archived = await self.projects.set_archived(
            project, archived=True, archived_at=utc_now()
        )
        await self.activities.create(
            org_id=org_id,
            project_id=archived.id,
            actor_id=actor_id,
            action=ActivityAction.PROJECT_ARCHIVED.value,
            details={"name": archived.name},
        )
        await self.session.commit()
        if self.cache is not None:
            await self.cache.invalidate_org(org_id)
        return archived

    async def restore_project(
        self,
        org_id: uuid.UUID,
        project_id: uuid.UUID,
        *,
        actor_id: uuid.UUID | None = None,
    ) -> Project:
        """Restore an archived project."""
        project = await self.get_project(org_id, project_id)
        if not project.is_archived:
            raise BadRequestError("Project is not archived", code="not_archived")
        restored = await self.projects.set_archived(
            project, archived=False, archived_at=None
        )
        await self.activities.create(
            org_id=org_id,
            project_id=restored.id,
            actor_id=actor_id,
            action=ActivityAction.PROJECT_RESTORED.value,
            details={"name": restored.name},
        )
        await self.session.commit()
        if self.cache is not None:
            await self.cache.invalidate_org(org_id)
        return restored

    async def delete_project(
        self,
        org_id: uuid.UUID,
        project_id: uuid.UUID,
        *,
        actor_id: uuid.UUID | None = None,
    ) -> None:
        """Soft-delete a project."""
        project = await self.get_project(org_id, project_id)
        await self.projects.soft_delete(project, utc_now())
        await self.activities.create(
            org_id=org_id,
            project_id=project.id,
            actor_id=actor_id,
            action=ActivityAction.PROJECT_DELETED.value,
            details={"name": project.name},
        )
        await self.session.commit()
        if self.cache is not None:
            await self.cache.invalidate_org(org_id)
