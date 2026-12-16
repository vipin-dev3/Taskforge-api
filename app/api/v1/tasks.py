"""Organization-scoped task and comment endpoints."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_task_service, require_role
from app.models.enums import Role, TaskPriority, TaskStatus
from app.models.organization import Membership
from app.schemas.common import PaginatedResponse
from app.schemas.task import (
    CommentCreate,
    CommentResponse,
    TaskCreate,
    TaskListParams,
    TaskResponse,
    TaskStatusUpdate,
    TaskUpdate,
)
from app.services.task_service import TaskService

router = APIRouter(prefix="/orgs/{org_id}", tags=["Tasks"])


def _task_list_params(
    task_status: TaskStatus | None = Query(default=None, alias="status"),
    priority: TaskPriority | None = Query(default=None),
    assignee_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    sort_by: Literal["created_at", "updated_at", "due_date", "priority", "status", "title"] = Query(
        default="created_at"
    ),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> TaskListParams:
    return TaskListParams(
        status=task_status,
        priority=priority,
        assignee_id=assignee_id,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/projects/{project_id}/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create task in project",
)
async def create_task(
    org_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: TaskCreate,
    membership: Membership = Depends(require_role(Role.MEMBER)),
    task_service: TaskService = Depends(get_task_service),
) -> TaskResponse:
    task = await task_service.create_task(
        org_id=org_id,
        project_id=project_id,
        actor_id=membership.user_id,
        payload=payload,
    )
    return TaskResponse.model_validate(task)


@router.get(
    "/projects/{project_id}/tasks",
    response_model=PaginatedResponse[TaskResponse],
    status_code=status.HTTP_200_OK,
    summary="List tasks in project",
)
async def list_project_tasks(
    org_id: uuid.UUID,
    project_id: uuid.UUID,
    params: TaskListParams = Depends(_task_list_params),
    _membership: Membership = Depends(require_role(Role.VIEWER)),
    task_service: TaskService = Depends(get_task_service),
) -> PaginatedResponse[TaskResponse]:
    return await task_service.list_tasks(
        org_id=org_id,
        project_id=project_id,
        params=params,
    )


@router.get(
    "/tasks",
    response_model=PaginatedResponse[TaskResponse],
    status_code=status.HTTP_200_OK,
    summary="List all tasks across organization",
)
async def list_org_tasks(
    org_id: uuid.UUID,
    params: TaskListParams = Depends(_task_list_params),
    _membership: Membership = Depends(require_role(Role.VIEWER)),
    task_service: TaskService = Depends(get_task_service),
) -> PaginatedResponse[TaskResponse]:
    return await task_service.list_tasks(org_id=org_id, params=params)


@router.get(
    "/tasks/{task_id}",
    response_model=TaskResponse,
    status_code=status.HTTP_200_OK,
    summary="Get task details",
)
async def get_task(
    org_id: uuid.UUID,
    task_id: uuid.UUID,
    _membership: Membership = Depends(require_role(Role.VIEWER)),
    task_service: TaskService = Depends(get_task_service),
) -> TaskResponse:
    task = await task_service.get_task(org_id, task_id)
    return TaskResponse.model_validate(task)


@router.patch(
    "/tasks/{task_id}",
    response_model=TaskResponse,
    status_code=status.HTTP_200_OK,
    summary="Update task",
)
async def update_task(
    org_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: TaskUpdate,
    membership: Membership = Depends(require_role(Role.MEMBER)),
    task_service: TaskService = Depends(get_task_service),
) -> TaskResponse:
    task = await task_service.update_task(
        org_id=org_id,
        task_id=task_id,
        payload=payload,
        actor_id=membership.user_id,
    )
    return TaskResponse.model_validate(task)


@router.patch(
    "/tasks/{task_id}/status",
    response_model=TaskResponse,
    status_code=status.HTTP_200_OK,
    summary="Transition task workflow status",
)
async def transition_task_status(
    org_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: TaskStatusUpdate,
    membership: Membership = Depends(require_role(Role.MEMBER)),
    task_service: TaskService = Depends(get_task_service),
) -> TaskResponse:
    task = await task_service.transition_status(
        org_id=org_id,
        task_id=task_id,
        target_status=payload.status,
        actor_id=membership.user_id,
    )
    return TaskResponse.model_validate(task)


@router.delete(
    "/tasks/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft-delete task",
)
async def delete_task(
    org_id: uuid.UUID,
    task_id: uuid.UUID,
    membership: Membership = Depends(require_role(Role.ADMIN)),
    task_service: TaskService = Depends(get_task_service),
) -> Response:
    await task_service.delete_task(org_id, task_id, actor_id=membership.user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/tasks/{task_id}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add comment to task",
)
async def add_comment(
    org_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: CommentCreate,
    membership: Membership = Depends(require_role(Role.MEMBER)),
    task_service: TaskService = Depends(get_task_service),
) -> CommentResponse:
    comment = await task_service.add_comment(
        org_id=org_id,
        task_id=task_id,
        author_id=membership.user_id,
        payload=payload,
    )
    return CommentResponse.model_validate(comment)


@router.get(
    "/tasks/{task_id}/comments",
    response_model=list[CommentResponse],
    status_code=status.HTTP_200_OK,
    summary="List task comments",
)
async def list_comments(
    org_id: uuid.UUID,
    task_id: uuid.UUID,
    _membership: Membership = Depends(require_role(Role.VIEWER)),
    task_service: TaskService = Depends(get_task_service),
) -> list[CommentResponse]:
    comments = await task_service.list_comments(org_id, task_id)
    return [CommentResponse.model_validate(c) for c in comments]


@router.delete(
    "/tasks/{task_id}/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete task comment",
)
async def delete_comment(
    org_id: uuid.UUID,
    task_id: uuid.UUID,
    comment_id: uuid.UUID,
    membership: Membership = Depends(require_role(Role.MEMBER)),
    task_service: TaskService = Depends(get_task_service),
) -> Response:
    await task_service.delete_comment(
        org_id=org_id,
        task_id=task_id,
        comment_id=comment_id,
        actor_membership=membership,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
