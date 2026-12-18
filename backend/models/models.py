"""SQLAlchemy 2.0 ORM models dong bo 100% voi db/init/init.sql (9 bang 3NF)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    BIGINT,
    BOOLEAN,
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.database import Base


class NguoiDung(Base):
    __tablename__ = "nguoi_dung"
    __table_args__ = (
        CheckConstraint("vai_tro IN ('sinh_vien', 'admin')", name="ck_nguoi_dung_vai_tro"),
    )

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    ten_dang_nhap: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    mat_khau_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    vai_tro: Mapped[str] = mapped_column(String(20), nullable=False, default="sinh_vien")
    ho_ten: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    dang_hoat_dong: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    khoa_hocs: Mapped[list["KhoaHoc"]] = relationship(
        back_populates="nguoi_dung", cascade="all, delete-orphan"
    )
    phien_quets: Mapped[list["PhienQuet"]] = relationship(
        back_populates="nguoi_dung", cascade="all, delete-orphan"
    )
    cau_hinhs: Mapped[list["CauHinhTomTat"]] = relationship(
        back_populates="nguoi_dung", cascade="all, delete-orphan"
    )


class KhoaHoc(Base):
    __tablename__ = "khoa_hoc"
    __table_args__ = (
        UniqueConstraint("nguoi_dung_id", "vle_course_id", name="uq_khoa_hoc_user_vle"),
        CheckConstraint(
            "course_url LIKE 'https://vle.hcmue.edu.vn/%'", name="ck_khoa_hoc_vle_url"
        ),
        Index("idx_khoa_hoc_nguoi_dung", "nguoi_dung_id", "lan_quet_cuoi"),
    )

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    nguoi_dung_id: Mapped[int] = mapped_column(
        BIGINT, ForeignKey("nguoi_dung.id", ondelete="CASCADE"), nullable=False
    )
    vle_course_id: Mapped[str] = mapped_column(String(100), nullable=False)
    ma_khoa_hoc: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    ten_khoa_hoc: Mapped[str] = mapped_column(String(255), nullable=False)
    giang_vien: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    hoc_ky: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    course_url: Mapped[str] = mapped_column(String(500), nullable=False)
    lan_quet_cuoi: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    nguoi_dung: Mapped["NguoiDung"] = relationship(back_populates="khoa_hocs")
    phien_quets: Mapped[list["PhienQuet"]] = relationship(
        back_populates="khoa_hoc", cascade="all, delete-orphan"
    )
    markdowns: Mapped[list["TaiLieuMarkdown"]] = relationship(
        back_populates="khoa_hoc", cascade="all, delete-orphan"
    )


class CauHinhTomTat(Base):
    __tablename__ = "cau_hinh_tom_tat"
    __table_args__ = (
        CheckConstraint(
            "phong_cach IN ('chi_tiet', 'de_cuong', 'qa_flashcard', 'cornell')",
            name="ck_cau_hinh_phong_cach",
        ),
        CheckConstraint("ngon_ngu_dau_ra IN ('vi', 'en')", name="ck_cau_hinh_ngon_ngu"),
        CheckConstraint(
            "do_chi_tiet IN ('ngan', 'trung_binh', 'day_du')", name="ck_cau_hinh_do_chi_tiet"
        ),
    )

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    nguoi_dung_id: Mapped[Optional[int]] = mapped_column(
        BIGINT, ForeignKey("nguoi_dung.id", ondelete="CASCADE"), nullable=True
    )
    ten_cau_hinh: Mapped[str] = mapped_column(String(100), nullable=False)
    phong_cach: Mapped[str] = mapped_column(String(30), nullable=False)
    ngon_ngu_dau_ra: Mapped[str] = mapped_column(String(10), nullable=False, default="vi")
    do_chi_tiet: Mapped[str] = mapped_column(String(20), nullable=False, default="day_du")
    template_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    mac_dinh: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    nguoi_dung: Mapped[Optional["NguoiDung"]] = relationship(back_populates="cau_hinhs")


class PhienQuet(Base):
    __tablename__ = "phien_quet"
    __table_args__ = (
        CheckConstraint(
            "che_do_tom_tat IN ('LLM_MAP_REDUCE', 'TEXTRANK_OFFLINE', 'HYBRID')",
            name="ck_phien_quet_che_do",
        ),
        CheckConstraint(
            "nha_cung_cap_llm IN ('gemini', 'openai', 'ollama', 'none')",
            name="ck_phien_quet_llm_prov",
        ),
        CheckConstraint("pdf_engine IN ('pymupdf', 'docling')", name="ck_phien_quet_pdf_engine"),
        CheckConstraint(
            "che_do_nhung_anh IN ('relative_zip', 'base64_inline')",
            name="ck_phien_quet_nhung_anh",
        ),
        CheckConstraint(
            "trang_thai IN ('cho_xu_ly', 'dang_quet', 'dang_trich_xuat', 'dang_tom_tat', 'hoan_tat', 'that_bai', 'da_huy')",
            name="ck_phien_quet_trang_thai",
        ),
        CheckConstraint("tien_do_phan_tram BETWEEN 0 AND 100", name="ck_phien_quet_tien_do"),
        CheckConstraint(
            "thoi_gian_xu_ly_ms IS NULL OR thoi_gian_xu_ly_ms >= 0",
            name="ck_phien_quet_thoi_gian",
        ),
        Index("idx_phien_quet_nguoi_dung", "nguoi_dung_id", "created_at"),
        Index("idx_phien_quet_khoa_hoc", "khoa_hoc_id", "created_at"),
        Index("idx_phien_quet_trang_thai", "trang_thai"),
    )

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    khoa_hoc_id: Mapped[int] = mapped_column(
        BIGINT, ForeignKey("khoa_hoc.id", ondelete="CASCADE"), nullable=False
    )
    nguoi_dung_id: Mapped[int] = mapped_column(
        BIGINT, ForeignKey("nguoi_dung.id", ondelete="CASCADE"), nullable=False
    )
    cau_hinh_id: Mapped[Optional[int]] = mapped_column(
        BIGINT, ForeignKey("cau_hinh_tom_tat.id", ondelete="SET NULL"), nullable=True
    )
    che_do_tom_tat: Mapped[str] = mapped_column(
        String(30), nullable=False, default="LLM_MAP_REDUCE"
    )
    nha_cung_cap_llm: Mapped[str] = mapped_column(String(30), nullable=False, default="none")
    ten_model_llm: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    pdf_engine: Mapped[str] = mapped_column(String(20), nullable=False, default="pymupdf")
    che_do_nhung_anh: Mapped[str] = mapped_column(
        String(20), nullable=False, default="relative_zip"
    )
    bo_qua_mac_dinh: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)
    bao_gom_ocr: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)
    phan_tich_video_voice: Mapped[bool] = mapped_column(BOOLEAN, nullable=False, default=True)
    trang_thai: Mapped[str] = mapped_column(String(25), nullable=False, default="cho_xu_ly")
    tien_do_phan_tram: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    thong_bao_loi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    thoi_gian_xu_ly_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    bat_dau_luc: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    ket_thuc_luc: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    khoa_hoc: Mapped["KhoaHoc"] = relationship(back_populates="phien_quets")
    nguoi_dung: Mapped["NguoiDung"] = relationship(back_populates="phien_quets")
    cau_hinh: Mapped[Optional["CauHinhTomTat"]] = relationship()
    chuong_mucs: Mapped[list["ChuongMuc"]] = relationship(
        back_populates="phien_quet", cascade="all, delete-orphan"
    )
    markdowns: Mapped[list["TaiLieuMarkdown"]] = relationship(
        back_populates="phien_quet", cascade="all, delete-orphan"
    )


class ChuongMuc(Base):
    __tablename__ = "chuong_muc"
    __table_args__ = (
        CheckConstraint("thu_tu >= 0", name="ck_chuong_muc_thu_tu"),
        Index("idx_chuong_muc_phien_thu_tu", "phien_quet_id", "parent_id", "thu_tu"),
    )

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    phien_quet_id: Mapped[int] = mapped_column(
        BIGINT, ForeignKey("phien_quet.id", ondelete="CASCADE"), nullable=False
    )
    parent_id: Mapped[Optional[int]] = mapped_column(
        BIGINT, ForeignKey("chuong_muc.id", ondelete="CASCADE"), nullable=True
    )
    thu_tu: Mapped[int] = mapped_column(Integer, nullable=False)
    tieu_de: Mapped[str] = mapped_column(String(300), nullable=False)
    mo_ta: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tom_tat_chuong: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    phien_quet: Mapped["PhienQuet"] = relationship(back_populates="chuong_mucs")
    parent: Mapped[Optional["ChuongMuc"]] = relationship(remote_side=[id])
    tai_nguyens: Mapped[list["TaiNguyen"]] = relationship(
        back_populates="chuong_muc", cascade="all, delete-orphan"
    )


class TaiNguyen(Base):
    __tablename__ = "tai_nguyen"
    __table_args__ = (
        CheckConstraint(
            "loai_tai_nguyen IN ('html_page','pdf','docx','pptx','xlsx','infographic',"
            "'video','voice','scorm','survey','assignment','exam','forum','folder_zip','external_link')",
            name="ck_tai_nguyen_loai",
        ),
        CheckConstraint(
            "hanh_dong_xu_ly IN ('tom_tat','danh_dau_bai_thi','danh_dau_nop_bai','danh_dau_thao_luan','bo_qua')",
            name="ck_tai_nguyen_hanh_dong",
        ),
        CheckConstraint(
            "asset_mime_type IS NULL OR asset_mime_type IN ('image/png','image/jpeg','image/webp')",
            name="ck_tai_nguyen_mime",
        ),
        CheckConstraint(
            "dung_luong_bytes IS NULL OR dung_luong_bytes >= 0",
            name="ck_tai_nguyen_dung_luong",
        ),
        CheckConstraint(
            "trang_thai_trich_xuat IN ('thanh_cong','ocr_fallback','vision_analyzed',"
            "'asr_transcribed','chi_danh_dau','bo_qua','loi')",
            name="ck_tai_nguyen_trang_thai",
        ),
        Index("idx_tai_nguyen_chuong_muc", "chuong_muc_id"),
        Index("idx_tai_nguyen_hanh_dong", "hanh_dong_xu_ly", "deadline_luc"),
        Index("idx_tai_nguyen_content_hash", "content_hash"),
    )

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    chuong_muc_id: Mapped[int] = mapped_column(
        BIGINT, ForeignKey("chuong_muc.id", ondelete="CASCADE"), nullable=False
    )
    vle_resource_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    loai_tai_nguyen: Mapped[str] = mapped_column(String(25), nullable=False)
    hanh_dong_xu_ly: Mapped[str] = mapped_column(String(25), nullable=False, default="tom_tat")
    tieu_de: Mapped[str] = mapped_column(String(300), nullable=False)
    nguon_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    deadline_luc: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    asset_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    asset_mime_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    content_hash: Mapped[Optional[str]] = mapped_column(CHAR(64), nullable=True)
    dung_luong_bytes: Mapped[Optional[int]] = mapped_column(BIGINT, nullable=True)
    trang_thai_trich_xuat: Mapped[str] = mapped_column(
        String(25), nullable=False, default="thanh_cong"
    )
    ghi_chu_loi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    chuong_muc: Mapped["ChuongMuc"] = relationship(back_populates="tai_nguyens")
    doan_noi_dungs: Mapped[list["DoanNoiDung"]] = relationship(
        back_populates="tai_nguyen", cascade="all, delete-orphan"
    )


class DoanNoiDung(Base):
    __tablename__ = "doan_noi_dung"
    __table_args__ = (
        UniqueConstraint("tai_nguyen_id", "thu_tu_doan", name="uq_doan_tai_nguyen_thu_tu"),
        CheckConstraint("thu_tu_doan > 0", name="ck_doan_thu_tu"),
        CheckConstraint("so_token >= 0", name="ck_doan_so_token"),
        Index("idx_doan_noi_dung_tai_nguyen", "tai_nguyen_id", "thu_tu_doan"),
    )

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    tai_nguyen_id: Mapped[int] = mapped_column(
        BIGINT, ForeignKey("tai_nguyen.id", ondelete="CASCADE"), nullable=False
    )
    thu_tu_doan: Mapped[int] = mapped_column(Integer, nullable=False)
    tieu_de_muc: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    noi_dung_sach: Mapped[str] = mapped_column(Text, nullable=False)
    so_token: Mapped[int] = mapped_column(Integer, nullable=False)
    tom_tat_doan: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    tai_nguyen: Mapped["TaiNguyen"] = relationship(back_populates="doan_noi_dungs")


class TaiLieuMarkdown(Base):
    __tablename__ = "tai_lieu_markdown"
    __table_args__ = (
        UniqueConstraint("phien_quet_id", "phien_ban", name="uq_markdown_phien_ban"),
        CheckConstraint("phien_ban > 0", name="ck_markdown_phien_ban"),
        CheckConstraint("tong_so_tu_goc >= 0", name="ck_markdown_tu_goc"),
        CheckConstraint("tong_so_tu_md >= 0", name="ck_markdown_tu_md"),
        CheckConstraint("ty_le_nen >= 0", name="ck_markdown_ty_le_nen"),
        CheckConstraint("do_phu_nguon_phan_tram BETWEEN 0 AND 100", name="ck_markdown_do_phu"),
        Index("idx_markdown_khoa_hoc_created", "khoa_hoc_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    phien_quet_id: Mapped[int] = mapped_column(
        BIGINT, ForeignKey("phien_quet.id", ondelete="CASCADE"), nullable=False
    )
    khoa_hoc_id: Mapped[int] = mapped_column(
        BIGINT, ForeignKey("khoa_hoc.id", ondelete="CASCADE"), nullable=False
    )
    phien_ban: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    ten_file: Mapped[str] = mapped_column(String(255), nullable=False)
    noi_dung_md: Mapped[str] = mapped_column(Text, nullable=False)
    tong_so_tu_goc: Mapped[int] = mapped_column(Integer, nullable=False)
    tong_so_tu_md: Mapped[int] = mapped_column(Integer, nullable=False)
    ty_le_nen: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    do_phu_nguon_phan_tram: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    phien_quet: Mapped["PhienQuet"] = relationship(back_populates="markdowns")
    khoa_hoc: Mapped["KhoaHoc"] = relationship(back_populates="markdowns")


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        CheckConstraint(
            "actor_role IN ('sinh_vien', 'admin', 'system')", name="ck_audit_actor_role"
        ),
        Index("idx_audit_log_created_at", "created_at"),
        Index("idx_audit_log_action", "action"),
    )

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    actor_username: Mapped[str] = mapped_column(String(50), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(20), nullable=False)
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    target_entity: Mapped[str] = mapped_column(String(50), nullable=False)
    target_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    summary: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


ALL_MODELS = (
    NguoiDung,
    KhoaHoc,
    CauHinhTomTat,
    PhienQuet,
    ChuongMuc,
    TaiNguyen,
    DoanNoiDung,
    TaiLieuMarkdown,
    AuditLog,
)
