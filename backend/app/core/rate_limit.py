"""Distributed Token-Bucket Rate Limiter (Redis Lua + InMemory fallback).

Supports both tenant-level QPS throttling and provider-level RPM/TPM rate limiting.
"""

import time
from dataclasses import dataclass
from typing import Protocol

from redis.asyncio import Redis

# Atomic Redis Lua token bucket script:
# KEYS[1]: bucket key
# ARGV[1]: capacity (burst)
# ARGV[2]: refill_rate (tokens per second)
# ARGV[3]: cost (tokens requested)
# ARGV[4]: now_seconds
_TOKEN_BUCKET_LUA = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill_rate = tonumber(ARGV[2])
local cost = tonumber(ARGV[3])
local now = tonumber(ARGV[4])

local data = redis.call("HMGET", key, "tokens", "ts")
local tokens = tonumber(data[1])
local last_ts = tonumber(data[2])

if tokens == nil or last_ts == nil then
    tokens = capacity
    last_ts = now
else
    local elapsed = math.max(0, now - last_ts)
    tokens = math.min(capacity, tokens + elapsed * refill_rate)
end

local allowed = 0
local retry_after = 0
if tokens >= cost then
    tokens = tokens - cost
    allowed = 1
else
    retry_after = (cost - tokens) / refill_rate
end

redis.call("HMSET", key, "tokens", tokens, "ts", now)
local ttl = math.ceil(capacity / math.max(refill_rate, 0.001)) + 5
redis.call("EXPIRE", key, ttl)

return {allowed, tokens, retry_after}
"""


@dataclass(slots=True)
class RateLimitDecision:
    """Result of a rate-limit token acquisition check."""

    allowed: bool
    remaining: float
    retry_after_seconds: float = 0.0


class RateLimiter(Protocol):
    """Abstract async rate-limiter interface."""

    async def allow(
        self,
        key: str,
        capacity: float,
        refill_per_sec: float,
        cost: float = 1.0,
    ) -> RateLimitDecision: ...


class RedisTokenBucketLimiter:
    """Distributed Redis Lua token-bucket rate limiter."""

    def __init__(self, redis_client: Redis) -> None:
        self._redis = redis_client
        self._script = self._redis.register_script(_TOKEN_BUCKET_LUA)

    async def allow(
        self,
        key: str,
        capacity: float,
        refill_per_sec: float,
        cost: float = 1.0,
    ) -> RateLimitDecision:
        now = time.time()
        allowed, remaining, retry_after = await self._script(
            keys=[f"athena:rl:{key}"],
            args=[capacity, refill_per_sec, cost, now],
        )
        return RateLimitDecision(
            allowed=bool(int(allowed)),
            remaining=float(remaining),
            retry_after_seconds=float(retry_after),
        )


class InMemoryTokenBucketLimiter:
    """In-memory token bucket with identical semantics (used for dev/tests and fallback)."""

    def __init__(self) -> None:
        self._buckets: dict[str, tuple[float, float]] = {}

    async def allow(
        self,
        key: str,
        capacity: float,
        refill_per_sec: float,
        cost: float = 1.0,
    ) -> RateLimitDecision:
        now = time.monotonic()
        tokens, last_ts = self._buckets.get(key, (capacity, now))
        elapsed = max(0.0, now - last_ts)
        tokens = min(capacity, tokens + elapsed * refill_per_sec)

        if tokens >= cost:
            tokens -= cost
            self._buckets[key] = (tokens, now)
            return RateLimitDecision(allowed=True, remaining=tokens, retry_after_seconds=0.0)

        self._buckets[key] = (tokens, now)
        retry_after = (cost - tokens) / max(refill_per_sec, 0.001)
        return RateLimitDecision(allowed=False, remaining=tokens, retry_after_seconds=retry_after)
