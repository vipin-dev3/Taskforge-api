"""Additional integration tests covering remaining endpoints and demo seeding."""

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.seed import seed_demo_data
from app.models.enums import Role
from app.models.organization import Organization
from app.models.task import Task
from tests.factories import (
    FakeAsyncRedis,
    add_membership,
    auth_headers,
    create_organization,
    create_project,
    create_user,
)


@pytest.mark.asyncio
async def test_remaining_org_project_task_and_notification_endpoints(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    fake_redis: FakeAsyncRedis,
) -> None:
    owner = await create_user(db_session, email="owner@edge.io", full_name="Owner")
    member = await create_user(db_session, email="member@edge.io", full_name="Member")
    org = await create_organization(db_session, owner=owner, name="Edge Org", slug="edge-org")
    await add_membership(db_session, org=org, user=member, role=Role.MEMBER)
    headers = auth_headers(owner, test_settings)
    member_hdr = auth_headers(member, test_settings)

    # List user orgs & update org
    orgs_resp = await client.get("/api/v1/orgs", headers=headers)
    assert orgs_resp.status_code == 200
    assert len(orgs_resp.json()) == 1

    upd_org = await client.patch(
        f"/api/v1/orgs/{org.id}",
        json={"name": "Edge Org Updated"},
        headers=headers,
    )
    assert upd_org.status_code == 200
    assert upd_org.json()["name"] == "Edge Org Updated"

    # Invite, list invitations, revoke invitation
    inv_resp = await client.post(
        f"/api/v1/orgs/{org.id}/invitations",
        json={"email": "pending@edge.io", "role": "viewer"},
        headers=headers,
    )
    assert inv_resp.status_code == 201
    inv_id = inv_resp.json()["id"]

    inv_list = await client.get(f"/api/v1/orgs/{org.id}/invitations", headers=headers)
    assert inv_list.status_code == 200
    assert len(inv_list.json()) == 1

    rev_resp = await client.delete(
        f"/api/v1/orgs/{org.id}/invitations/{inv_id}", headers=headers
    )
    assert rev_resp.status_code == 204

    # Project update, archive, restore, delete
    proj = await create_project(db_session, org=org, created_by=owner, name="Edge Project")
    upd_proj = await client.patch(
        f"/api/v1/orgs/{org.id}/projects/{proj.id}",
        json={"name": "Edge Project v2", "description": None},
        headers=headers,
    )
    assert upd_proj.status_code == 200
    assert upd_proj.json()["description"] is None

    await client.post(f"/api/v1/orgs/{org.id}/projects/{proj.id}/archive", headers=headers)
    restore_resp = await client.post(
        f"/api/v1/orgs/{org.id}/projects/{proj.id}/restore", headers=headers
    )
    assert restore_resp.status_code == 200
    assert restore_resp.json()["is_archived"] is False

    # Task create, org-wide list (populates task cache), get, update, comment delete, task delete
    task_resp = await client.post(
        f"/api/v1/orgs/{org.id}/projects/{proj.id}/tasks",
        json={"title": "Cacheable Task", "assignee_id": str(member.id)},
        headers=headers,
    )
    assert task_resp.status_code == 201
    task_id = task_resp.json()["id"]

    org_tasks_1 = await client.get(f"/api/v1/orgs/{org.id}/tasks", headers=headers)
    assert org_tasks_1.status_code == 200
    assert org_tasks_1.json()["total"] == 1
    assert any(f":org:{org.id}:tasks:" in k for k in fake_redis.store)

    # Cached second call
    org_tasks_2 = await client.get(f"/api/v1/orgs/{org.id}/tasks", headers=headers)
    assert org_tasks_2.json()["total"] == 1

    get_t = await client.get(f"/api/v1/orgs/{org.id}/tasks/{task_id}", headers=headers)
    assert get_t.status_code == 200

    upd_t = await client.patch(
        f"/api/v1/orgs/{org.id}/tasks/{task_id}",
        json={"title": "Renamed Task", "priority": "urgent", "status": "in_progress"},
        headers=headers,
    )
    assert upd_t.status_code == 200
    assert upd_t.json()["status"] == "in_progress"

    # Comment create and delete
    cmt = await client.post(
        f"/api/v1/orgs/{org.id}/tasks/{task_id}/comments",
        json={"body": "Temporary comment"},
        headers=member_hdr,
    )
    assert cmt.status_code == 201
    cmt_id = cmt.json()["id"]

    del_cmt = await client.delete(
        f"/api/v1/orgs/{org.id}/tasks/{task_id}/comments/{cmt_id}",
        headers=member_hdr,
    )
    assert del_cmt.status_code == 204

    # Org activity feed
    act_resp = await client.get(f"/api/v1/orgs/{org.id}/activity", headers=headers)
    assert act_resp.status_code == 200
    assert act_resp.json()["total"] >= 4

    # Member marks all notifications read (1 unread from task assignment)
    read_all = await client.post("/api/v1/notifications/read-all", headers=member_hdr)
    assert read_all.status_code == 200
    assert read_all.json()["updated_count"] == 1

    # Delete task, remove member, delete project
    assert (
        await client.delete(f"/api/v1/orgs/{org.id}/tasks/{task_id}", headers=headers)
    ).status_code == 204
    assert (
        await client.delete(f"/api/v1/orgs/{org.id}/members/{member.id}", headers=headers)
    ).status_code == 204
    assert (
        await client.delete(f"/api/v1/orgs/{org.id}/projects/{proj.id}", headers=headers)
    ).status_code == 204


@pytest.mark.asyncio
async def test_seed_demo_data_is_idempotent(db_session: AsyncSession) -> None:
    await seed_demo_data(db_session)
    await seed_demo_data(db_session)

    org_count = int(
        (await db_session.execute(select(func.count(Organization.id)))).scalar_one()
    )
    task_count = int(
        (await db_session.execute(select(func.count(Task.id)))).scalar_one()
    )
    assert org_count == 1
    assert task_count == 4
