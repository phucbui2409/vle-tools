"""Kiem thu Office parsers (.docx, .pptx kem Speaker Notes, .xlsx)."""

from pathlib import Path
from docx import Document as DocxDocument
import openpyxl
from pptx import Presentation
import pytest

from backend.parsers.office_parser import (
    parse_docx_file,
    parse_office_file,
    parse_pptx_file,
    parse_xlsx_file,
)


def test_parse_docx_preserves_headings_paragraphs_and_tables(tmp_path: Path) -> None:
    docx_path = tmp_path / "sample.docx"
    doc = DocxDocument()
    doc.add_heading("Chương 2: Cấu trúc dữ liệu cây", level=1)
    doc.add_paragraph("Cây nhị phân tìm kiếm (BST) cho phép tìm kiếm trung bình O(log n).")
    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Thao tác"
    tbl.cell(0, 1).text = "Độ phức tạp"
    tbl.cell(1, 0).text = "Tìm kiếm"
    tbl.cell(1, 1).text = "O(log n)"
    doc.save(str(docx_path))

    res = parse_docx_file(docx_path)
    assert res.kind == "docx"
    assert "# Chương 2: Cấu trúc dữ liệu cây" in res.markdown
    assert "| Thao tác | Độ phức tạp |" in res.markdown
    assert "| Tìm kiếm | O(log n) |" in res.markdown
    assert res.word_count > 15


def test_parse_pptx_extracts_slides_tables_and_speaker_notes(tmp_path: Path) -> None:
    pptx_path = tmp_path / "sample.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Thuật toán DSatur"
    body = slide.placeholders[1].text_frame
    body.text = "Ưu tiên đỉnh có độ bão hòa màu lớn nhất"
    p2 = body.add_paragraph()
    p2.text = "Độ phức tạp O(|V|^2)"
    p2.level = 1
    slide.notes_slide.notes_text_frame.text = "Chú ý phần này rất hay ra thi cuối kỳ!"
    prs.save(str(pptx_path))

    res = parse_pptx_file(pptx_path)
    assert res.kind == "pptx"
    assert res.section_count == 1
    assert "### Slide 1: Thuật toán DSatur" in res.markdown
    assert "- Ưu tiên đỉnh có độ bão hòa màu lớn nhất" in res.markdown
    assert "  - Độ phức tạp O(|V|^2)" in res.markdown
    assert "Speaker Notes" in res.markdown
    assert "Chú ý phần này rất hay ra thi cuối kỳ!" in res.markdown


def test_parse_xlsx_and_router(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "sample.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "LichTrinh"
    ws.append(["Tuần", "Chủ đề"])
    ws.append(["Tuần 1", "Giới thiệu HTTP"])
    wb.save(str(xlsx_path))

    res = parse_office_file(xlsx_path)
    assert res.kind == "xlsx"
    assert "### Sheet: LichTrinh" in res.markdown
    assert "| Tuần 1 | Giới thiệu HTTP |" in res.markdown

    with pytest.raises(ValueError):
        parse_office_file(tmp_path / "unsupported.odt")
