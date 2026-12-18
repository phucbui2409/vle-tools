"""Kiem thu API Tai tom tat (POST /scans/{id}/resummarize khong can quet lai VLE) va Thong ke (/stats)."""

from __future__ import annotations

from decimal import Decimal
import hashlib
import uuid

from fastapi.testclient import TestClient

from backend.core.database import transactional_scope
from backend.core.security import create_access_token, get_password_hash
from backend.main import app
from backend.models.models import (
    ChuongMuc,
    DoanNoiDung,
    KhoaHoc,
    NguoiDung,
    PhienQuet,
    TaiLieuMarkdown,
    TaiNguyen,
)
from backend.services import scan_service


def _seed_completed_scan() -> tuple[int, int, str]:
    suffix = uuid.uuid4().hex[:8]
    username = f"resum_{suffix}"
    with transactional_scope() as db:
        u = NguoiDung(
            ten_dang_nhap=username,
            mat_khau_hash=get_password_hash("StrongPass123!"),
            vai_tro="sinh_vien",
            ho_ten="SV Resummarize",
            email=f"{username}@hcmue.edu.vn",
            dang_hoat_dong=True,
        )
        db.add(u)
        db.flush()

        c = KhoaHoc(
            nguoi_dung_id=u.id,
            vle_course_id=f"c_{suffix}",
            ma_khoa_hoc="COMP3005",
            ten_khoa_hoc="Trí tuệ nhân tạo",
            course_url=f"https://vle.hcmue.edu.vn/courses/courses/{suffix}",
        )
        db.add(c)
        db.flush()

        scan = PhienQuet(
            khoa_hoc_id=c.id,
            nguoi_dung_id=u.id,
            che_do_tom_tat="TEXTRANK_OFFLINE",
            nha_cung_cap_llm="none",
            pdf_engine="pymupdf",
            che_do_nhung_anh="relative_zip",
            trang_thai="hoan_tat",
            tien_do_phan_tram=100,
            thoi_gian_xu_ly_ms=1450,
        )
        db.add(scan)
        db.flush()

        ch = ChuongMuc(phien_quet_id=scan.id, thu_tu=1, tieu_de="Chương 1: Tìm kiếm Heuristic")
        db.add(ch)
        db.flush()

        tn_pdf = TaiNguyen(
            chuong_muc_id=ch.id,
            loai_tai_nguyen="pdf",
            hanh_dong_xu_ly="tom_tat",
            tieu_de="Slide Tìm kiếm A*",
            nguon_url=f"https://vle.hcmue.edu.vn/mod/resource/view.php?id=1{suffix}",
            trang_thai_trich_xuat="thanh_cong",
        )
        tn_exam = TaiNguyen(
            chuong_muc_id=ch.id,
            loai_tai_nguyen="exam",
            hanh_dong_xu_ly="danh_dau_bai_thi",
            tieu_de="Kiểm tra giữa kỳ AI",
            nguon_url=f"https://vle.hcmue.edu.vn/mod/quiz/view.php?id=2{suffix}",
            trang_thai_trich_xuat="chi_danh_dau",
        )
        tn_skip = TaiNguyen(
            chuong_muc_id=ch.id,
            loai_tai_nguyen="survey",
            hanh_dong_xu_ly="bo_qua",
            tieu_de="Khảo sát đầu khóa",
            nguon_url=f"https://vle.hcmue.edu.vn/mod/feedback/view.php?id=3{suffix}",
            trang_thai_trich_xuat="bo_qua",
        )
        db.add_all([tn_pdf, tn_exam, tn_skip])
        db.flush()

        db.add(
            DoanNoiDung(
                tai_nguyen_id=tn_pdf.id,
                thu_tu_doan=1,
                tieu_de_muc="Thuật toán A*",
                noi_dung_sach="Thuật toán A* đánh giá nút bằng f(n) = g(n) + h(n) với heuristic chấp nhận được.",
                so_token=28,
            )
        )

        md_text = "# Trí tuệ nhân tạo\n\n- A* dùng f(n) = g(n) + h(n)."
        db.add(
            TaiLieuMarkdown(
                phien_quet_id=scan.id,
                khoa_hoc_id=c.id,
                phien_ban=1,
                ten_file="comp3005_v1.md",
                noi_dung_md=md_text,
                tong_so_tu_goc=200,
                tong_so_tu_md=60,
                ty_le_nen=Decimal("0.3000"),
                do_phu_nguon_phan_tram=Decimal("100.00"),
                checksum_sha256=hashlib.sha256(md_text.encode("utf-8")).hexdigest(),
            )
        )
        db.flush()
        uid, sid = u.id, scan.id

    token = create_access_token(
        sub=username,
        user_id=uid,
        vai_tro="sinh_vien",
        ho_ten="SV Resummarize",
    )
    return uid, sid, token


