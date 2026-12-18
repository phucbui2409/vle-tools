"""Courses & Course TOC Preview API endpoints (UC03, UC04) with strict anti-IDOR checks."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.core.security import get_current_user
from backend.crawler.selectors import VLE_MY_COURSES_URL
from backend.crawler.tree_crawler import fetch_vle_html_with_session, parse_course_tree_html
from backend.crawler.vle_connector import parse_my_courses_html
from backend.models.models import KhoaHoc, NguoiDung
from backend.schemas.auth import MessageResponse
from backend.schemas.course import (
    CourseOut,
    CourseSyncResponse,
    CourseTocResponse,
    TocResourceOut,
    TocSectionOut,
)
from backend.services.audit_service import record_audit_log
from backend.services.vle_session_service import load_vle_session

router = APIRouter(prefix="/api/v1/courses", tags=["Courses"])


def _require_vle_session(user_id: int) -> dict:
    session_state = load_vle_session(user_id)
    if session_state is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="VLE_SESSION_EXPIRED: Vui lòng kết nối lại phiên vle.hcmue.edu.vn.",
        )
    return session_state


def _get_owned_course(db: Session, course_id: int, user_id: int) -> KhoaHoc:
    """Chong IDOR: chi tra ve khoa hoc thuoc chinh nguoi_dung_id trong JWT."""
    course = db.execute(
        select(KhoaHoc).where(KhoaHoc.id == course_id, KhoaHoc.nguoi_dung_id == user_id)
    ).scalar_one_or_none()
    if course is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy khóa học.",
        )
    return course


@router.post("/sync", response_model=CourseSyncResponse)
def sync_my_courses(
    current_user: NguoiDung = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CourseSyncResponse:
    """Dong bo danh sach My Courses tu vle.hcmue.edu.vn va UPSERT vao bang khoa_hoc (UC03)."""
    storage_state = _require_vle_session(current_user.id)
    try:
        html = fetch_vle_html_with_session(VLE_MY_COURSES_URL, storage_state)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Không thể tải trang My Courses từ vle.hcmue.edu.vn.",
        ) from exc

    parsed_items = parse_my_courses_html(html)
    upserted: list[KhoaHoc] = []

    for item in parsed_items:
        existing = db.execute(
            select(KhoaHoc).where(
                KhoaHoc.nguoi_dung_id == current_user.id,
                KhoaHoc.vle_course_id == item.vle_course_id,
            )
        ).scalar_one_or_none()
        if existing is None:
            course = KhoaHoc(
                nguoi_dung_id=current_user.id,
                vle_course_id=item.vle_course_id,
                ma_khoa_hoc=item.ma_khoa_hoc,
                ten_khoa_hoc=item.ten_khoa_hoc,
                giang_vien=item.giang_vien,
                hoc_ky=item.hoc_ky,
                course_url=item.course_url,
            )
            db.add(course)
            upserted.append(course)
        else:
            existing.ma_khoa_hoc = item.ma_khoa_hoc
            existing.ten_khoa_hoc = item.ten_khoa_hoc
            existing.giang_vien = item.giang_vien
            existing.hoc_ky = item.hoc_ky
            existing.course_url = item.course_url
            upserted.append(existing)

    record_audit_log(
        db,
        actor_username=current_user.ten_dang_nhap,
        actor_role=current_user.vai_tro,
        action="SYNC_MY_COURSES",
        target_entity="khoa_hoc",
        summary=f"Dong bo thanh cong {len(upserted)} khoa hoc tu My Courses",
    )
    db.commit()
    for c in upserted:
        db.refresh(c)

    return CourseSyncResponse(
        synced_count=len(upserted),
        courses=[CourseOut.model_validate(c) for c in upserted],
    )


@router.get("", response_model=list[CourseOut])
def list_my_courses(
    current_user: NguoiDung = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CourseOut]:
    """Liet ke danh sach khoa hoc thuoc so huu cua nguoi dung hien tai."""
    rows = (
        db.execute(
            select(KhoaHoc)
            .where(KhoaHoc.nguoi_dung_id == current_user.id)
            .order_by(KhoaHoc.lan_quet_cuoi.desc().nulls_last(), KhoaHoc.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [CourseOut.model_validate(r) for r in rows]


@router.get("/{course_id}/toc", response_model=CourseTocResponse)
def preview_course_toc(
    course_id: int,
    bo_qua_mac_dinh: bool = Query(default=True),
    current_user: NguoiDung = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CourseTocResponse:
    """Xem truoc cay chuong muc & nhan phan loai 3 nhom truoc khi quet sau (UC04)."""
    course = _get_owned_course(db, course_id, current_user.id)
    storage_state = _require_vle_session(current_user.id)
    try:
        html = fetch_vle_html_with_session(course.course_url, storage_state)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Không thể tải mục lục khóa học từ vle.hcmue.edu.vn.",
        ) from exc

    sections = parse_course_tree_html(html, bo_qua_mac_dinh=bo_qua_mac_dinh)
    counts = {"SKIP": 0, "ACTION_ONLY": 0, "EXTRACT_AND_SUMMARIZE": 0}
    sections_out: list[TocSectionOut] = []
    for sec in sections:
        res_outs = []
        for r in sec.tai_nguyens:
            counts[r.nhom_xu_ly] = counts.get(r.nhom_xu_ly, 0) + 1
            res_outs.append(
                TocResourceOut(
                    vle_resource_id=r.vle_resource_id,
                    tieu_de=r.tieu_de,
                    nguon_url=r.nguon_url,
                    loai_tai_nguyen=r.loai_tai_nguyen,
                    hanh_dong_xu_ly=r.hanh_dong_xu_ly,
                    nhom_xu_ly=r.nhom_xu_ly,
                    ly_do=r.ly_do,
                    allow_deep_navigation=r.allow_deep_navigation,
                    deadline_luc=r.deadline_luc,
                )
            )
        sections_out.append(
            TocSectionOut(
                section_key=sec.section_key,
                thu_tu=sec.thu_tu,
                tieu_de=sec.tieu_de,
                mo_ta=sec.mo_ta,
                tai_nguyens=res_outs,
            )
        )

    return CourseTocResponse(
        course=CourseOut.model_validate(course),
        summary_counts=counts,
        sections=sections_out,
    )


@router.delete("/{course_id}", response_model=MessageResponse)
def delete_course(
    course_id: int,
    current_user: NguoiDung = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Xoa vinh vien khoa hoc va toan bo du lieu quet con (ON DELETE CASCADE, chong IDOR)."""
    course = _get_owned_course(db, course_id, current_user.id)
    course_name = course.ten_khoa_hoc
    db.delete(course)
    record_audit_log(
        db,
        actor_username=current_user.ten_dang_nhap,
        actor_role=current_user.vai_tro,
        action="DELETE_COURSE",
        target_entity="khoa_hoc",
        target_id=course_id,
        summary=f"Xoa khoa hoc: {course_name}",
    )
    db.commit()
    return MessageResponse(message=f"Đã xóa khóa học '{course_name}'.")
