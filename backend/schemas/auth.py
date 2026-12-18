"""Pydantic v2 schemas for authentication endpoints (UC01)."""

from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class RegisterRequest(BaseModel):
    ten_dang_nhap: str = Field(..., min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    mat_khau: str = Field(..., min_length=8, max_length=128)
    ho_ten: str = Field(..., min_length=2, max_length=100)
    email: EmailStr

    @field_validator("ten_dang_nhap")
    @classmethod
    def normalize_username(cls, v: str) -> str:
        return v.strip().lower()

    @field_validator("ho_ten")
    @classmethod
    def strip_full_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Ho ten khong hop le.")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()


class LoginRequest(BaseModel):
    ten_dang_nhap: str = Field(..., min_length=1, max_length=120)
    mat_khau: str = Field(..., min_length=1, max_length=128)

    @field_validator("ten_dang_nhap")
    @classmethod
    def normalize_identifier(cls, v: str) -> str:
        return v.strip().lower()


class VleLoginRequest(BaseModel):
    ten_dang_nhap: str = Field(..., min_length=1, max_length=120)
    mat_khau: str = Field(..., min_length=1, max_length=128)
    auto_sync_courses: bool = True

    @field_validator("ten_dang_nhap")
    @classmethod
    def normalize_vle_identifier(cls, v: str) -> str:
        return v.strip()


class VleCookieLoginRequest(BaseModel):
    cookie_input: str = Field(..., min_length=3, max_length=16000)
    ten_tai_khoan: str | None = Field(default=None, max_length=100)
    verify_live: bool = True
    auto_sync_courses: bool = True


class ChangePasswordRequest(BaseModel):
    mat_khau_cu: str = Field(..., min_length=1, max_length=128)
    mat_khau_moi: str = Field(..., min_length=8, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ten_dang_nhap: str
    vai_tro: str
    ho_ten: str
    email: str
    dang_hoat_dong: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut
    vle_connected: bool = False
    vle_expires_in_seconds: int = 0
    synced_courses_count: int = 0


class MessageResponse(BaseModel):
    message: str
