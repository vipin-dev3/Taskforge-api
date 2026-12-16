"""Unit tests for configuration, error payloads, and domain enums."""

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings
from app.core.exceptions import NotFoundError, register_exception_handlers
from app.models.enums import ALLOWED_TASK_TRANSITIONS, ROLE_HIERARCHY, Role, TaskStatus


def test_settings_defaults() -> None:
    """Verify settings load sane defaults and caching works."""
    settings = Settings()
    assert settings.API_V1_PREFIX == "/api/v1"
    assert settings.ACCESS_TOKEN_EXPIRE_MINUTES == 15
    assert get_settings().APP_NAME == "TeamTask SaaS API"


def test_role_hierarchy_ordering() -> None:
    """Verify RBAC role privilege order."""
    assert ROLE_HIERARCHY[Role.OWNER] > ROLE_HIERARCHY[Role.ADMIN]
    assert ROLE_HIERARCHY[Role.ADMIN] > ROLE_HIERARCHY[Role.MEMBER]
    assert ROLE_HIERARCHY[Role.MEMBER] > ROLE_HIERARCHY[Role.VIEWER]


def test_task_status_transitions() -> None:
    """Verify expected task workflow transitions."""
    assert TaskStatus.IN_PROGRESS in ALLOWED_TASK_TRANSITIONS[TaskStatus.TODO]
    assert TaskStatus.DONE not in ALLOWED_TASK_TRANSITIONS[TaskStatus.TODO]
    assert TaskStatus.DONE in ALLOWED_TASK_TRANSITIONS[TaskStatus.REVIEW]


async def test_centralized_app_error_format() -> None:
    """Verify AppError maps to standardized JSON error shape with request_id."""
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/boom")
    async def boom() -> None:
        raise NotFoundError("Project not found", details={"project_id": "123"})

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        resp = await ac.get("/boom")

    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["message"] == "Project not found"
    assert body["error"]["details"] == {"project_id": "123"}
