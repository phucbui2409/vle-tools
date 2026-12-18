"""Pydantic v2 schemas for courses & TOC preview endpoints (UC03, UC04)."""

from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, ConfigDict


class CourseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    vle_course_id: str
    ma_khoa_hoc: str | None
    ten_khoa_hoc: str
    giang_vien: str | None
    hoc_ky: str | None
    course_url: str
    lan_quet_cuoi: datetime | None
    created_at: datetime


class CourseSyncResponse(BaseModel):
    synced_count: int
    courses: list[CourseOut]


class TocResourceOut(BaseModel):
    vle_resource_id: str
    tieu_de: str
    nguon_url: str
    loai_tai_nguyen: str
    hanh_dong_xu_ly: str
    nhom_xu_ly: str
    ly_do: str
    allow_deep_navigation: bool
    deadline_luc: datetime | None = None


class TocSectionOut(BaseModel):
    section_key: str
    thu_tu: int
    tieu_de: str
    mo_ta: str | None = None
    tai_nguyens: list[TocResourceOut]


class CourseTocResponse(BaseModel):
    course: CourseOut
    summary_counts: dict[str, int]
    sections: list[TocSectionOut]
