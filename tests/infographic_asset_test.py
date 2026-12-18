"""Kiem thu luu anh goc Infographic (chong SVG-XSS, Image Bomb, Path Traversal) & API /api/v1/assets anti-IDOR."""

import asyncio
import io
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import delete

from backend.core.database import transactional_scope
from backend.crawler.file_downloader import UnsafeFileError
from backend.main import app
from backend.models.models import AuditLog, ChuongMuc, KhoaHoc, NguoiDung, PhienQuet, TaiNguyen
from backend.parsers.infographic_parser import preserve_infographic_asset
from backend.services.asset_service import (
    AssetPathError,
    delete_scan_assets,
    encode_asset_to_data_uri,
    resolve_safe_asset_path,
    save_infographic_bytes,
)


def _make_png_bytes(width: int = 200, height: int = 120) -> bytes:
    img = Image.new("RGB", (width, height), color=(30, 64, 175))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_asset_service_blocks_svg_image_bomb_and_path_traversal(tmp_path: Path) -> None:
    # 1. Valid PNG saved losslessly + Base64 data URI
    png_bytes = _make_png_bytes(160, 90)
    stored = save_infographic_bytes(
        png_bytes, user_id=10, scan_id=20, name_hint="Chuong 1 Info", asset_root_override=tmp_path
    )
    assert stored.mime_type == "image/png"
    assert stored.absolute_path.read_bytes() == png_bytes
    data_uri = encode_asset_to_data_uri(
        stored.relative_path, stored.mime_type, asset_root_override=tmp_path
    )
    assert data_uri.startswith("data:image/png;base64,")

    # 2. Raw SVG blocked directly by save_infographic_bytes
    with pytest.raises(UnsafeFileError, match="SVG-XSS"):
        save_infographic_bytes(
            b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"></svg>',
            user_id=10,
            scan_id=20,
            asset_root_override=tmp_path,
        )

    # 3. Image pixel bomb blocked
    with pytest.raises(UnsafeFileError, match="pixel|Bomb"):
        save_infographic_bytes(
            _make_png_bytes(500, 500),
            user_id=10,
            scan_id=20,
            max_pixels=100_000,
            asset_root_override=tmp_path,
        )

    # 4. Path traversal blocked
    with pytest.raises(AssetPathError):
        resolve_safe_asset_path("../../etc/passwd", asset_root_override=tmp_path)


def test_preserve_svg_infographic_rasterizes_safely_with_playwright(tmp_path: Path) -> None:
    svg_bytes = (
        b'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="150">'
        b'<script>window.__pwned = true;</script>'
        b'<rect width="300" height="150" fill="#1d4ed8"/>'
        b'<text x="20" y="80" fill="white" font-size="24">HTTP Flow</text>'
        b"</svg>"
    )
    stored = asyncio.run(
        preserve_infographic_asset(
            svg_bytes, user_id=11, scan_id=22, name_hint="svg_info", asset_root_override=tmp_path
        )
    )
    assert stored.mime_type == "image/png"
    assert stored.absolute_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_assets_api_enforces_owner_anti_idor() -> None:
    client = TestClient(app)
    users = [("asset_sv_a", "asset_sv_a@hcmue.edu.vn"), ("asset_sv_b", "asset_sv_b@hcmue.edu.vn")]

    with transactional_scope() as db:
        db.execute(delete(AuditLog).where(AuditLog.actor_username.in_([u[0] for u in users])))
        db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap.in_([u[0] for u in users])))

    uid_a = scan_id = None
    try:
        tokens = {}
        ids = {}
        for uname, uemail in users:
            r = client.post(
                "/api/v1/auth/register",
                json={"ten_dang_nhap": uname, "mat_khau": "AssetPass123!", "ho_ten": uname, "email": uemail},
            )
            assert r.status_code == 201
            ids[uname] = r.json()["id"]
            tokens[uname] = client.post(
                "/api/v1/auth/login", json={"ten_dang_nhap": uname, "mat_khau": "AssetPass123!"}
            ).json()["access_token"]

        uid_a = ids["asset_sv_a"]
        png_bytes = _make_png_bytes(120, 80)

        with transactional_scope() as db:
            course = KhoaHoc(
                nguoi_dung_id=uid_a,
                vle_course_id="INFO-1",
                ten_khoa_hoc="Course Info",
                course_url="https://vle.hcmue.edu.vn/courses/view/999",
            )
            db.add(course)
            db.flush()
            scan = PhienQuet(khoa_hoc_id=course.id, nguoi_dung_id=uid_a)
            db.add(scan)
            db.flush()
            scan_id = scan.id

            stored = save_infographic_bytes(png_bytes, user_id=uid_a, scan_id=scan_id, name_hint="test_info")
            sec = ChuongMuc(phien_quet_id=scan_id, thu_tu=1, tieu_de="Chuong 1")
            db.add(sec)
            db.flush()
            res = TaiNguyen(
                chuong_muc_id=sec.id,
                loai_tai_nguyen="infographic",
                hanh_dong_xu_ly="tom_tat",
                tieu_de="Infographic HTTP",
                nguon_url="https://vle.hcmue.edu.vn/courses/999/info.png",
                asset_path=stored.relative_path,
                asset_mime_type=stored.mime_type,
                trang_thai_trich_xuat="vision_analyzed",
            )
            db.add(res)
            db.flush()
            res_id = res.id

        # Unauthenticated -> 401
        assert client.get(f"/api/v1/assets/{res_id}").status_code == 401

        # User B (not owner) -> 404 (anti-IDOR)
        r_b = client.get(
            f"/api/v1/assets/{res_id}",
            headers={"Authorization": f"Bearer {tokens['asset_sv_b']}"},
        )
        assert r_b.status_code == 404

        # User A (owner) -> 200 with exact lossless PNG bytes
        r_a = client.get(
            f"/api/v1/assets/{res_id}",
            headers={"Authorization": f"Bearer {tokens['asset_sv_a']}"},
        )
        assert r_a.status_code == 200
        assert r_a.headers["content-type"] == "image/png"
        assert r_a.content == png_bytes
    finally:
        if uid_a is not None and scan_id is not None:
            delete_scan_assets(uid_a, scan_id)
        with transactional_scope() as db:
            db.execute(delete(AuditLog).where(AuditLog.actor_username.in_([u[0] for u in users])))
            db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap.in_([u[0] for u in users])))
