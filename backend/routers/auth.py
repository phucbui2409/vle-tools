"""Authentication API endpoints (UC01): register, login, me, change-password, logout."""

from __future__ import annotations

import hashlib
import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.database import get_db
from backend.core.security import (
    create_access_token,
    get_current_user,
    get_password_hash,
    verify_password,
)
from backend.crawler.selectors import VLE_MY_COURSES_URL
from backend.crawler.tree_crawler import fetch_vle_html_with_session
from backend.crawler.vle_connector import (
    ephemeral_http_login,
    extract_profile_name_from_vle_html,
    parse_cookie_input_to_storage_state,
    parse_my_courses_html,
    verify_vle_session_http,
)
from backend.models.models import KhoaHoc, NguoiDung
from backend.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    TokenResponse,
    UserOut,
    VleCookieLoginRequest,
    VleLoginRequest,
)
from backend.services.audit_service import record_audit_log
from backend.services.vle_session_service import (
    get_vle_session_status,
    revoke_vle_session,
    save_vle_session,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])

GENERIC_LOGIN_ERROR = "Tên đăng nhập hoặc mật khẩu không chính xác."


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> UserOut:
    """Dang ky tai khoan moi voi vai tro mac dinh sinh_vien."""
    existing = db.execute(
        select(NguoiDung).where(
            or_(
                func.lower(NguoiDung.ten_dang_nhap) == payload.ten_dang_nhap,
                func.lower(NguoiDung.email) == payload.email,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tên đăng nhập hoặc email đã được sử dụng.",
        )

    user = NguoiDung(
        ten_dang_nhap=payload.ten_dang_nhap,
        mat_khau_hash=get_password_hash(payload.mat_khau),
        vai_tro="sinh_vien",
        ho_ten=payload.ho_ten,
        email=payload.email,
        dang_hoat_dong=True,
    )
    db.add(user)
    db.flush()

    record_audit_log(
        db,
        actor_username=user.ten_dang_nhap,
        actor_role=user.vai_tro,
        action="REGISTER",
        target_entity="nguoi_dung",
        target_id=user.id,
        summary=f"Dang ky tai khoan moi: {user.ten_dang_nhap}",
    )
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Dang nhap bang ten_dang_nhap hoac email, cap JWT HS256 (chong User Enumeration)."""
    user = db.execute(
        select(NguoiDung).where(
            or_(
                func.lower(NguoiDung.ten_dang_nhap) == payload.ten_dang_nhap,
                func.lower(NguoiDung.email) == payload.ten_dang_nhap,
            )
        )
    ).scalar_one_or_none()

    if user is None or not verify_password(payload.mat_khau, user.mat_khau_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_LOGIN_ERROR,
        )

    if not user.dang_hoat_dong:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tài khoản đã bị khóa. Vui lòng liên hệ quản trị viên.",
        )

    settings = get_settings()
    token = create_access_token(
        sub=user.ten_dang_nhap,
        user_id=user.id,
        vai_tro=user.vai_tro,
        ho_ten=user.ho_ten,
    )
    record_audit_log(
        db,
        actor_username=user.ten_dang_nhap,
        actor_role=user.vai_tro,
        action="LOGIN",
        target_entity="nguoi_dung",
        target_id=user.id,
        summary="Dang nhap thanh cong",
    )
    db.commit()

    return TokenResponse(
        access_token=token,
        expires_in=settings.jwt_expire_minutes * 60,
        user=UserOut.model_validate(user),
    )


def _derive_vle_identity(raw_identifier: str, display_name: str | None = None) -> tuple[str, str, str]:
    """Chuan hoa (ten_dang_nhap, email, ho_ten) tu tai khoan VLE HCMUE."""
    ident = (raw_identifier or "").strip().lower()
    if "@" in ident:
        local_part = ident.split("@", 1)[0]
        email = ident[:120]
    else:
        local_part = ident
        clean_local = re.sub(r"[^a-z0-9_.-]+", "_", local_part).strip("._-") or "sv_vle"
        email = f"{clean_local[:60]}@student.hcmue.edu.vn"

    username = re.sub(r"[^a-z0-9_.-]+", "_", local_part).strip("._-")[:50]
    if len(username) < 3:
        username = f"vle_{hashlib.sha256(ident.encode('utf-8')).hexdigest()[:8]}"

    ho_ten = (display_name or "").strip()[:100]
    if len(ho_ten) < 2:
        ho_ten = f"Sinh viên VLE ({username})"
    return username, email, ho_ten


def _get_or_provision_vle_user(
    db: Session,
    *,
    raw_identifier: str,
    display_name: str | None = None,
) -> NguoiDung:
    """Tim hoac tu dong khoi tao tai khoan NguoiDung cho sinh vien dang nhap truc tiep bang VLE (khong luu mat khau VLE)."""
    username, email, ho_ten = _derive_vle_identity(raw_identifier, display_name)
    existing = db.execute(
        select(NguoiDung).where(
            or_(
                func.lower(NguoiDung.ten_dang_nhap) == username,
                func.lower(NguoiDung.email) == email,
            )
        )
    ).scalar_one_or_none()

    if existing is not None:
        if not existing.dang_hoat_dong:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài khoản đã bị khóa. Vui lòng liên hệ quản trị viên.",
            )
        if display_name and len(display_name.strip()) >= 2:
            existing.ho_ten = display_name.strip()[:100]
        return existing

    # Zero-Plaintext: sinh mat khau noi bo ngau nhien (KHONG luu mat khau VLE cua sinh vien)
    user = NguoiDung(
        ten_dang_nhap=username,
        mat_khau_hash=get_password_hash(secrets.token_urlsafe(32)),
        vai_tro="sinh_vien",
        ho_ten=ho_ten,
        email=email,
        dang_hoat_dong=True,
    )
    db.add(user)
    db.flush()
    return user


def _upsert_courses_from_html(db: Session, user_id: int, mycourses_html: str) -> int:
    """Tu dong dong bo danh sach My Courses ngay khi dang nhap VLE thanh cong."""
    if not mycourses_html or not mycourses_html.strip():
        return 0
    parsed_items = parse_my_courses_html(mycourses_html)
    count = 0
    for item in parsed_items:
        existing = db.execute(
            select(KhoaHoc).where(
                KhoaHoc.nguoi_dung_id == user_id,
                KhoaHoc.vle_course_id == item.vle_course_id,
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                KhoaHoc(
                    nguoi_dung_id=user_id,
                    vle_course_id=item.vle_course_id,
                    ma_khoa_hoc=item.ma_khoa_hoc,
                    ten_khoa_hoc=item.ten_khoa_hoc,
                    giang_vien=item.giang_vien,
                    hoc_ky=item.hoc_ky,
                    course_url=item.course_url,
                )
            )
        else:
            existing.ma_khoa_hoc = item.ma_khoa_hoc
            existing.ten_khoa_hoc = item.ten_khoa_hoc
            existing.giang_vien = item.giang_vien
            existing.hoc_ky = item.hoc_ky
            existing.course_url = item.course_url
        count += 1
    return count


@router.post("/vle-login", response_model=TokenResponse)
def vle_direct_login(payload: VleLoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Dang nhap 1 buoc bang tai khoan VLE HCMUE (khong can dang ky) & tu dong lien ket phien VLE + dong bo My Courses.

    Van ho tro dang nhap tai khoan Quan tri vien (admin) cuc bo tren cung man hinh.
    """
    settings = get_settings()
    raw_ident = payload.ten_dang_nhap.strip()
    ident_lower = raw_ident.lower()

    # 1) Cho phep tai khoan admin cuc bo dang nhap truc tiep khong goi ra VLE
    local_admin = db.execute(
        select(NguoiDung).where(
            NguoiDung.vai_tro == "admin",
            or_(
                func.lower(NguoiDung.ten_dang_nhap) == ident_lower,
                func.lower(NguoiDung.email) == ident_lower,
            ),
        )
    ).scalar_one_or_none()
    if local_admin is not None and verify_password(payload.mat_khau, local_admin.mat_khau_hash):
        if not local_admin.dang_hoat_dong:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài khoản quản trị đã bị khóa.",
            )
        token = create_access_token(
            sub=local_admin.ten_dang_nhap,
            user_id=local_admin.id,
            vai_tro=local_admin.vai_tro,
            ho_ten=local_admin.ho_ten,
        )
        vle_st = get_vle_session_status(local_admin.id)
        record_audit_log(
            db,
            actor_username=local_admin.ten_dang_nhap,
            actor_role=local_admin.vai_tro,
            action="LOGIN",
            target_entity="nguoi_dung",
            target_id=local_admin.id,
            summary="Dang nhap quan tri vien qua cong VLE Login",
        )
        db.commit()
        return TokenResponse(
            access_token=token,
            expires_in=settings.jwt_expire_minutes * 60,
            user=UserOut.model_validate(local_admin),
            vle_connected=bool(vle_st["connected"]),
            vle_expires_in_seconds=int(vle_st["expires_in_seconds"]),
            synced_courses_count=0,
        )

    # 2) Xac thuc truc tiep voi vle.hcmue.edu.vn va lay cookie phien (Zero-Plaintext)
    try:
        storage_state, mycourses_html, display_name = ephemeral_http_login(
            raw_ident, payload.mat_khau, fetch_courses=payload.auto_sync_courses
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc) or GENERIC_LOGIN_ERROR,
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Không thể kết nối tới vle.hcmue.edu.vn để xác thực. Vui lòng thử lại sau ít phút.",
        ) from exc
    finally:
        payload.mat_khau = ""

    # 3) Tu dong tao / cap nhat NguoiDung + luu phien VLE ma hoa AES-256 tren Redis + dong bo My Courses
    user = _get_or_provision_vle_user(db, raw_identifier=raw_ident, display_name=display_name)
    ttl = save_vle_session(user.id, storage_state)
    synced_count = (
        _upsert_courses_from_html(db, user.id, mycourses_html)
        if payload.auto_sync_courses
        else 0
    )

    token = create_access_token(
        sub=user.ten_dang_nhap,
        user_id=user.id,
        vai_tro=user.vai_tro,
        ho_ten=user.ho_ten,
    )
    record_audit_log(
        db,
        actor_username=user.ten_dang_nhap,
        actor_role=user.vai_tro,
        action="VLE_DIRECT_LOGIN",
        target_entity="nguoi_dung",
        target_id=user.id,
        summary=f"Dang nhap truc tiep bang tai khoan VLE va tu dong lien ket (ttl={ttl}s, synced_courses={synced_count})",
    )
    db.commit()
    db.refresh(user)

    return TokenResponse(
        access_token=token,
        expires_in=settings.jwt_expire_minutes * 60,
        user=UserOut.model_validate(user),
        vle_connected=True,
        vle_expires_in_seconds=ttl,
        synced_courses_count=synced_count,
    )


