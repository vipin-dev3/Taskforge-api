"""Unit tests for ProjectService and TaskService."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    BadRequestError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)
from app.models.enums import Role, TaskPriority, TaskStatus
from app.schemas.project import ProjectCreate
from app.schemas.task import CommentCreate, TaskCreate, TaskUpdate
from app.services.project_service import ProjectService
from app.services.task_service import TaskService
from tests.factories import (
    add_membership,
    create_organization,
    create_project,
    create_task,
    create_user,
)


@pytest.mark.asyncio
async def test_project_archive_restore_and_archived_task_block(
    db_session: AsyncSession,
) -> None:
    owner = await create_user(db_session, email="owner@proj.io")
    org = await create_organization(db_session, owner=owner)
    proj_svc = ProjectService(db_session)
    task_svc = TaskService(db_session)

    proj = await proj_svc.create_project(
        org_id=org.id,
        actor_id=owner.id,
        payload=ProjectCreate(name="Alpha", description="Initial"),
    )
    archived = await proj_svc.archive_project(org.id, proj.id)
    assert archived.is_archived is True

    # Creating a task inside an archived project fails
    with pytest.raises(BadRequestError):
        await task_svc.create_task(
            org_id=org.id,
            project_id=proj.id,
            actor_id=owner.id,
            payload=TaskCreate(title="Blocked task"),
        )

    restored = await proj_svc.restore_project(org.id, proj.id)
    assert restored.is_archived is False

    # Soft delete hides project
    await proj_svc.delete_project(org.id, proj.id)
    with pytest.raises(NotFoundError):
        await proj_svc.get_project(org.id, proj.id)


@pytest.mark.asyncio
async def test_task_workflow_and_cross_tenant_assignee_rejection(
    db_session: AsyncSession,
) -> None:
    owner_a = await create_user(db_session, email="a@proj.io")
    outsider = await create_user(db_session, email="b@proj.io")
    org_a = await create_organization(db_session, owner=owner_a, slug="org-a-tasks")
    await create_organization(db_session, owner=outsider, slug="org-b-tasks")
    proj = await create_project(db_session, org=org_a, created_by=owner_a)

    task_svc = TaskService(db_session)

    # Assigning a non-member fails
    with pytest.raises(BadRequestError):
        await task_svc.create_task(
            org_id=org_a.id,
            project_id=proj.id,
            actor_id=owner_a.id,
            payload=TaskCreate(title="Cross tenant", assignee_id=outsider.id),
        )

    task = await task_svc.create_task(
        org_id=org_a.id,
        project_id=proj.id,
        actor_id=owner_a.id,
        payload=TaskCreate(
            title="Workflow task",
            priority=TaskPriority.HIGH,
            assignee_id=owner_a.id,
        ),
    )

    # Skipping todo -> done is invalid
    with pytest.raises(ValidationAppError):
        await task_svc.transition_status(
            org_id=org_a.id, task_id=task.id, target_status=TaskStatus.DONE
        )

    task = await task_svc.transition_status(
        org_id=org_a.id, task_id=task.id, target_status=TaskStatus.IN_PROGRESS
    )
    task = await task_svc.transition_status(
        org_id=org_a.id, task_id=task.id, target_status=TaskStatus.REVIEW
    )
    task = await task_svc.update_task(
        org_id=org_a.id,
        task_id=task.id,
        payload=TaskUpdate(status=TaskStatus.DONE, assignee_id=None),
    )
    assert task.status == TaskStatus.DONE
    assert task.assignee_id is None


@pytest.mark.asyncio
async def test_comment_delete_permissions(db_session: AsyncSession) -> None:
    owner = await create_user(db_session, email="o@cmt.io")
    m1 = await create_user(db_session, email="m1@cmt.io")
    m2 = await create_user(db_session, email="m2@cmt.io")
    org = await create_organization(db_session, owner=owner)
    m1_mem = await add_membership(db_session, org=org, user=m1, role=Role.MEMBER)
    m2_mem = await add_membership(db_session, org=org, user=m2, role=Role.MEMBER)
    proj = await create_project(db_session, org=org, created_by=owner)
    task = await create_task(db_session, org=org, project=proj, created_by=owner)

    task_svc = TaskService(db_session)
    comment = await task_svc.add_comment(
        org_id=org.id,
        task_id=task.id,
        author_id=m1.id,
        payload=CommentCreate(body="My note"),
    )

    # m2 cannot delete m1's comment
    with pytest.raises(ForbiddenError):
        await task_svc.delete_comment(
            org_id=org.id,
            task_id=task.id,
            comment_id=comment.id,
            actor_membership=m2_mem,
        )

    # m1 can delete their own comment
    await task_svc.delete_comment(
        org_id=org.id,
        task_id=task.id,
        comment_id=comment.id,
        actor_membership=m1_mem,
    )
    assert await task_svc.list_comments(org.id, task.id) == []
