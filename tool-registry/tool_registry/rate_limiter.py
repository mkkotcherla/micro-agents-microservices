"""Redis sliding-window rate limiter for tool invocations."""

from __future__ import annotations

import time

import redis.asyncio as aioredis

__all__ = ["RateLimiter"]


class RateLimiter:
    """Per-agent, per-tool sliding window rate limiter backed by Redis sorted sets."""

    def __init__(self, redis: aioredis.Redis) -> None:
        self._redis = redis

    async def check_and_consume(
        self, agent_id: str, tool_name: str, limit_per_minute: int
    ) -> bool:
        """Return True if the request is within rate limits; False if throttled.

        Uses a 60-second sliding window implemented as a Redis sorted set where
        member scores are Unix timestamps in milliseconds.
        """
        now_ms = int(time.time() * 1000)
        window_start = now_ms - 60_000
        key = f"ratelimit:{agent_id}:{tool_name}"

        pipe = self._redis.pipeline()
        pipe.zremrangebyscore(key, "-inf", window_start)
        pipe.zcard(key)
        pipe.zadd(key, {str(now_ms): now_ms})
        pipe.expire(key, 90)
        results = await pipe.execute()

        current_count: int = results[1]
        return current_count < limit_per_minute
