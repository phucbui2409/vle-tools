"""HTML lesson parser: DOM pruning (BeautifulSoup4 + Readability) -> clean Markdown."""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from bs4 import BeautifulSoup
from markdownify import markdownify as html_to_md
from readability import Document

_NOISE_TAGS = (
    "script",
    "style",
    "noscript",
    "nav",
    "header",
    "footer",
    "aside",
    "iframe",
    "form",
    "button",
)

_NOISE_CLASS_RE = re.compile(
    r"(?i)(navbar|sidebar|breadcrumb|footer|menu|cookie-banner|advert|social-share|pagination)"
)


@dataclass(frozen=True)
class ParsedHtmlLesson:
    title: str
    markdown: str
    word_count: int


def _prune_dom_noise(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup.find_all(_NOISE_TAGS):
        tag.decompose()
    for el in list(soup.find_all(True)):
        if getattr(el, "attrs", None) is None:
            continue
        classes = " ".join(el.get("class", []))
        el_id = str(el.get("id", ""))
        if _NOISE_CLASS_RE.search(classes) or _NOISE_CLASS_RE.search(el_id):
            el.decompose()
    return str(soup)


def parse_html_lesson(html: str, *, fallback_title: str = "") -> ParsedHtmlLesson:
    """Loc bo nhieu navbar/sidebar/footer/script va chuyen HTML bai giang sang Markdown sach."""
    if not html or not html.strip():
        return ParsedHtmlLesson(title=fallback_title, markdown="", word_count=0)

    pruned_html = _prune_dom_noise(html)
    doc = Document(pruned_html)
    extracted_title = (doc.short_title() or "").strip() or fallback_title
    summary_html = doc.summary(html_partial=True)

    # Kiem tra neu Readability cat qua manh (VD trang chi co bang/code ngan) thi dung body da loc
    summary_text = BeautifulSoup(summary_html, "lxml").get_text(" ", strip=True)
    pruned_text = BeautifulSoup(pruned_html, "lxml").get_text(" ", strip=True)
    chosen_html = (
        pruned_html if (len(summary_text) < 40 and len(pruned_text) > len(summary_text)) else summary_html
    )

    # Chuyen doi sang Markdown bao toan heading, bang, code block va lien ket
    raw_md = html_to_md(
        chosen_html,
        heading_style="ATX",
        bullets="-",
        code_language="",
        strip=["script", "style"],
    )

    # Chuan hoa Unicode NFC va gom dong trong thua
    normalized = unicodedata.normalize("NFC", raw_md)
    lines = [line.rstrip() for line in normalized.splitlines()]
    cleaned_md = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    word_count = len(cleaned_md.split()) if cleaned_md else 0

    return ParsedHtmlLesson(
        title=extracted_title,
        markdown=cleaned_md,
        word_count=word_count,
    )
