"""Pydantic v2 schemas for VLE session connection endpoints (UC02)."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field, model_validator


class VleConnectRequest(BaseModel):
    mode: Literal["cookie", "ephemeral_login"] = "cookie"
    cookie_input: str | None = Field(default=None, max_length=20000)
    vle_username: str | None = Field(default=None, max_length=120)
    vle_password: str | None = Field(default=None, max_length=128)
    verify_live: bool = Field(
        default=True,
        description="Xac thuc truc tiep cookie voi vle.hcmue.edu.vn truoc khi luu vao Redis.",
    )

    @model_validator(mode="after")
    def validate_mode_fields(self) -> "VleConnectRequest":
        if self.mode == "cookie":
            if not self.cookie_input or not self.cookie_input.strip():
                raise ValueError("Vui long nhap chuoi cookie hoac storageState JSON.")
        else:
            if not self.vle_username or not self.vle_password:
                raise ValueError("Vui long nhap day du tai khoan va mat khau VLE.")
        return self


class VleSessionStatusResponse(BaseModel):
    connected: bool
    expires_in_seconds: int
    message: str = ""
