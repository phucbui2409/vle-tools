"""Audit log service and sensitive-secret log redaction filter."""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from backend.models.models import AuditLog

_SENSITIVE_KV_PATTERN = re.compile(
    r"(?i)\b(password|mat_khau|mat_khau_cu|mat_khau_moi|cookie|cookies|phpsessid|"
    r"authorization|bearer|token|access_token|api_key|gemini_api_key|openai_api_key|"
    r"jwt_secret|vle_session_enc_key)\b(\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s,;&]+)"
)
_BEARER_HEADER_PATTERN = re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9\-._~+/]+=*")
_JWT_PATTERN = re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\b")


def redact_sensitive_text(text: str) -> str:
    """Tu dong che mo moi truong mat khau, cookie, token, API key thanh [REDACTED]."""
    if not text:
        return text
    cleaned = _BEARER_HEADER_PATTERN.sub(r"\1[REDACTED]", text)
    cleaned = _JWT_PATTERN.sub("[REDACTED]", cleaned)
    cleaned = _SENSITIVE_KV_PATTERN.sub(r"\1\2[REDACTED]", cleaned)
    return cleaned


class SensitiveLogRedactionFilter(logging.Filter):
    """Logging filter chan ro ri bi mat vao stdout/file log cua Python/Uvicorn."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = redact_sensitive_text(rendered)
        record.args = None
        return True


def install_log_redaction() -> None:
    """Gan SensitiveLogRedactionFilter vao root logger va cac logger cua Uvicorn."""
    redactor = SensitiveLogRedactionFilter()
    for logger_name in ("", "uvicorn", "uvicorn.access", "uvicorn.error", "fastapi"):
        target = logging.getLogger(logger_name)
        if not any(isinstance(f, SensitiveLogRedactionFilter) for f in target.filters):
            target.addFilter(redactor)


def record_audit_log(
    db: Session,
    *,
    actor_username: str,
    actor_role: str,
    action: str,
    target_entity: str,
    summary: str,
    target_id: Any | None = None,
) -> AuditLog:
    """Ghi nhat ky kiem toan vao bang audit_log (da loc sach thong tin nhay cam)."""
    entry = AuditLog(
        actor_username=actor_username[:50],
        actor_role=actor_role if actor_role in {"sinh_vien", "admin", "system"} else "system",
        action=action[:50],
        target_entity=target_entity[:50],
        target_id=str(target_id)[:64] if target_id is not None else None,
        summary=redact_sensitive_text(summary)[:1000],
    )
    db.add(entry)
    return entry
