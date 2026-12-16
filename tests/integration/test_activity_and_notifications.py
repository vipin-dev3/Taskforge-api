"""Integration tests for activity feed and in-app notifications."""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.enums import Role
from tests.factories import (
    FakeEmailDispatcher,
    add_membership,
    auth_headers,
    create_organization,
    create_user,
)


@pytest.mark.asyncio
async def test_activity_feed_and_assignment_notifications(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    fake_email_dispatcher: FakeEmailDispatcher,
) -> None:
    owner = await create_user(db_session, email="owner@act.io", full_name="Owner")
    assignee = await create_user(db_session, email="dev@act.io", full_name="Dev")
    org = await create_organization(db_session, owner=owner, name="Act Org", slug="act-org")
    await add_membership(db_session, org=org, user=assignee, role=Role.MEMBER)

    owner_hdr = auth_headers(owner, test_settings)
    assignee_hdr = auth_headers(assignee, test_settings)

    # Create project
    proj_resp = await client.post(
        f"/api/v1/orgs/{org.id}/projects",
        json={"name": "Observability"},
        headers=owner_hdr,
    )
    assert proj_resp.status_code == 201
    proj_id = proj_resp.json()["id"]

    # Create task assigned to dev -> creates activity + notification + dispatches email
    task_resp = await client.post(
        f"/api/v1/orgs/{org.id}/projects/{proj_id}/tasks",
        json={
            "title": "Wire notifications",
            "priority": "high",
            "assignee_id": str(assignee.id),
        },
        headers=owner_hdr,
    )
    assert task_resp.status_code == 201
    task_id = task_resp.json()["id"]

    assert any(
        e.template == "task_assigned" and e.to_email == "dev@act.io"
        for e in fake_email_dispatcher.sent
    )

    # Transition status and add comment
    await client.patch(
        f"/api/v1/orgs/{org.id}/tasks/{task_id}/status",
        json={"status": "in_progress"},
        headers=assignee_hdr,
    )
    await client.post(
        f"/api/v1/orgs/{org.id}/tasks/{task_id}/comments",
        json={"body": "Working on it"},
        headers=assignee_hdr,
    )

    # Project activity feed captures project.created, task.created, task.assigned, status, comment
    proj_act = await client.get(
        f"/api/v1/orgs/{org.id}/projects/{proj_id}/activity",
        headers=assignee_hdr,
    )
    assert proj_act.status_code == 200
    actions = [item["action"] for item in proj_act.json()["items"]]
    assert "project.created" in actions
    assert "task.created" in actions
    assert "task.assigned" in actions
    assert "task.status_changed" in actions
    assert "comment.added" in actions

    # Assignee sees unread notification
    notif_resp = await client.get(
        "/api/v1/notifications",
        params={"unread_only": True},
        headers=assignee_hdr,
    )
    assert notif_resp.status_code == 200
    notif_data = notif_resp.json()
    assert notif_data["total"] == 1
    notif_id = notif_data["items"][0]["id"]

    # Owner cannot mark assignee's notification as read (404)
    wrong_user = await client.patch(
        f"/api/v1/notifications/{notif_id}/read",
        headers=owner_hdr,
    )
    assert wrong_user.status_code == 404

    # Assignee marks notification as read
    read_resp = await client.patch(
        f"/api/v1/notifications/{notif_id}/read",
        headers=assignee_hdr,
    )
    assert read_resp.status_code == 200
    assert read_resp.json()["is_read"] is True

    # Mark-all-read returns 0 since already read
    read_all = await client.post("/api/v1/notifications/read-all", headers=assignee_hdr)
    assert read_all.status_code == 200
    assert read_all.json()["updated_count"] == 0
