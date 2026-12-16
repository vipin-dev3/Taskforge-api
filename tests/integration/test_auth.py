"""Integration tests for /api/v1/auth endpoints."""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from tests.factories import FakeEmailDispatcher, create_user


@pytest.mark.asyncio
async def test_full_auth_lifecycle(
    client: AsyncClient,
    fake_email_dispatcher: FakeEmailDispatcher,
) -> None:
    # 1. Register
    reg_resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@acme.io",
            "password": "StrongPassword!1",
            "full_name": "Alice Johnson",
        },
    )
    assert reg_resp.status_code == 201
    reg_data = reg_resp.json()
    assert reg_data["user"]["email"] == "alice@acme.io"
    assert reg_data["user"]["is_verified"] is False
    assert "hashed_password" not in reg_data["user"]

    # 2. Verify email using captured token
    assert len(fake_email_dispatcher.sent) == 1
    verify_token = fake_email_dispatcher.sent[0].payload["token"]
    verify_resp = await client.post("/api/v1/auth/verify-email", json={"token": verify_token})
    assert verify_resp.status_code == 200

    # 3. Login
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@acme.io", "password": "StrongPassword!1"},
    )
    assert login_resp.status_code == 200
    tokens = login_resp.json()
    assert tokens["token_type"] == "bearer"

    # 4. Get current profile (/me)
    me_resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["is_verified"] is True

    # 5. Refresh tokens
    refresh_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refresh_resp.status_code == 200
    new_tokens = refresh_resp.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]

    # 6. Logout revokes active refresh token
    logout_resp = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": new_tokens["refresh_token"]},
    )
    assert logout_resp.status_code == 200

    post_logout_refresh = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": new_tokens["refresh_token"]},
    )
    assert post_logout_refresh.status_code == 401
    assert post_logout_refresh.json()["error"]["code"] == "refresh_token_revoked"


@pytest.mark.asyncio
async def test_auth_error_cases(
    client: AsyncClient,
    db_session: AsyncSession,
    fake_email_dispatcher: FakeEmailDispatcher,
) -> None:
    await create_user(
        db_session,
        email="bob@acme.io",
        password="BobPassword!1",
        is_active=True,
    )

    # Unauthenticated /me -> 401
    unauth = await client.get("/api/v1/auth/me")
    assert unauth.status_code == 401
    assert unauth.json()["error"]["code"] == "unauthorized"

    # Wrong password -> 401
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "bob@acme.io", "password": "WrongPassword!1"},
    )
    assert bad_login.status_code == 401
    assert bad_login.json()["error"]["code"] == "invalid_credentials"

    # Forgot + reset password flow
    forgot_resp = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "bob@acme.io"},
    )
    assert forgot_resp.status_code == 200
    reset_token = fake_email_dispatcher.sent[-1].payload["token"]

    reset_resp = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_token, "new_password": "NewBobPassword!2"},
    )
    assert reset_resp.status_code == 200

    login_new = await client.post(
        "/api/v1/auth/login",
        json={"email": "bob@acme.io", "password": "NewBobPassword!2"},
    )
    assert login_new.status_code == 200
