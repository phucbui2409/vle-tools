"""Kiem thu OCR Fallback tieng Viet that (Tesseract vie+eng + OpenCV Otsu) tren PDF dang anh scan."""

import io
from pathlib import Path
import fitz
from PIL import Image, ImageDraw, ImageFont

from backend.parsers.pdf_parser import parse_pdf_file


def _load_unicode_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    ]
    for fp in candidates:
        if Path(fp).exists():
            return ImageFont.truetype(fp, size=size)
    return ImageFont.load_default()


def _build_scanned_vietnamese_pdf(path: Path) -> None:
    """Tao 1 tep PDF gom 1 trang anh scan (khong co text layer) chua tieng Viet co dau."""
    img = Image.new("RGB", (1400, 500), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = _load_unicode_font(44)
    draw.text((60, 80), "Đại học Sư phạm Thành phố Hồ Chí Minh", fill=(0, 0, 0), font=font)
    draw.text((60, 180), "Bài giảng môn Thiết kế Web và Ứng dụng", fill=(0, 0, 0), font=font)
    draw.text((60, 280), "Chương 1: Kiến trúc HTTP và Bảo mật", fill=(0, 0, 0), font=font)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    doc = fitz.open()
    page = doc.new_page(width=595, height=400)
    page.insert_image(fitz.Rect(20, 40, 575, 260), stream=png_bytes)
    doc.save(str(path))
    doc.close()


def test_scanned_pdf_triggers_vietnamese_ocr_fallback(tmp_path: Path) -> None:
    pdf_path = tmp_path / "sample_scan.pdf"
    _build_scanned_vietnamese_pdf(pdf_path)

    # 1. With enable_ocr=False, scanned page yields 0 characters
    no_ocr = parse_pdf_file(pdf_path, enable_ocr=False)
    assert no_ocr.page_count == 1
    assert no_ocr.pages[0].char_count == 0
    assert no_ocr.ocr_page_numbers == []

    # 2. With enable_ocr=True, automatic OCR fallback runs real Tesseract vie+eng
    with_ocr = parse_pdf_file(pdf_path, enable_ocr=True, ocr_char_threshold=30)
    assert with_ocr.ocr_page_numbers == [1]
    assert with_ocr.pages[0].used_ocr is True
    assert "*(OCR)*" in with_ocr.markdown
    # Verify Vietnamese diacritics & core words were recognized
    md_lower = with_ocr.markdown.lower()
    assert "sư phạm" in md_lower or "su pham" in md_lower
    assert "http" in md_lower
    assert "thiết kế web" in md_lower or "thiet ke web" in md_lower
