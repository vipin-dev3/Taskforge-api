"""FastAPI application factory and top-level wiring."""

import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.health import router as health_router
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers, request_id_ctx
from app.core.logging import configure_logging, get_logger
from app.core.redis import create_redis_client

OPENAPI_TAGS = [
    {"name": "Health", "description": "Liveness and readiness probe endpoints."},
    {"name": "Auth", "description": "Registration, login, token refresh, and password reset."},
    {
        "name": "Organizations",
        "description": "Multi-tenant organization management, members, and invitations.",
    },
    {"name": "Projects", "description": "Organization-scoped project CRUD and archive/restore."},
    {"name": "Tasks", "description": "Task workflow, filtering, sorting, search, and comments."},
    {"name": "Activity", "description": "Project and organization audit activity feed."},
    {"name": "Notifications", "description": "In-app notifications and read-state management."},
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize logging and Redis client on startup and clean up on shutdown."""
    settings: Settings = getattr(app.state, "settings", None) or get_settings()
    configure_logging(settings.LOG_LEVEL)
    logger = get_logger(__name__)
    owns_redis = not hasattr(app.state, "redis")
    if owns_redis:
        app.state.redis = create_redis_client(settings)
    logger.info("application_startup", environment=settings.ENVIRONMENT)
    try:
        yield
    finally:
        if owns_redis and getattr(app.state, "redis", None) is not None:
            await app.state.redis.aclose()
        logger.info("application_shutdown")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()

    app = FastAPI(
        title=resolved_settings.APP_NAME,
        version=resolved_settings.APP_VERSION,
        description="Production-style Multi-Tenant Team Task Management SaaS API.",
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=req_id)
        started = time.perf_counter()
        logger = get_logger("app.http")
        try:
            response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            request_id_ctx.reset(token)
            structlog.contextvars.clear_contextvars()
        response.headers["X-Request-ID"] = req_id
        logger.info(
            "http_request_completed",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=duration_ms,
            client_ip=request.client.host if request.client else None,
            request_id=req_id,
        )
        return response

    register_exception_handlers(app)
    app.include_router(health_router, include_in_schema=False)
    app.include_router(api_router, prefix=resolved_settings.API_V1_PREFIX)
    return app


app = create_app()
