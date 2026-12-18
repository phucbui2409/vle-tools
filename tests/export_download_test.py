"""Kiem thu API Markdown Viewer/Editor, Export .md (Base64) & .zip (lossless Infographic), chong IDOR & Profiles CRUD."""

from __future__ import annotations

import base64
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
import uuid
import zipfile

from fastapi.testclient import TestClient

from backend.core.database import transactional_scope
from backend.core.security import create_access_token, get_password_hash
from backend.main import app
from backend.models.models import (
    ChuongMuc,
    KhoaHoc,
    NguoiDung,
    PhienQuet,
    TaiLieuMarkdown,
    TaiNguyen,
)
from backend.services.asset_service import save_infographic_bytes


PNG_1X1_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _create_user(prefix: str, role: str = "sinh_vien") -> tuple[int, str, dict[str, str]]:
    suffix = uuid.uuid4().hex[:8]
    username = f"{prefix}_{suffix}"
    with transactional_scope() as db:
        u = NguoiDung(
            ten_dang_nhap=username,
            mat_khau_hash=get_password_hash("StrongPass123!"),
            vai_tro=role,
            ho_ten=f"User {prefix}",
            email=f"{username}@hcmue.edu.vn",
            dang_hoat_dong=True,
        )
        db.add(u)
        db.flush()
        uid = u.id
    token = create_access_token(
        sub=username, user_id=uid, vai_tro=role, ho_ten=f"User {prefix}"
    )
    return uid, token, {"Authorization": f"Bearer {token}"}


def _cleanup_users(*uids: int) -> None:
    with transactional_scope() as db:
        for uid in uids:
            u = db.get(NguoiDung, uid)
            if u is not None:
                db.delete(u)


def test_markdown_view_edit_download_base64_zip_and_anti_idor() -> None:
    uid_a, _, hdr_a = _create_user("exp_a")
    uid_b, _, hdr_b = _create_user("exp_b")
    stored_abs_path: Path | None = None

    try:
        suffix = uuid.uuid4().hex[:8]
        with transactional_scope() as db:
            course = KhoaHoc(
                nguoi_dung_id=uid_a,
                vle_course_id=f"vc_{suffix}",
                ma_khoa_hoc="COMP4001",
                ten_khoa_hoc="Học máy cơ bản",
                course_url=f"https://vle.hcmue.edu.vn/courses/courses/{suffix}",
            )
            db.add(course)
            db.flush()

            scan = PhienQuet(
                khoa_hoc_id=course.id,
                nguoi_dung_id=uid_a,
                che_do_tom_tat="TEXTRANK_OFFLINE",
                nha_cung_cap_llm="none",
                che_do_nhung_anh="relative_zip",
                trang_thai="hoan_tat",
                tien_do_phan_tram=100,
            )
            db.add(scan)
            db.flush()

            stored = save_infographic_bytes(
                PNG_1X1_BYTES,
                user_id=uid_a,
                scan_id=scan.id,
                name_hint="ml_pipeline",
            )
            stored_abs_path = stored.absolute_path
            filename = Path(stored.relative_path).name

            ch = ChuongMuc(phien_quet_id=scan.id, thu_tu=1, tieu_de="Chương 1: Hồi quy tuyến tính")
            db.add(ch)
            db.flush()

            tn = TaiNguyen(
                chuong_muc_id=ch.id,
                loai_tai_nguyen="infographic",
                hanh_dong_xu_ly="tom_tat",
                tieu_de="Infographic Gradient Descent",
                nguon_url=f"https://vle.hcmue.edu.vn/mod/resource/view.php?id=9{suffix}",
                asset_path=stored.relative_path,
                asset_mime_type=stored.mime_type,
                dung_luong_bytes=stored.size_bytes,
                trang_thai_trich_xuat="vision_analyzed",
            )
            db.add(tn)
            db.flush()
            tn_id = tn.id

            md_raw = (
                "# Học máy cơ bản\n\n"
                f"![Infographic gốc: Gradient Descent](assets/infographics/{filename})\n\n"
                "- Gradient Descent cập nhật trọng số theo ngược chiều đạo hàm hàm mất mát.\n"
            )
            md_doc = TaiLieuMarkdown(
                phien_quet_id=scan.id,
                khoa_hoc_id=course.id,
                phien_ban=1,
                ten_file="comp4001_v1.md",
                noi_dung_md=md_raw,
                tong_so_tu_goc=100,
                tong_so_tu_md=25,
                ty_le_nen=Decimal("0.2500"),
                do_phu_nguon_phan_tram=Decimal("100.00"),
                checksum_sha256=hashlib.sha256(md_raw.encode("utf-8")).hexdigest(),
            )
            db.add(md_doc)
            db.flush()
            md_id = md_doc.id

        client = TestClient(app)

        # 1) Chong IDOR: User B bi chan 403 tren GET, PUT, download
        assert client.get(f"/api/v1/markdown/{md_id}", headers=hdr_b).status_code == 403
        assert (
            client.put(
                f"/api/v1/markdown/{md_id}",
                headers=hdr_b,
                json={"noi_dung_md": "# Hacked"},
            ).status_code
            == 403
        )
        assert (
            client.get(f"/api/v1/markdown/{md_id}/download?format=zip", headers=hdr_b).status_code
            == 403
        )

        # 2) User A xem chi tiet -> noi_dung_preview_md chuyen sang /api/v1/assets/{tn_id}
        get_resp = client.get(f"/api/v1/markdown/{md_id}", headers=hdr_a)
        assert get_resp.status_code == 200
        detail = get_resp.json()
        assert f"](/api/v1/assets/{tn_id})" in detail["noi_dung_preview_md"]
        assert len(detail["infographics"]) == 1

        # 3) User A chinh sua bang PUT -> cap nhat SHA-256 & tong_so_tu_md
        edited_md = detail["noi_dung_md"] + "\n- Ghi chú thêm bởi sinh viên.\n"
        put_resp = client.put(
            f"/api/v1/markdown/{md_id}",
            headers=hdr_a,
            json={"noi_dung_md": edited_md},
        )
        assert put_resp.status_code == 200
        assert put_resp.json()["checksum_sha256"] == hashlib.sha256(
            edited_md.encode("utf-8")
        ).hexdigest()

        # 4) Tai .md Base64 doc lap -> anh PNG goc duoc nhung data:image/png;base64,... khop tung byte
        b64_resp = client.get(f"/api/v1/markdown/{md_id}/download?format=md_base64", headers=hdr_a)
        assert b64_resp.status_code == 200
        assert "text/markdown" in b64_resp.headers["content-type"]
        expected_b64 = base64.b64encode(PNG_1X1_BYTES).decode("ascii")
        assert f"](data:image/png;base64,{expected_b64})" in b64_resp.text

        # 5) Tai goi .zip -> gom .md + assets/infographics/<filename> lossless + MANIFEST.json
        zip_resp = client.get(f"/api/v1/markdown/{md_id}/download?format=zip", headers=hdr_a)
        assert zip_resp.status_code == 200
        assert zip_resp.headers["content-type"] == "application/zip"
        with zipfile.ZipFile(io.BytesIO(zip_resp.content), "r") as zf:
            names = set(zf.namelist())
            assert "comp4001_v1.md" in names
            assert f"assets/infographics/{filename}" in names
            assert "MANIFEST.json" in names
            assert zf.read(f"assets/infographics/{filename}") == PNG_1X1_BYTES
            manifest = json.loads(zf.read("MANIFEST.json").decode("utf-8"))
            assert manifest["infographic_count"] == 1
            assert manifest["markdown_file"] == "comp4001_v1.md"
    finally:
        if stored_abs_path and stored_abs_path.exists():
            stored_abs_path.unlink(missing_ok=True)
        _cleanup_users(uid_a, uid_b)


