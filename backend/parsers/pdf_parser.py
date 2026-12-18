"""PDF parser supporting PyMuPDF + pdfplumber (standard) and optional Docling academic engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
import unicodedata

import fitz  # PyMuPDF
import pdfplumber

from backend.parsers.office_parser import _rows_to_markdown_table


@dataclass(frozen=True)
class ParsedPdfPage:
    page_number: int
    text: str
    tables_markdown: list[str]
    char_count: int
    used_ocr: bool = False


@dataclass(frozen=True)
class ParsedPdfDocument:
    engine_used: str
    markdown: str
    page_count: int
    toc: list[tuple[int, str, int]] = field(default_factory=list)
    pages: list[ParsedPdfPage] = field(default_factory=list)
    ocr_page_numbers: list[int] = field(default_factory=list)
    word_count: int = 0


def _try_parse_with_docling(path: Path) -> str | None:
    """Thu dung IBM Docling (neu da cai dat trong moi truong full-academic)."""
    try:
        from docling.document_converter import DocumentConverter  # type: ignore
    except ImportError:
        return None
    converter = DocumentConverter()
    result = converter.convert(str(path))
    return result.document.export_to_markdown()


def parse_pdf_file(
    path: Path,
    *,
    pdf_engine: str = "pymupdf",
    enable_ocr: bool = False,
    ocr_char_threshold: int = 30,
    ocr_page_fn: Callable[[fitz.Page], str] | None = None,
) -> ParsedPdfDocument:
    """Trich xuat PDF thanh Markdown sach giu muc luc (outline) va bang bieu.

    - ``pdf_engine="docling"``: thu dung Docling; neu chua cai dat thi tu dong fallback sang PyMuPDF + pdfplumber.
    - ``enable_ocr=True``: voi trang co mat do ky tu < ``ocr_char_threshold`` (dau hieu PDF scan), goi ``ocr_page_fn``.
    """
    normalized_engine = (pdf_engine or "pymupdf").strip().lower()
    if normalized_engine not in {"pymupdf", "docling"}:
        raise ValueError(f"pdf_engine khong hop le: {pdf_engine!r}")

    if normalized_engine == "docling":
        docling_md = _try_parse_with_docling(path)
        if docling_md is not None:
            clean_md = unicodedata.normalize("NFC", docling_md).strip()
            with fitz.open(str(path)) as doc:
                p_count = len(doc)
                toc_items = [(int(lvl), str(t).strip(), int(pg)) for lvl, t, pg in doc.get_toc()]
            return ParsedPdfDocument(
                engine_used="docling",
                markdown=clean_md,
                page_count=p_count,
                toc=toc_items,
                word_count=len(clean_md.split()) if clean_md else 0,
            )

    pages_out: list[ParsedPdfPage] = []
    ocr_pages: list[int] = []
    toc_items: list[tuple[int, str, int]] = []
    toc_by_page: dict[int, list[tuple[int, str]]] = {}

    with fitz.open(str(path)) as fitz_doc, pdfplumber.open(str(path)) as plumber_doc:
        for lvl, title, page_num in fitz_doc.get_toc():
            cleaned_title = unicodedata.normalize("NFC", str(title)).strip()
            if cleaned_title:
                toc_items.append((int(lvl), cleaned_title, int(page_num)))
                toc_by_page.setdefault(int(page_num), []).append((int(lvl), cleaned_title))

        for idx in range(len(fitz_doc)):
            page_no = idx + 1
            fitz_page = fitz_doc[idx]
            raw_text = unicodedata.normalize("NFC", fitz_page.get_text("text") or "").strip()
            used_ocr = False

            if enable_ocr and len(raw_text) < ocr_char_threshold and ocr_page_fn is not None:
                ocr_text = unicodedata.normalize("NFC", ocr_page_fn(fitz_page) or "").strip()
                if len(ocr_text) > len(raw_text):
                    raw_text = ocr_text
                    used_ocr = True
                    ocr_pages.append(page_no)

            tables_md: list[str] = []
            if idx < len(plumber_doc.pages):
                for raw_tbl in plumber_doc.pages[idx].extract_tables() or []:
                    norm_rows = [
                        ["" if cell is None else str(cell).strip() for cell in row]
                        for row in raw_tbl
                        if row
                    ]
                    md_tbl = _rows_to_markdown_table(norm_rows)
                    if md_tbl:
                        tables_md.append(md_tbl)

            pages_out.append(
                ParsedPdfPage(
                    page_number=page_no,
                    text=raw_text,
                    tables_markdown=tables_md,
                    char_count=len(raw_text),
                    used_ocr=used_ocr,
                )
            )

    blocks: list[str] = []
    for p in pages_out:
        page_parts: list[str] = []
        for lvl, title in toc_by_page.get(p.page_number, []):
            hashes = "#" * min(max(lvl + 1, 2), 6)
            page_parts.append(f"{hashes} {title}")
        if p.text:
            page_parts.append(p.text)
        page_parts.extend(p.tables_markdown)
        if page_parts:
            tag = " *(OCR)*" if p.used_ocr else ""
            blocks.append(f"<!-- Page {p.page_number}{tag} -->\n" + "\n\n".join(page_parts))

    full_md = "\n\n".join(blocks).strip()
    return ParsedPdfDocument(
        engine_used="pymupdf",
        markdown=full_md,
        page_count=len(pages_out),
        toc=toc_items,
        pages=pages_out,
        ocr_page_numbers=ocr_pages,
        word_count=len(full_md.split()) if full_md else 0,
    )
