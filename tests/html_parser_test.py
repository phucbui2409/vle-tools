"""Kiem thu HTML lesson parser (Readability + BeautifulSoup4 + Markdownify)."""

from pathlib import Path

from backend.parsers.html_parser import parse_html_lesson

FIXTURES_DIR = Path("/app/tests/fixtures")


def test_parse_html_lesson_prunes_noise_and_preserves_structure() -> None:
    html = (FIXTURES_DIR / "lesson.html").read_text(encoding="utf-8")
    result = parse_html_lesson(html)

    assert "HTTP" in result.title
    assert result.word_count > 30

    # Da loai bo navbar, sidebar, footer, script
    assert "Menu điều hướng trái" not in result.markdown
    assert "hotrovle@hcmue.edu.vn" not in result.markdown
    assert "xss_should_be_removed" not in result.markdown

    # Bao toan heading, bang, code block va lien ket
    assert "Kiến trúc giao thức HTTP/1.1 và HTTP/2" in result.markdown
    assert "| Nhóm mã | Ý nghĩa | Ví dụ |" in result.markdown
    assert "401 Unauthorized" in result.markdown
    assert "GET /api/v1/courses HTTP/1.1" in result.markdown
    assert "[Tài liệu tham khảo HTTP](https://vle.hcmue.edu.vn/courses/10421/refs/http)" in result.markdown


def test_parse_empty_html_returns_empty_result() -> None:
    res = parse_html_lesson("   ", fallback_title="Empty")
    assert res.title == "Empty"
    assert res.markdown == ""
    assert res.word_count == 0
