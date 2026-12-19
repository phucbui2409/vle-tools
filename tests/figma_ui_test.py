"""Kiem thu dong bo giao dien theo ban thiet ke Figma:
- Toan bo 25 tai nguyen SVG Figma tai ve cuc bo hoat dong HTTP 200, khong con URL tam figma.com
- Design tokens & Typography (Be Vietnam Pro + JetBrains Mono + #2563eb)
- Man hinh 01 (Login Motion Stage + 1 buoc VLE, khong dang ky, khong cookie)
- Man hinh 07 (documents.html — Tai lieu da tao) hoat dong tron tru tren Playwright Chromium
"""

from __future__ import annotations

from decimal import Decimal
import hashlib
from pathlib import Path
import uuid

import httpx
from playwright.sync_api import sync_playwright

from backend.core.database import transactional_scope
from backend.core.security import create_access_token, get_password_hash
from backend.models.models import KhoaHoc, NguoiDung, PhienQuet, TaiLieuMarkdown


def test_figma_assets_local_valid_and_no_temp_urls() -> None:
    assets_dir = Path("/app/web/assets/figma")
    svg_files = sorted(assets_dir.glob("*.svg"))
    assert len(svg_files) >= 25, f"Expected >=25 Figma SVGs, got {len(svg_files)}"

    with httpx.Client(verify=False, timeout=5.0) as client:
        for svg_path in svg_files:
            raw = svg_path.read_text(encoding="utf-8", errors="ignore")
            assert len(raw) > 50 and "<svg" in raw.lower(), f"Invalid SVG file: {svg_path.name}"
            resp = client.get(f"https://caddy/assets/figma/{svg_path.name}")
            assert resp.status_code == 200, f"HTTP {resp.status_code} for {svg_path.name}"

    web_root = Path("/app/web")
    for p in list(web_root.rglob("*.html")) + list(web_root.rglob("*.css")) + list(web_root.rglob("*.js")):
        txt = p.read_text(encoding="utf-8", errors="ignore")
        assert "figma.com/api/mcp/asset" not in txt, f"Temporary Figma URL leaked in {p}"


def test_figma_tokens_typography_and_all_pages_served() -> None:
    css = Path("/app/web/css/app.css").read_text(encoding="utf-8")
    assert "Be Vietnam Pro" in css
    assert "JetBrains Mono" in css
    assert "--color-bg-brand: #2563eb" in css
    assert "--color-bg-canvas: #f8fafc" in css

    pages = [
        "/login.html",
        "/index.html",
        "/documents.html",
        "/viewer.html",
        "/profiles.html",
        "/stats.html",
        "/admin.html",
    ]
    with httpx.Client(verify=False, timeout=5.0) as client:
        for page_path in pages:
            resp = client.get(f"https://caddy{page_path}")
            assert resp.status_code == 200, f"Failed serving {page_path}"
            assert "Be+Vietnam+Pro" in resp.text, f"Missing Be Vietnam Pro font link in {page_path}"

    login_html = Path("/app/web/login.html").read_text(encoding="utf-8")
    assert "Biến khóa học VLE thành tài liệu ôn thi" in login_html
    assert 'id="register-form"' not in login_html
    assert 'id="cookie-login-form"' not in login_html


def test_documents_screen_playwright_renders_generated_markdown_list() -> None:
    suffix = uuid.uuid4().hex[:8]
    username = f"docs_ui_{suffix}"
    uid = 0

    try:
        with transactional_scope() as db:
            u = NguoiDung(
                ten_dang_nhap=username,
                mat_khau_hash=get_password_hash("StrongPass123!"),
                vai_tro="sinh_vien",
                ho_ten="SV Documents UI",
                email=f"{username}@hcmue.edu.vn",
                dang_hoat_dong=True,
            )
            db.add(u)
            db.flush()
            uid = u.id

            c = KhoaHoc(
                nguoi_dung_id=uid,
                vle_course_id=f"doc_{suffix}",
                ma_khoa_hoc="COMP1502",
                ten_khoa_hoc="Mạng máy tính (Figma Test)",
                giang_vien="TS. Lê Hoàng Nam",
                hoc_ky="HK1 · 2026–2027",
                course_url=f"https://vle.hcmue.edu.vn/courses/courses/{suffix}",
            )
            db.add(c)
            db.flush()

            s = PhienQuet(
                khoa_hoc_id=c.id,
                nguoi_dung_id=uid,
                che_do_tom_tat="TEXTRANK_OFFLINE",
                nha_cung_cap_llm="none",
                trang_thai="hoan_tat",
                tien_do_phan_tram=100,
            )
            db.add(s)
            db.flush()

            md_txt = "# Mạng máy tính\n\n## 1. Mô hình OSI\n- Nội dung ôn tập."
            md = TaiLieuMarkdown(
                phien_quet_id=s.id,
                khoa_hoc_id=c.id,
                phien_ban=1,
                ten_file="comp1502_summary.md",
                noi_dung_md=md_txt,
                tong_so_tu_goc=200,
                tong_so_tu_md=50,
                ty_le_nen=Decimal("0.2500"),
                do_phu_nguon_phan_tram=Decimal("100.00"),
                checksum_sha256=hashlib.sha256(md_txt.encode("utf-8")).hexdigest(),
            )
            db.add(md)
            db.flush()
            md_id = md.id

        token = create_access_token(
            sub=username, user_id=uid, vai_tro="sinh_vien", ho_ten="SV Documents UI"
        )
        page_errors: list[str] = []

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(ignore_https_errors=True)
            page = context.new_page()
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto("https://caddy/login.html", wait_until="domcontentloaded", timeout=15000)
            page.evaluate("tok => window.localStorage.setItem('vle_tool_access_token', tok)", token)
            page.goto("https://caddy/documents.html", wait_until="domcontentloaded", timeout=15000)

            page.locator("#docs-list").get_by_text("Mạng máy tính (Figma Test)").wait_for(timeout=10000)
            open_link = page.locator(f'#docs-list a[href="/viewer.html?id={md_id}"]')
            assert open_link.is_visible()

            browser.close()

        assert page_errors == [], f"JS page errors: {page_errors}"
    finally:
        if uid:
            with transactional_scope() as db:
                u = db.get(NguoiDung, uid)
                if u is not None:
                    db.delete(u)
