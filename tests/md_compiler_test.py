"""Kiem thu trinh bien dich Markdown Compiler: Frontmatter, Action Checklist, Mermaid, TOC, Infographic Embed & Coverage Report."""

from __future__ import annotations

import base64
from datetime import datetime, timezone

from backend.exporter.md_compiler import (
    ActionChecklistItem,
    CompiledChapter,
    CompiledLessonSection,
    CourseMarkdownInput,
    InfographicEmbedSpec,
    SkippedOrFailedItem,
    compile_course_markdown,
)


PNG_1X1_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _sample_course_input(embed_mode: str = "relative_zip") -> CourseMarkdownInput:
    return CourseMarkdownInput(
        course_title="Lý thuyết Đồ thị (COMP1401)",
        course_code="COMP1401",
        vle_url="https://vle.hcmue.edu.vn/courses/courses/101",
        semester="HK1 2026-2027",
        lecturer="TS. Nguyễn Văn A",
        summary_engine="HYBRID",
        style="on_thi_chi_tiet",
        infographic_embed_mode=embed_mode,
        overview_markdown="- Hệ thống hóa đồ thị, đường đi ngắn nhất và cây khung nhỏ nhất.",
        mermaid_map='flowchart TD\n    C1[Chương 1 (Cơ bản)] --> C2[Chương 2: Dijkstra]',
        action_items=[
            ActionChecklistItem(
                title="Bài kiểm tra giữa kỳ (Trắc nghiệm 45 phút)",
                action_type="danh_dau_bai_thi",
                vle_url="https://vle.hcmue.edu.vn/mod/quiz/view.php?id=901",
                chapter_title="Chương 2: Đường đi ngắn nhất",
                deadline_text="20/12/2026 23:59",
            ),
            ActionChecklistItem(
                title="Nộp bài tập thực hành Lab 02",
                action_type="danh_dau_nop_bai",
                vle_url="https://vle.hcmue.edu.vn/mod/assign/view.php?id=902",
                chapter_title="Chương 2: Đường đi ngắn nhất",
                deadline_text="25/12/2026 23:59",
            ),
        ],
        chapters=[
            CompiledChapter(
                title="Chương 1: Khái niệm cơ bản",
                order_index=1,
                lessons=[
                    CompiledLessonSection(
                        title="Infographic quy trình duyệt BFS & DFS",
                        resource_type="infographic",
                        vle_url="https://vle.hcmue.edu.vn/mod/resource/view.php?id=201",
                        infographic=InfographicEmbedSpec(
                            title="Quy trình duyệt BFS & DFS",
                            relative_zip_path="assets/infographics/tn_201.png",
                            mime_type="image/png",
                            width=800,
                            height=2400,
                            resource_id=201,
                            image_bytes=PNG_1X1_BYTES,
                        ),
                        summary_markdown="- BFS dùng hàng đợi Queue duyệt theo chiều rộng.\n- DFS dùng ngăn xếp Stack duyệt theo chiều sâu.",
                    ),
                ],
            ),
            CompiledChapter(
                title="Chương 2: Đường đi ngắn nhất",
                order_index=2,
                summary_markdown="- Thuật toán Dijkstra hoạt động với cạnh có trọng số không âm.",
            ),
        ],
        glossary_terms=[
            ("Đồ thị liên thông", "Đồ thị vô hướng mà mọi cặp đỉnh đều có đường đi nối với nhau."),
            ("Min-Heap", "Cấu trúc hàng đợi ưu tiên hỗ trợ lấy đỉnh khoảng cách nhỏ nhất trong O(log V)."),
        ],
        skipped_items=[
            SkippedOrFailedItem(
                title="Lời nói đầu & Đề cương môn học",
                chapter_title="Mở đầu",
                status="bo_qua",
                reason="Lời nói đầu / Giới thiệu (nhóm SKIP)",
            ),
            SkippedOrFailedItem(
                title="Khảo sát ý kiến sinh viên cuối khóa",
                chapter_title="Tổng kết",
                status="bo_qua",
                reason="Khảo sát HTML (nhóm SKIP)",
            ),
        ],
        generated_at=datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc),
    )


def test_compile_markdown_relative_zip_checklist_top_and_infographic_above_summary() -> None:
    artifact = compile_course_markdown(_sample_course_input("relative_zip"))
    md = artifact.markdown

    # 1) YAML Frontmatter dung cau truc
    assert md.startswith("---\n")
    assert 'title: "Lý thuyết Đồ thị (COMP1401)"' in md
    assert 'infographic_embed_mode: "relative_zip"' in md
    assert "total_action_items: 2" in md
    assert "total_skipped_items: 2" in md

    # 2) Action Checklist (Ky thi 📝 + Nop bai 📤) nam o dau tep, TRUOC chi tiet chuong
    pos_checklist = md.index("## Danh sách việc cần làm (Action Checklist)")
    pos_ch1 = md.index("## Chương 1: Khái niệm cơ bản")
    assert pos_checklist < pos_ch1
    assert "- [ ] 📝 **[Kỳ thi / Trắc nghiệm] Bài kiểm tra giữa kỳ" in md
    assert "- [ ] 📤 **[Bài tập / Nộp bài] Nộp bài tập thực hành Lab 02**" in md
    assert "không bao giờ" in md

    # 3) Anh goc Infographic phai duoc dan NGAY PHIA TREN phan tom tat cua bai hoc do
    img_syntax = "![Infographic gốc: Quy trình duyệt BFS & DFS](assets/infographics/tn_201.png)"
    assert img_syntax in md
    assert md.index(img_syntax) < md.index("- BFS dùng hàng đợi Queue")

    # 4) Mermaid duoc boc nhan ngoac kep an toan, co TOC, Glossary va Coverage Report
    assert 'C1["Chương 1 (Cơ bản)"]' in md
    assert "## Mục lục" in md
    assert "## Bảng thuật ngữ cốt lõi" in md
    assert "## Báo cáo độ phủ học liệu" in md
    assert "Lời nói đầu & Đề cương môn học" in md
    assert len(artifact.sha256) == 64
    assert artifact.embedded_infographic_paths == ["assets/infographics/tn_201.png"]


def test_compile_markdown_base64_inline_and_api_preview_modes() -> None:
    b64_art = compile_course_markdown(_sample_course_input("base64_inline"))
    assert "](data:image/png;base64,iVBORw0KGgo" in b64_art.markdown
    assert b64_art.embedded_infographic_paths[0].startswith("data:image/png;base64,")

    api_art = compile_course_markdown(_sample_course_input("api_preview"))
    assert "](/api/v1/assets/201)" in api_art.markdown
    assert api_art.embedded_infographic_paths == ["/api/v1/assets/201"]