def test_profiles_crud_default_switch_and_system_protection() -> None:
    uid_a, _, hdr_a = _create_user("prof_a")
    uid_b, _, hdr_b = _create_user("prof_b")
    client = TestClient(app)

    try:
        # 1) Liet ke gom cac mau he thong (seed)
        list_resp = client.get("/api/v1/profiles", headers=hdr_a)
        assert list_resp.status_code == 200
        sys_profiles = [p for p in list_resp.json() if p["is_system"]]
        assert len(sys_profiles) >= 1

        # Sinh vien khong duoc sua/xoa mau he thong (403)
        sys_id = sys_profiles[0]["id"]
        assert (
            client.put(
                f"/api/v1/profiles/{sys_id}",
                headers=hdr_a,
                json={"ten_cau_hinh": "Hack system"},
            ).status_code
            == 403
        )
        assert client.delete(f"/api/v1/profiles/{sys_id}", headers=hdr_a).status_code == 403

        # 2) Tao 2 ho so ca nhan; dat ho so 2 lam mac dinh -> ho so 1 tu dong tat mac dinh
        p1 = client.post(
            "/api/v1/profiles",
            headers=hdr_a,
            json={
                "ten_cau_hinh": "Ôn thi nhanh Toán rời rạc",
                "phong_cach": "de_cuong",
                "ngon_ngu_dau_ra": "vi",
                "do_chi_tiet": "ngan",
                "template_prompt": "Tập trung định lý và ví dụ đếm tổ hợp.",
                "mac_dinh": True,
            },
        )
        assert p1.status_code == 201
        p1_id = p1.json()["id"]
        assert p1.json()["mac_dinh"] is True

        p2 = client.post(
            "/api/v1/profiles",
            headers=hdr_a,
            json={
                "ten_cau_hinh": "Cornell tiếng Anh",
                "phong_cach": "cornell",
                "ngon_ngu_dau_ra": "en",
                "do_chi_tiet": "day_du",
                "template_prompt": "Summarize in Cornell format with key cues.",
                "mac_dinh": True,
            },
        )
        assert p2.status_code == 201
        p2_id = p2.json()["id"]

        # Kiem tra p1 da tat mac_dinh va p2 dang la mac_dinh
        after_list = {p["id"]: p for p in client.get("/api/v1/profiles", headers=hdr_a).json()}
        assert after_list[p1_id]["mac_dinh"] is False
        assert after_list[p2_id]["mac_dinh"] is True

        # 3) User B khong duoc sua/xoa ho so cua User A (chong IDOR)
        assert (
            client.put(
                f"/api/v1/profiles/{p1_id}",
                headers=hdr_b,
                json={"ten_cau_hinh": "IDOR edit"},
            ).status_code
            == 403
        )
        assert client.delete(f"/api/v1/profiles/{p1_id}", headers=hdr_b).status_code == 403

        # 4) User A cap nhat & xoa ho so ca nhan
        upd = client.put(
            f"/api/v1/profiles/{p1_id}",
            headers=hdr_a,
            json={"ten_cau_hinh": "Ôn thi đã cập nhật", "mac_dinh": True},
        )
        assert upd.status_code == 200 and upd.json()["ten_cau_hinh"] == "Ôn thi đã cập nhật"
        assert client.delete(f"/api/v1/profiles/{p1_id}", headers=hdr_a).status_code == 204
        assert client.delete(f"/api/v1/profiles/{p2_id}", headers=hdr_a).status_code == 204
    finally:
        _cleanup_users(uid_a, uid_b)
