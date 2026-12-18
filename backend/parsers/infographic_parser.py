"""Infographic parser: lossless asset preservation, OpenCV Content-Aware Tiling & OCR/Vision analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
import unicodedata

import cv2
import numpy as np
from PIL import Image

from backend.core.url_guard import is_allowed_vle_url, validate_vle_url
from backend.parsers.pdf_parser import ocr_image_vietnamese
from backend.services.asset_service import StoredAsset, save_infographic_bytes


@dataclass(frozen=True)
class InfographicTile:
    index: int
    y_start: int
    y_end: int
    image: Image.Image


@dataclass(frozen=True)
class ParsedInfographic:
    width: int
    height: int
    aspect_ratio: float
    tile_count: int
    tile_bounds: list[tuple[int, int]] = field(default_factory=list)
    extracted_markdown: str = ""
    used_vision: bool = False
    word_count: int = 0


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


def compute_row_energy(gray: np.ndarray) -> np.ndarray:
    """Tinh nang luong bien ngang e(y) = mean(|dI/dx|) + std(I(., y)) de tim dai khoang trong."""
    sobel_x = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    grad_mean = np.mean(np.abs(sobel_x), axis=1)
    row_std = np.std(gray.astype(np.float32), axis=1)
    return grad_mean + row_std


def slice_infographic_content_aware(
    image: Image.Image,
    *,
    aspect_ratio_threshold: float = 2.0,
    tile_height_ratio: float = 1.4,
    overlap_ratio: float = 0.06,
    search_window_ratio: float = 0.25,
) -> list[InfographicTile]:
    """Cat lat doc bao toan dong chu (Content-Aware Vertical Tiling) cho Infographic dai H/W > 2.0."""
    rgb_img = image.convert("RGB")
    w, h = rgb_img.size
    if w <= 0 or h <= 0:
        return []

    if (h / float(w)) <= aspect_ratio_threshold:
        return [InfographicTile(index=0, y_start=0, y_end=h, image=rgb_img)]

    gray = cv2.cvtColor(np.array(rgb_img), cv2.COLOR_RGB2GRAY)
    energy = compute_row_energy(gray)
    # Lam muot nang luong theo truc y de uu tien dai trong rong thay vi 1 dong pixel don le
    kernel = np.ones(9, dtype=np.float32) / 9.0
    smooth_energy = np.convolve(energy, kernel, mode="same")

    target_tile_h = max(int(w * tile_height_ratio), 400)
    overlap_px = max(int(target_tile_h * overlap_ratio), 16)
    search_delta = max(int(target_tile_h * search_window_ratio), 40)

    tiles: list[InfographicTile] = []
    y_cursor = 0
    idx = 0

    while y_cursor < h:
        y_nom = y_cursor + target_tile_h
        if y_nom >= h - int(target_tile_h * 0.25):
            y_cut = h
        else:
            win_lo = max(y_cursor + int(target_tile_h * 0.5), y_nom - search_delta)
            win_hi = min(h - 1, y_nom + search_delta)
            if win_hi <= win_lo:
                y_cut = min(y_nom, h)
            else:
                local_slice = smooth_energy[win_lo : win_hi + 1]
                best_offset = int(np.argmin(local_slice))
                y_cut = win_lo + best_offset

        crop = rgb_img.crop((0, y_cursor, w, y_cut))
        tiles.append(InfographicTile(index=idx, y_start=y_cursor, y_end=y_cut, image=crop))
        idx += 1

        if y_cut >= h:
            break
        y_cursor = max(y_cut - overlap_px, y_cursor + 1)

    return tiles


def _deduplicate_overlapping_lines(tile_texts: list[str]) -> str:
    """Hop nhat van ban cac lat cat va khu cac dong trung lap o vung goi dau."""
    merged_lines: list[str] = []
    seen_recent: list[str] = []

    for text in tile_texts:
        for raw_line in (text or "").splitlines():
            line = unicodedata.normalize("NFC", raw_line).strip()
            if not line:
                continue
            norm_key = " ".join(line.lower().split())
            if norm_key in seen_recent[-12:]:
                continue
            merged_lines.append(line)
            seen_recent.append(norm_key)

    return "\n".join(merged_lines).strip()


def analyze_infographic_file(
    image_path: Path,
    *,
    ocr_engine: str = "tesseract",
    vision_analyze_fn: Callable[[Image.Image, int], str] | None = None,
) -> ParsedInfographic:
    """Phan tich chuyen sau 1 tep Infographic bang Content-Aware Tiling + Vision LLM / OCR."""
    with Image.open(str(image_path)) as raw_img:
        img = raw_img.convert("RGB")
        w, h = img.size
        tiles = slice_infographic_content_aware(img)

    tile_outputs: list[str] = []
    used_vision = vision_analyze_fn is not None

    for tile in tiles:
        parts: list[str] = []
        ocr_text = ocr_image_vietnamese(tile.image, ocr_engine=ocr_engine)
        if ocr_text:
            parts.append(ocr_text)
        if vision_analyze_fn is not None:
            vis_text = unicodedata.normalize("NFC", vision_analyze_fn(tile.image, tile.index) or "").strip()
            if vis_text:
                parts.append(vis_text)
        if parts:
            tile_outputs.append("\n".join(parts))

    merged = _deduplicate_overlapping_lines(tile_outputs)
    return ParsedInfographic(
        width=w,
        height=h,
        aspect_ratio=round(h / float(max(w, 1)), 3),
        tile_count=len(tiles),
        tile_bounds=[(t.y_start, t.y_end) for t in tiles],
        extracted_markdown=merged,
        used_vision=used_vision,
        word_count=len(merged.split()) if merged else 0,
    )
