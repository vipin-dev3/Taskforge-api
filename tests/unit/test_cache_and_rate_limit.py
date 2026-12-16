"""Unit tests for CacheService, RateLimiter, and structured logging."""

import uuid

import pytest

from app.core.exceptions import RateLimitError
from app.core.logging import configure_logging
from app.core.rate_limit import RateLimiter
from app.core.redis import CacheService
from tests.factories import FakeAsyncRedis


@pytest.mark.asyncio
async def test_cache_service_versioning_and_invalidation() -> None:
    redis = FakeAsyncRedis()
    cache = CacheService(redis=redis, ttl_seconds=120)
    org_id = uuid.uuid4()

    key_v0 = await cache.build_org_key(org_id, "projects", page=1)
    assert key_v0.startswith(f"cache:v0:org:{org_id}:projects:")
    await cache.set_json(key_v0, {"total": 1})
    assert await cache.get_json(key_v0) == {"total": 1}

    await cache.invalidate_org(org_id)
    key_v1 = await cache.build_org_key(org_id, "projects", page=1)
    assert key_v1.startswith(f"cache:v1:org:{org_id}:projects:")
    assert await cache.get_json(key_v1) is None


@pytest.mark.asyncio
async def test_rate_limiter_enforces_quota_and_sets_retry_after() -> None:
    redis = FakeAsyncRedis()
    limiter = RateLimiter(redis=redis, max_requests=3, window_seconds=60)

    await limiter.check("rl:auth:login:127.0.0.1")
    await limiter.check("rl:auth:login:127.0.0.1")
    await limiter.check("rl:auth:login:127.0.0.1")

    with pytest.raises(RateLimitError) as exc_info:
        await limiter.check("rl:auth:login:127.0.0.1")

    assert exc_info.value.status_code == 429
    assert exc_info.value.headers == {"Retry-After": "60"}


def test_configure_logging_runs_cleanly() -> None:
    configure_logging("INFO")
