"""Pydantic schemas cho API Phien quet (Scans), SSE, Cancel, Resummarize va Thong ke."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


SummaryMode = Literal["LLM_MAP_REDUCE", "TEXTRANK_OFFLINE", "HYBRID"]
LlmProvider = Literal["gemini", "openai", "ollama", "none"]
PdfEngine = Literal["pymupdf", "docling"]
InfographicEmbedMode = Literal["relative_zip", "base64_inline"]


class CreateScanRequest(BaseModel):
    khoa_hoc_id: int = Field(gt=0)
    cau_hinh_id: int | None = Field(default=None, gt=0)
    che_do_tom_tat: SummaryMode = "TEXTRANK_OFFLINE"
    nha_cung_cap_llm: LlmProvider = "none"
    ten_model_llm: str | None = Field(default=None, max_length=100)
    pdf_engine: PdfEngine = "pymupdf"
    che_do_nhung_anh: InfographicEmbedMode = "relative_zip"
    bo_qua_mac_dinh: bool = True
    bao_gom_ocr: bool = True
    phan_tich_video_voice: bool = True
    selected_chapter_orders: list[int] | None = None
    action_overrides: dict[str, str] | None = None


class ResummarizeRequest(BaseModel):
    cau_hinh_id: int | None = Field(default=None, gt=0)
    che_do_tom_tat: SummaryMode | None = None
    nha_cung_cap_llm: LlmProvider | None = None
    ten_model_llm: str | None = Field(default=None, max_length=100)
    che_do_nhung_anh: InfographicEmbedMode | None = None


class ScanSummaryItem(BaseModel):
    id: int
    khoa_hoc_id: int
    ten_khoa_hoc: str
    ma_khoa_hoc: str | None = None
    cau_hinh_id: int | None = None
    che_do_tom_tat: str
    nha_cung_cap_llm: str
    ten_model_llm: str | None = None
    pdf_engine: str
    che_do_nhung_anh: str
    bo_qua_mac_dinh: bool
    bao_gom_ocr: bool
    phan_tich_video_voice: bool
    trang_thai: str
    tien_do_phan_tram: int
    thong_bao_loi: str | None = None
    thoi_gian_xu_ly_ms: int | None = None
    bat_dau_luc: datetime | None = None
    ket_thuc_luc: datetime | None = None
    created_at: datetime
    latest_markdown_id: int | None = None
    version_count: int = 0


class ActionItemOut(BaseModel):
    tai_nguyen_id: int
    tieu_de: str
    hanh_dong_xu_ly: str
    nguon_url: str
    deadline_luc: datetime | None = None
    chuong_tieu_de: str


class MarkdownVersionBrief(BaseModel):
    id: int
    phien_ban: int
    ten_file: str
    tong_so_tu_goc: int
    tong_so_tu_md: int
    ty_le_nen: float
    do_phu_nguon_phan_tram: float
    checksum_sha256: str
    created_at: datetime


class ScanDetailResponse(ScanSummaryItem):
    markdown_versions: list[MarkdownVersionBrief] = Field(default_factory=list)
    action_items: list[ActionItemOut] = Field(default_factory=list)


class ScanCancelResponse(BaseModel):
    scan_id: int
    trang_thai: str
    message: str


class ResummarizeResponse(BaseModel):
    scan_id: int
    job_id: str | None = None
    trang_thai: str
    message: str


class ScanStatsResponse(BaseModel):
    scan_id: int
    khoa_hoc_id: int
    ten_khoa_hoc: str
    trang_thai: str
    thoi_gian_xu_ly_ms: int | None = None
    tong_so_chuong: int
    tong_so_tai_nguyen: int
    theo_loai_tai_nguyen: dict[str, int]
    theo_hanh_dong_xu_ly: dict[str, int]
    theo_trang_thai_trich_xuat: dict[str, int]
    tong_so_tu_goc: int
    tong_so_tu_md: int
    ty_le_nen: float
    do_phu_nguon_phan_tram: float
    so_phien_ban_markdown: int
