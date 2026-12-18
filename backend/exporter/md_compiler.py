"""Trinh bien dich Markdown (Markdown Compiler) cho VLE-Tool: YAML Frontmatter, Action Checklist, Mermaid Map, TOC, Infographic Embed & Coverage Report."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import mimetypes
from pathlib import Path
import re
import unicodedata


VALID_EMBED_MODES: frozenset[str] = frozenset({"relative_zip", "base64_inline", "api_preview"})


@dataclass(frozen=True)
class ActionChecklistItem:
    title: str
    action_type: str  # "danh_dau_bai_thi" | "danh_dau_nop_bai" | "danh_dau_thao_luan"
    vle_url: str
    chapter_title: str = ""
    deadline_text: str | None = None
    resource_id: int | None = None


@dataclass(frozen=True)
class InfographicEmbedSpec:
    title: str
    relative_zip_path: str  # vd: "assets/infographics/tn_12.png"
    mime_type: str = "image/png"
    width: int | None = None
    height: int | None = None
    resource_id: int | None = None
    local_file_path: Path | None = None
    image_bytes: bytes | None = None


@dataclass(frozen=True)
class CompiledLessonSection:
    title: str
    resource_type: str
    summary_markdown: str
    vle_url: str = ""
    infographic: InfographicEmbedSpec | None = None


@dataclass(frozen=True)
class CompiledChapter:
    title: str
    order_index: int
    summary_markdown: str = ""
    lessons: list[CompiledLessonSection] = field(default_factory=list)


@dataclass(frozen=True)
class SkippedOrFailedItem:
    title: str
    chapter_title: str
    status: str  # "bo_qua" | "loi"
    reason: str
    vle_url: str = ""


@dataclass(frozen=True)
class CourseMarkdownInput:
    course_title: str
    course_code: str = ""
    vle_url: str = ""
    semester: str = ""
    lecturer: str = ""
    summary_engine: str = "TEXTRANK_OFFLINE"
    style: str = "on_thi_chi_tiet"
    infographic_embed_mode: str = "relative_zip"
    overview_markdown: str = ""
    mermaid_map: str = ""
    action_items: list[ActionChecklistItem] = field(default_factory=list)
    chapters: list[CompiledChapter] = field(default_factory=list)
    glossary_terms: list[tuple[str, str]] = field(default_factory=list)
    skipped_items: list[SkippedOrFailedItem] = field(default_factory=list)
    failed_items: list[SkippedOrFailedItem] = field(default_factory=list)
    source_word_count: int = 0
    generated_at: datetime | None = None


@dataclass(frozen=True)
class CompiledMarkdownArtifact:
    markdown: str
    sha256: str
    word_count: int
    embedded_infographic_paths: list[str] = field(default_factory=list)
    toc_anchors: list[tuple[str, str]] = field(default_factory=list)


def slugify_markdown_anchor(heading_text: str) -> str:
    """Tao anchor slug tuong thich GitHub/Obsidian/Marked cho tieu de co dau tieng Viet."""
    clean = unicodedata.normalize("NFC", heading_text or "").strip().lower()
    # Loai bo dinh dang inline markdown (**bold**, `code`, [link](url))
    clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", clean)
    clean = re.sub(r"[`*_~]", "", clean)
    # Giu lai chu cai Unicode, chu so, khoang trang va dau gach ngang
    clean = re.sub(r"[^\w\s-]", "", clean, flags=re.UNICODE)
    clean = re.sub(r"\s+", "-", clean.strip())
    clean = re.sub(r"-{2,}", "-", clean)
    return clean or "section"


def _yaml_quote(value: str) -> str:
    escaped = (value or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").strip()
    return f'"{escaped}"'


def _sanitize_mermaid_block(mermaid_code: str, chapters: list[CompiledChapter]) -> str:
    """Chuan hoa so do Mermaid, bao dam cac nhan dac biet duoc boc ngoac kep an toan."""
    code = unicodedata.normalize("NFC", mermaid_code or "").strip()
    if code.startswith("```"):
        code = re.sub(r"^```(?:mermaid)?\s*\n?", "", code, flags=re.IGNORECASE)
        code = re.sub(r"\n?```\s*$", "", code).strip()

    if not code:
        lines = ["flowchart TD", '    COURSE["Tổng quan khóa học"]']
        for idx, ch in enumerate(chapters[:15], start=1):
            label = ch.title.replace('"', "'").replace("\n", " ").strip()
            lines.append(f'    CH{idx}["{label}"]')
            lines.append(f"    COURSE --> CH{idx}")
        return "\n".join(lines)

    # Bao ve nhan trong ngoac vuong chua ngoac don/ky tu dac biet ma chua co ngoac kep
    fixed_lines: list[str] = []
    for ln in code.splitlines():
        fixed = re.sub(
            r'(\b[A-Za-z0-9_]+)\[([^"\[\]]+)\]',
            lambda m: f'{m.group(1)}["{m.group(2).strip()}"]',
            ln,
        )
        fixed_lines.append(fixed)
    return "\n".join(fixed_lines)


def _render_infographic_embed(
    spec: InfographicEmbedSpec,
    embed_mode: str,
) -> tuple[str, str]:
    """Ket xuat cu phap Markdown dan anh Infographic goc nguyen ven theo che do da chon."""
    alt_text = f"Infographic gốc: {spec.title}".replace("]", "").replace("[", "")
    caption_dims = f" ({spec.width}×{spec.height}px)" if spec.width and spec.height else ""

    if embed_mode == "base64_inline":
        raw_bytes = spec.image_bytes
        if raw_bytes is None and spec.local_file_path and spec.local_file_path.exists():
            raw_bytes = spec.local_file_path.read_bytes()
        if not raw_bytes:
            raise ValueError(
                f"Khong tim thay du lieu anh goc de nhung base64_inline cho '{spec.title}'."
            )
        mime = spec.mime_type or mimetypes.guess_type(spec.relative_zip_path)[0] or "image/png"
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        target = f"data:{mime};base64,{b64}"
    elif embed_mode == "api_preview":
        if spec.resource_id is None:
            target = spec.relative_zip_path
        else:
            target = f"/api/v1/assets/{spec.resource_id}"
    else:  # relative_zip (mac dinh)
        target = spec.relative_zip_path.replace("\\", "/")

    block = (
        f"![{alt_text}]({target})\n"
        f"*Ảnh Infographic gốc được giữ nguyên vẹn{caption_dims}*"
    )
    return block, target


def _action_badge(action_type: str) -> tuple[str, str]:
    if action_type == "danh_dau_bai_thi":
        return "📝", "Kỳ thi / Trắc nghiệm"
    if action_type == "danh_dau_nop_bai":
        return "📤", "Bài tập / Nộp bài"
    return "💬", "Thảo luận tính điểm"


def compile_course_markdown(data: CourseMarkdownInput) -> CompiledMarkdownArtifact:
    """Bien dich toan bo du lieu khoa hoc thanh tep Markdown chuan VLE-Tool."""
    embed_mode = (data.infographic_embed_mode or "relative_zip").strip().lower()
    if embed_mode not in VALID_EMBED_MODES:
        raise ValueError(f"infographic_embed_mode khong hop le: {data.infographic_embed_mode!r}")

    now_utc = data.generated_at or datetime.now(timezone.utc)
    chapters_sorted = sorted(data.chapters, key=lambda c: c.order_index)
    summarized_count = sum(
        max(1, len(ch.lessons)) if (ch.lessons or ch.summary_markdown.strip()) else 0
        for ch in chapters_sorted
    )

    # 1) YAML Frontmatter
    frontmatter_lines = [
        "---",
        f"title: {_yaml_quote(data.course_title)}",
        f"course_code: {_yaml_quote(data.course_code)}",
        f"vle_url: {_yaml_quote(data.vle_url)}",
        f"semester: {_yaml_quote(data.semester)}",
        f"lecturer: {_yaml_quote(data.lecturer)}",
        f"generated_at: {_yaml_quote(now_utc.isoformat())}",
        f"summary_engine: {_yaml_quote(data.summary_engine)}",
        f"style: {_yaml_quote(data.style)}",
        f"infographic_embed_mode: {_yaml_quote(embed_mode)}",
        f"total_chapters: {len(chapters_sorted)}",
        f"total_resources_summarized: {summarized_count}",
        f"total_action_items: {len(data.action_items)}",
        f"total_skipped_items: {len(data.skipped_items)}",
        f"total_failed_items: {len(data.failed_items)}",
        "---",
    ]

    # 2) Xay dung danh sach tieu de H2 cho TOC (bao dam anchor duy nhat)
    h2_headings: list[str] = []
    if data.action_items:
        h2_headings.append("Danh sách việc cần làm (Action Checklist)")
    h2_headings.append("Tổng quan khóa học")
    h2_headings.append("Bản đồ tri thức khóa học")
    for ch in chapters_sorted:
        h2_headings.append(ch.title)
    if data.glossary_terms:
        h2_headings.append("Bảng thuật ngữ cốt lõi")
    h2_headings.append("Báo cáo độ phủ học liệu")

    anchor_counts: dict[str, int] = {}
    toc_anchors: list[tuple[str, str]] = []
    for h_text in h2_headings:
        base_slug = slugify_markdown_anchor(h_text)
        seen = anchor_counts.get(base_slug, 0)
        anchor_counts[base_slug] = seen + 1
        final_slug = base_slug if seen == 0 else f"{base_slug}-{seen}"
        toc_anchors.append((h_text, final_slug))

    sections: list[str] = ["\n".join(frontmatter_lines)]

    # Tieu de khoa hoc & thong tin meta
    meta_badges: list[str] = []
    if data.course_code:
        meta_badges.append(f"**Mã học phần:** `{data.course_code}`")
    if data.semester:
        meta_badges.append(f"**Học kỳ:** {data.semester}")
    if data.lecturer:
        meta_badges.append(f"**Giảng viên:** {data.lecturer}")
    if data.vle_url:
        meta_badges.append(f"**Nguồn VLE:** [{data.vle_url}]({data.vle_url})")
    header_block = f"# {unicodedata.normalize('NFC', data.course_title).strip()}"
    if meta_badges:
        header_block += "\n\n" + " · ".join(meta_badges)
    sections.append(header_block)

    # 3) Action Checklist (dat NGAY DAU tep .md)
    if data.action_items:
        checklist_lines = [
            "## Danh sách việc cần làm (Action Checklist)",
            "",
            "> **Lưu ý an toàn:** VLE-Tool chỉ đánh dấu và tổng hợp liên kết các kỳ thi/bài nộp; hệ thống **không bao giờ** tự bấm nút bắt đầu lượt thi (*Start Attempt*).",
            "",
        ]
        for item in data.action_items:
            icon, badge_lbl = _action_badge(item.action_type)
            parts = [f"- [ ] {icon} **[{badge_lbl}] {item.title}**"]
            if item.chapter_title:
                parts.append(f"*(Thuộc: {item.chapter_title})*")
            if item.deadline_text:
                parts.append(f"— **Hạn:** `{item.deadline_text}`")
            if item.vle_url:
                parts.append(f"— [Mở trên VLE]({item.vle_url})")
            checklist_lines.append(" ".join(parts))
        sections.append("\n".join(checklist_lines))

    # 4) Muc luc tu dong (TOC)
    toc_lines = ["## Mục lục", ""]
    for h_text, slug in toc_anchors:
        toc_lines.append(f"- [{h_text}](#{slug})")
    sections.append("\n".join(toc_lines))

    # 5) Tong quan khoa hoc
    overview_body = (
        unicodedata.normalize("NFC", data.overview_markdown).strip()
        or f"- Tài liệu tổng hợp và tóm tắt chi tiết **{len(chapters_sorted)} chương** học liệu cốt lõi của khóa học **{data.course_title}**."
    )
    sections.append(f"## Tổng quan khóa học\n\n{overview_body}")

    # 6) Ban do tri thuc Mermaid
    mermaid_clean = _sanitize_mermaid_block(data.mermaid_map, chapters_sorted)
    sections.append(f"## Bản đồ tri thức khóa học\n\n```mermaid\n{mermaid_clean}\n```")

    # 7) Chi tiet tung chuong & hoc lieu (dan anh goc Infographic NGAY TREN phan tom tat)
    embedded_paths: list[str] = []
    for ch in chapters_sorted:
        ch_parts = [f"## {unicodedata.normalize('NFC', ch.title).strip()}"]
        if ch.summary_markdown.strip():
            ch_parts.append(unicodedata.normalize("NFC", ch.summary_markdown).strip())

        for lesson in ch.lessons:
            lesson_parts = [f"### {unicodedata.normalize('NFC', lesson.title).strip()}"]
            meta_line = f"*Loại học liệu: `{lesson.resource_type}`*"
            if lesson.vle_url:
                meta_line += f" · [Mở học liệu gốc trên VLE]({lesson.vle_url})"
            lesson_parts.append(meta_line)

            # Bat buoc dan anh Infographic goc nguyen ven NGAY PHIA TREN noi dung tom tat
            if lesson.infographic is not None:
                embed_md, target = _render_infographic_embed(lesson.infographic, embed_mode)
                lesson_parts.append(embed_md)
                embedded_paths.append(target)

            if lesson.summary_markdown.strip():
                lesson_parts.append(unicodedata.normalize("NFC", lesson.summary_markdown).strip())

            ch_parts.append("\n\n".join(lesson_parts))

        sections.append("\n\n".join(ch_parts))

    # 8) Bang thuat ngu cot loi (Glossary)
    if data.glossary_terms:
        g_lines = [
            "## Bảng thuật ngữ cốt lõi",
            "",
            "| Thuật ngữ | Giải thích ngắn gọn |",
            "| :--- | :--- |",
        ]
        seen_terms: set[str] = set()
        for term, definition in data.glossary_terms:
            t_clean = unicodedata.normalize("NFC", term).strip().replace("|", "\\|")
            d_clean = unicodedata.normalize("NFC", definition).strip().replace("|", "\\|")
            if not t_clean or t_clean.lower() in seen_terms:
                continue
            seen_terms.add(t_clean.lower())
            g_lines.append(f"| **{t_clean}** | {d_clean} |")
        sections.append("\n".join(g_lines))

    # 9) Bao cao do phu hoc lieu (Coverage Report)
    total_effective = summarized_count + len(data.failed_items)
    effective_coverage = (
        round((summarized_count / total_effective) * 100.0, 1) if total_effective > 0 else 100.0
    )
    cov_lines = [
        "## Báo cáo độ phủ học liệu",
        "",
        "| Chỉ số | Giá trị |",
        "| :--- | :---: |",
        f"| Học liệu kiến thức đã trích xuất & tóm tắt (`EXTRACT_AND_SUMMARIZE`) | **{summarized_count}** |",
        f"| Mục đánh dấu hành động (`ACTION_ONLY`: Kỳ thi / Nộp bài / Thảo luận) | **{len(data.action_items)}** |",
        f"| Mục bỏ qua tự động (`SKIP`: Lời nói đầu / Giới thiệu / Khảo sát) | **{len(data.skipped_items)}** |",
        f"| Học liệu lỗi trích xuất | **{len(data.failed_items)}** |",
        f"| Độ phủ học liệu hiệu dụng (không tính mục `SKIP`/`ACTION_ONLY`) | **{effective_coverage:.1f}%** |",
    ]
    if data.skipped_items:
        cov_lines.extend(
            [
                "",
                "### Danh mục tài nguyên đã bỏ qua (`SKIP`)",
                "",
                "| Tài nguyên | Chương | Lý do lọc |",
                "| :--- | :--- | :--- |",
            ]
        )
        for sk in data.skipped_items:
            cov_lines.append(
                f"| {sk.title.replace('|', '/')} | {sk.chapter_title.replace('|', '/')} | {sk.reason.replace('|', '/')} |"
            )

    if data.failed_items:
        cov_lines.extend(
            [
                "",
                "### Danh mục tài nguyên gặp lỗi cần kiểm tra",
                "",
                "| Tài nguyên | Chương | Chi tiết lỗi |",
                "| :--- | :--- | :--- |",
            ]
        )
        for fl in data.failed_items:
            cov_lines.append(
                f"| {fl.title.replace('|', '/')} | {fl.chapter_title.replace('|', '/')} | {fl.reason.replace('|', '/')} |"
            )

    sections.append("\n".join(cov_lines))

    full_markdown = unicodedata.normalize("NFC", "\n\n---\n\n".join(sections)).strip() + "\n"
    sha256_hex = hashlib.sha256(full_markdown.encode("utf-8")).hexdigest()
    word_count = len(re.findall(r"\S+", full_markdown))

    return CompiledMarkdownArtifact(
        markdown=full_markdown,
        sha256=sha256_hex,
        word_count=word_count,
        embedded_infographic_paths=embedded_paths,
        toc_anchors=toc_anchors,
    )
