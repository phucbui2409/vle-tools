"""Kiem thu giao dien hoat anh nhan vat Be Cu VLE & nen man hinh dang nhap (web/login.html)."""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import sync_playwright


def test_login_mascot_markup_and_css_animations_present() -> None:
    html = Path("/app/web/login.html").read_text(encoding="utf-8")
    css = Path("/app/web/css/app.css").read_text(encoding="utf-8")
    js = Path("/app/web/js/login.js").read_text(encoding="utf-8")

    assert 'id="vle-mascot"' in html
    assert 'id="mascot-bubble"' not in html
    assert "vle-mascot-frame" in html
    assert "vle-bg-orb-1" in html
    assert "vle-mascot-wing" in html
    assert "vle-eyes-shy" in html
    assert "vle-eyes-peek" in html

    # Confirm 6 requested elements were removed from login.html
    assert "Quét bài giảng vle.hcmue.edu.vn và xuất 1 tệp Markdown gọn sạch chỉ trong vài phút." not in html
    assert "Chào bạn! Cùng ôn thi nhé" not in html
    assert "<footer" not in html.lower()
    assert "Hỗ trợ ôn tập khóa học Trường ĐH Sư phạm TP.HCM" not in html
    assert "Bảo mật Zero-Plaintext" not in html
    assert "Đăng nhập trực tiếp bằng tài khoản" not in html
    assert "(MSSV hoặc Email HCMUE)" not in html
    assert "Tài khoản VLE" in html

    assert "@keyframes vleMascotBob" in css
    assert "@keyframes vleWingWave" in css
    assert "@keyframes vleNaturalBlinkOpen" in css
    assert "prefers-reduced-motion: reduce" in css

    assert "bindMascotInteractions" in js
    assert "mascotBubble" not in js
    assert ".innerHTML" not in js


def test_login_mascot_playwright_interactive_states() -> None:
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            ignore_https_errors=True,
            viewport={"width": 1440, "height": 900},
        )
        page = context.new_page()
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        page.goto("https://caddy/login.html", wait_until="domcontentloaded", timeout=15000)

        mascot = page.locator("#vle-mascot")
        assert mascot.is_visible()
        assert page.locator("#mascot-bubble").count() == 0
        # Default when password is hidden -> 1 eye open (peek)
        assert mascot.get_attribute("data-mascot-state") == "peek"

        # 1. Click 'Hiện' toggle -> password shown -> 2 eyes open (idle)
        page.locator('[data-toggle-password="login-password"]').click()
        assert mascot.get_attribute("data-mascot-state") == "idle"

        # 2. Click 'Ẩn' toggle -> password hidden -> 1 eye open (peek)
        page.locator('[data-toggle-password="login-password"]').click()
        assert mascot.get_attribute("data-mascot-state") == "peek"

        # 3. Click mascot -> NO click hop effect, state stays unchanged
        mascot.click()
        assert mascot.get_attribute("data-mascot-state") == "peek"

        # 4. Move mouse -> pupils track cursor via transform
        page.mouse.move(1100, 300)
        transform_val = page.evaluate(
            "() => document.querySelector('#vle-mascot .vle-eyes-peek .vle-pupils')?.style.transform || ''"
        )
        assert "translate(" in transform_val

        # Confirm label text and removed elements in rendered DOM
        assert (page.locator('label[for="login-username"]').text_content() or "").strip() == "Tài khoản VLE"
        assert page.locator("footer").count() == 0
        body_text = page.locator("body").text_content() or ""
        assert "Quét bài giảng vle.hcmue.edu.vn" not in body_text
        assert "Bảo mật Zero-Plaintext" not in body_text
        assert "Đăng nhập trực tiếp bằng tài khoản" not in body_text
        assert "(MSSV hoặc Email HCMUE)" not in body_text

        browser.close()

    assert page_errors == [], f"JS page errors: {page_errors}"
