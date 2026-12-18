"""FastAPI application entrypoint for VLE-Tool."""

from __future__ import annotations

import os
from fastapi import FastAPI, status
from fastapi.responses import JSONResponse
import psycopg
import redis as redis_sync

APP_NAME = os.getenv("APP_NAME", "VLE-Tool")
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@postgres:5432/vle_tool",
).replace("postgresql+psycopg://", "postgresql://")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")

app = FastAPI(
    title=f"{APP_NAME} API",
    description="VLE HCMUE Course Scanner & Markdown Summarizer API",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/api/v1/openapi.json",
)


@app.get("/api/v1/health", tags=["System"])
def health_check() -> JSONResponse:
    """Kiem tra suc khoe API, PostgreSQL 16 va Redis 7."""
    db_status = "ok"
    redis_status = "ok"

    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=3) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
    except Exception:
        db_status = "error"

    try:
        client = redis_sync.Redis.from_url(REDIS_URL, socket_connect_timeout=3, socket_timeout=3)
        try:
            if not client.ping():
                redis_status = "error"
        finally:
            client.close()
    except Exception:
        redis_status = "error"

    healthy = db_status == "ok" and redis_status == "ok"
    payload = {
        "status": "ok" if healthy else "degraded",
        "app": APP_NAME,
        "db": db_status,
        "redis": redis_status,
    }
    return JSONResponse(
        content=payload,
        status_code=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
    )
