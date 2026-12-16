"""FastAPI application factory and top-level wiring."""

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers, request_id_ctx
from app.core.logging import configure_logging, get_logger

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
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize logging on startup and clean up resources on shutdown."""
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    logger = get_logger(__name__)
    logger.info("application_startup", environment=settings.ENVIRONMENT)
    yield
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
        try:
            response = await call_next(request)
        finally:
            request_id_ctx.reset(token)
        response.headers["X-Request-ID"] = req_id
        return response

    register_exception_handlers(app)
    app.include_router(api_router, prefix=resolved_settings.API_V1_PREFIX)
    return app


app = create_app()
