"""API Router CRUD Ho so Cau hinh Tom tat (UC10: mau he thong + ho so ca nhan)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.core.security import get_current_user
from backend.models.models import CauHinhTomTat, NguoiDung
from backend.schemas.markdown import (
    ProfileCreateRequest,
    ProfileOut,
    ProfileUpdateRequest,
)
from backend.services.audit_service import record_audit_log


router = APIRouter(prefix="/api/v1/profiles", tags=["Profiles"])


def _to_profile_out(p: CauHinhTomTat) -> ProfileOut:
    return ProfileOut(
        id=p.id,
        nguoi_dung_id=p.nguoi_dung_id,
        is_system=p.nguoi_dung_id is None,
        ten_cau_hinh=p.ten_cau_hinh,
        phong_cach=p.phong_cach,
        ngon_ngu_dau_ra=p.ngon_ngu_dau_ra,
        do_chi_tiet=p.do_chi_tiet,
        template_prompt=p.template_prompt,
        mac_dinh=p.mac_dinh,
        created_at=p.created_at,
    )


@router.get("", response_model=list[ProfileOut])
def list_profiles(
    db: Session = Depends(get_db),
    current_user: NguoiDung = Depends(get_current_user),
) -> list[ProfileOut]:
    rows = list(
        db.execute(
            select(CauHinhTomTat)
            .where(
                or_(
                    CauHinhTomTat.nguoi_dung_id.is_(None),
                    CauHinhTomTat.nguoi_dung_id == current_user.id,
                )
            )
            .order_by(CauHinhTomTat.nguoi_dung_id.is_not(None), CauHinhTomTat.id)
        ).scalars()
    )
    return [_to_profile_out(p) for p in rows]


@router.post("", response_model=ProfileOut, status_code=status.HTTP_201_CREATED)
def create_profile(
    payload: ProfileCreateRequest,
    db: Session = Depends(get_db),
    current_user: NguoiDung = Depends(get_current_user),
) -> ProfileOut:
    if payload.mac_dinh:
        db.execute(
            update(CauHinhTomTat)
            .where(CauHinhTomTat.nguoi_dung_id == current_user.id)
            .values(mac_dinh=False)
        )

    profile = CauHinhTomTat(
        nguoi_dung_id=current_user.id,
        ten_cau_hinh=payload.ten_cau_hinh.strip(),
        phong_cach=payload.phong_cach,
        ngon_ngu_dau_ra=payload.ngon_ngu_dau_ra,
        do_chi_tiet=payload.do_chi_tiet,
        template_prompt=payload.template_prompt.strip(),
        mac_dinh=payload.mac_dinh,
    )
    db.add(profile)
    db.flush()

    record_audit_log(
        db,
        actor_username=current_user.ten_dang_nhap,
        actor_role=current_user.vai_tro,
        action="PROFILE_CREATED",
        target_entity="cau_hinh_tom_tat",
        target_id=str(profile.id),
        summary=f"ten={profile.ten_cau_hinh}, phong_cach={profile.phong_cach}",
    )
    db.commit()
    db.refresh(profile)
    return _to_profile_out(profile)


def _get_editable_profile_or_403(
    db: Session,
    profile_id: int,
    current_user: NguoiDung,
) -> CauHinhTomTat:
    profile = db.get(CauHinhTomTat, profile_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy hồ sơ cấu hình tóm tắt.",
        )
    if profile.nguoi_dung_id is None:
        if current_user.vai_tro != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Chỉ quản trị viên mới được chỉnh sửa hoặc xóa hồ sơ mẫu hệ thống.",
            )
    elif profile.nguoi_dung_id != current_user.id and current_user.vai_tro != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn không có quyền chỉnh sửa hồ sơ của người dùng khác.",
        )
    return profile


@router.put("/{profile_id}", response_model=ProfileOut)
def update_profile(
    profile_id: int,
    payload: ProfileUpdateRequest,
    db: Session = Depends(get_db),
    current_user: NguoiDung = Depends(get_current_user),
) -> ProfileOut:
    profile = _get_editable_profile_or_403(db, profile_id, current_user)

    if payload.mac_dinh is True and profile.nguoi_dung_id is not None:
        db.execute(
            update(CauHinhTomTat)
            .where(
                CauHinhTomTat.nguoi_dung_id == profile.nguoi_dung_id,
                CauHinhTomTat.id != profile.id,
            )
            .values(mac_dinh=False)
        )

    if payload.ten_cau_hinh is not None:
        profile.ten_cau_hinh = payload.ten_cau_hinh.strip()
    if payload.phong_cach is not None:
        profile.phong_cach = payload.phong_cach
    if payload.ngon_ngu_dau_ra is not None:
        profile.ngon_ngu_dau_ra = payload.ngon_ngu_dau_ra
    if payload.do_chi_tiet is not None:
        profile.do_chi_tiet = payload.do_chi_t
    if payload.template_prompt is not None:
        profile.template_prompt = payload.template_prompt.strip()
    if payload.mac_dinh is not None:
        profile.mac_dinh = payload.mac_dinh

    record_audit_log(
        db,
        actor_username=current_user.ten_dang_nhap,
        actor_role=current_user.vai_tro,
        action="PROFILE_UPDATED",
        target_entity="cau_hinh_tom_tat",
        target_id=str(profile.id),
        summary=f"ten={profile.ten_cau_hinh}, mac_dinh={profile.mac_dinh}",
    )
    db.commit()
    db.refresh(profile)
    return _to_profile_out(profile)


@router.delete("/{profile_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_profile(
    profile_id: int,
    db: Session = Depends(get_db),
    current_user: NguoiDung = Depends(get_current_user),
) -> Response:
    profile = _get_editable_profile_or_403(db, profile_id, current_user)
    record_audit_log(
        db,
        actor_username=current_user.ten_dang_nhap,
        actor_role=current_user.vai_tro,
        action="PROFILE_DELETED",
        target_entity="cau_hinh_tom_tat",
        target_id=str(profile.id),
        summary=f"ten={profile.ten_cau_hinh}",
    )
    db.delete(profile)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
