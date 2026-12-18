"""Kiem thu tich hop Pipeline 4 pha ARQ Worker (PostgreSQL ACID, Redis Pub/Sub, Cancel checkpoint, Resummarize & Infographic)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import uuid

from PIL import Image, ImageDraw
from sqlalchemy import select

from backend.core.database import transactional_scope
from backend.core.redis_client import get_sync_redis, key_job_cancel, key_job_progress
from backend.core.security import get_password_hash
from backend.models.models import (
    ChuongMuc,
    DoanNoiDung,
    KhoaHoc,
    NguoiDung,
    PhienQuet,
    TaiLieuMarkdown,
    TaiNguyen,
)
from backend.worker.settings import WorkerSettings
from backend.worker.tasks import (
    FetchedResourcePayload,
    run_resummarize_pipeline,
    run_scan_pipeline,
)


FIXTURES_DIR = Path("/app/tests/fixtures")


def _make_sample_infographic_png(path: Path) -> bytes:
    img = Image.new("RGB", (600, 320), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 580, 300], outline=(30, 60, 140), width=4)
    draw.text((60, 120), "INFOGRAPHIC BFS VA DFS", fill=(10, 10, 10))
    img.save(path, format="PNG")
    return path.read_bytes()


def _seed_user_course_and_scan(
    *,
    che_do_tom_tat: str = "TEXTRANK_OFFLINE",
    che_do_nhung_anh: str = "relative_zip",
) -> tuple[int, int, int]:
    suffix = uuid.uuid4().hex[:8]
    with transactional_scope() as db:
        user = NguoiDung(
            ten_dang_nhap=f"worker_u_{suffix}",
            mat_khau_hash=get_password_hash("TestPass123!"),
            vai_tro="sinh_vien",
            ho_ten="SV Pipeline Test",
            email=f"worker_{suffix}@hcmue.edu.vn",
            dang_hoat_dong=True,
        )
        db.add(user)
        db.flush()

        course = KhoaHoc(
            nguoi_dung_id=user.id,
            vle_course_id=f"c_{suffix}",
            ma_khoa_hoc="COMP1401",
            ten_khoa_hoc="Lý thuyết Đồ thị & Ứng dụng",
            giang_vien="TS. Trần Văn B",
            hoc_ky="HK1 2026-2027",
            course_url=f"https://vle.hcmue.edu.vn/courses/courses/{suffix}",
        )
        db.add(course)
        db.flush()

        scan = PhienQuet(
            khoa_hoc_id=course.id,
            nguoi_dung_id=user.id,
            che_do_tom_tat=che_do_tom_tat,
            nha_cung_cap_llm="none",
            pdf_engine="pymupdf",
            che_do_nhung_anh=che_do_nhung_anh,
            bo_qua_mac_dinh=True,
            bao_gom_ocr=True,
            phan_tich_video_voice=True,
            trang_thai="cho_xu_ly",
            tien_do_phan_tram=0,
        )
        db.add(scan)
        db.flush()
        return user.id, course.id, scan.id


def _cleanup_user(user_id: int) -> None:
    with transactional_scope() as db:
        u = db.get(NguoiDung, user_id)
        if u is not None:
            db.delete(u)


def test_worker_settings_registers_pipeline_tasks() -> None:
    fn_names = [fn.__name__ for fn in WorkerSettings.functions]
    assert "worker_ping" in fn_names
    assert "run_scan_pipeline" in fn_names
    assert "run_resummarize_pipeline" in fn_names


def test_full_4_phase_pipeline_acid_redis_progress_and_resummarize(tmp_path: Path) -> None:
    user_id, course_id, scan_id = _seed_user_course_and_scan(
        che_do_tom_tat="TEXTRANK_OFFLINE",
        che_do_nhung_anh="relative_zip",
    )
    redis_client = get_sync_redis()
    pubsub = redis_client.pubsub()
    pubsub.subscribe(key_job_progress(scan_id))

    try:
        course_html = (FIXTURES_DIR / "course_tree.html").read_text(encoding="utf-8")
        infographic_bytes = _make_sample_infographic_png(tmp_path / "info.png")

        def mock_fetcher(tn: TaiNguyen, _cookies: list[dict]) -> FetchedResourcePayload:
            if tn.loai_tai_nguyen == "infographic":
                return FetchedResourcePayload(
                    raw_bytes=infographic_bytes,
                    mime_type="image/png",
                    markdown_text=(
                        "Infographic quy trình duyệt đồ thị BFS và DFS.\n"
                        "BFS duyệt từng mức bằng hàng đợi Queue để tìm đường đi ngắn nhất không trọng số.\n"
                        "DFS duyệt sâu theo nhánh bằng ngăn xếp Stack để phát hiện chu trình và sắp xếp topo."
                    ),
                )
            if tn.loai_tai_nguyen in {"video", "voice"}:
                return FetchedResourcePayload(
                    subtitle_text=(
                        "WEBVTT\n\n"
                        "00:00:01.000 --> 00:00:08.000\n"
                        "Thuật toán Dijkstra sử dụng hàng đợi ưu tiên Min-Heap cho đồ thị trọng số không âm.\n"
                    )
                )
            return FetchedResourcePayload(
                markdown_text=(
                    f"# {tn.tieu_de}\n\n"
                    "Đồ thị G = (V, E) gồm tập đỉnh V và tập cạnh E mô tả quan hệ giữa các đối tượng.\n"
                    "Định lý bắt tay: Tổng bậc tất cả các đỉnh trong đồ thị vô hướng bằng hai lần số cạnh.\n"
                    "Cây khung nhỏ nhất kết nối mọi đỉnh với tổng trọng số nhỏ nhất bằng thuật toán Kruskal hoặc Prim."
                )
            )

        res = asyncio.run(
            run_scan_pipeline(
                {},
                scan_id,
                course_html=course_html,
                resource_fetcher=mock_fetcher,
            )
        )

        assert res["status"] == "hoan_tat"
        assert res["version"] == 1
        assert res["verifier_passed"] is True

        # Kiem tra trang thai ACID trong PostgreSQL
        with transactional_scope() as db:
            scan = db.get(PhienQuet, scan_id)
            assert scan is not None
            assert scan.trang_thai == "hoan_tat"
            assert scan.tien_do_phan_tram == 100
            assert scan.ket_thuc_luc is not None

            chapters = list(db.execute(select(ChuongMuc).where(ChuongMuc.phien_quet_id == scan_id)).scalars())
            assert len(chapters) >= 1

            resources = list(
                db.execute(
                    select(TaiNguyen)
                    .join(ChuongMuc, TaiNguyen.chuong_muc_id == ChuongMuc.id)
                    .where(ChuongMuc.phien_quet_id == scan_id)
                ).scalars()
            )
            actions = {r.hanh_dong_xu_ly for r in resources}
            assert "tom_tat" in actions
            assert "bo_qua" in actions or "danh_dau_bai_thi" in actions

            # Kiem tra DoanNoiDung da duoc luu de phuc vu Resummarize khong can quet lai VLE
            chunks = list(
                db.execute(
                    select(DoanNoiDung)
                    .join(TaiNguyen, DoanNoiDung.tai_nguyen_id == TaiNguyen.id)
                    .join(ChuongMuc, TaiNguyen.chuong_muc_id == ChuongMuc.id)
                    .where(ChuongMuc.phien_quet_id == scan_id)
                ).scalars()
            )
            assert len(chunks) >= 1

            md_doc = db.get(TaiLieuMarkdown, res["markdown_id"])
            assert md_doc is not None
            assert md_doc.phien_ban == 1
            assert len(md_doc.checksum_sha256) == 64
            assert "## Danh sách việc cần làm (Action Checklist)" in md_doc.noi_dung_md
            assert "## Báo cáo độ phủ học liệu" in md_doc.noi_dung_md
            # Anh Infographic goc phai duoc luu tren volume va nhung vao Markdown
            info_items = [r for r in resources if r.loai_tai_nguyen == "infographic" and r.hanh_dong_xu_ly == "tom_tat"]
            if info_items:
                assert info_items[0].asset_path is not None
                assert "assets/infographics/" in md_doc.noi_dung_md

        # Kiem tra su kien SSE da duoc publish qua Redis Pub/Sub
        received_events = []
        for _ in range(30):
            msg = pubsub.get_message(timeout=0.05)
            if msg and msg["type"] == "message":
                received_events.append(json.loads(msg["data"]))
        phases_seen = {ev["phase"] for ev in received_events}
        assert {"crawl_filter", "extract", "summarize", "compile_verify", "done"}.issubset(phases_seen)

        # Kiem tra Resummarize (KHONG quet lai VLE, doi sang base64_inline -> phien_ban = 2)
        res2 = asyncio.run(
            run_resummarize_pipeline(
                {},
                scan_id,
                che_do_tom_tat="TEXTRANK_OFFLINE",
                che_do_nhung_anh="base64_inline",
            )
        )
        assert res2["status"] == "hoan_tat"
        assert res2["version"] == 2
        assert res2["verifier_passed"] is True

        with transactional_scope() as db:
            md_v2 = db.get(TaiLieuMarkdown, res2["markdown_id"])
            assert md_v2 is not None and md_v2.phien_ban == 2
            assert 'infographic_embed_mode: "base64_inline"' in md_v2.noi_dung_md
    finally:
        pubsub.close()
        _cleanup_user(user_id)


def test_pipeline_stops_cleanly_when_cancel_flag_set() -> None:
    user_id, _course_id, scan_id = _seed_user_course_and_scan()
    redis_client = get_sync_redis()
    try:
        redis_client.setex(key_job_cancel(scan_id), 60, "1")
        course_html = (FIXTURES_DIR / "course_tree.html").read_text(encoding="utf-8")
        res = asyncio.run(run_scan_pipeline({}, scan_id, course_html=course_html))
        assert res["status"] == "da_huy"

        with transactional_scope() as db:
            scan = db.get(PhienQuet, scan_id)
            assert scan is not None and scan.trang_thai == "da_huy"
    finally:
        redis_client.delete(key_job_cancel(scan_id))
        _cleanup_user(user_id)
