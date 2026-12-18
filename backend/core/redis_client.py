"""Redis 7 sync & async client helpers (ARQ queue, SSE Pub/Sub, Cancel flags, VLE Vault)."""

from __future__ import annotations

from functools import lru_cache
import redis
import redis.asyncio as aioredis

from backend.core.config import get_settings


def key_vle_session(user_id: int) -> str:
    return f"vle_session:{user_id}"


def key_job_progress(scan_id: int) -> str:
    return f"job_progress:{scan_id}"


def key_job_cancel(scan_id: int) -> str:
    return f"job_cancel:{scan_id}"


def key_rate_limit(user_id: int) -> str:
    return f"rate_limit:vle:{user_id}"


@lru_cache(maxsize=1)
def get_sync_redis() -> redis.Redis:
    """Tra ve client Redis dong bo dung cho REST endpoints & services."""
    settings = get_settings()
    return redis.Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
    )


def create_async_redis() -> aioredis.Redis:
    """Tao client Redis bat dong bo dung cho SSE Pub/Sub va ARQ Worker."""
    settings = get_settings()
    return aioredis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
    )
