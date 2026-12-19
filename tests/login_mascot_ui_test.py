"""Kiem thu giao dien hoat anh nhan vat Be Cu VLE & nen man hinh dang nhap (web/login.html)."""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import sync_playwright


def test_login_mascot_markup_and_css_animations_present() -> None:
    html = Path("/app/web/login.html").read_text(encoding="utf-8")
    css = Path("/app/web/css/app.css").read_text(encoding="utf-8")
    js = Path("/app/web/js/login.js").read_text(encoding="utf-8")

    assert 'id="vle-mascot"' in html
    assert 'id="mascot-bubble"' in html
    assert "vle-mascot-frame" in html
    assert "vle-bg-orb-1" in html
    assert "vle-mascot-wing" in html
    assert "vle-eyes-shy" in html
    assert "vle-eyes-peek" in html

    assert "@keyframes vleMascotBob" in css
    assert "@keyframes vleWingWave" in css
    assert "@keyframes vleNaturalBlinkOpen" in css
    assert "prefers-reduced-motion: reduce" in css

    assert "bindMascotInteractions" in js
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
        bubble = page.locator("#mascot-bubble")
        assert mascot.is_visible()
        assert mascot.get_attribute("data-mascot-state") == "idle"
        assert "Chào bạn" in (bubble.text_content() or "")

        # 1. Focus username -> mascot leans toward form (focus)
        page.locator("#login-username").focus()
        assert mascot.get_attribute("data-mascot-state") == "focus"

        # 2. Focus password (hidden) -> mascot shyly covers eyes (shy)
        page.locator("#login-password").focus()
        assert mascot.get_attribute("data-mascot-state") == "shy"
        assert "không nhìn mật khẩu" in (bubble.text_content() or "")

        # 3. Click 'Hiện' toggle -> mascot peeks playfully (peek)
        page.locator('[data-toggle-password="login-password"]').click()
        assert mascot.get_attribute("data-mascot-state") == "peek"

        # 4. Click 'Ẩn' toggle -> mascot covers eyes again (shy)
        page.locator('[data-toggle-password="login-password"]').click()
        assert mascot.get_attribute("data-mascot-state") == "shy"

        # 5. Click mascot -> happy hop reaction
        mascot.click()
        assert mascot.get_attribute("data-mascot-state") == "happy"

        browser.close()

    assert page_errors == [], f"JS page errors: {page_errors}"
