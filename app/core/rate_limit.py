"""Redis-backed fixed-window rate limiter for sensitive endpoints."""

from app.core.exceptions import RateLimitError
from app.core.logging import get_logger
from app.core.redis import AsyncRedisLike

logger = get_logger(__name__)


class RateLimiter:
    """Enforces request quotas per key within a rolling/fixed Redis window."""

    def __init__(
        self,
        redis: AsyncRedisLike | None,
        *,
        max_requests: int,
        window_seconds: int,
    ) -> None:
        self.redis = redis
        self.max_requests = max_requests
        self.window_seconds = window_seconds

    async def check(self, key: str) -> None:
        """Increment request counter and raise RateLimitError when quota is exceeded."""
        if self.redis is None:
            return

        try:
            count = await self.redis.incr(key)
            if count == 1:
                await self.redis.expire(key, self.window_seconds)
            if count > self.max_requests:
                ttl = await self.redis.ttl(key)
                retry_after = max(ttl, 1)
                raise RateLimitError(
                    "Too many requests. Please try again later.",
                    headers={"Retry-After": str(retry_after)},
                )
        except RateLimitError:
            raise
        except Exception as exc:
            logger.warning("rate_limiter_unavailable", key=key, error=str(exc))
