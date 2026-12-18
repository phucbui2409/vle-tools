"""PDF parser supporting PyMuPDF + pdfplumber, optional Docling and Vietnamese OCR fallback."""

from __future__ import annotations

from dataclasses import dataclass, field
import io
from pathlib import Path
from typing import Callable
import unicodedata

import cv2
import fitz  # PyMuPDF
import numpy as np
import pdfplumber
from PIL import Image
import pytesseract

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


def preprocess_image_for_ocr(image: Image.Image) -> Image.Image:
    """Tien xu ly anh (grayscale + khu nhieu nhe + nguong Otsu) giup OCR tieng Viet chinh xac hon."""
    rgb = np.array(image.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    # Neu anh qua nho thi phong to nhe de Tesseract doc ro dau tieng Viet
    h, w = gray.shape
    if w < 1000:
        scale = 1000.0 / max(w, 1)
        gray = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)
    _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return Image.fromarray(thresh)


def ocr_image_vietnamese(
    image: Image.Image,
    *,
    ocr_engine: str = "tesseract",
    lang: str = "vie+eng",
) -> str:
    """Nhan dang chu tieng Viet/Anh tu anh (uu tien PaddleOCR neu duoc cai va chon, mac dinh Tesseract)."""
    if ocr_engine == "paddleocr":
        try:
            from paddleocr import PaddleOCR  # type: ignore

            ocr = PaddleOCR(use_angle_cls=True, lang="vi", show_log=False)
            res = ocr.ocr(np.array(image.convert("RGB")), cls=True)
            lines = [line[1][0] for page in (res or []) for line in (page or []) if line and len(line) > 1]
            if lines:
                return unicodedata.normalize("NFC", "\n".join(lines)).strip()
        except ImportError:
            pass

    processed = preprocess_image_for_ocr(image)
    raw = pytesseract.image_to_string(processed, lang=lang, config="--psm 6")
    return unicodedata.normalize("NFC", raw or "").strip()


def ocr_fitz_page(
    fitz_page: fitz.Page,
    *,
    dpi: int = 300,
    ocr_engine: str = "tesseract",
    lang: str = "vie+eng",
) -> str:
    """Render 1 trang PDF scan o 300 DPI va chay OCR tieng Viet/Anh."""
    pix = fitz_page.get_pixmap(dpi=dpi, alpha=False)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    return ocr_image_vietnamese(img, ocr_engine=ocr_engine, lang=lang)


def parse_pdf_file(
    path: Path,
    *,
    pdf_engine: str = "pymupdf",
    enable_ocr: bool = True,
    ocr_engine: str = "tesseract",
    ocr_char_threshold: int = 30,
    ocr_page_fn: Callable[[fitz.Page], str] | None = None,
) -> ParsedPdfDocument:
    """Trich xuat PDF thanh Markdown sach giu muc luc (outline), bang bieu va OCR fallback cho trang scan."""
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

    active_ocr_fn = ocr_page_fn or (lambda pg: ocr_fitz_page(pg, ocr_engine=ocr_engine))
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

            if enable_ocr and len(raw_text) < ocr_char_threshold:
                ocr_text = unicodedata.normalize("NFC", active_ocr_fn(fitz_page) or "").strip()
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
