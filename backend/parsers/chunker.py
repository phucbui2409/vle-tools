"""Structure-Aware Semantic Chunker: bao toan bang Markdown, code block, LaTeX $$...$$ va gan Breadcrumb + Overlap."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import unicodedata


_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_FENCE_RE = re.compile(r"^(\s*)(```+|~~~+)")
_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")


@dataclass(frozen=True)
class AtomicBlock:
    kind: str  # "heading" | "code" | "latex" | "table" | "paragraph"
    text: str
    breadcrumb: tuple[str, ...]
    level: int = 0


@dataclass(frozen=True)
class SemanticChunk:
    index: int
    breadcrumb: str
    text: str
    token_count: int
    has_overlap: bool = False
    block_kinds: tuple[str, ...] = field(default_factory=tuple)


def count_tokens(text: str) -> int:
    """Dem token uu tien tiktoken (cl100k_base), fallback uoc luong tu/ky tu neu moi truong khong co mang."""
    if not text:
        return 0
    try:
        import tiktoken  # type: ignore

        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text))
    except Exception:
        # Uoc luong an toan cho tieng Viet (trung binh ~1.35 token / tu)
        words = len(text.split())
        return max(1, int(round(words * 1.35)))


def split_markdown_into_atomic_blocks(markdown_text: str) -> list[AtomicBlock]:
    """Phan tach Markdown thanh cac khoi nguyen tu khong bao gio cat ngang code/LaTeX/bang."""
    norm = unicodedata.normalize("NFC", markdown_text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = norm.split("\n")
    blocks: list[AtomicBlock] = []
    heading_stack: list[tuple[int, str]] = []

    def current_breadcrumb() -> tuple[str, ...]:
        return tuple(title for _, title in heading_stack)

    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # 1) Heading (# .. ######)
        h_match = _HEADING_RE.match(stripped)
        if h_match:
            level = len(h_match.group(1))
            title = h_match.group(2).strip()
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, title))
            blocks.append(
                AtomicBlock(
                    kind="heading",
                    text=stripped,
                    breadcrumb=current_breadcrumb(),
                    level=level,
                )
            )
            i += 1
            continue

        # 2) Fenced Code Block (``` hoac ~~~)
        f_match = _FENCE_RE.match(line)
        if f_match:
            fence_marker = f_match.group(2)[0]
            fence_len = len(f_match.group(2))
            buf = [line]
            i += 1
            while i < n:
                buf.append(lines[i])
                close_m = _FENCE_RE.match(lines[i])
                if close_m and close_m.group(2)[0] == fence_marker and len(close_m.group(2)) >= fence_len:
                    i += 1
                    break
                i += 1
            blocks.append(AtomicBlock(kind="code", text="\n".join(buf), breadcrumb=current_breadcrumb()))
            continue

        # 3) Display LaTeX Math Block ($$ ... $$)
        if stripped.startswith("$$"):
            buf = [line]
            # Neu ca mo va dong tren cung 1 dong (vd: $$E = mc^2$$)
            if stripped.endswith("$$") and len(stripped) > 4:
                i += 1
            else:
                i += 1
                while i < n:
                    buf.append(lines[i])
                    if lines[i].strip().endswith("$$"):
                        i += 1
                        break
                    i += 1
            blocks.append(AtomicBlock(kind="latex", text="\n".join(buf), breadcrumb=current_breadcrumb()))
            continue

        # 4) Markdown Table (cac dong bat dau/ket thuc bang '|')
        if _TABLE_ROW_RE.match(line):
            buf = [line]
            i += 1
            while i < n and _TABLE_ROW_RE.match(lines[i]):
                buf.append(lines[i])
                i += 1
            blocks.append(AtomicBlock(kind="table", text="\n".join(buf), breadcrumb=current_breadcrumb()))
            continue

        # 5) Doan van ban thuong (gom toi dong trong hoac khoi dac biet tiep theo)
        buf = [line]
        i += 1
        while i < n:
            nxt = lines[i]
            nxt_s = nxt.strip()
            if (
                not nxt_s
                or _HEADING_RE.match(nxt_s)
                or _FENCE_RE.match(nxt)
                or nxt_s.startswith("$$")
                or _TABLE_ROW_RE.match(nxt)
            ):
                break
            buf.append(nxt)
            i += 1
        blocks.append(AtomicBlock(kind="paragraph", text="\n".join(buf).strip(), breadcrumb=current_breadcrumb()))

    return blocks


def _tail_overlap_text(blocks: list[AtomicBlock], overlap_tokens: int) -> str:
    """Lay phan overlap cuoi chunk truoc (khong cat ngang code/latex/table)."""
    if overlap_tokens <= 0 or not blocks:
        return ""
    chosen: list[str] = []
    acc = 0
    for blk in reversed(blocks):
        if blk.kind in {"code", "table", "latex"}:
            # Khong sao chep nguyen bang/code lon vao overlap de tranh phinh token
            continue
        t = count_tokens(blk.text)
        if acc > 0 and acc + t > overlap_tokens:
            break
        chosen.append(blk.text)
        acc += t
        if acc >= overlap_tokens:
            break
    chosen.reverse()
    return "\n\n".join(chosen).strip()


def chunk_markdown_semantically(
    markdown_text: str,
    *,
    max_tokens: int = 2000,
    overlap_tokens: int = 150,
    root_breadcrumb: str | None = None,
) -> list[SemanticChunk]:
    """Chia nho Markdown theo cau truc ngu nghia: bao toan bang/code/LaTeX va dinh kem Breadcrumb + Overlap."""
    blocks = split_markdown_into_atomic_blocks(markdown_text)
    if not blocks:
        return []

    chunks: list[SemanticChunk] = []
    cur_blocks: list[AtomicBlock] = []
    cur_tokens = 0
    prev_overlap = ""

    def flush_chunk(chunk_blocks: list[AtomicBlock], overlap_prefix: str) -> None:
        if not chunk_blocks:
            return
        # Chon breadcrumb phong phu nhat (hoac cua block noi dung dau tien)
        crumbs: tuple[str, ...] = ()
        for b in chunk_blocks:
            if b.breadcrumb:
                crumbs = b.breadcrumb
                break
        if root_breadcrumb:
            bc_parts = [root_breadcrumb, *crumbs]
        else:
            bc_parts = list(crumbs)
        bc_str = " > ".join(bc_parts)

        parts: list[str] = []
        if bc_str:
            parts.append(f"[Ngữ cảnh: {bc_str}]")
        has_ov = False
        if overlap_prefix:
            parts.append(overlap_prefix)
            has_ov = True
        parts.extend(b.text for b in chunk_blocks)
        full_text = "\n\n".join(parts).strip()

        chunks.append(
            SemanticChunk(
                index=len(chunks) + 1,
                breadcrumb=bc_str,
                text=full_text,
                token_count=count_tokens(full_text),
                has_overlap=has_ov,
                block_kinds=tuple(b.kind for b in chunk_blocks),
            )
        )

    for blk in blocks:
        blk_tokens = count_tokens(blk.text)
        # Neu them khoi nay vuot max_tokens (va da co it nhat 1 khoi trong chunk hien tai) -> cat chunk moi
        if cur_blocks and (cur_tokens + blk_tokens > max_tokens):
            flush_chunk(cur_blocks, prev_overlap)
            prev_overlap = _tail_overlap_text(cur_blocks, overlap_tokens)
            cur_blocks = [blk]
            cur_tokens = blk_tokens + (count_tokens(prev_overlap) if prev_overlap else 0)
        else:
            cur_blocks.append(blk)
            cur_tokens += blk_tokens

    if cur_blocks:
        flush_chunk(cur_blocks, prev_overlap)

    return chunks
