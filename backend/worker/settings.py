"""ARQ async multimodal worker configuration connected to Redis 7."""

from __future__ import annotations

import logging
from typing import Any

from arq.connections import RedisSettings

from backend.core.config import get_settings
from backend.services.audit_service import install_log_redaction
from backend.worker.tasks import run_resummarize_pipeline, run_scan_pipeline

logger = logging.getLogger("vle_worker")


async def worker_ping(ctx: dict[str, Any]) -> dict[str, str]:
    """Tac vu healthcheck don gian de xac minh ARQ Worker nhan va xu ly job tu Redis."""
    return {"status": "pong", "worker": "vle_worker"}


async def startup(ctx: dict[str, Any]) -> None:
    install_log_redaction()
    settings = get_settings()
    ctx["settings"] = settings
    logger.info("VLE-Tool ARQ Worker started (env=%s)", settings.app_env)


async def shutdown(ctx: dict[str, Any]) -> None:
    logger.info("VLE-Tool ARQ Worker shutting down cleanly.")


def get_arq_redis_settings() -> RedisSettings:
    settings = get_settings()
    return RedisSettings.from_dsn(settings.redis_url)


class WorkerSettings:
    functions = [worker_ping, run_scan_pipeline, run_resummarize_pipeline]
    redis_settings = get_arq_redis_settings()
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 2
    job_timeout = 3600
    keep_result = 3600
