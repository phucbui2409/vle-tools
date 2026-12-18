"""FastAPI application entrypoint for VLE-Tool."""

from __future__ import annotations

from fastapi import FastAPI, status
from fastapi.responses import JSONResponse
import redis as redis_sync

from backend.core.config import get_settings
from backend.core.database import check_database_connection
from backend.routers import admin as admin_router
from backend.routers import assets as assets_router
from backend.routers import auth as auth_router
from backend.routers import courses as courses_router
from backend.routers import markdown as markdown_router
from backend.routers import profiles as profiles_router
from backend.routers import scans as scans_router
from backend.routers import vle_session as vle_session_router
from backend.services.audit_service import install_log_redaction

settings = get_settings()
install_log_redaction()

app = FastAPI(
    title=f"{settings.app_name} API",
    description="VLE HCMUE Course Scanner & Markdown Summarizer API",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/api/v1/openapi.json",
)

app.include_router(auth_router.router)
app.include_router(vle_session_router.router)
app.include_router(courses_router.router)
app.include_router(scans_router.router)
app.include_router(markdown_router.router)
app.include_router(profiles_router.router)
app.include_router(assets_router.router)
app.include_router(admin_router.router)


@app.get("/api/v1/health", tags=["System"])
def health_check() -> JSONResponse:
    """Kiem tra suc khoe API, PostgreSQL 16 va Redis 7."""
    db_status = "ok"
    redis_status = "ok"

    try:
        if not check_database_connection():
            db_status = "error"
    except Exception:
        db_status = "error"

    try:
        client = redis_sync.Redis.from_url(
            settings.redis_url, socket_connect_timeout=3, socket_timeout=3
        )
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
        "app": settings.app_name,
        "db": db_status,
        "redis": redis_status,
    }
    return JSONResponse(
        content=payload,
        status_code=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
    )
