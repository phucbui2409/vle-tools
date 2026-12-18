"""Service xu ly xem/sua Markdown, chuyen doi anh Preview/Base64 va dong goi ZIP an toan (chong IDOR & Path Traversal)."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
import re
import unicodedata
import zipfile

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.models.models import ChuongMuc, NguoiDung, PhienQuet, TaiLieuMarkdown, TaiNguyen
from backend.schemas.markdown import InfographicAssetRef
from backend.services.asset_service import AssetPathError, resolve_safe_asset_path
from backend.services.audit_service import record_audit_log


@dataclass(frozen=True)
class ResolvedInfographicAsset:
    tai_nguyen_id: int
    tieu_de: str
    filename: str
    mime_type: str
    relative_zip_path: str
    api_url: str
    absolute_path: Path | None


def get_owned_markdown_or_404(
    db: Session,
    markdown_id: int,
    current_user: NguoiDung,
) -> TaiLieuMarkdown:
    """Lay TaiLieuMarkdown co kiem tra chong IDOR theo chu so huu PhienQuet."""
    md_doc = db.execute(
        select(TaiLieuMarkdown)
        .options(
            selectinload(TaiLieuMarkdown.phien_quet),
            selectinload(TaiLieuMarkdown.khoa_hoc),
        )
        .where(TaiLieuMarkdown.id == markdown_id)
    ).scalar_one_or_none()
    if md_doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy tài liệu Markdown.",
        )
    owner_id = md_doc.phien_quet.nguoi_dung_id if md_doc.phien_quet else md_doc.khoa_hoc.nguoi_dung_id
    if current_user.vai_tro != "admin" and owner_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn không có quyền truy cập tài liệu Markdown này.",
        )
    return md_doc


def collect_scan_infographic_assets(
    db: Session,
    phien_quet_id: int,
    *,
    asset_root_override: Path | None = None,
) -> list[ResolvedInfographicAsset]:
    """Thu thap danh sach anh Infographic goc an toan thuoc phien quet (da kiem tra Path Traversal)."""
    rows = list(
        db.execute(
            select(TaiNguyen)
            .join(ChuongMuc, TaiNguyen.chuong_muc_id == ChuongMuc.id)
            .where(
                ChuongMuc.phien_quet_id == phien_quet_id,
                TaiNguyen.asset_path.is_not(None),
            )
            .order_by(TaiNguyen.id)
        ).scalars()
    )
    resolved: list[ResolvedInfographicAsset] = []
    for tn in rows:
        if not tn.asset_path:
            continue
        abs_path: Path | None = None
        try:
            candidate = resolve_safe_asset_path(
                tn.asset_path, asset_root_override=asset_root_override
            )
            if candidate.exists() and candidate.is_file():
                abs_path = candidate
        except AssetPathError:
            abs_path = None

        filename = Path(tn.asset_path).name
        resolved.append(
            ResolvedInfographicAsset(
                tai_nguyen_id=tn.id,
                tieu_de=tn.tieu_de,
                filename=filename,
                mime_type=tn.asset_mime_type or "image/png",
                relative_zip_path=f"assets/infographics/{filename}",
                api_url=f"/api/v1/assets/{tn.id}",
                absolute_path=abs_path,
            )
        )
    return resolved


def to_asset_refs(assets: list[ResolvedInfographicAsset]) -> list[InfographicAssetRef]:
    return [
        InfographicAssetRef(
            tai_nguyen_id=a.tai_nguyen_id,
            tieu_de=a.tieu_de,
            filename=a.filename,
            mime_type=a.mime_type,
            api_url=a.api_url,
            relative_zip_path=a.relative_zip_path,
        )
        for a in assets
    ]


def build_preview_markdown(
    raw_md: str,
    assets: list[ResolvedInfographicAsset],
) -> str:
    """Chuyen duong dan tuong doi assets/infographics/<file> sang /api/v1/assets/{id} cho Web Viewer."""
    rendered = raw_md
    for asset in assets:
        rendered = rendered.replace(f"]({asset.relative_zip_path})", f"]({asset.api_url})")
    return rendered


def build_standalone_base64_markdown(
    raw_md: str,
    assets: list[ResolvedInfographicAsset],
) -> str:
    """Chuyen moi anh Infographic sang data:<mime>;base64,... de file .md mo doc lap 100% offline."""
    rendered = raw_md
    for asset in assets:
        if asset.absolute_path is None or not asset.absolute_path.exists():
            continue
        raw_bytes = asset.absolute_path.read_bytes()
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        data_uri = f"data:{asset.mime_type};base64,{b64}"
        rendered = rendered.replace(f"]({asset.relative_zip_path})", f"]({data_uri})")
        rendered = rendered.replace(f"]({asset.api_url})", f"]({data_uri})")
    return rendered


def build_zip_bundle_bytes(
    ten_file: str,
    raw_md: str,
    assets: list[ResolvedInfographicAsset],
) -> bytes:
    """Dong goi tep .zip gom file .md + thu muc assets/infographics/ nguyen ven lossless + MANIFEST.json."""
    safe_md_name = Path(ten_file).name or "course_summary.md"
    if not safe_md_name.lower().endswith(".md"):
        safe_md_name += ".md"

    zip_md = raw_md
    manifest_assets: list[dict[str, object]] = []

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for asset in assets:
            # Bao dam trong goi ZIP link anh luon tro dung duong dan tuong doi assets/infographics/<filename>
            zip_md = zip_md.replace(f"]({asset.api_url})", f"]({asset.relative_zip_path})")
            if asset.absolute_path is not None and asset.absolute_path.exists():
                img_bytes = asset.absolute_path.read_bytes()
                # Neu ban luu trong DB dang dung base64_inline thi rut gon lai thanh duong dan tuong doi cho goi ZIP gon nhe
                b64 = base64.b64encode(img_bytes).decode("ascii")
                data_uri = f"data:{asset.mime_type};base64,{b64}"
                zip_md = zip_md.replace(f"]({data_uri})", f"]({asset.relative_zip_path})")

                zf.writestr(asset.relative_zip_path, img_bytes)
                manifest_assets.append(
                    {
                        "tai_nguyen_id": asset.tai_nguyen_id,
                        "title": asset.tieu_de,
                        "path": asset.relative_zip_path,
                        "mime_type": asset.mime_type,
                        "size_bytes": len(img_bytes),
                        "sha256": hashlib.sha256(img_bytes).hexdigest(),
                    }
                )

        md_bytes = unicodedata.normalize("NFC", zip_md).encode("utf-8")
        zf.writestr(safe_md_name, md_bytes)

        manifest = {
            "markdown_file": safe_md_name,
            "markdown_sha256": hashlib.sha256(md_bytes).hexdigest(),
            "infographic_count": len(manifest_assets),
            "infographics": manifest_assets,
        }
        zf.writestr(
            "MANIFEST.json",
            json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
        )

    return buf.getvalue()


def update_markdown_content(
    db: Session,
    md_doc: TaiLieuMarkdown,
    current_user: NguoiDung,
    *,
    noi_dung_md: str,
    ten_file: str | None = None,
) -> TaiLieuMarkdown:
    """Cap nhat noi dung Markdown sau khi nguoi dung chinh sua tren Split Editor va tinh lai SHA-256."""
    norm_md = unicodedata.normalize("NFC", noi_dung_md)
    word_count = len(re.findall(r"\S+", norm_md))
    ratio_val = (
        min(9.9999, round(word_count / md_doc.tong_so_tu_goc, 4))
        if md_doc.tong_so_tu_goc > 0
        else 0.0
    )

    md_doc.noi_dung_md = norm_md
    md_doc.tong_so_tu_md = word_count
    md_doc.ty_le_nen = Decimal(str(ratio_val)).quantize(Decimal("0.0001"))
    md_doc.checksum_sha256 = hashlib.sha256(norm_md.encode("utf-8")).hexdigest()
    if ten_file:
        safe_name = Path(ten_file.strip()).name
        if not safe_name.lower().endswith(".md"):
            safe_name += ".md"
        md_doc.ten_file = safe_name[:255]

    record_audit_log(
        db,
        actor_username=current_user.ten_dang_nhap,
        actor_role=current_user.vai_tro,
        action="MARKDOWN_UPDATED",
        target_entity="tai_lieu_markdown",
        target_id=str(md_doc.id),
        summary=f"words={word_count}, sha256={md_doc.checksum_sha256[:16]}",
    )
    db.commit()
    db.refresh(md_doc)
    return md_doc
