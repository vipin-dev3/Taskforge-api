"""Organization and project activity feed endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import get_activity_service, require_role
from app.models.enums import Role
from app.models.organization import Membership
from app.schemas.activity import ActivityLogResponse
from app.schemas.common import PaginatedResponse
from app.services.activity_service import ActivityService

router = APIRouter(prefix="/orgs/{org_id}", tags=["Activity"])


@router.get(
    "/activity",
    response_model=PaginatedResponse[ActivityLogResponse],
    status_code=status.HTTP_200_OK,
    summary="List organization activity feed",
)
async def list_org_activity(
    org_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _membership: Membership = Depends(require_role(Role.VIEWER)),
    activity_service: ActivityService = Depends(get_activity_service),
) -> PaginatedResponse[ActivityLogResponse]:
    return await activity_service.list_org_activity(org_id, page=page, page_size=page_size)


@router.get(
    "/projects/{project_id}/activity",
    response_model=PaginatedResponse[ActivityLogResponse],
    status_code=status.HTTP_200_OK,
    summary="List project activity feed",
)
async def list_project_activity(
    org_id: uuid.UUID,
    project_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _membership: Membership = Depends(require_role(Role.VIEWER)),
    activity_service: ActivityService = Depends(get_activity_service),
) -> PaginatedResponse[ActivityLogResponse]:
    return await activity_service.list_project_activity(
        org_id, project_id, page=page, page_size=page_size
    )
