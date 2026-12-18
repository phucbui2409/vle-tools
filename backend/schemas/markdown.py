"""Pydantic schemas cho API Tai lieu Markdown (Viewer/Editor/Export) va Ho so Cau hinh Tom tat (Profiles)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


ProfileStyle = Literal["chi_tiet", "de_cuong", "qa_flashcard", "cornell"]
ProfileLang = Literal["vi", "en"]
ProfileDetailLevel = Literal["ngan", "trung_binh", "day_du"]


class InfographicAssetRef(BaseModel):
    tai_nguyen_id: int
    tieu_de: str
    filename: str
    mime_type: str
    api_url: str
    relative_zip_path: str


class MarkdownDetailResponse(BaseModel):
    id: int
    phien_quet_id: int
    khoa_hoc_id: int
    ten_khoa_hoc: str
    ma_khoa_hoc: str | None = None
    phien_ban: int
    ten_file: str
    noi_dung_md: str
    noi_dung_preview_md: str
    tong_so_tu_goc: int
    tong_so_tu_md: int
    ty_le_nen: float
    do_phu_nguon_phan_tram: float
    checksum_sha256: str
    created_at: datetime
    infographics: list[InfographicAssetRef] = Field(default_factory=list)


class MarkdownUpdateRequest(BaseModel):
    noi_dung_md: str = Field(min_length=1)
    ten_file: str | None = Field(default=None, min_length=3, max_length=255)


class ProfileCreateRequest(BaseModel):
    ten_cau_hinh: str = Field(min_length=2, max_length=100)
    phong_cach: ProfileStyle = "chi_tiet"
    ngon_ngu_dau_ra: ProfileLang = "vi"
    do_chi_tiet: ProfileDetailLevel = "day_du"
    template_prompt: str = Field(min_length=5, max_length=4000)
    mac_dinh: bool = False


class ProfileUpdateRequest(BaseModel):
    ten_cau_hinh: str | None = Field(default=None, min_length=2, max_length=100)
    phong_cach: ProfileStyle | None = None
    ngon_ngu_dau_ra: ProfileLang | None = None
    do_chi_tiet: ProfileDetailLevel | None = None
    template_prompt: str | None = Field(default=None, min_length=5, max_length=4000)
    mac_dinh: bool | None = None


class ProfileOut(BaseModel):
    id: int
    nguoi_dung_id: int | None = None
    is_system: bool
    ten_cau_hinh: str
    phong_cach: str
    ngon_ngu_dau_ra: str
    do_chi_tiet: str
    template_prompt: str
    mac_dinh: bool
    created_at: datetime
