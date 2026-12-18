"""API Router Cong Quan tri (UC12-UC14): Users, System Config, ARQ Queue & Audit Logs — bat buoc require_admin."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from backend.core.config import get_settings
from backend.core.database import get_db
from backend.core.redis_client import get_sync_redis
from backend.core.security import get_password_hash, require_admin
from backend.models.models import AuditLog, KhoaHoc, NguoiDung, PhienQuet
from backend.schemas.admin import (
    AdminAuditLogItem,
    AdminQueueScanBrief,
    AdminQueueStatusResponse,
    AdminResetPasswordRequest,
    AdminSystemConfig,
    AdminSystemConfigUpdate,
    AdminToggleUserStatusRequest,
    AdminUserItem,
)
from backend.schemas.auth import MessageResponse
from backend.services.audit_service import record_audit_log
from backend.services.vle_session_service import revoke_vle_session


router = APIRouter(
    prefix="/api/v1/admin",
    tags=["Admin"],
    dependencies=[Depends(require_admin)],
)

RUNTIME_CONFIG_REDIS_KEY = "vle_admin:runtime_config"


def _load_effective_config() -> AdminSystemConfig:
    s = get_settings()
    base = {
        "vle_rate_limit_rps": s.vle_rate_limit_rps,
        "vle_rate_limit_burst": s.vle_rate_limit_burst,
        "vle_session_ttl_seconds": s.vle_session_ttl_seconds,
        "max_file_size_mb": s.max_file_size_mb,
        "max_video_duration_min": s.max_video_duration_min,
        "default_llm_provider": s.default_llm_provider if s.default_llm_provider in {"none", "gemini", "openai", "ollama"} else "none",
        "default_pdf_engine": s.default_pdf_engine if s.default_pdf_engine in {"pymupdf", "docling"} else "pymupdf",
        "default_infographic_embed": s.default_infographic_embed if s.default_infographic_embed in {"relative_zip", "base64_inline"} else "relative_zip",
        "asr_engine": s.asr_engine if s.asr_engine in {"faster_whisper", "phowhisper", "gemini_native"} else "faster_whisper",
        "ocr_engine": s.ocr_engine if s.ocr_engine in {"paddleocr", "tesseract"} else "paddleocr",
    }
    try:
        raw = get_sync_redis().get(RUNTIME_CONFIG_REDIS_KEY)
        if raw:
            overrides = json.loads(raw)
            if isinstance(overrides, dict):
                base.update({k: v for k, v in overrides.items() if k in base and v is not None})
    except Exception:
        pass
    return AdminSystemConfig(**base)


@router.get("/users", response_model=list[AdminUserItem])
def admin_list_users(
    search: str | None = Query(default=None, max_length=100),
    role: str | None = Query(default=None),
    active: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[AdminUserItem]:
    stmt = select(NguoiDung).order_by(NguoiDung.created_at.desc(), NguoiDung.id.desc())
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                NguoiDung.ten_dang_nhap.ilike(pat),
                NguoiDung.ho_ten.ilike(pat),
                NguoiDung.email.ilike(pat),
            )
        )
    if role in {"sinh_vien", "admin"}:
        stmt = stmt.where(NguoiDung.vai_tro == role)
    if active is not None:
        stmt = stmt.where(NguoiDung.dang_hoat_dong == active)

    users = list(db.execute(stmt).scalars())
    if not users:
        return []

    user_ids = [u.id for u in users]
    course_counts = dict(
        db.execute(
            select(KhoaHoc.nguoi_dung_id, func.count(KhoaHoc.id))
            .where(KhoaHoc.nguoi_dung_id.in_(user_ids))
            .group_by(KhoaHoc.nguoi_dung_id)
        ).all()
    )
    scan_counts = dict(
        db.execute(
            select(PhienQuet.nguoi_dung_id, func.count(PhienQuet.id))
            .where(PhienQuet.nguoi_dung_id.in_(user_ids))
            .group_by(PhienQuet.nguoi_dung_id)
        ).all()
    )

    return [
        AdminUserItem(
            id=u.id,
            ten_dang_nhap=u.ten_dang_nhap,
            vai_tro=u.vai_tro,
            ho_ten=u.ho_ten,
            email=u.email,
            dang_hoat_dong=u.dang_hoat_dong,
            created_at=u.created_at,
            course_count=int(course_counts.get(u.id, 0)),
            scan_count=int(scan_counts.get(u.id, 0)),
        )
        for u in users
    ]


@router.patch("/users/{user_id}/status", response_model=AdminUserItem)
def admin_toggle_user_status(
    user_id: int,
    payload: AdminToggleUserStatusRequest,
    db: Session = Depends(get_db),
    admin_user: NguoiDung = Depends(require_admin),
) -> AdminUserItem:
    target = db.get(NguoiDung, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy người dùng.")
    if target.id == admin_user.id and not payload.dang_hoat_dong:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không thể tự khóa tài khoản quản trị đang đăng nhập.",
        )

    target.dang_hoat_dong = payload.dang_hoat_dong
    if not payload.dang_hoat_dong:
        # Thu hoi lap tuc phien VLE cua nguoi dung bi khoa
        revoke_vle_session(target.id)

    record_audit_log(
        db,
        actor_username=admin_user.ten_dang_nhap,
        actor_role=admin_user.vai_tro,
        action="ADMIN_USER_STATUS_CHANGED",
        target_entity="nguoi_dung",
        target_id=str(target.id),
        summary=f"target={target.ten_dang_nhap}, dang_hoat_dong={target.dang_hoat_dong}",
    )
    db.commit()
    db.refresh(target)

    c_cnt = int(
        db.execute(select(func.count(KhoaHoc.id)).where(KhoaHoc.nguoi_dung_id == target.id)).scalar_one()
    )
    s_cnt = int(
        db.execute(select(func.count(PhienQuet.id)).where(PhienQuet.nguoi_dung_id == target.id)).scalar_one()
    )
    return AdminUserItem(
        id=target.id,
        ten_dang_nhap=target.ten_dang_nhap,
        vai_tro=target.vai_tro,
        ho_ten=target.ho_ten,
        email=target.email,
        dang_hoat_dong=target.dang_hoat_dong,
        created_at=target.created_at,
        course_count=c_cnt,
        scan_count=s_cnt,
    )


@router.post("/users/{user_id}/reset-password", response_model=MessageResponse)
def admin_reset_user_password(
    user_id: int,
    payload: AdminResetPasswordRequest,
    db: Session = Depends(get_db),
    admin_user: NguoiDung = Depends(require_admin),
) -> MessageResponse:
    target = db.get(NguoiDung, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy người dùng.")

    target.mat_khau_hash = get_password_hash(payload.mat_khau_moi)
    record_audit_log(
        db,
        actor_username=admin_user.ten_dang_nhap,
        actor_role=admin_user.vai_tro,
        action="ADMIN_PASSWORD_RESET",
        target_entity="nguoi_dung",
        target_id=str(target.id),
        summary=f"Cap lai mat khau moi cho tai khoan {target.ten_dang_nhap}",
    )
    db.commit()
    return MessageResponse(message=f"Đã cấp lại mật khẩu mới cho tài khoản '{target.ten_dang_nhap}'.")


@router.get("/config", response_model=AdminSystemConfig)
def admin_get_config() -> AdminSystemConfig:
    return _load_effective_config()


@router.put("/config", response_model=AdminSystemConfig)
def admin_update_config(
    payload: AdminSystemConfigUpdate,
    db: Session = Depends(get_db),
    admin_user: NguoiDung = Depends(require_admin),
) -> AdminSystemConfig:
    current = _load_effective_config().model_dump()
    updates = payload.model_dump(exclude_none=True)
    current.update(updates)
    validated = AdminSystemConfig(**current)

    get_sync_redis().set(RUNTIME_CONFIG_REDIS_KEY, json.dumps(validated.model_dump()))
    record_audit_log(
        db,
        actor_username=admin_user.ten_dang_nhap,
        actor_role=admin_user.vai_tro,
        action="ADMIN_CONFIG_UPDATED",
        target_entity="system_config",
        target_id="runtime",
        summary=f"Cap nhat cau hinh: {', '.join(sorted(updates.keys())) or 'none'}",
    )
    db.commit()
    return validated


@router.get("/queue", response_model=AdminQueueStatusResponse)
def admin_get_queue_status(
    db: Session = Depends(get_db),
) -> AdminQueueStatusResponse:
    r = get_sync_redis()
    redis_ok = False
    queued_jobs = 0
    in_progress = 0
    vle_sessions = 0
    try:
        redis_ok = bool(r.ping())
        queued_jobs = int(r.zcard("arq:queue") or 0)
        in_progress = len(list(r.scan_iter(match="arq:in-progress:*", count=100)))
        vle_sessions = len(list(r.scan_iter(match="vle_session:*", count=100)))
    except Exception:
        redis_ok = False

    status_rows = db.execute(
        select(PhienQuet.trang_thai, func.count(PhienQuet.id)).group_by(PhienQuet.trang_thai)
    ).all()
    scans_by_status = {str(k): int(v) for k, v in status_rows}

    active_rows = list(
        db.execute(
            select(PhienQuet)
            .options(selectinload(PhienQuet.nguoi_dung), selectinload(PhienQuet.khoa_hoc))
            .where(PhienQuet.trang_thai.in_(["cho_xu_ly", "dang_quet", "dang_trich_xuat", "dang_tom_tat"]))
            .order_by(PhienQuet.created_at.desc())
            .limit(30)
        ).scalars()
    )
    active_briefs = [
        AdminQueueScanBrief(
            scan_id=s.id,
            nguoi_dung=s.nguoi_dung.ten_dang_nhap if s.nguoi_dung else f"#{s.nguoi_dung_id}",
            ten_khoa_hoc=s.khoa_hoc.ten_khoa_hoc if s.khoa_hoc else f"#{s.khoa_hoc_id}",
            trang_thai=s.trang_thai,
            tien_do_phan_tram=s.tien_do_phan_tram,
            che_do_tom_tat=s.che_do_tom_tat,
            created_at=s.created_at,
        )
        for s in active_rows
    ]

    return AdminQueueStatusResponse(
        redis_connected=redis_ok,
        arq_queued_jobs=queued_jobs,
        arq_in_progress_keys=in_progress,
        active_vle_sessions=vle_sessions,
        scans_by_status=scans_by_status,
        active_scans=active_briefs,
    )


@router.get("/audit-logs", response_model=list[AdminAuditLogItem])
def admin_list_audit_logs(
    action: str | None = Query(default=None, max_length=50),
    actor: str | None = Query(default=None, max_length=50),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[AdminAuditLogItem]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit)
    if action and action.strip():
        stmt = stmt.where(AuditLog.action.ilike(f"%{action.strip()}%"))
    if actor and actor.strip():
        stmt = stmt.where(AuditLog.actor_username.ilike(f"%{actor.strip()}%"))
    if q and q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                AuditLog.summary.ilike(pat),
                AuditLog.action.ilike(pat),
                AuditLog.target_entity.ilike(pat),
                AuditLog.actor_username.ilike(pat),
            )
        )

    rows = list(db.execute(stmt).scalars())
    return [
        AdminAuditLogItem(
            id=row.id,
            actor_username=row.actor_username,
            actor_role=row.actor_role,
            action=row.action,
            target_entity=row.target_entity,
            target_id=row.target_id,
            summary=row.summary,
            created_at=row.created_at,
        )
        for row in rows
    ]
