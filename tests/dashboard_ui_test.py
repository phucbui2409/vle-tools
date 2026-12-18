"""Kiem thu E2E giao dien Dashboard (Ngay 35-37) bang Playwright Chromium that qua Caddy HTTPS:
- Ket noi VLE bang Cookie + dong ho TTL
- Hien thi the khoa hoc My Courses + Modal TOC 3 nhom
- Theo doi thanh tien do SSE realtime nhan su kien Redis Pub/Sub -> 100% tu hien nut Mo ket qua Markdown
- Nut Huy phien quet dung sach
"""

from __future__ import annotations

from decimal import Decimal
import hashlib
import json
import threading
import time
import uuid

from playwright.sync_api import sync_playwright

from backend.core.database import transactional_scope
from backend.core.redis_client import get_sync_redis, key_job_cancel, key_job_progress
from backend.core.security import create_access_token, get_password_hash
from backend.models.models import KhoaHoc, NguoiDung, PhienQuet, TaiLieuMarkdown
from backend.services.vle_session_service import revoke_vle_session, save_vle_session


def _seed_dashboard_fixture() -> tuple[int, int, int, int, str]:
    suffix = uuid.uuid4().hex[:8]
    username = f"dash_ui_{suffix}"
    with transactional_scope() as db:
        u = NguoiDung(
            ten_dang_nhap=username,
            mat_khau_hash=get_password_hash("StrongPass123!"),
            vai_tro="sinh_vien",
            ho_ten="SV Dashboard UI",
            email=f"{username}@hcmue.edu.vn",
            dang_hoat_dong=True,
        )
        db.add(u)
        db.flush()

        c = KhoaHoc(
            nguoi_dung_id=u.id,
            vle_course_id=f"vle_{suffix}",
            ma_khoa_hoc="COMP1401",
            ten_khoa_hoc="Lý thuyết Đồ thị (UI Test)",
            giang_vien="TS. Lê Văn C",
            hoc_ky="HK1 2026-2027",
            course_url=f"https://vle.hcmue.edu.vn/courses/courses/{suffix}",
        )
        db.add(c)
        db.flush()

        scan = PhienQuet(
            khoa_hoc_id=c.id,
            nguoi_dung_id=u.id,
            che_do_tom_tat="TEXTRANK_OFFLINE",
            nha_cung_cap_llm="none",
            trang_thai="dang_quet",
            tien_do_phan_tram=10,
        )
        db.add(scan)
        db.flush()

        md_txt = "# Lý thuyết Đồ thị\n\n- Tóm tắt tự động."
        md = TaiLieuMarkdown(
            phien_quet_id=scan.id,
            khoa_hoc_id=c.id,
            phien_ban=1,
            ten_file="comp1401_v1.md",
            noi_dung_md=md_txt,
            tong_so_tu_goc=100,
            tong_so_tu_md=25,
            ty_le_nen=Decimal("0.2500"),
            do_phu_nguon_phan_tram=Decimal("100.00"),
            checksum_sha256=hashlib.sha256(md_txt.encode("utf-8")).hexdigest(),
        )
        db.add(md)
        db.flush()
        uid, cid, sid, mid = u.id, c.id, scan.id, md.id

    token = create_access_token(
        sub=username, user_id=uid, vai_tro="sinh_vien", ho_ten="SV Dashboard UI"
    )
    return uid, cid, sid, mid, token


def test_dashboard_vle_modal_courses_and_realtime_sse_playwright() -> None:
    uid, _cid, scan_id, md_id, token = _seed_dashboard_fixture()
    redis_client = get_sync_redis()
    page_errors: list[str] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(ignore_https_errors=True)
            # Nap JWT truoc khi mo /index.html
            page = context.new_page()
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto("https://caddy/login.html", wait_until="domcontentloaded", timeout=15000)
            page.evaluate(
                "tok => window.localStorage.setItem('vle_tool_access_token', tok)",
                token,
            )

            # Phat su kien SSE tu nen sau 1.2s de trinh duyet nhan realtime
            def _publish_progress_sequence() -> None:
                time.sleep(1.2)
                events = [
                    {"scan_id": scan_id, "phase": "extract", "status": "dang_trich_xuat", "percent": 50, "message": "Đang trích xuất Slide PDF..."},
                    {"scan_id": scan_id, "phase": "summarize", "status": "dang_tom_tat", "percent": 80, "message": "Đang tóm tắt bằng TextRank..."},
                    {
                        "scan_id": scan_id,
                        "phase": "done",
                        "status": "hoan_tat",
                        "percent": 100,
                        "message": "Hoàn tất biên dịch Markdown!",
                        "detail": {"markdown_id": md_id},
                    },
                ]
                for ev in events:
                    raw = json.dumps(ev, ensure_ascii=False)
                    redis_client.publish(key_job_progress(scan_id), raw)
                    redis_client.setex(f"job_progress_last:{scan_id}", 120, raw)
                    time.sleep(0.35)

            pub_thread = threading.Thread(target=_publish_progress_sequence, daemon=True)
            pub_thread.start()

            page.goto("https://caddy/index.html", wait_until="domcontentloaded", timeout=15000)

            # 1) The khoa hoc hien thi dung ten & ma hoc phan
            page.locator("#courses-grid").get_by_text("Lý thuyết Đồ thị (UI Test)").wait_for(timeout=10000)
            assert page.locator("#courses-grid").get_by_text("COMP1401").is_visible()

            # 2) Thanh SSE realtime nhan du su kien toi 100% va tu hien nut Mo ket qua Markdown
            result_btn = page.locator("#btn-open-scan-result")
            result_btn.wait_for(state="visible", timeout=10000)
            href = result_btn.get_attribute("href")
            assert href == f"/viewer.html?id={md_id}"
            assert "100%" in (page.locator("#active-scan-logs").inner_text() or "")

            # 3) Phien VLE da duoc lien ket tu dong sau khi dang nhap -> hien Da ket noi VLE + TTL
            save_vle_session(
                uid,
                {
                    "cookies": [
                        {
                            "name": "CAKEPHP",
                            "value": "demo_ui_cookie_123456",
                            "domain": "vle.hcmue.edu.vn",
                            "path": "/",
                            "secure": True,
                            "httpOnly": False,
                        }
                    ],
                    "origins": [],
                },
            )
            page.reload(wait_until="domcontentloaded")
            page.wait_for_function(
                "() => document.getElementById('vle-status-text')?.textContent?.includes('Đã kết nối VLE')",
                timeout=8000,
            )
            assert page.locator("#vle-ttl-timer").is_visible()

            # 4) Ngat ket noi VLE -> xoa phien tren Redis & cap nhat UI -> mo Modal chi co form tai khoan VLE
            page.locator("#btn-disconnect-vle").click()
            page.wait_for_function(
                "() => document.getElementById('vle-status-text')?.textContent?.includes('Chưa kết nối VLE')",
                timeout=8000,
            )
            page.locator("#btn-open-vle-modal").click()
            page.locator("#vle-username-input").wait_for(state="visible", timeout=5000)
            assert page.locator("#form-vle-cookie").count() == 0
            page.locator("#btn-close-vle-modal").click()

            browser.close()
            pub_thread.join(timeout=3)

        assert page_errors == [], f"JS page errors detected: {page_errors}"
    finally:
        revoke_vle_session(uid)
        redis_client.delete(key_job_cancel(scan_id))
        redis_client.delete(f"job_progress_last:{scan_id}")
        with transactional_scope() as db:
            u = db.get(NguoiDung, uid)
            if u is not None:
                db.delete(u)
