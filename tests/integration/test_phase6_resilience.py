"""Integration tests for Redis caching, rate limiting, and request-ID logging."""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from tests.factories import FakeAsyncRedis, auth_headers, create_organization, create_user


@pytest.mark.asyncio
async def test_auth_login_rate_limiting(
    client: AsyncClient,
    test_settings: Settings,
) -> None:
    limit = test_settings.RATE_LIMIT_AUTH_REQUESTS
    for _ in range(limit):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@rl.io", "password": "wrongpassword"},
        )
        assert resp.status_code == 401

    blocked = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@rl.io", "password": "wrongpassword"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limit_exceeded"
    assert "Retry-After" in blocked.headers


@pytest.mark.asyncio
async def test_project_and_task_cache_hit_and_invalidation(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    fake_redis: FakeAsyncRedis,
) -> None:
    owner = await create_user(db_session, email="cache@org.io")
    org = await create_organization(db_session, owner=owner, slug="cache-org")
    headers = auth_headers(owner, test_settings)

    # First read populates cache
    r1 = await client.get(f"/api/v1/orgs/{org.id}/projects", headers=headers)
    assert r1.status_code == 200
    assert r1.json()["total"] == 0
    assert any(k.startswith(f"cache:v0:org:{org.id}:projects:") for k in fake_redis.store)

    # Second read returns cached payload
    r2 = await client.get(f"/api/v1/orgs/{org.id}/projects", headers=headers)
    assert r2.status_code == 200
    assert r2.json()["total"] == 0

    # Creating a project invalidates org cache version -> next read fetches fresh total=1
    create_resp = await client.post(
        f"/api/v1/orgs/{org.id}/projects",
        json={"name": "Cached Project"},
        headers=headers,
    )
    assert create_resp.status_code == 201
    assert fake_redis.store[f"cache:ver:org:{org.id}"] == "1"

    r3 = await client.get(f"/api/v1/orgs/{org.id}/projects", headers=headers)
    assert r3.status_code == 200
    assert r3.json()["total"] == 1
