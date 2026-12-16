"""In-app user notification endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import get_current_user, get_notification_service
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.notification import MarkAllReadResponse, NotificationResponse
from app.services.notification_service import NotificationService

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get(
    "",
    response_model=PaginatedResponse[NotificationResponse],
    status_code=status.HTTP_200_OK,
    summary="List notifications for current user",
)
async def list_notifications(
    org_id: uuid.UUID | None = Query(default=None),
    unread_only: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    notification_service: NotificationService = Depends(get_notification_service),
) -> PaginatedResponse[NotificationResponse]:
    return await notification_service.list_notifications(
        current_user.id,
        org_id=org_id,
        unread_only=unread_only,
        page=page,
        page_size=page_size,
    )


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Mark notification as read",
)
async def mark_notification_read(
    notification_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    notification_service: NotificationService = Depends(get_notification_service),
) -> NotificationResponse:
    notification = await notification_service.mark_as_read(
        notification_id, current_user.id
    )
    return NotificationResponse.model_validate(notification)


@router.post(
    "/read-all",
    response_model=MarkAllReadResponse,
    status_code=status.HTTP_200_OK,
    summary="Mark all notifications as read",
)
async def mark_all_notifications_read(
    org_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    notification_service: NotificationService = Depends(get_notification_service),
) -> MarkAllReadResponse:
    updated = await notification_service.mark_all_as_read(
        current_user.id, org_id=org_id
    )
    return MarkAllReadResponse(updated_count=updated)
