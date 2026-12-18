"""Bo trich xuat bai giang SCORM (iframe) bang Playwright co dung vong lap an toan bang 64-bit SimHash."""

from __future__ import annotations

from dataclasses import dataclass, field
import unicodedata

from playwright.sync_api import Frame, Page, sync_playwright

from backend.crawler.resource_filter import is_forbidden_exam_click
from backend.parsers.cleaner import (
    compute_simhash64,
    normalize_unicode_nfc,
    simhash_hamming_distance,
)
from backend.parsers.html_parser import parse_html_lesson


NEXT_BUTTON_SELECTORS: tuple[str, ...] = (
    "button[data-scorm-next]",
    "button.scorm-next",
    "a.scorm-next",
    "#next-slide",
    "#btn-next",
    "button[aria-label*='Next' i]",
    "button[aria-label*='Tiếp' i]",
    "button:has-text('Next')",
    "button:has-text('Tiếp theo')",
    "a:has-text('Next')",
    "a:has-text('Tiếp theo')",
)

SCORM_IFRAME_SELECTORS: tuple[str, ...] = (
    "iframe#scorm_object",
    "iframe[name='scorm_object']",
    "iframe[src*='scorm' i]",
    "iframe[data-scorm]",
    "iframe",
)


@dataclass(frozen=True)
class ScormSlide:
    index: int
    title: str
    markdown: str
    simhash: int


@dataclass(frozen=True)
class ParsedScormPackage:
    title: str
    slides: list[ScormSlide] = field(default_factory=list)
    stopped_reason: str = "completed"  # "completed" | "simhash_loop" | "no_next_button" | "forbidden_exam_button" | "max_slides"
    markdown: str = ""


def extract_scorm_slides_from_html_sequence(
    slides_html: list[str],
    *,
    package_title: str = "Bài giảng SCORM",
    simhash_threshold: int = 3,
    max_slides: int = 100,
) -> ParsedScormPackage:
    """Xu ly chuoi HTML cac slide SCORM (thuan logic) voi co che chong lap SimHash."""
    slides: list[ScormSlide] = []
    seen_hashes: list[int] = []
    stopped_reason = "completed"

    for raw_html in slides_html[:max_slides]:
        parsed = parse_html_lesson(raw_html)
        md = normalize_unicode_nfc(parsed.markdown)
        if not md:
            continue
        fp = compute_simhash64(md)
        if any(simhash_hamming_distance(fp, old) <= simhash_threshold for old in seen_hashes):
            stopped_reason = "simhash_loop"
            break
        seen_hashes.append(fp)
        slides.append(
            ScormSlide(
                index=len(slides) + 1,
                title=parsed.title or f"Slide {len(slides) + 1}",
                markdown=md,
                simhash=fp,
            )
        )

    return _compose_scorm_result(package_title, slides, stopped_reason)


def _compose_scorm_result(
    package_title: str,
    slides: list[ScormSlide],
    stopped_reason: str,
) -> ParsedScormPackage:
    blocks: list[str] = []
    clean_pkg_title = unicodedata.normalize("NFC", package_title).strip()
    if clean_pkg_title:
        blocks.append(f"## {clean_pkg_title}")
    for slide in slides:
        blocks.append(f"### Slide {slide.index}: {slide.title}\n\n{slide.markdown}")
    return ParsedScormPackage(
        title=clean_pkg_title,
        slides=slides,
        stopped_reason=stopped_reason,
        markdown="\n\n".join(blocks).strip(),
    )


def _locate_scorm_frame(page: Page) -> Frame:
    """Tim iframe noi dung SCORM; neu khong co iframe thi dung main_frame."""
    for sel in SCORM_IFRAME_SELECTORS:
        loc = page.locator(sel).first
        if loc.count() > 0:
            handle = loc.element_handle()
            if handle is not None:
                frame = handle.content_frame()
                if frame is not None:
                    return frame
    return page.main_frame


def _find_safe_next_button(target_frame: Frame, page: Page):
    """Tim nut Next/Tiep theo an toan trong iframe (hoac trang cha), TUYET DOI bo qua nut Start Attempt."""
    for scope in (target_frame, page):
        for sel in NEXT_BUTTON_SELECTORS:
            locator = scope.locator(sel)
            count = locator.count()
            for idx in range(count):
                btn = locator.nth(idx)
                try:
                    if not btn.is_visible() or btn.is_disabled():
                        continue
                    label = (btn.inner_text() or "").strip()
                    aria = (btn.get_attribute("aria-label") or "").strip()
                    href = (btn.get_attribute("href") or "").strip()
                    if is_forbidden_exam_click(f"{label} {aria} {href}"):
                        return "FORBIDDEN", None
                    return "OK", btn
                except Exception:
                    continue
    return "NONE", None


def parse_scorm_page_with_playwright(
    url: str,
    *,
    package_title: str = "Bài giảng SCORM",
    cookies: list[dict] | None = None,
    max_slides: int = 80,
    simhash_threshold: int = 3,
    wait_after_click_ms: int = 150,
    timeout_ms: int = 15000,
) -> ParsedScormPackage:
    """Mo bai giang SCORM (iframe) tren Playwright Chromium, duyet slide va dung an toan bang SimHash."""
    slides: list[ScormSlide] = []
    seen_hashes: list[int] = []
    stopped_reason = "completed"

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context()
            if cookies:
                context.add_cookies(cookies)
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            page.wait_for_timeout(150)

            for step in range(max_slides):
                frame = _locate_scorm_frame(page)
                raw_html = frame.content()
                parsed = parse_html_lesson(raw_html)
                md = normalize_unicode_nfc(parsed.markdown)

                if md:
                    fp = compute_simhash64(md)
                    if any(simhash_hamming_distance(fp, old) <= simhash_threshold for old in seen_hashes):
                        stopped_reason = "simhash_loop"
                        break
                    seen_hashes.append(fp)
                    slides.append(
                        ScormSlide(
                            index=len(slides) + 1,
                            title=parsed.title or f"Slide {len(slides) + 1}",
                            markdown=md,
                            simhash=fp,
                        )
                    )

                status, next_btn = _find_safe_next_button(frame, page)
                if status == "FORBIDDEN":
                    stopped_reason = "forbidden_exam_button"
                    break
                if status == "NONE" or next_btn is None:
                    stopped_reason = "no_next_button"
                    break

                next_btn.click()
                page.wait_for_timeout(wait_after_click_ms)
            else:
                stopped_reason = "max_slides"
        finally:
            browser.close()

    return _compose_scorm_result(package_title, slides, stopped_reason)
