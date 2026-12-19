"""Kiem thu logo thuong hieu PB Slate Split tren toan bo 7 trang web VLE-Tool."""

from __future__ import annotations

from pathlib import Path
import uuid

import httpx
from playwright.sync_api import sync_playwright

from backend.core.database import transactional_scope
from backend.core.security import create_access_token, get_password_hash
from backend.models.models import NguoiDung

LOGO_WEB_PATH = "/assets/brand/logo-pb.svg"
ALL_PAGES = [
    "/login.html",
    "/index.html",
    "/documents.html",
    "/viewer.html",
    "/profiles.html",
    "/stats.html",
    "/admin.html",
]


def test_pb_logo_svg_structure_and_served_via_caddy() -> None:
    logo_file = Path("/app/web/assets/brand/logo-pb.svg")
    assert logo_file.is_file(), "Thieu tep logo /app/web/assets/brand/logo-pb.svg"

    raw = logo_file.read_text(encoding="utf-8")
    assert 'viewBox="0 0 64 64"' in raw
    assert "pb-slate-bg" in raw
    assert "pb-slate-stem" in raw
    assert "<text" not in raw.lower(), "Logo SVG nen dung path thuan, khong phu thuoc font"
    assert "<script" not in raw.lower(), "Khong cho phep script trong SVG"

    with httpx.Client(verify=False, timeout=5.0) as client:
        resp = client.get(f"https://caddy{LOGO_WEB_PATH}")
        assert resp.status_code == 200
        assert "svg" in resp.headers.get("content-type", "").lower()
        assert "pb-slate-bg" in resp.text


def test_all_pages_include_pb_favicon_and_layout_uses_pb_logo() -> None:
    expected_favicon = f'<link rel="icon" type="image/svg+xml" href="{LOGO_WEB_PATH}" />'
    for page_path in ALL_PAGES:
        html = Path(f"/app/web{page_path}").read_text(encoding="utf-8")
        assert expected_favicon in html, f"Thieu favicon PB trong {page_path}"

    login_html = Path("/app/web/login.html").read_text(encoding="utf-8")
    assert login_html.count(f'src="{LOGO_WEB_PATH}"') == 1, "Can co 1 logo PB thong nhat o the dang nhap tren login.html"
    assert "Đăng nhập 1 bước" not in login_html, "Da xoa nhan thua tren the dang nhap"

    layout_js = Path("/app/web/js/pages/layout.js").read_text(encoding="utf-8")
    assert LOGO_WEB_PATH in layout_js
    assert ".innerHTML" not in layout_js


def test_pb_logo_renders_cleanly_on_login_and_dashboard_playwright() -> None:
    suffix = uuid.uuid4().hex[:8]
    username = f"logo_ui_{suffix}"
    uid = 0

    try:
        with transactional_scope() as db:
            user = NguoiDung(
                ten_dang_nhap=username,
                mat_khau_hash=get_password_hash("StrongPass123!"),
                vai_tro="sinh_vien",
                ho_ten="SV Logo Test",
                email=f"{username}@hcmue.edu.vn",
                dang_hoat_dong=True,
            )
            db.add(user)
            db.flush()
            uid = user.id

        token = create_access_token(
            sub=username, user_id=uid, vai_tro="sinh_vien", ho_ten="SV Logo Test"
        )
        page_errors: list[str] = []

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)

            # 1. Desktop login.html
            ctx_desktop = browser.new_context(
                ignore_https_errors=True, viewport={"width": 1440, "height": 900}
            )
            page = ctx_desktop.new_page()
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto("https://caddy/login.html", wait_until="networkidle", timeout=15000)
            favicon_href = page.locator('link[rel="icon"]').get_attribute("href")
            assert favicon_href == LOGO_WEB_PATH

            desktop_logo = page.locator(f'img[src="{LOGO_WEB_PATH}"]').first
            assert desktop_logo.is_visible()
            loaded = desktop_logo.evaluate("el => el.complete && el.naturalWidth > 0 && el.naturalHeight > 0")
            assert loaded, "Logo PB tren login.html desktop chua tai thanh cong"

            # 2. Authenticated TopNavBar on index.html
            page.evaluate("tok => window.localStorage.setItem('vle_tool_access_token', tok)", token)
            page.goto("https://caddy/index.html", wait_until="networkidle", timeout=15000)
            nav_logo = page.locator(f'#app-header img[src="{LOGO_WEB_PATH}"]')
            nav_logo.wait_for(state="visible", timeout=10000)
            nav_loaded = nav_logo.evaluate("el => el.complete && el.naturalWidth > 0 && el.naturalHeight > 0")
            assert nav_loaded, "Logo PB tren TopNavBar chua tai thanh cong"
            ctx_desktop.close()

            # 3. Mobile login.html
            ctx_mobile = browser.new_context(
                ignore_https_errors=True, viewport={"width": 390, "height": 844}
            )
            m_page = ctx_mobile.new_page()
            m_page.on("pageerror", lambda err: page_errors.append(str(err)))
            m_page.goto("https://caddy/login.html", wait_until="networkidle", timeout=15000)
            mobile_logo = m_page.locator(f'img[src="{LOGO_WEB_PATH}"]').first
            assert mobile_logo.is_visible()
            mobile_loaded = mobile_logo.evaluate("el => el.complete && el.naturalWidth > 0")
            assert mobile_loaded, "Logo PB tren login.html mobile chua tai thanh cong"
            ctx_mobile.close()

            browser.close()

        assert page_errors == [], f"JS page errors: {page_errors}"
    finally:
        if uid:
            with transactional_scope() as db:
                user = db.get(NguoiDung, uid)
                if user is not None:
                    db.delete(user)