def test_resummarize_without_vle_cookie_and_scan_stats(monkeypatch) -> None:
    enqueued_jobs: list[tuple] = []

    async def fake_enqueue(fn_name: str, *args, **kwargs) -> str:
        enqueued_jobs.append((fn_name, args, kwargs))
        return "job-resum-999"

    orig_resum = scan_service.trigger_resummarize

    async def patched_resum(db, scan_id, current_user, req, **kw):
        return await orig_resum(db, scan_id, current_user, req, enqueue_fn=fake_enqueue)

    monkeypatch.setattr("backend.routers.scans.trigger_resummarize", patched_resum)

    uid, scan_id, token = _seed_completed_scan()
    headers = {"Authorization": f"Bearer {token}"}
    client = TestClient(app)

    try:
        # 1) Kiem tra GET /scans/{id}/stats khop SQL muc 7.1
        stats_resp = client.get(f"/api/v1/scans/{scan_id}/stats", headers=headers)
        assert stats_resp.status_code == 200
        st = stats_resp.json()
        assert st["tong_so_chuong"] == 1
        assert st["tong_so_tai_nguyen"] == 3
        assert st["theo_loai_tai_nguyen"] == {"pdf": 1, "exam": 1, "survey": 1}
        assert st["theo_hanh_dong_xu_ly"] == {
            "tom_tat": 1,
            "danh_dau_bai_thi": 1,
            "bo_qua": 1,
        }
        assert st["do_phu_nguon_phan_tram"] == 100.0
        assert st["so_phien_ban_markdown"] == 1

        # 2) Kiem tra GET /scans/{id} tra du action_items + markdown_versions
        det_resp = client.get(f"/api/v1/scans/{scan_id}", headers=headers)
        assert det_resp.status_code == 200
        det = det_resp.json()
        assert len(det["action_items"]) == 1
        assert det["action_items"][0]["hanh_dong_xu_ly"] == "danh_dau_bai_thi"
        assert len(det["markdown_versions"]) == 1

        # 3) Tai tom tat (KHONG co VLE session tren Redis) -> 202 Accepted + day job run_resummarize_pipeline
        resum_resp = client.post(
            f"/api/v1/scans/{scan_id}/resummarize",
            headers=headers,
            json={
                "che_do_tom_tat": "HYBRID",
                "nha_cung_cap_llm": "gemini",
                "che_do_nhung_anh": "base64_inline",
            },
        )
        assert resum_resp.status_code == 202
        body = resum_resp.json()
        assert body["job_id"] == "job-resum-999"
        assert body["trang_thai"] == "dang_tom_tat"
        assert len(enqueued_jobs) == 1
        assert enqueued_jobs[0][0] == "run_resummarize_pipeline"
        assert enqueued_jobs[0][2]["che_do_nhung_anh"] == "base64_inline"
    finally:
        with transactional_scope() as db:
            u = db.get(NguoiDung, uid)
            if u is not None:
                db.delete(u)
