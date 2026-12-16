"""Integration tests for projects, tasks, search/filtering/pagination, and comments."""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.enums import Role
from tests.factories import (
    add_membership,
    auth_headers,
    create_organization,
    create_project,
    create_user,
)


@pytest.mark.asyncio
async def test_projects_and_tasks_full_workflow(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    admin = await create_user(db_session, email="admin@p4.io")
    member = await create_user(db_session, email="member@p4.io")
    viewer = await create_user(db_session, email="viewer@p4.io")
    org = await create_organization(db_session, owner=admin, slug="p4-org")
    await add_membership(db_session, org=org, user=member, role=Role.MEMBER)
    await add_membership(db_session, org=org, user=viewer, role=Role.VIEWER)

    admin_hdr = auth_headers(admin, test_settings)
    member_hdr = auth_headers(member, test_settings)
    viewer_hdr = auth_headers(viewer, test_settings)

    # Member cannot create a project (403)
    forbidden_proj = await client.post(
        f"/api/v1/orgs/{org.id}/projects",
        json={"name": "Unauthorized"},
        headers=member_hdr,
    )
    assert forbidden_proj.status_code == 403

    # Admin creates project
    proj_resp = await client.post(
        f"/api/v1/orgs/{org.id}/projects",
        json={"name": "SaaS Backend", "description": "FastAPI core"},
        headers=admin_hdr,
    )
    assert proj_resp.status_code == 201
    proj_id = proj_resp.json()["id"]

    # Member creates 3 tasks
    for idx, (title, priority) in enumerate(
        [
            ("Setup JWT auth", "high"),
            ("Write Alembic migration", "urgent"),
            ("Add JWT refresh tests", "low"),
        ]
    ):
        t_resp = await client.post(
            f"/api/v1/orgs/{org.id}/projects/{proj_id}/tasks",
            json={
                "title": title,
                "priority": priority,
                "assignee_id": str(member.id) if idx < 2 else None,
            },
            headers=member_hdr,
        )
        assert t_resp.status_code == 201

    # Viewer cannot create task (403), but can filter/search/paginate
    assert (
        await client.post(
            f"/api/v1/orgs/{org.id}/projects/{proj_id}/tasks",
            json={"title": "Nope"},
            headers=viewer_hdr,
        )
    ).status_code == 403

    search_resp = await client.get(
        f"/api/v1/orgs/{org.id}/projects/{proj_id}/tasks",
        params={
            "search": "JWT",
            "sort_by": "title",
            "sort_order": "asc",
            "page": 1,
            "page_size": 1,
        },
        headers=viewer_hdr,
    )
    assert search_resp.status_code == 200
    body = search_resp.json()
    assert body["total"] == 2
    assert body["pages"] == 2
    assert len(body["items"]) == 1
    assert body["items"][0]["title"] == "Add JWT refresh tests"

    task_id = body["items"][0]["id"]

    # Status workflow transition
    bad_transition = await client.patch(
        f"/api/v1/orgs/{org.id}/tasks/{task_id}/status",
        json={"status": "done"},
        headers=member_hdr,
    )
    assert bad_transition.status_code == 422

    ok_transition = await client.patch(
        f"/api/v1/orgs/{org.id}/tasks/{task_id}/status",
        json={"status": "in_progress"},
        headers=member_hdr,
    )
    assert ok_transition.status_code == 200
    assert ok_transition.json()["status"] == "in_progress"

    # Comments add & list
    cmt_resp = await client.post(
        f"/api/v1/orgs/{org.id}/tasks/{task_id}/comments",
        json={"body": "Started implementation"},
        headers=member_hdr,
    )
    assert cmt_resp.status_code == 201

    cmts_list = await client.get(
        f"/api/v1/orgs/{org.id}/tasks/{task_id}/comments",
        headers=viewer_hdr,
    )
    assert cmts_list.status_code == 200
    assert len(cmts_list.json()) == 1

    # Archive & restore project
    arch_resp = await client.post(
        f"/api/v1/orgs/{org.id}/projects/{proj_id}/archive",
        headers=admin_hdr,
    )
    assert arch_resp.status_code == 200
    assert arch_resp.json()["is_archived"] is True

    # Default listing hides archived projects unless include_archived=true
    list_default = await client.get(
        f"/api/v1/orgs/{org.id}/projects",
        headers=viewer_hdr,
    )
    assert list_default.json()["total"] == 0

    list_incl = await client.get(
        f"/api/v1/orgs/{org.id}/projects",
        params={"include_archived": True},
        headers=viewer_hdr,
    )
    assert list_incl.json()["total"] == 1


@pytest.mark.asyncio
async def test_project_and_task_tenant_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    owner_a = await create_user(db_session, email="pa@iso.io")
    owner_b = await create_user(db_session, email="pb@iso.io")
    org_a = await create_organization(db_session, owner=owner_a, slug="iso-a")
    org_b = await create_organization(db_session, owner=owner_b, slug="iso-b")
    proj_a = await create_project(db_session, org=org_a, created_by=owner_a)

    # Owner B calling Org A route -> 403
    resp = await client.get(
        f"/api/v1/orgs/{org_a.id}/projects/{proj_a.id}",
        headers=auth_headers(owner_b, test_settings),
    )
    assert resp.status_code == 403

    # Owner B calling Org B route with Org A's project_id -> 404 (strictly scoped)
    resp_cross = await client.get(
        f"/api/v1/orgs/{org_b.id}/projects/{proj_a.id}",
        headers=auth_headers(owner_b, test_settings),
    )
    assert resp_cross.status_code == 404
