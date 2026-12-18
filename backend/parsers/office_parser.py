"""Office document parsers (.docx, .pptx with Speaker Notes, .xlsx) -> structured Markdown."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import unicodedata

from docx import Document as DocxDocument
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
import openpyxl
from pptx import Presentation


@dataclass(frozen=True)
class ParsedOfficeDocument:
    kind: str  # "docx" | "pptx" | "xlsx"
    markdown: str
    section_count: int
    word_count: int


def _escape_md_cell(value: object) -> str:
    text = "" if value is None else str(value)
    text = unicodedata.normalize("NFC", text).replace("\r\n", " ").replace("\n", " ").strip()
    return text.replace("|", "\\|")


def _rows_to_markdown_table(rows: list[list[str]]) -> str:
    cleaned_rows = [r for r in rows if any(cell.strip() for cell in r)]
    if not cleaned_rows:
        return ""
    col_count = max(len(r) for r in cleaned_rows)
    padded = [r + [""] * (col_count - len(r)) for r in cleaned_rows]
    header = "| " + " | ".join(_escape_md_cell(c) for c in padded[0]) + " |"
    sep = "| " + " | ".join("---" for _ in range(col_count)) + " |"
    body = [
        "| " + " | ".join(_escape_md_cell(c) for c in row) + " |"
        for row in padded[1:]
    ]
    return "\n".join([header, sep, *body])


def parse_docx_file(path: Path) -> ParsedOfficeDocument:
    """Trich xuat Word (.docx) giu dung thu tu heading, doan van va bang bieu."""
    doc = DocxDocument(str(path))
    blocks: list[str] = []
    heading_count = 0

    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            para = Paragraph(child, doc)
            text = unicodedata.normalize("NFC", para.text or "").strip()
            if not text:
                continue
            style_name = (para.style.name or "").lower() if para.style else ""
            if style_name.startswith("heading"):
                level_digits = "".join(ch for ch in style_name if ch.isdigit())
                level = min(max(int(level_digits) if level_digits else 2, 1), 6)
                blocks.append(f"{'#' * level} {text}")
                heading_count += 1
            elif style_name == "title":
                blocks.append(f"# {text}")
                heading_count += 1
            elif "list" in style_name:
                blocks.append(f"- {text}")
            else:
                blocks.append(text)
        elif isinstance(child, CT_Tbl):
            tbl = Table(child, doc)
            rows = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
            md_tbl = _rows_to_markdown_table(rows)
            if md_tbl:
                blocks.append(md_tbl)

    md = "\n\n".join(blocks).strip()
    return ParsedOfficeDocument(
        kind="docx",
        markdown=md,
        section_count=max(heading_count, 1 if md else 0),
        word_count=len(md.split()) if md else 0,
    )


def parse_pptx_file(path: Path) -> ParsedOfficeDocument:
    """Trich xuat PowerPoint (.pptx) theo tung slide: tieu de, bullet, bang va Speaker Notes."""
    prs = Presentation(str(path))
    slide_blocks: list[str] = []

    for idx, slide in enumerate(prs.slides, start=1):
        title_text = ""
        if slide.shapes.title and slide.shapes.title.text:
            title_text = unicodedata.normalize("NFC", slide.shapes.title.text).strip()
        heading = f"### Slide {idx}: {title_text}" if title_text else f"### Slide {idx}"
        parts: list[str] = [heading]

        for shape in slide.shapes:
            if shape == slide.shapes.title:
                continue
            if shape.has_text_frame:
                lines: list[str] = []
                for p in shape.text_frame.paragraphs:
                    txt = unicodedata.normalize("NFC", p.text or "").strip()
                    if not txt:
                        continue
                    indent = "  " * min(p.level or 0, 3)
                    lines.append(f"{indent}- {txt}")
                if lines:
                    parts.append("\n".join(lines))
            if shape.has_table:
                tbl = shape.table
                rows = [
                    [cell.text.strip() for cell in row.cells]
                    for row in tbl.rows
                ]
                md_tbl = _rows_to_markdown_table(rows)
                if md_tbl:
                    parts.append(md_tbl)

        # Trich Speaker Notes cua giang vien (thuong chua kien thuc giai thich quan trong)
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = unicodedata.normalize(
                "NFC", slide.notes_slide.notes_text_frame.text or ""
            ).strip()
            if notes:
                parts.append(f"> **Ghi chú giảng viên (Speaker Notes):** {notes}")

        slide_blocks.append("\n\n".join(parts))

    md = "\n\n".join(slide_blocks).strip()
    return ParsedOfficeDocument(
        kind="pptx",
        markdown=md,
        section_count=len(prs.slides),
        word_count=len(md.split()) if md else 0,
    )


def parse_xlsx_file(path: Path, *, max_rows_per_sheet: int = 200) -> ParsedOfficeDocument:
    """Trich xuat Excel (.xlsx) theo tung sheet thanh bang Markdown."""
    wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    sheet_blocks: list[str] = []
    try:
        for name in wb.sheetnames:
            ws = wb[name]
            rows: list[list[str]] = []
            for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                if r_idx >= max_rows_per_sheet:
                    break
                rows.append(["" if v is None else str(v) for v in row])
            md_tbl = _rows_to_markdown_table(rows)
            if md_tbl:
                sheet_blocks.append(f"### Sheet: {name}\n\n{md_tbl}")
    finally:
        wb.close()

    md = "\n\n".join(sheet_blocks).strip()
    return ParsedOfficeDocument(
        kind="xlsx",
        markdown=md,
        section_count=len(sheet_blocks),
        word_count=len(md.split()) if md else 0,
    )


def parse_office_file(path: Path) -> ParsedOfficeDocument:
    """Bo dinh tuyen chung theo duoi tep (.docx / .pptx / .xlsx)."""
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return parse_docx_file(path)
    if suffix == ".pptx":
        return parse_pptx_file(path)
    if suffix == ".xlsx":
        return parse_xlsx_file(path)
    raise ValueError(f"Dinh dang Office khong duoc ho tro: {suffix}")
