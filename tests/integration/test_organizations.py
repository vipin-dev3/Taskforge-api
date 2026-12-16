"""Integration tests for organizations, invitations, RBAC, and tenant isolation."""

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
async def test_organization_invitation_and_membership_lifecycle(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    fake_email_dispatcher: FakeEmailDispatcher,
) -> None:
    owner = await create_user(db_session, email="owner@acme.io", full_name="Owner User")
    teammate = await create_user(db_session, email="dev@acme.io", full_name="Dev User")

    # 1. Create organization
    create_resp = await client.post(
        "/api/v1/orgs",
        json={"name": "Acme Corp"},
        headers=auth_headers(owner, test_settings),
    )
    assert create_resp.status_code == 201
    org_id = create_resp.json()["id"]
    assert create_resp.json()["role"] == "owner"

    # 2. Invite teammate
    invite_resp = await client.post(
        f"/api/v1/orgs/{org_id}/invitations",
        json={"email": "dev@acme.io", "role": "member"},
        headers=auth_headers(owner, test_settings),
    )
    assert invite_resp.status_code == 201
    invite_token = fake_email_dispatcher.sent[-1].payload["token"]

    # 3. Teammate accepts invitation
    accept_resp = await client.post(
        "/api/v1/orgs/invitations/accept",
        json={"token": invite_token},
        headers=auth_headers(teammate, test_settings),
    )
    assert accept_resp.status_code == 200
    assert accept_resp.json()["role"] == "member"

    # 4. List members & promote teammate to admin
    members_resp = await client.get(
        f"/api/v1/orgs/{org_id}/members",
        headers=auth_headers(teammate, test_settings),
    )
    assert members_resp.status_code == 200
    assert len(members_resp.json()) == 2

    promote_resp = await client.patch(
        f"/api/v1/orgs/{org_id}/members/{teammate.id}",
        json={"role": "admin"},
        headers=auth_headers(owner, test_settings),
    )
    assert promote_resp.status_code == 200
    assert promote_resp.json()["role"] == "admin"

    # 5. Teammate leaves org
    leave_resp = await client.post(
        f"/api/v1/orgs/{org_id}/leave",
        headers=auth_headers(teammate, test_settings),
    )
    assert leave_resp.status_code == 200


@pytest.mark.asyncio
async def test_rbac_forbidden_and_cross_tenant_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    owner_a = await create_user(db_session, email="ownera@org.io")
    member_a = await create_user(db_session, email="membera@org.io")
    viewer_a = await create_user(db_session, email="viewera@org.io")
    outsider = await create_user(db_session, email="outsider@other.io")

    org_a = await create_organization(db_session, owner=owner_a, name="Org A", slug="org-a")
    await create_organization(db_session, owner=outsider, name="Org B", slug="org-b")
    await add_membership(db_session, org=org_a, user=member_a, role=Role.MEMBER)
    await add_membership(db_session, org=org_a, user=viewer_a, role=Role.VIEWER)

    # Viewer and Member can read org A, but cannot update org or invite members (403)
    assert (
        await client.get(
            f"/api/v1/orgs/{org_a.id}",
            headers=auth_headers(viewer_a, test_settings),
        )
    ).status_code == 200

    for low_priv_user in (member_a, viewer_a):
        headers = auth_headers(low_priv_user, test_settings)
        patch_resp = await client.patch(
            f"/api/v1/orgs/{org_a.id}",
            json={"name": "Hacked"},
            headers=headers,
        )
        assert patch_resp.status_code == 403
        assert patch_resp.json()["error"]["code"] == "insufficient_permissions"

        invite_resp = await client.post(
            f"/api/v1/orgs/{org_a.id}/invitations",
            json={"email": "new@org.io", "role": "member"},
            headers=headers,
        )
        assert invite_resp.status_code == 403

    # Outsider from Org B cannot access Org A at all (403)
    outsider_resp = await client.get(
        f"/api/v1/orgs/{org_a.id}/members",
        headers=auth_headers(outsider, test_settings),
    )
    assert outsider_resp.status_code == 403
    assert outsider_resp.json()["error"]["code"] == "not_organization_member"
