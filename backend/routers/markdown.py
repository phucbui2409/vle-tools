"""API Router xem, chinh sua va tai xuong Tai lieu Markdown (.md Base64 / .md / .zip) kem chong IDOR."""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.core.security import get_current_user
from backend.models.models import NguoiDung
from backend.schemas.markdown import MarkdownDetailResponse, MarkdownUpdateRequest
from backend.services.export_service import (
    build_preview_markdown,
    build_standalone_base64_markdown,
    build_zip_bundle_bytes,
    collect_scan_infographic_assets,
    get_owned_markdown_or_404,
    to_asset_refs,
    update_markdown_content,
)


router = APIRouter(prefix="/api/v1/markdown", tags=["Markdown"])


def _content_disposition_attachment(filename: str) -> str:
    safe_ascii = Path(filename).name.encode("ascii", errors="ignore").decode("ascii") or "summary.md"
    utf8_quoted = quote(Path(filename).name)
    return f'attachment; filename="{safe_ascii}"; filename*=UTF-8\'\'{utf8_quoted}'


def _serialize_detail(db: Session, md_doc) -> MarkdownDetailResponse:
    assets = collect_scan_infographic_assets(db, md_doc.phien_quet_id)
    preview_md = build_preview_markdown(md_doc.noi_dung_md, assets)
    return MarkdownDetailResponse(
        id=md_doc.id,
        phien_quet_id=md_doc.phien_quet_id,
        khoa_hoc_id=md_doc.khoa_hoc_id,
        ten_khoa_hoc=md_doc.khoa_hoc.ten_khoa_hoc if md_doc.khoa_hoc else "",
        ma_khoa_hoc=md_doc.khoa_hoc.ma_khoa_hoc if md_doc.khoa_hoc else None,
        phien_ban=md_doc.phien_ban,
        ten_file=md_doc.ten_file,
        noi_dung_md=md_doc.noi_dung_md,
        noi_dung_preview_md=preview_md,
        tong_so_tu_goc=md_doc.tong_so_tu_goc,
        tong_so_tu_md=md_doc.tong_so_tu_md,
        ty_le_nen=float(md_doc.ty_le_nen),
        do_phu_nguon_phan_tram=float(md_doc.do_phu_nguon_phan_tram),
        checksum_sha256=md_doc.checksum_sha256,
        created_at=md_doc.created_at,
        infographics=to_asset_refs(assets),
    )


@router.get("/{markdown_id}", response_model=MarkdownDetailResponse)
def get_markdown_detail(
    markdown_id: int,
    db: Session = Depends(get_db),
    current_user: NguoiDung = Depends(get_current_user),
) -> MarkdownDetailResponse:
    md_doc = get_owned_markdown_or_404(db, markdown_id, current_user)
    return _serialize_detail(db, md_doc)


@router.put("/{markdown_id}", response_model=MarkdownDetailResponse)
def edit_markdown_document(
    markdown_id: int,
    payload: MarkdownUpdateRequest,
    db: Session = Depends(get_db),
    current_user: NguoiDung = Depends(get_current_user),
) -> MarkdownDetailResponse:
    md_doc = get_owned_markdown_or_404(db, markdown_id, current_user)
    updated = update_markdown_content(
        db,
        md_doc,
        current_user,
        noi_dung_md=payload.noi_dung_md,
        ten_file=payload.ten_file,
    )
    return _serialize_detail(db, updated)


@router.get("/{markdown_id}/download")
def download_markdown_artifact(
    markdown_id: int,
    format: Literal["md_base64", "md", "zip"] = Query(default="md_base64"),
    db: Session = Depends(get_db),
    current_user: NguoiDung = Depends(get_current_user),
) -> Response:
    """Tai xuong .md (Base64 doc lap / nguyen ban) hoac .zip (gom .md + assets/infographics/ lossless)."""
    md_doc = get_owned_markdown_or_404(db, markdown_id, current_user)
    assets = collect_scan_infographic_assets(db, md_doc.phien_quet_id)

    if format == "zip":
        zip_bytes = build_zip_bundle_bytes(md_doc.ten_file, md_doc.noi_dung_md, assets)
        zip_name = Path(md_doc.ten_file).with_suffix(".zip").name
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={
                "Content-Disposition": _content_disposition_attachment(zip_name),
                "X-Content-Type-Options": "nosniff",
            },
        )

    if format == "md_base64":
        content_md = build_standalone_base64_markdown(md_doc.noi_dung_md, assets)
    else:
        content_md = md_doc.noi_dung_md

    return Response(
        content=content_md.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": _content_disposition_attachment(md_doc.ten_file),
            "X-Content-Type-Options": "nosniff",
        },
    )
