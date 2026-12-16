"""Async Redis client and tenant-versioned cache service."""

import hashlib
import json
import uuid
from typing import Any, Protocol, cast

from redis.asyncio import Redis

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class AsyncRedisLike(Protocol):
    """Minimal async Redis protocol for production Redis and in-memory test doubles."""

    async def get(self, name: str) -> str | bytes | None: ...

    async def set(self, name: str, value: str, ex: int | None = None) -> Any: ...

    async def incr(self, name: str) -> int: ...

    async def expire(self, name: str, time: int) -> Any: ...

    async def ttl(self, name: str) -> int: ...

    async def ping(self) -> Any: ...

    async def aclose(self) -> None: ...


def create_redis_client(settings: Settings) -> AsyncRedisLike:
    """Instantiate an async Redis client from configuration."""
    client: Redis[str] = Redis.from_url(
        settings.REDIS_URL,
        encoding="utf-8",
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    return cast(AsyncRedisLike, client)


class CacheService:
    """Organization-versioned Redis read-through cache with fail-open resilience."""

    def __init__(self, redis: AsyncRedisLike | None, ttl_seconds: int = 60) -> None:
        self.redis = redis
        self.ttl_seconds = ttl_seconds

    @staticmethod
    def _version_key(org_id: uuid.UUID) -> str:
        return f"cache:ver:org:{org_id}"

    async def get_org_version(self, org_id: uuid.UUID) -> int:
        if self.redis is None:
            return 0
        try:
            raw = await self.redis.get(self._version_key(org_id))
            return int(raw) if raw is not None else 0
        except Exception as exc:
            logger.warning("cache_version_read_failed", org_id=str(org_id), error=str(exc))
            return 0

    async def invalidate_org(self, org_id: uuid.UUID) -> None:
        """Atomically advance an organization's cache namespace version."""
        if self.redis is None:
            return
        try:
            await self.redis.incr(self._version_key(org_id))
        except Exception as exc:
            logger.warning("cache_invalidation_failed", org_id=str(org_id), error=str(exc))

    async def build_org_key(
        self, org_id: uuid.UUID, namespace: str, **parts: Any
    ) -> str:
        version = await self.get_org_version(org_id)
        serialized = json.dumps(parts, sort_keys=True, default=str)
        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]
        return f"cache:v{version}:org:{org_id}:{namespace}:{digest}"

    async def get_json(self, key: str) -> dict[str, Any] | None:
        if self.redis is None:
            return None
        try:
            raw = await self.redis.get(key)
            if raw is None:
                return None
            text_val = raw.decode("utf-8") if isinstance(raw, bytes) else raw
            data: dict[str, Any] = json.loads(text_val)
            return data
        except Exception as exc:
            logger.warning("cache_get_failed", key=key, error=str(exc))
            return None

    async def set_json(self, key: str, payload: dict[str, Any]) -> None:
        if self.redis is None:
            return
        try:
            await self.redis.set(key, json.dumps(payload, default=str), ex=self.ttl_seconds)
        except Exception as exc:
            logger.warning("cache_set_failed", key=key, error=str(exc))
