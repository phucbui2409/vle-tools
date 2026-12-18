"""Authentication API endpoints (UC01): register, login, me, change-password, logout."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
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
from backend.models.models import NguoiDung
from backend.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from backend.services.audit_service import record_audit_log
from backend.services.vle_session_service import revoke_vle_session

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
