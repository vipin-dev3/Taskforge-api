"""Health and readiness probe endpoints."""

from typing import Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_redis
from app.core.config import Settings, get_settings
from app.core.exceptions import ServiceUnavailableError
from app.core.redis import AsyncRedisLike
from app.db.session import get_db

router = APIRouter(tags=["Health"])


class HealthResponse(BaseModel):
    """Liveness response schema."""

    status: Literal["ok"]
    service: str
    version: str
    environment: str


class ReadinessResponse(BaseModel):
    """Readiness response schema detailing dependency checks."""

    status: Literal["ready"]
    checks: dict[str, str]


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Liveness check",
    description="Returns service liveness metadata without hitting external dependencies.",
)
async def health_check(
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    """Return basic service liveness status."""
    return HealthResponse(
        status="ok",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    status_code=status.HTTP_200_OK,
    summary="Readiness check",
    description="Verifies connectivity to PostgreSQL and Redis.",
)
async def readiness_check(
    db: AsyncSession = Depends(get_db),
    redis: AsyncRedisLike = Depends(get_redis),
) -> ReadinessResponse:
    """Verify backing PostgreSQL and Redis connectivity before serving traffic."""
    checks: dict[str, str] = {}
    failed = False

    try:
        await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:
        checks["database"] = f"error: {exc}"
        failed = True

    try:
        await redis.ping()
        checks["redis"] = "ok"
    except Exception as exc:
        checks["redis"] = f"error: {exc}"
        failed = True

    if failed:
        raise ServiceUnavailableError(
            "Service readiness check failed",
            details=checks,
        )

    return ReadinessResponse(status="ready", checks=checks)