@router.post("/vle-cookie-login", response_model=TokenResponse)
def vle_cookie_direct_login(
    payload: VleCookieLoginRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Dang nhap & lien ket VLE trong 1 buoc bang Cookie trinh duyet (khong can dang ky, khong can mat khau)."""
    settings = get_settings()
    try:
        storage_state = parse_cookie_input_to_storage_state(payload.cookie_input)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    mycourses_html = ""
    display_name: str | None = None
    if payload.verify_live:
        try:
            valid = verify_vle_session_http(storage_state)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Không thể kết nối tới vle.hcmue.edu.vn để xác thực Cookie.",
            ) from exc
        if not valid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Cookie phiên VLE không hợp lệ hoặc đã hết hạn.",
            )
        if payload.auto_sync_courses:
            try:
                mycourses_html = fetch_vle_html_with_session(VLE_MY_COURSES_URL, storage_state)
                display_name = extract_profile_name_from_vle_html(mycourses_html)
            except Exception:
                mycourses_html = ""

    raw_ident = (payload.ten_tai_khoan or "").strip()
    if not raw_ident:
        # Tao dinh danh on dinh tu ten/gia tri cookie neu nguoi dung de trong
        seed_str = "|".join(f"{c['name']}={c['value']}" for c in storage_state.get("cookies", []))
        raw_ident = f"sv_{hashlib.sha256(seed_str.encode('utf-8')).hexdigest()[:10]}"

    user = _get_or_provision_vle_user(db, raw_identifier=raw_ident, display_name=display_name)
    ttl = save_vle_session(user.id, storage_state)
    synced_count = (
        _upsert_courses_from_html(db, user.id, mycourses_html)
        if (payload.auto_sync_courses and mycourses_html)
        else 0
    )

    token = create_access_token(
        sub=user.ten_dang_nhap,
        user_id=user.id,
        vai_tro=user.vai_tro,
        ho_ten=user.ho_ten,
    )
    record_audit_log(
        db,
        actor_username=user.ten_dang_nhap,
        actor_role=user.vai_tro,
        action="VLE_COOKIE_LOGIN",
        target_entity="nguoi_dung",
        target_id=user.id,
        summary=f"Dang nhap bang Cookie VLE va tu dong lien ket (ttl={ttl}s, synced_courses={synced_count})",
    )
    db.commit()
    db.refresh(user)

    return TokenResponse(
        access_token=token,
        expires_in=settings.jwt_expire_minutes * 60,
        user=UserOut.model_validate(user),
        vle_connected=True,
        vle_expires_in_seconds=ttl,
        synced_courses_count=synced_count,
    )


@router.get("/me", response_model=UserOut)
def get_me(current_user: NguoiDung = Depends(get_current_user)) -> UserOut:
    """Tra ve thong tin nguoi dung hien tai tu JWT."""
    return UserOut.model_validate(current_user)


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    payload: ChangePasswordRequest,
    current_user: NguoiDung = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Tu doi mat khau ca nhan (xac minh mat khau cu bang bcrypt)."""
    if not verify_password(payload.mat_khau_cu, current_user.mat_khau_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu hiện tại không chính xác.",
        )
    if payload.mat_khau_moi == payload.mat_khau_cu:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu mới phải khác mật khẩu hiện tại.",
        )

    current_user.mat_khau_hash = get_password_hash(payload.mat_khau_moi)
    record_audit_log(
        db,
        actor_username=current_user.ten_dang_nhap,
        actor_role=current_user.vai_tro,
        action="CHANGE_PASSWORD",
        target_entity="nguoi_dung",
        target_id=current_user.id,
        summary="Nguoi dung tu doi mat khau",
    )
    db.commit()
    return MessageResponse(message="Đổi mật khẩu thành công.")


@router.post("/logout", response_model=MessageResponse)
def logout(
    current_user: NguoiDung = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Thu hoi phien VLE tren Redis RAM va ghi nhan su kien dang xuat."""
    revoke_vle_session(current_user.id)
    record_audit_log(
        db,
        actor_username=current_user.ten_dang_nhap,
        actor_role=current_user.vai_tro,
        action="LOGOUT",
        target_entity="nguoi_dung",
        target_id=current_user.id,
        summary="Dang xuat khoi he thong va thu hoi phien VLE tam",
    )
    db.commit()
    return MessageResponse(message="Đăng xuất thành công.")
