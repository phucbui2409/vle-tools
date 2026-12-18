"""Pydantic schemas cho Cong Quan tri (UC12-UC14: Users, Runtime Config, ARQ Queue & Audit Logs)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class AdminUserItem(BaseModel):
    id: int
    ten_dang_nhap: str
    vai_tro: str
    ho_ten: str
    email: str
    dang_hoat_dong: bool
    created_at: datetime
    course_count: int = 0
    scan_count: int = 0


class AdminToggleUserStatusRequest(BaseModel):
    dang_hoat_dong: bool


class AdminResetPasswordRequest(BaseModel):
    mat_khau_moi: str = Field(min_length=8, max_length=128)


class AdminSystemConfig(BaseModel):
    vle_rate_limit_rps: float = Field(ge=0.2, le=10.0)
    vle_rate_limit_burst: int = Field(ge=1, le=20)
    vle_session_ttl_seconds: int = Field(ge=60, le=86400)
    max_file_size_mb: int = Field(ge=1, le=500)
    max_video_duration_min: int = Field(ge=1, le=360)
    default_llm_provider: Literal["none", "gemini", "openai", "ollama"]
    default_pdf_engine: Literal["pymupdf", "docling"]
    default_infographic_embed: Literal["relative_zip", "base64_inline"]
    asr_engine: Literal["faster_whisper", "phowhisper", "gemini_native"]
    ocr_engine: Literal["paddleocr", "tesseract"]


class AdminSystemConfigUpdate(BaseModel):
    vle_rate_limit_rps: float | None = Field(default=None, ge=0.2, le=10.0)
    vle_rate_limit_burst: int | None = Field(default=None, ge=1, le=20)
    vle_session_ttl_seconds: int | None = Field(default=None, ge=60, le=86400)
    max_file_size_mb: int | None = Field(default=None, ge=1, le=500)
    max_video_duration_min: int | None = Field(default=None, ge=1, le=360)
    default_llm_provider: Literal["none", "gemini", "openai", "ollama"] | None = None
    default_pdf_engine: Literal["pymupdf", "docling"] | None = None
    default_infographic_embed: Literal["relative_zip", "base64_inline"] | None = None
    asr_engine: Literal["faster_whisper", "phowhisper", "gemini_native"] | None = None
    ocr_engine: Literal["paddleocr", "tesseract"] | None = None


class AdminQueueScanBrief(BaseModel):
    scan_id: int
    nguoi_dung: str
    ten_khoa_hoc: str
    trang_thai: str
    tien_do_phan_tram: int
    che_do_tom_tat: str
    created_at: datetime


class AdminQueueStatusResponse(BaseModel):
    redis_connected: bool
    arq_queued_jobs: int
    arq_in_progress_keys: int
    active_vle_sessions: int
    scans_by_status: dict[str, int]
    active_scans: list[AdminQueueScanBrief] = Field(default_factory=list)


class AdminAuditLogItem(BaseModel):
    id: int
    actor_username: str
    actor_role: str
    action: str
    target_entity: str
    target_id: str | None = None
    summary: str
    created_at: datetime
