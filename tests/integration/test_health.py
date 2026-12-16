"""Integration tests for health and readiness endpoints."""

import pytest
from httpx import AsyncClient

from tests.factories import FakeAsyncRedis


@pytest.mark.asyncio
async def test_health_endpoint(client: AsyncClient) -> None:
    """GET /api/v1/health and /health return 200 OK with service metadata and X-Request-ID."""
    response = await client.get("/api/v1/health", headers={"X-Request-ID": "req-phase1"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-phase1"
    data = response.json()
    assert data["status"] == "ok"
    assert data["environment"] == "test"

    root_resp = await client.get("/health")
    assert root_resp.status_code == 200


@pytest.mark.asyncio
async def test_readiness_endpoint(
    client: AsyncClient, fake_redis: FakeAsyncRedis
) -> None:
    """GET /api/v1/ready verifies PostgreSQL and Redis connectivity."""
    response = await client.get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "ok", "redis": "ok"},
    }

    fake_redis.fail_ping = True
    degraded = await client.get("/ready")
    assert degraded.status_code == 503
    assert degraded.json()["error"]["code"] == "service_unavailable"
