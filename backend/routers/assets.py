"""Authenticated Infographic asset serving endpoint (anti-IDOR & Path Traversal guard)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.core.security import get_current_user
from backend.models.models import ChuongMuc, NguoiDung, PhienQuet, TaiNguyen
from backend.services.asset_service import AssetPathError, resolve_safe_asset_path

router = APIRouter(prefix="/api/v1/assets", tags=["Assets"])


@router.get("/{tai_nguyen_id}")
def get_infographic_asset(
    tai_nguyen_id: int,
    current_user: NguoiDung = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Phuc vu anh goc Infographic chi cho dung chu so huu trong JWT (chong IDOR & Path Traversal)."""
    row = db.execute(
        select(TaiNguyen)
        .join(ChuongMuc, ChuongMuc.id == TaiNguyen.chuong_muc_id)
        .join(PhienQuet, PhienQuet.id == ChuongMuc.phien_quet_id)
        .where(
            TaiNguyen.id == tai_nguyen_id,
            PhienQuet.nguoi_dung_id == current_user.id,
        )
    ).scalar_one_or_none()

    if row is None or not row.asset_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy tệp hình ảnh yêu cầu.",
        )

    try:
        abs_path = resolve_safe_asset_path(row.asset_path)
    except AssetPathError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Đường dẫn tài nguyên không hợp lệ.",
        ) from exc

    if not abs_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tệp hình ảnh không tồn tại trên bộ lưu trữ.",
        )

    return FileResponse(
        path=str(abs_path),
        media_type=row.asset_mime_type or "image/png",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )
