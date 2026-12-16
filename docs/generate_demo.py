"""Reproducible API demo generator producing real HTTP request/response transcripts.

Run with:
    python docs/generate_demo.py
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.deps import get_email_dispatcher, get_redis
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.models import *  # noqa: F401, F403
from app.services.email_dispatcher import LoggingEmailDispatcher


class _InMemoryRedis:
    def __init__(self) -> None:
        self._store: dict[str, str] = {}
        self._ttls: dict[str, int] = {}

    async def get(self, name: str) -> str | None:
        return self._store.get(name)

    async def set(self, name: str, value: str, ex: int | None = None) -> bool:
        self._store[name] = value
        if ex is not None:
            self._ttls[name] = ex
        return True

    async def incr(self, name: str) -> int:
        val = int(self._store.get(name, "0")) + 1
        self._store[name] = str(val)
        return val

    async def expire(self, name: str, time: int) -> bool:
        self._ttls[name] = time
        return True

    async def ttl(self, name: str) -> int:
        return self._ttls.get(name, -1)

    async def ping(self) -> bool:
        return True

    async def aclose(self) -> None:
        return None


def _fmt_step(
    title: str,
    method: str,
    path: str,
    status_code: int,
    response_body: Any,
    request_body: dict[str, Any] | None = None,
) -> str:
    lines = [f"### {title}", "", "```http", f"{method} {path} HTTP/1.1"]
    if request_body is not None:
        lines.append("Content-Type: application/json")
        lines.append("")
        lines.append(json.dumps(request_body, indent=2))
    lines.extend(
        [
            "",
            f"HTTP/1.1 {status_code}",
            "Content-Type: application/json",
            "",
            json.dumps(response_body, indent=2),
            "```",
            "",
        ]
    )
    return "\n".join(lines)


async def run_demo() -> str:
    """Execute end-to-end API flow and return formatted Markdown transcript."""
    settings = Settings(
        ENVIRONMENT="development",
        DATABASE_URL="sqlite+aiosqlite:///:memory:",
        TEST_DATABASE_URL="sqlite+aiosqlite:///:memory:",
        JWT_SECRET_KEY="demo-secret-key-at-least-32-bytes-long-1234",
    )
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    redis = _InMemoryRedis()
    app = create_app(settings=settings)
    app.state.redis = redis

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_email_dispatcher] = LoggingEmailDispatcher
    app.dependency_overrides[get_redis] = lambda: redis

    sections: list[str] = [
        "# TaskForge API — Reproducible Demo Transcript",
        "",
        "Generated directly from live ASGI execution via `python docs/generate_demo.py`.",
        "",
    ]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost:8000") as c:
        r_health = await c.get("/api/v1/health")
        sections.append(
            _fmt_step(
                "1. Health Check",
                "GET",
                "/api/v1/health",
                r_health.status_code,
                r_health.json(),
            )
        )

        reg_payload = {
            "email": "alice@acme.io",
            "password": "StrongPassword!123",
            "full_name": "Alice Johnson",
        }
        r_reg = await c.post("/api/v1/auth/register", json=reg_payload)
        sections.append(
            _fmt_step(
                "2. Register Account",
                "POST",
                "/api/v1/auth/register",
                r_reg.status_code,
                r_reg.json(),
                {"email": "alice@acme.io", "password": "<redacted>", "full_name": "Alice Johnson"},
            )
        )

        r_login = await c.post(
            "/api/v1/auth/login",
            json={"email": "alice@acme.io", "password": "StrongPassword!123"},
        )
        login_data = r_login.json()
        headers = {"Authorization": f"Bearer {login_data['access_token']}"}
        sections.append(
            _fmt_step(
                "3. Log In (JWT + Refresh Token)",
                "POST",
                "/api/v1/auth/login",
                r_login.status_code,
                {
                    **login_data,
                    "access_token": f"{login_data['access_token'][:24]}...<jwt>",
                    "refresh_token": f"{login_data['refresh_token'][:12]}...<opaque>",
                },
                {"email": "alice@acme.io", "password": "<redacted>"},
            )
        )

        org_payload = {"name": "Acme Engineering"}
        r_org = await c.post("/api/v1/orgs", json=org_payload, headers=headers)
        org_id = r_org.json()["id"]
        sections.append(
            _fmt_step(
                "4. Create Multi-Tenant Organization",
                "POST",
                "/api/v1/orgs",
                r_org.status_code,
                r_org.json(),
                org_payload,
            )
        )

        proj_payload = {"name": "Core API Platform", "description": "FastAPI + PostgreSQL core."}
        r_proj = await c.post(
            f"/api/v1/orgs/{org_id}/projects", json=proj_payload, headers=headers
        )
        proj_id = r_proj.json()["id"]
        sections.append(
            _fmt_step(
                "5. Create Organization Project",
                "POST",
                f"/api/v1/orgs/{org_id}/projects",
                r_proj.status_code,
                r_proj.json(),
                proj_payload,
            )
        )

        task_payload = {"title": "Configure Redis caching", "priority": "high"}
        r_task = await c.post(
            f"/api/v1/orgs/{org_id}/projects/{proj_id}/tasks",
            json=task_payload,
            headers=headers,
        )
        task_id = r_task.json()["id"]
        sections.append(
            _fmt_step(
                "6. Create Task",
                "POST",
                f"/api/v1/orgs/{org_id}/projects/{proj_id}/tasks",
                r_task.status_code,
                r_task.json(),
                task_payload,
            )
        )

        status_payload = {"status": "in_progress"}
        r_status = await c.patch(
            f"/api/v1/orgs/{org_id}/tasks/{task_id}/status",
            json=status_payload,
            headers=headers,
        )
        sections.append(
            _fmt_step(
                "7. Transition Task Status",
                "PATCH",
                f"/api/v1/orgs/{org_id}/tasks/{task_id}/status",
                r_status.status_code,
                r_status.json(),
                status_payload,
            )
        )

        r_act = await c.get(f"/api/v1/orgs/{org_id}/projects/{proj_id}/activity", headers=headers)
        sections.append(
            _fmt_step(
                "8. Query Project Activity Feed",
                "GET",
                f"/api/v1/orgs/{org_id}/projects/{proj_id}/activity",
                r_act.status_code,
                r_act.json(),
            )
        )

    await engine.dispose()
    return "\n".join(sections)


def main() -> None:
    output = asyncio.run(run_demo())
    target = Path(__file__).parent / "demo_output.md"
    target.write_text(output, encoding="utf-8")
    print(f"Wrote real demo transcript to {target}")


if __name__ == "__main__":
    main()
