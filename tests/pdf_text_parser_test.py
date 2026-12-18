"""Kiem thu PDF parser (PyMuPDF + pdfplumber bang bieu, outline TOC va giao dien Docling)."""

from pathlib import Path
import fitz
import pytest

from backend.parsers import pdf_parser
from backend.parsers.pdf_parser import parse_pdf_file


def _build_sample_text_pdf(path: Path) -> None:
    doc = fitz.open()
    # Page 1: Heading + body + bordered table
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((50, 70), "Chuong 1: Giao thuc HTTP", fontsize=16)
    p1.insert_text(
        (50, 105),
        "HTTP la giao thuc phi trang thai phuc vu truyen tai sieu van ban tren Web.",
        fontsize=11,
    )

    # Draw a 2x2 bordered table so pdfplumber extracts it cleanly
    x0, y0, col_w, row_h = 50, 150, 180, 30
    shape = p1.new_shape()
    for r in range(3):
        shape.draw_line((x0, y0 + r * row_h), (x0 + 2 * col_w, y0 + r * row_h))
    for c in range(3):
        shape.draw_line((x0 + c * col_w, y0), (x0 + c * col_w, y0 + 2 * row_h))
    shape.finish(color=(0, 0, 0), width=1)
    shape.commit()

    p1.insert_text((x0 + 10, y0 + 20), "Method", fontsize=11)
    p1.insert_text((x0 + col_w + 10, y0 + 20), "Purpose", fontsize=11)
    p1.insert_text((x0 + 10, y0 + row_h + 20), "GET", fontsize=11)
    p1.insert_text((x0 + col_w + 10, y0 + row_h + 20), "Read Resource", fontsize=11)

    # Page 2: Second section
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((50, 70), "Chuong 2: Bao mat TLS/HTTPS", fontsize=16)
    p2.insert_text((50, 105), "TLS ma hoa du lieu tren duong truyen chong nghe len.", fontsize=11)

    doc.set_toc([[1, "Chuong 1: Giao thuc HTTP", 1], [1, "Chuong 2: Bao mat TLS/HTTPS", 2]])
    doc.save(str(path))
    doc.close()


def test_parse_pdf_pymupdf_and_pdfplumber_tables_and_toc(tmp_path: Path) -> None:
    pdf_path = tmp_path / "sample_text.pdf"
    _build_sample_text_pdf(pdf_path)

    res = parse_pdf_file(pdf_path, pdf_engine="pymupdf")
    assert res.engine_used == "pymupdf"
    assert res.page_count == 2
    assert len(res.toc) == 2
    assert "## Chuong 1: Giao thuc HTTP" in res.markdown
    assert "## Chuong 2: Bao mat TLS/HTTPS" in res.markdown
    assert "| Method | Purpose |" in res.markdown
    assert "| GET | Read Resource |" in res.markdown
    assert res.word_count > 20


def test_parse_pdf_docling_interface_and_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_path = tmp_path / "sample_docling.pdf"
    _build_sample_text_pdf(pdf_path)

    # 1. Mock docling available -> returns docling markdown
    monkeypatch.setattr(
        pdf_parser, "_try_parse_with_docling", lambda p: "# Academic PDF\n\n$$E = mc^2$$"
    )
    res_doc = parse_pdf_file(pdf_path, pdf_engine="docling")
    assert res_doc.engine_used == "docling"
    assert "$$E = mc^2$$" in res_doc.markdown

    # 2. Mock docling not installed -> graceful fallback to pymupdf
    monkeypatch.setattr(pdf_parser, "_try_parse_with_docling", lambda p: None)
    res_fb = parse_pdf_file(pdf_path, pdf_engine="docling")
    assert res_fb.engine_used == "pymupdf"
    assert res_fb.page_count == 2

    with pytest.raises(ValueError):
        parse_pdf_file(pdf_path, pdf_engine="invalid_engine")
