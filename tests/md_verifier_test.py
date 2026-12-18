"""Kiem thu bo kiem chung Markdown Verifier (6 quy tac: Fence/LaTeX, TOC, Infographic, Action Checklist, Mermaid, Metrics/SHA-256)."""

from __future__ import annotations

import base64

from backend.exporter.md_compiler import (
    ActionChecklistItem,
    CompiledChapter,
    CompiledLessonSection,
    CourseMarkdownInput,
    InfographicEmbedSpec,
    compile_course_markdown,
)
from backend.exporter.md_verifier import verify_compiled_markdown


PNG_1X1_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def test_verifier_passes_all_6_rules_on_valid_compiled_markdown() -> None:
    inp = CourseMarkdownInput(
        course_title="Cấu trúc dữ liệu & Giải thuật",
        course_code="COMP1402",
        summary_engine="TEXTRANK_OFFLINE",
        infographic_embed_mode="relative_zip",
        action_items=[
            ActionChecklistItem(
                title="Thi cuối kỳ trắc nghiệm",
                action_type="danh_dau_bai_thi",
                vle_url="https://vle.hcmue.edu.vn/mod/quiz/view.php?id=55",
            ),
            ActionChecklistItem(
                title="Nộp đồ án môn học",
                action_type="danh_dau_nop_bai",
                vle_url="https://vle.hcmue.edu.vn/mod/assign/view.php?id=56",
            ),
        ],
        chapters=[
            CompiledChapter(
                title="Chương 1: Cây nhị phân",
                order_index=1,
                lessons=[
                    CompiledLessonSection(
                        title="Infographic Cây AVL",
                        resource_type="infographic",
                        infographic=InfographicEmbedSpec(
                            title="Cây AVL",
                            relative_zip_path="assets/infographics/avl.png",
                            image_bytes=PNG_1X1_BYTES,
                        ),
                        summary_markdown=(
                            "Độ cao cân bằng:\n\n$$\n|h_L - h_R| \\le 1\n$$\n\n"
                            "```python\ndef balance(node):\n    return node.hl - node.hr\n```"
                        ),
                    )
                ],
            )
        ],
    )
    compiled = compile_course_markdown(inp)

    report = verify_compiled_markdown(
        compiled.markdown,
        expected_infographics=["assets/infographics/avl.png"],
        existing_relative_paths={"assets/infographics/avl.png"},
        expected_action_titles=["Thi cuối kỳ trắc nghiệm", "Nộp đồ án môn học"],
        source_word_count=500,
        summarized_count=4,
        failed_count=1,
    )

    assert report.passed is True
    assert all(r.passed for r in report.rules.values())
    assert len(report.rules) == 6
    assert report.sha256 == compiled.sha256
    assert report.effective_coverage_pct == 80.0
    assert 0.0 < report.compression_ratio < 1.0
    assert report.to_dict()["passed"] is True


def test_verifier_catches_all_defects_across_rules() -> None:
    broken_md = """# Khóa học lỗi

## Mục lục

- [Chương 1](#chuong-1)
- [Mục không tồn tại](#muc-khong-ton-tai)

## Chương 1

![Infographic SVG độc](data:image/svg+xml;base64,PHN2Zy8+)
![Path traversal](../etc/passwd)

```mermaid
flowchart TD
    A[Nhãn (có ngoặc chưa bọc)] --> B["OK"]
```

$$
x^2 + y^2 = z^2

```python
def unclosed():
    pass
"""
    report = verify_compiled_markdown(
        broken_md,
        expected_infographics=["assets/infographics/missing.png"],
        expected_action_titles=["Bài kiểm tra giữa kỳ"],
        source_word_count=200,
        summarized_count=1,
        failed_count=0,
    )

    assert report.passed is False
    assert report.rules["fence_and_latex_balance"].passed is False
    assert report.rules["toc_anchor_integrity"].passed is False
    assert report.rules["infographic_embed_integrity"].passed is False
    assert report.rules["action_checklist_completeness"].passed is False
    assert report.rules["mermaid_syntax_validity"].passed is False
    assert report.rules["metrics_and_integrity"].passed is True
    assert len(report.errors) >= 6
