"""Service dieu phoi Phien quet (Scans), ARQ Enqueue, Cancel, Resummarize, SSE & Thong ke (SQL muc 7.1)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from typing import Any

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.core.config import get_settings
from backend.core.redis_client import get_sync_redis, key_job_cancel, key_job_progress
from backend.models.models import (
    CauHinhTomTat,
    ChuongMuc,
    DoanNoiDung,
    KhoaHoc,
    NguoiDung,
    PhienQuet,
    TaiLieuMarkdown,
    TaiNguyen,
)
from backend.schemas.scan import (
    ActionItemOut,
    CreateScanRequest,
    MarkdownVersionBrief,
    ResummarizeRequest,
    ScanDetailResponse,
    ScanStatsResponse,
    ScanSummaryItem,
)
from backend.services.audit_service import record_audit_log


logger = logging.getLogger("vle_api.scans")
TERMINAL_SCAN_STATES: frozenset[str] = frozenset({"hoan_tat", "that_bai", "da_huy"})
ACTIVE_SCAN_STATES: frozenset[str] = frozenset({"cho_xu_ly", "dang_quet", "dang_trich_xuat", "dang_tom_tat"})


async def enqueue_worker_job(function_name: str, *args: Any, **kwargs: Any) -> str | None:
    """Day job vao hang doi ARQ Redis (khong import truc tiep module worker nang trong API)."""
    settings = get_settings()
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        job = await pool.enqueue_job(function_name, *args, **kwargs)
        return job.job_id if job is not None else None
    finally:
        await pool.close()


def get_owned_scan_or_404(
    db: Session,
    scan_id: int,
    current_user: NguoiDung,
    *,
    load_details: bool = False,
) -> PhienQuet:
    """Lay PhienQuet co kiem tra chong IDOR (chi chu so huu hoac admin duoc truy cap)."""
    stmt = select(PhienQuet).where(PhienQuet.id == scan_id)
    if load_details:
        stmt = stmt.options(
            selectinload(PhienQuet.khoa_hoc),
            selectinload(PhienQuet.markdowns),
            selectinload(PhienQuet.chuong_mucs).selectinload(ChuongMuc.tai_nguyens),
        )
    else:
        stmt = stmt.options(selectinload(PhienQuet.khoa_hoc))

    scan = db.execute(stmt).scalar_one_or_none()
    if scan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy phiên quét.")
    if current_user.vai_tro != "admin" and scan.nguoi_dung_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn không có quyền truy cập phiên quét này.",
        )
    return scan


def _serialize_scan_summary(
    scan: PhienQuet,
    *,
    latest_md_id: int | None = None,
    version_count: int = 0,
) -> ScanSummaryItem:
    return ScanSummaryItem(
        id=scan.id,
        khoa_hoc_id=scan.khoa_hoc_id,
        ten_khoa_hoc=scan.khoa_hoc.ten_khoa_hoc if scan.khoa_hoc else "",
        ma_khoa_hoc=scan.khoa_hoc.ma_khoa_hoc if scan.khoa_hoc else None,
        cau_hinh_id=scan.cau_hinh_id,
        che_do_tom_tat=scan.che_do_tom_tat,
        nha_cung_cap_llm=scan.nha_cung_cap_llm,
        ten_model_llm=scan.ten_model_llm,
        pdf_engine=scan.pdf_engine,
        che_do_nhung_anh=scan.che_do_nhung_anh,
        bo_qua_mac_dinh=scan.bo_qua_mac_dinh,
        bao_gom_ocr=scan.bao_gom_ocr,
        phan_tich_video_voice=scan.phan_tich_video_voice,
        trang_thai=scan.trang_thai,
        tien_do_phan_tram=scan.tien_do_phan_tram,
        thong_bao_loi=scan.thong_bao_loi,
        thoi_gian_xu_ly_ms=scan.thoi_gian_xu_ly_ms,
        bat_dau_luc=scan.bat_dau_luc,
        ket_thuc_luc=scan.ket_thuc_luc,
        created_at=scan.created_at,
        latest_markdown_id=latest_md_id,
        version_count=version_count,
    )


async def create_scan_session(
    db: Session,
    current_user: NguoiDung,
    req: CreateScanRequest,
    *,
    enqueue_fn: Any = enqueue_worker_job,
) -> ScanSummaryItem:
    """Khoi tao PhienQuet moi (kiem tra IDOR khoa hoc & cau hinh) va day job vao ARQ."""
    course = db.get(KhoaHoc, req.khoa_hoc_id)
    if course is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy khóa học.")
    if current_user.vai_tro != "admin" and course.nguoi_dung_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn không có quyền quét khóa học của người dùng khác.",
        )

    if req.cau_hinh_id is not None:
        profile = db.get(CauHinhTomTat, req.cau_hinh_id)
        if profile is None or (
            profile.nguoi_dung_id is not None
            and profile.nguoi_dung_id != current_user.id
            and current_user.vai_tro != "admin"
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy hồ sơ cấu hình tóm tắt hợp lệ.",
            )

    scan = PhienQuet(
        khoa_hoc_id=course.id,
        nguoi_dung_id=current_user.id,
        cau_hinh_id=req.cau_hinh_id,
        che_do_tom_tat=req.che_do_tom_tat,
        nha_cung_cap_llm=req.nha_cung_cap_llm,
        ten_model_llm=req.ten_model_llm,
        pdf_engine=req.pdf_engine,
        che_do_nhung_anh=req.che_do_nhung_anh,
        bo_qua_mac_dinh=req.bo_qua_mac_dinh,
        bao_gom_ocr=req.bao_gom_ocr,
        phan_tich_video_voice=req.phan_tich_video_voice,
        trang_thai="cho_xu_ly",
        tien_do_phan_tram=0,
    )
    db.add(scan)
    db.flush()

    record_audit_log(
        db,
        actor_username=current_user.ten_dang_nhap,
        actor_role=current_user.vai_tro,
        action="SCAN_CREATED",
        target_entity="phien_quet",
        target_id=str(scan.id),
        summary=f"khoa_hoc_id={course.id}, che_do={scan.che_do_tom_tat}, pdf_engine={scan.pdf_engine}",
    )
    db.commit()
    db.refresh(scan)
    scan.khoa_hoc = course

    # Day job len ARQ Worker
    if enqueue_fn is not None:
        await enqueue_fn(
            "run_scan_pipeline",
            scan.id,
            selected_chapter_orders=req.selected_chapter_orders,
            action_overrides=req.action_overrides,
        )

    return _serialize_scan_summary(scan, latest_md_id=None, version_count=0)


def list_user_scans(
    db: Session,
    current_user: NguoiDung,
    *,
    trang_thai: str | None = None,
    khoa_hoc_id: int | None = None,
    limit: int = 50,
) -> list[ScanSummaryItem]:
    stmt = (
        select(PhienQuet)
        .options(selectinload(PhienQuet.khoa_hoc), selectinload(PhienQuet.markdowns))
        .order_by(PhienQuet.created_at.desc(), PhienQuet.id.desc())
        .limit(max(1, min(200, limit)))
    )
    if current_user.vai_tro != "admin":
        stmt = stmt.where(PhienQuet.nguoi_dung_id == current_user.id)
    if trang_thai:
        stmt = stmt.where(PhienQuet.trang_thai == trang_thai)
    if khoa_hoc_id is not None:
        stmt = stmt.where(PhienQuet.khoa_hoc_id == khoa_hoc_id)

    scans = list(db.execute(stmt).scalars())
    items: list[ScanSummaryItem] = []
    for s in scans:
        mds = sorted(s.markdowns, key=lambda m: m.phien_ban, reverse=True)
        items.append(
            _serialize_scan_summary(
                s,
                latest_md_id=mds[0].id if mds else None,
                version_count=len(mds),
            )
        )
    return items


def get_scan_detail(
    db: Session,
    scan_id: int,
    current_user: NguoiDung,
) -> ScanDetailResponse:
    scan = get_owned_scan_or_404(db, scan_id, current_user, load_details=True)
    mds = sorted(scan.markdowns, key=lambda m: m.phien_ban, reverse=True)
    base = _serialize_scan_summary(
        scan,
        latest_md_id=mds[0].id if mds else None,
        version_count=len(mds),
    )
    versions = [
        MarkdownVersionBrief(
            id=m.id,
            phien_ban=m.phien_ban,
            ten_file=m.ten_file,
            tong_so_tu_goc=m.tong_so_tu_goc,
            tong_so_tu_md=m.tong_so_tu_md,
            ty_le_nen=float(m.ty_le_nen),
            do_phu_nguon_phan_tram=float(m.do_phu_nguon_phan_tram),
            checksum_sha256=m.checksum_sha256,
            created_at=m.created_at,
        )
        for m in mds
    ]

    actions: list[ActionItemOut] = []
    for ch in sorted(scan.chuong_mucs, key=lambda c: c.thu_tu):
        for tn in sorted(ch.tai_nguyens, key=lambda t: t.id):
            if tn.hanh_dong_xu_ly in {"danh_dau_bai_thi", "danh_dau_nop_bai", "danh_dau_thao_luan"}:
                actions.append(
                    ActionItemOut(
                        tai_nguyen_id=tn.id,
                        tieu_de=tn.tieu_de,
                        hanh_dong_xu_ly=tn.hanh_dong_xu_ly,
                        nguon_url=tn.nguon_url,
                        deadline_luc=tn.deadline_luc,
                        chuong_tieu_de=ch.tieu_de,
                    )
                )

    return ScanDetailResponse(
        **base.model_dump(),
        markdown_versions=versions,
        action_items=actions,
    )


def cancel_scan_session(
    db: Session,
    scan_id: int,
    current_user: NguoiDung,
) -> tuple[str, str]:
    """Dat co huy job_cancel:{scan_id} tren Redis va cap nhat trang thai huy an toan."""
    scan = get_owned_scan_or_404(db, scan_id, current_user)
    if scan.trang_thai in TERMINAL_SCAN_STATES:
        return scan.trang_thai, f"Phiên quét đã ở trạng thái kết thúc ({scan.trang_thai})."

    r = get_sync_redis()
    r.setex(key_job_cancel(scan.id), 3600, "1")

    # Neu phien chua bat dau xu ly trong worker (hoac dang cho), danh dau da_huy ngay
    scan.trang_thai = "da_huy"
    scan.ket_thuc_luc = datetime.now(timezone.utc)
    scan.thong_bao_loi = "Đã hủy theo yêu cầu người dùng."

    record_audit_log(
        db,
        actor_username=current_user.ten_dang_nhap,
        actor_role=current_user.vai_tro,
        action="SCAN_CANCELLED",
        target_entity="phien_quet",
        target_id=str(scan.id),
        summary="Nguoi dung yeu cau huy phien quet",
    )
    db.commit()

    cancel_event = json.dumps(
        {
            "scan_id": scan.id,
            "phase": "cancelled",
            "status": "da_huy",
            "percent": scan.tien_do_phan_tram,
            "message": "Phiên quét đã được hủy theo yêu cầu người dùng.",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        ensure_ascii=False,
    )
    r.publish(key_job_progress(scan.id), cancel_event)
    r.setex(f"job_progress_last:{scan.id}", 3600, cancel_event)
    return "da_huy", "Đã gửi tín hiệu hủy phiên quét thành công."


async def trigger_resummarize(
    db: Session,
    scan_id: int,
    current_user: NguoiDung,
    req: ResummarizeRequest,
    *,
    enqueue_fn: Any = enqueue_worker_job,
) -> tuple[str | None, str]:
    """Tai tom tat tu du lieu sach da luu trong DB (KHONG quet lai VLE va khong doi cookie VLE)."""
    scan = get_owned_scan_or_404(db, scan_id, current_user)
    if scan.trang_thai in {"dang_quet", "dang_trich_xuat", "dang_tom_tat"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Phiên quét đang chạy, vui lòng đợi hoàn tất hoặc hủy trước khi tái tóm tắt.",
        )

    # Kiem tra da co du lieu sach ChuongMuc/DoanNoiDung trong CSDL
    chunk_count = db.execute(
        select(func.count(DoanNoiDung.id))
        .join(TaiNguyen, DoanNoiDung.tai_nguyen_id == TaiNguyen.id)
        .join(ChuongMuc, TaiNguyen.chuong_muc_id == ChuongMuc.id)
        .where(ChuongMuc.phien_quet_id == scan.id)
    ).scalar_one()
    if int(chunk_count) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Phiên quét chưa có dữ liệu trích xuất sạch để tái tóm tắt.",
        )

    if req.cau_hinh_id is not None:
        profile = db.get(CauHinhTomTat, req.cau_hinh_id)
        if profile is None or (
            profile.nguoi_dung_id is not None
            and profile.nguoi_dung_id != current_user.id
            and current_user.vai_tro != "admin"
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy hồ sơ cấu hình tóm tắt hợp lệ.",
            )
        scan.cau_hinh_id = req.cau_hinh_id

    if req.che_do_tom_tat is not None:
        scan.che_do_tom_tat = req.che_do_tom_tat
    if req.nha_cung_cap_llm is not None:
        scan.nha_cung_cap_llm = req.nha_cung_cap_llm
    if req.ten_model_llm is not None:
        scan.ten_model_llm = req.ten_model_llm
    if req.che_do_nhung_anh is not None:
        scan.che_do_nhung_anh = req.che_do_nhung_anh

    scan.trang_thai = "dang_tom_tat"
    scan.tien_do_phan_tram = 60
    scan.thong_bao_loi = None

    # Xoa co cancel cu (neu co)
    get_sync_redis().delete(key_job_cancel(scan.id))

    record_audit_log(
        db,
        actor_username=current_user.ten_dang_nhap,
        actor_role=current_user.vai_tro,
        action="SCAN_RESUMMARIZE_REQUESTED",
        target_entity="phien_quet",
        target_id=str(scan.id),
        summary=f"che_do={scan.che_do_tom_tat}, nhung_anh={scan.che_do_nhung_anh}",
    )
    db.commit()

    job_id = None
    if enqueue_fn is not None:
        job_id = await enqueue_fn(
            "run_resummarize_pipeline",
            scan.id,
            cau_hinh_id=req.cau_hinh_id,
            che_do_tom_tat=req.che_do_tom_tat,
            nha_cung_cap_llm=req.nha_cung_cap_llm,
            ten_model_llm=req.ten_model_llm,
            che_do_nhung_anh=req.che_do_nhung_anh,
        )

    return job_id, "dang_tom_tat"


def get_scan_stats(
    db: Session,
    scan_id: int,
    current_user: NguoiDung,
) -> ScanStatsResponse:
    """Truy van thong ke phien quet khop SQL muc 7.1 trong 04. Database design.md."""
    scan = get_owned_scan_or_404(db, scan_id, current_user)

    chapter_count = int(
        db.execute(
            select(func.count(ChuongMuc.id)).where(ChuongMuc.phien_quet_id == scan.id)
        ).scalar_one()
    )

    by_type_rows = db.execute(
        select(TaiNguyen.loai_tai_nguyen, func.count(TaiNguyen.id))
        .join(ChuongMuc, TaiNguyen.chuong_muc_id == ChuongMuc.id)
        .where(ChuongMuc.phien_quet_id == scan.id)
        .group_by(TaiNguyen.loai_tai_nguyen)
    ).all()
    theo_loai = {str(k): int(v) for k, v in by_type_rows}

    by_action_rows = db.execute(
        select(TaiNguyen.hanh_dong_xu_ly, func.count(TaiNguyen.id))
        .join(ChuongMuc, TaiNguyen.chuong_muc_id == ChuongMuc.id)
        .where(ChuongMuc.phien_quet_id == scan.id)
        .group_by(TaiNguyen.hanh_dong_xu_ly)
    ).all()
    theo_hanh_dong = {str(k): int(v) for k, v in by_action_rows}

    by_status_rows = db.execute(
        select(TaiNguyen.trang_thai_trich_xuat, func.count(TaiNguyen.id))
        .join(ChuongMuc, TaiNguyen.chuong_muc_id == ChuongMuc.id)
        .where(ChuongMuc.phien_quet_id == scan.id)
        .group_by(TaiNguyen.trang_thai_trich_xuat)
    ).all()
    theo_trang_thai = {str(k): int(v) for k, v in by_status_rows}

    mds = list(
        db.execute(
            select(TaiLieuMarkdown)
            .where(TaiLieuMarkdown.phien_quet_id == scan.id)
            .order_by(TaiLieuMarkdown.phien_ban.desc())
        ).scalars()
    )
    latest_md = mds[0] if mds else None

    return ScanStatsResponse(
        scan_id=scan.id,
        khoa_hoc_id=scan.khoa_hoc_id,
        ten_khoa_hoc=scan.khoa_hoc.ten_khoa_hoc if scan.khoa_hoc else "",
        trang_thai=scan.trang_thai,
        thoi_gian_xu_ly_ms=scan.thoi_gian_xu_ly_ms,
        tong_so_chuong=chapter_count,
        tong_so_tai_nguyen=sum(theo_loai.values()),
        theo_loai_tai_nguyen=theo_loai,
        theo_hanh_dong_xu_ly=theo_hanh_dong,
        theo_trang_thai_trich_xuat=theo_trang_thai,
        tong_so_tu_goc=latest_md.tong_so_tu_goc if latest_md else 0,
        tong_so_tu_md=latest_md.tong_so_tu_md if latest_md else 0,
        ty_le_nen=float(latest_md.ty_le_nen) if latest_md else 0.0,
        do_phu_nguon_phan_tram=float(latest_md.do_phu_nguon_phan_tram) if latest_md else 0.0,
        so_phien_ban_markdown=len(mds),
    )
