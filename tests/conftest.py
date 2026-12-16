"""Pytest configuration, isolated test database, and HTTP client fixtures."""

import os
from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.api.deps import get_email_dispatcher, get_redis
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.models import *  # noqa: F401, F403
from tests.factories import FakeAsyncRedis, FakeEmailDispatcher


def _build_test_settings() -> Settings:
    test_db_url = os.getenv("TEST_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    return Settings(
        ENVIRONMENT="test",
        DEBUG=True,
        DATABASE_URL=test_db_url,
        TEST_DATABASE_URL=test_db_url,
        CELERY_TASK_ALWAYS_EAGER=True,
        JWT_SECRET_KEY="test-secret-key-at-least-32-bytes-long-1234",
    )


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    """Return immutable test settings."""
    return _build_test_settings()


@pytest.fixture
async def db_engine(test_settings: Settings) -> AsyncGenerator[AsyncEngine, None]:
    """Create a fresh isolated database schema per test."""
    url = test_settings.TEST_DATABASE_URL
    if url.startswith("sqlite"):
        engine = create_async_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    else:
        engine = create_async_engine(url, pool_pre_ping=True)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    try:
        yield engine
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await engine.dispose()


@pytest.fixture
async def db_session(db_engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    """Yield an async session bound to the test database."""
    session_factory = async_sessionmaker(
        bind=db_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    async with session_factory() as session:
        yield session


@pytest.fixture
def fake_email_dispatcher() -> FakeEmailDispatcher:
    """Provide an in-memory email dispatcher spy per test."""
    return FakeEmailDispatcher()


@pytest.fixture
def fake_redis() -> FakeAsyncRedis:
    """Provide an isolated in-memory async Redis fake per test."""
    return FakeAsyncRedis()


@pytest.fixture
async def client(
    test_settings: Settings,
    db_session: AsyncSession,
    fake_email_dispatcher: FakeEmailDispatcher,
    fake_redis: FakeAsyncRedis,
) -> AsyncGenerator[AsyncClient, None]:
    """Provide an HTTPX AsyncClient wired to the FastAPI app with test DB override."""
    app = create_app(settings=test_settings)
    app.state.redis = fake_redis

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_email_dispatcher] = lambda: fake_email_dispatcher
    app.dependency_overrides[get_redis] = lambda: fake_redis

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as async_client:
        yield async_client
