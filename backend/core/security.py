"""Core security utilities: bcrypt hashing, JWT HS256, Fernet encryption and FastAPI RBAC guards."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.database import get_db
from backend.models.models import NguoiDung

BCRYPT_ROUNDS = 12
bearer_scheme = HTTPBearer(auto_error=False)


def get_password_hash(plain_password: str) -> str:
    """Bam mat khau bang bcrypt voi cost factor 12 va salt ngau nhien."""
    if not plain_password:
        raise ValueError("Mat khau khong duoc rong.")
    salt = bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Doi chieu mat khau voi chuoi bam bcrypt (thoi gian hang so)."""
    if not plain_password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except ValueError:
        return False


def create_access_token(
    *,
    sub: str,
    user_id: int,
    vai_tro: str,
    ho_ten: str,
    expires_minutes: int | None = None,
) -> str:
    """Ky JWT Access Token chuan HS256."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire_delta = timedelta(
        minutes=expires_minutes if expires_minutes is not None else settings.jwt_expire_minutes
    )
    payload: dict[str, Any] = {
        "sub": sub,
        "user_id": user_id,
        "vai_tro": vai_tro,
        "ho_ten": ho_ten,
        "iat": int(now.timestamp()),
        "exp": int((now + expire_delta).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Giai ma va xac minh chu ky + thoi han JWT."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "user_id", "vai_tro", "exp", "iat"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phien dang nhap da het han. Vui long dang nhap lai.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token xac thuc khong hop le.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    return payload


def _get_fernet() -> Fernet:
    settings = get_settings()
    return Fernet(settings.vle_session_enc_key.encode("utf-8"))


def encrypt_ephemeral_payload(plaintext: str) -> str:
    """Ma hoa chuoi nhay cam (cookie phien VLE) bang Fernet truoc khi luu RAM Redis."""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_ephemeral_payload(ciphertext: str) -> str:
    """Giai ma chuoi nhay cam tu Redis."""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Khong the giai ma phien VLE (khoa khong khop hoac du lieu hong).") from exc


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> NguoiDung:
    """Dependency xac thuc Bearer JWT va kiem tra tai khoan dang hoat dong."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Thieu token xac thuc.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials)
    user_id = payload.get("user_id")
    user = db.execute(select(NguoiDung).where(NguoiDung.id == user_id)).scalar_one_or_none()
    if user is None or not user.dang_hoat_dong:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tai khoan khong ton tai hoac da bi khoa.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_admin(current_user: NguoiDung = Depends(get_current_user)) -> NguoiDung:
    """Dependency phan quyen chi cho phep vai tro admin."""
    if current_user.vai_tro != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ban khong co quyen truy cap tai nguyen quan tri.",
        )
    return current_user
