"""Atomic, shared write quotas; local fallback is limited to development."""
import asyncio
import hashlib
import time

from fastapi import HTTPException
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import settings


_INCREMENT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return {count, redis.call('TTL', KEYS[1])}
"""


class RateLimiter:
    def __init__(self, redis_url: str = "") -> None:
        self.client: Redis | None = Redis.from_url(redis_url, decode_responses=True,
            socket_connect_timeout=1, socket_timeout=1, health_check_interval=30) if redis_url else None
        self._local: dict[str, tuple[int, float]] = {}
        self._lock = asyncio.Lock()

    async def check(self, scope: str, subject: str, limit: int, window: int = 60) -> None:
        digest = hashlib.sha256(subject.encode("utf-8")).hexdigest()
        key = f"resq:rate:{scope}:{digest}"
        if self.client is not None:
            try:
                count, remaining = await self.client.eval(_INCREMENT, 1, key, window)
            except (RedisError, OSError, TimeoutError):
                raise HTTPException(503, "Rate limiting is temporarily unavailable. Please try again.") from None
        else:
            if settings.ENVIRONMENT == "production":
                raise HTTPException(503, "Rate limiting is unavailable.")
            async with self._lock:
                now = time.monotonic()
                count, expiry = self._local.get(key, (0, now + window))
                if expiry <= now:
                    count, expiry = 0, now + window
                count += 1
                self._local[key] = (count, expiry)
                remaining = max(1, int(expiry - now))
                if len(self._local) > 4096:
                    self._local = {k: v for k, v in self._local.items() if v[1] > now}
        if int(count) > limit:
            raise HTTPException(429, "Too many requests. Please try again shortly.",
                                headers={"Retry-After": str(max(1, int(remaining)))})

    async def ping(self) -> bool:
        return bool(await self.client.ping()) if self.client is not None else False

    async def close(self) -> None:
        if self.client is not None:
            await self.client.aclose()
