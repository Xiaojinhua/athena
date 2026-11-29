"""Shared async Redis client for caching, rate limiting, and Redis Streams."""

from redis.asyncio import Redis

from app.core.config import get_settings

# Well-known Redis Stream keys for minimal-middleware async decoupling
STREAM_KNOWLEDGE_INGEST = "athena:stream:knowledge_ingest"
STREAM_EVAL_RUNS = "athena:stream:eval_runs"
STREAM_TRACES = "athena:stream:traces"

_redis_client: Redis | None = None


def get_redis() -> Redis:
    """Lazily initialize and return the shared async Redis client."""
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        _redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    return _redis_client


async def close_redis() -> None:
    """Close Redis connection pool on shutdown."""
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None
