"""Integration tests for health and readiness endpoints."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health_endpoint(client: AsyncClient) -> None:
    """GET /api/v1/health returns 200 OK with service metadata and X-Request-ID."""
    response = await client.get("/api/v1/health", headers={"X-Request-ID": "req-phase1"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-phase1"
    data = response.json()
    assert data["status"] == "ok"
    assert data["environment"] == "test"


@pytest.mark.asyncio
async def test_readiness_endpoint(client: AsyncClient) -> None:
    """GET /api/v1/ready verifies database connectivity."""
    response = await client.get("/api/v1/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}
