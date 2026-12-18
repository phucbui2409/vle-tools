"""Infographic parser (Part 1: Lossless asset preservation & SVG/Canvas 2x PNG rasterization)."""

from __future__ import annotations

from pathlib import Path

from backend.core.url_guard import is_allowed_vle_url, validate_vle_url
from backend.services.asset_service import StoredAsset, save_infographic_bytes


async def capture_svg_or_canvas_to_png_bytes(
    html_or_url: str,
    *,
    selector: str = "svg, canvas, body",
    is_url: bool = False,
    device_scale_factor: int = 2,
) -> bytes:
    """Chup Infographic dang SVG/Canvas bang Playwright (scale 2x) sang PNG an toan (chong SVG-XSS)."""
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            device_scale_factor=device_scale_factor,
            java_script_enabled=is_url,  # Tat JS khi render SVG HTML cuc bo de chan SVG-XSS
        )
        page = await context.new_page()

        if is_url:
            safe_url = validate_vle_url(html_or_url, allow_media_hosts=True)

            async def _guard(route):
                if is_allowed_vle_url(route.request.url, allow_media_hosts=True):
                    await route.continue_()
                else:
                    await route.abort()

            await page.route("**/*", _guard)
            await page.goto(safe_url, wait_until="networkidle", timeout=25000)
        else:
            await page.set_content(html_or_url, wait_until="load")

        locator = page.locator(selector).first
        if await locator.count() > 0:
            png_bytes = await locator.screenshot(type="png")
        else:
            png_bytes = await page.screenshot(type="png", full_page=True)

        await browser.close()
        return png_bytes


async def preserve_infographic_asset(
    raw_bytes: bytes,
    *,
    user_id: int,
    scan_id: int,
    name_hint: str = "infographic",
    asset_root_override: Path | None = None,
) -> StoredAsset:
    """Bao toan anh goc Infographic (tu dong raster hoa SVG sang PNG 2x chong XSS)."""
    stripped = raw_bytes.lstrip().lower()
    if stripped.startswith((b"<svg", b"<?xml")) and b"<svg" in stripped[:300]:
        svg_html = (
            "<!DOCTYPE html><html><body style='margin:0;background:#fff;'>"
            + raw_bytes.decode("utf-8", errors="ignore")
            + "</body></html>"
        )
        png_bytes = await capture_svg_or_canvas_to_png_bytes(
            svg_html, selector="svg", is_url=False, device_scale_factor=2
        )
        return save_infographic_bytes(
            png_bytes,
            user_id=user_id,
            scan_id=scan_id,
            name_hint=name_hint,
            asset_root_override=asset_root_override,
        )

    return save_infographic_bytes(
        raw_bytes,
        user_id=user_id,
        scan_id=scan_id,
        name_hint=name_hint,
        asset_root_override=asset_root_override,
    )
