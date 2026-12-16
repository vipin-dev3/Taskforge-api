"""Repository for organization-scoped Project persistence."""

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project import Project


class ProjectRepository:
    """Data access for projects, strictly scoped by organization_id."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        org_id: uuid.UUID,
        name: str,
        description: str | None,
        created_by: uuid.UUID,
    ) -> Project:
        project = Project(
            organization_id=org_id,
            name=name.strip(),
            description=description,
            created_by=created_by,
        )
        self.session.add(project)
        await self.session.flush()
        await self.session.refresh(project)
        return project

    async def get_by_id(
        self, org_id: uuid.UUID, project_id: uuid.UUID
    ) -> Project | None:
        stmt = select(Project).where(
            Project.id == project_id,
            Project.organization_id == org_id,
            Project.deleted_at.is_(None),
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_org(
        self,
        org_id: uuid.UUID,
        *,
        include_archived: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Project], int]:
        filters = [
            Project.organization_id == org_id,
            Project.deleted_at.is_(None),
        ]
        if not include_archived:
            filters.append(Project.is_archived.is_(False))

        count_stmt = select(func.count(Project.id)).where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one())

        stmt = (
            select(Project)
            .where(*filters)
            .order_by(Project.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all()), total

    async def update(
        self,
        project: Project,
        *,
        name: str | None = None,
        description: str | None = None,
        description_provided: bool = False,
    ) -> Project:
        if name is not None:
            project.name = name.strip()
        if description_provided:
            project.description = description
        await self.session.flush()
        await self.session.refresh(project)
        return project

    async def set_archived(
        self,
        project: Project,
        *,
        archived: bool,
        archived_at: datetime | None,
    ) -> Project:
        project.is_archived = archived
        project.archived_at = archived_at
        await self.session.flush()
        await self.session.refresh(project)
        return project

    async def soft_delete(self, project: Project, deleted_at: datetime) -> None:
        project.deleted_at = deleted_at
        await self.session.flush()
