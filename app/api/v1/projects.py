"""Organization-scoped project endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_project_service, require_role
from app.models.enums import Role
from app.models.organization import Membership
from app.schemas.common import PaginatedResponse
from app.schemas.project import ProjectCreate, ProjectResponse, ProjectUpdate
from app.services.project_service import ProjectService

router = APIRouter(prefix="/orgs/{org_id}/projects", tags=["Projects"])


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create project",
    description="Creates a project inside the organization (requires Admin or Owner).",
)
async def create_project(
    org_id: uuid.UUID,
    payload: ProjectCreate,
    membership: Membership = Depends(require_role(Role.ADMIN)),
    project_service: ProjectService = Depends(get_project_service),
) -> ProjectResponse:
    project = await project_service.create_project(
        org_id=org_id,
        actor_id=membership.user_id,
        payload=payload,
    )
    return ProjectResponse.model_validate(project)


@router.get(
    "",
    response_model=PaginatedResponse[ProjectResponse],
    status_code=status.HTTP_200_OK,
    summary="List projects",
)
async def list_projects(
    org_id: uuid.UUID,
    include_archived: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _membership: Membership = Depends(require_role(Role.VIEWER)),
    project_service: ProjectService = Depends(get_project_service),
) -> PaginatedResponse[ProjectResponse]:
    return await project_service.list_projects(
        org_id,
        include_archived=include_archived,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
    status_code=status.HTTP_200_OK,
    summary="Get project",
)
async def get_project(
    org_id: uuid.UUID,
    project_id: uuid.UUID,
    _membership: Membership = Depends(require_role(Role.VIEWER)),
    project_service: ProjectService = Depends(get_project_service),
) -> ProjectResponse:
    project = await project_service.get_project(org_id, project_id)
    return ProjectResponse.model_validate(project)


@router.patch(
    "/{project_id}",
    response_model=ProjectResponse,
    status_code=status.HTTP_200_OK,
    summary="Update project",
)
async def update_project(
    org_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    membership: Membership = Depends(require_role(Role.ADMIN)),
    project_service: ProjectService = Depends(get_project_service),
) -> ProjectResponse:
    project = await project_service.update_project(
        org_id=org_id,
        project_id=project_id,
        payload=payload,
        actor_id=membership.user_id,
    )
    return ProjectResponse.model_validate(project)


@router.post(
    "/{project_id}/archive",
    response_model=ProjectResponse,
    status_code=status.HTTP_200_OK,
    summary="Archive project",
)
async def archive_project(
    org_id: uuid.UUID,
    project_id: uuid.UUID,
    membership: Membership = Depends(require_role(Role.ADMIN)),
    project_service: ProjectService = Depends(get_project_service),
) -> ProjectResponse:
    project = await project_service.archive_project(
        org_id, project_id, actor_id=membership.user_id
    )
    return ProjectResponse.model_validate(project)


@router.post(
    "/{project_id}/restore",
    response_model=ProjectResponse,
    status_code=status.HTTP_200_OK,
    summary="Restore archived project",
)
async def restore_project(
    org_id: uuid.UUID,
    project_id: uuid.UUID,
    membership: Membership = Depends(require_role(Role.ADMIN)),
    project_service: ProjectService = Depends(get_project_service),
) -> ProjectResponse:
    project = await project_service.restore_project(
        org_id, project_id, actor_id=membership.user_id
    )
    return ProjectResponse.model_validate(project)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft-delete project",
)
async def delete_project(
    org_id: uuid.UUID,
    project_id: uuid.UUID,
    membership: Membership = Depends(require_role(Role.ADMIN)),
    project_service: ProjectService = Depends(get_project_service),
) -> Response:
    await project_service.delete_project(org_id, project_id, actor_id=membership.user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
