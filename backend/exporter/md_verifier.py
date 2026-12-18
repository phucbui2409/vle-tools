"""Bo kiem chung chat luong Markdown (Markdown Verifier - 6 quy tac kiem chung bat bien + tinh SHA-256 & do phu)."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
import unicodedata

from backend.exporter.md_compiler import slugify_markdown_anchor


SUPPORTED_MERMAID_HEADERS: tuple[str, ...] = (
    "flowchart",
    "graph",
    "sequencediagram",
    "statediagram",
    "statediagram-v2",
    "classdiagram",
    "erdiagram",
    "mindmap",
)

_IMAGE_MD_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
_TOC_LINK_RE = re.compile(r"^\s*[-*]\s+\[([^\]]+)\]\(#([^)]+)\)\s*$")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_FENCE_LINE_RE = re.compile(r"^\s*(```+|~~~+)(.*)$")


@dataclass(frozen=True)
class RuleCheckResult:
    name: str
    passed: bool
    message: str
    details: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class VerificationReport:
    passed: bool
    rules: dict[str, RuleCheckResult]
    errors: list[str]
    warnings: list[str]
    sha256: str
    summary_word_count: int
    source_word_count: int
    compression_ratio: float
    effective_coverage_pct: float

    def to_dict(self) -> dict[str, object]:
        return {
            "passed": self.passed,
            "sha256": self.sha256,
            "summary_word_count": self.summary_word_count,
            "source_word_count": self.source_word_count,
            "compression_ratio": self.compression_ratio,
            "effective_coverage_pct": self.effective_coverage_pct,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "rules": {
                k: {"passed": r.passed, "message": r.message, "details": list(r.details)}
                for k, r in self.rules.items()
            },
        }


def _strip_frontmatter(md: str) -> str:
    if md.startswith("---\n"):
        end_idx = md.find("\n---\n", 4)
        if end_idx != -1:
            return md[end_idx + 5 :]
    return md


def _check_rule_1_fence_and_latex(body: str) -> RuleCheckResult:
    """Quy tac 1: Can bang fenced code block (```/~~~) va display LaTeX ($$...$$)."""
    details: list[str] = []
    open_fence_char: str | None = None
    open_fence_len = 0
    non_code_lines: list[str] = []

    for lineno, line in enumerate(body.splitlines(), start=1):
        m = _FENCE_LINE_RE.match(line)
        if m:
            marker = m.group(1)
            ch, ln = marker[0], len(marker)
            if open_fence_char is None:
                open_fence_char = ch
                open_fence_len = ln
            elif ch == open_fence_char and ln >= open_fence_len and not m.group(2).strip():
                open_fence_char = None
                open_fence_len = 0
            continue
        if open_fence_char is None:
            non_code_lines.append(line)

    if open_fence_char is not None:
        details.append(f"Co khoi code fence ({open_fence_char * open_fence_len}) mo ma chua duoc dong.")

    # Dem $$ ngoai code block va ngoai inline code `...`
    stripped_inline_code = re.sub(r"`[^`\n]+`", "", "\n".join(non_code_lines))
    # Bo qua \$ escaped
    cleaned_dollars = stripped_inline_code.replace(r"\$", "")
    display_dollar_count = len(re.findall(r"\$\$", cleaned_dollars))
    if display_dollar_count % 2 != 0:
        details.append(
            f"So luong dau phan cach display LaTeX '$$' bi le ({display_dollar_count}), cong thuc co the bi cat ngang."
        )

    passed = len(details) == 0
    return RuleCheckResult(
        name="fence_and_latex_balance",
        passed=passed,
        message="Can bang code fence va LaTeX hop le." if passed else "; ".join(details),
        details=details,
    )


def _check_rule_2_toc_anchors(body: str) -> RuleCheckResult:
    """Quy tac 2: Moi anchor trong ## Muc luc phai tro den dung tieu de ton tai trong tai lieu."""
    in_code = False
    open_char = ""
    heading_anchors: set[str] = set()
    anchor_counts: dict[str, int] = {}

    toc_links: list[tuple[str, str]] = []
    in_toc_section = False

    for line in body.splitlines():
        fm = _FENCE_LINE_RE.match(line)
        if fm:
            ch = fm.group(1)[0]
            if not in_code:
                in_code, open_char = True, ch
            elif ch == open_char and not fm.group(2).strip():
                in_code, open_char = False, ""
            continue
        if in_code:
            continue

        hm = _HEADING_RE.match(line.strip())
        if hm:
            level = len(hm.group(1))
            h_text = hm.group(2).strip()
            base = slugify_markdown_anchor(h_text)
            seen = anchor_counts.get(base, 0)
            anchor_counts[base] = seen + 1
            slug = base if seen == 0 else f"{base}-{seen}"
            heading_anchors.add(slug)

            if level == 2:
                in_toc_section = h_text.lower() in {"mục lục", "table of contents"}
            continue

        if in_toc_section:
            tm = _TOC_LINK_RE.match(line)
            if tm:
                toc_links.append((tm.group(1).strip(), tm.group(2).strip()))

    broken: list[str] = []
    for label, slug in toc_links:
        if slug not in heading_anchors:
            broken.append(f"Anchor hong trong Muc luc: [{label}](#{slug})")

    passed = len(broken) == 0
    return RuleCheckResult(
        name="toc_anchor_integrity",
        passed=passed,
        message=(
            f"Tat ca {len(toc_links)} lien ket Muc luc deu hop le."
            if passed
            else f"Phat hien {len(broken)} anchor hong trong Muc luc."
        ),
        details=broken,
    )


def _check_rule_3_infographics(
    body: str,
    *,
    expected_infographics: list[str] | None = None,
    existing_relative_paths: set[str] | None = None,
    asset_root: Path | None = None,
) -> RuleCheckResult:
    """Quy tac 3: Xac minh 100% anh Infographic nhung hop le (chong SVG-XSS, chong Path Traversal, Base64/File ton tai)."""
    found_targets = [m.group(1).strip() for m in _IMAGE_MD_RE.finditer(body)]
    details: list[str] = []

    for target in found_targets:
        low = target.lower()
        if low.startswith("data:"):
            if "svg" in low.split(",", 1)[0]:
                details.append(f"Chan data URI SVG khong an toan: {target[:40]}...")
                continue
            if ";base64," not in low:
                details.append(f"Data URI thieu base64: {target[:40]}...")
                continue
            b64_part = target.split(",", 1)[1]
            try:
                decoded = base64.b64decode(b64_part, validate=True)
                if len(decoded) == 0:
                    details.append("Anh Base64 rong (0 bytes).")
            except Exception:
                details.append("Du lieu anh Base64 bi loi khong the giai ma.")
        elif target.startswith("/api/v1/assets/"):
            if not re.match(r"^/api/v1/assets/\d+$", target):
                details.append(f"Duong dan API asset khong hop le: {target}")
        elif low.startswith(("http://", "https://")):
            continue
        else:
            # Duong dan tuong doi trong goi ZIP
            norm_rel = target.replace("\\", "/")
            if ".." in norm_rel.split("/") or norm_rel.startswith("/"):
                details.append(f"Phat hien Path Traversal trong duong dan anh: {target}")
                continue
            if existing_relative_paths is not None and norm_rel not in existing_relative_paths:
                details.append(f"Anh Infographic tham chieu nhung khong co trong goi ZIP: {norm_rel}")
            elif asset_root is not None:
                resolved = (asset_root / norm_rel).resolve()
                if not resolved.exists():
                    details.append(f"Khong tim thay tep anh Infographic tren dia: {norm_rel}")

    if expected_infographics:
        for exp in expected_infographics:
            if exp not in found_targets:
                details.append(f"Thieu anh Infographic bat buoc trong Markdown: {exp}")

    passed = len(details) == 0
    return RuleCheckResult(
        name="infographic_embed_integrity",
        passed=passed,
        message=(
            f"Xac minh hop le {len(found_targets)} anh nhung trong tai lieu."
            if passed
            else f"Phat hien {len(details)} loi anh nhung Infographic."
        ),
        details=details,
    )


def _check_rule_4_action_checklist(
    body: str,
    *,
    expected_action_titles: list[str] | None = None,
) -> RuleCheckResult:
    """Quy tac 4: Xac minh 100% muc ACTION_ONLY (Ky thi / Nop bai) co mat trong Action Checklist."""
    expected = [unicodedata.normalize("NFC", t).strip() for t in (expected_action_titles or []) if t.strip()]
    if not expected:
        return RuleCheckResult(
            name="action_checklist_completeness",
            passed=True,
            message="Khong co muc ACTION_ONLY nao bat buoc kiem chung.",
        )

    checklist_lines = [
        unicodedata.normalize("NFC", ln)
        for ln in body.splitlines()
        if ln.strip().startswith("- [ ]") or ln.strip().startswith("- [x]")
    ]
    joined = "\n".join(checklist_lines).lower()
    missing = [title for title in expected if title.lower() not in joined]

    passed = len(missing) == 0
    return RuleCheckResult(
        name="action_checklist_completeness",
        passed=passed,
        message=(
            f"Day du 100% ({len(expected)}/{len(expected)}) muc Action Checklist."
            if passed
            else f"Thieu {len(missing)}/{len(expected)} muc trong Action Checklist."
        ),
        details=[f"Thieu muc hanh dong: {m}" for m in missing],
    )


def _check_rule_5_mermaid(body: str) -> RuleCheckResult:
    """Quy tac 5: Kiem tra cu phap co ban va an toan cho moi khoi Mermaid."""
    blocks = re.findall(r"```mermaid\s*\n([\s\S]*?)```", body, flags=re.IGNORECASE)
    details: list[str] = []

    for idx, blk in enumerate(blocks, start=1):
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip() and not ln.strip().startswith("%%")]
        if not lines:
            details.append(f"Khoi Mermaid #{idx} rong.")
            continue
        first_token = lines[0].split()[0].lower()
        if first_token not in SUPPORTED_MERMAID_HEADERS:
            details.append(f"Khoi Mermaid #{idx} co khai bao loai so do khong hop le: '{lines[0]}'.")
        if re.search(r"<\s*(script|img|iframe|svg)\b", blk, flags=re.IGNORECASE):
            details.append(f"Khoi Mermaid #{idx} chua the HTML khong an toan.")
        # Kiem tra nhan chua ngoac don () trong [] nhung quen boc ngoac kep ""
        for ln in lines[1:]:
            if re.search(r'\b[A-Za-z0-9_]+\[[^"\[\]]*[()][^"\[\]]*\]', ln):
                details.append(
                    f"Khoi Mermaid #{idx} co nhan chua dau ngoac don chua boc ngoac kep: {ln}"
                )

    passed = len(details) == 0
    return RuleCheckResult(
        name="mermaid_syntax_validity",
        passed=passed,
        message=(
            f"Tat ca {len(blocks)} khoi Mermaid dat chuan cu phap va an toan."
            if passed
            else f"Phat hien {len(details)} loi cu phap/an toan Mermaid."
        ),
        details=details,
    )


def verify_compiled_markdown(
    markdown_text: str,
    *,
    expected_infographics: list[str] | None = None,
    existing_relative_paths: set[str] | None = None,
    asset_root: Path | None = None,
    expected_action_titles: list[str] | None = None,
    source_word_count: int = 0,
    summarized_count: int = 0,
    failed_count: int = 0,
) -> VerificationReport:
    """Chay tron bo 6 quy tac kiem chung Markdown va tinh SHA-256, ty le nen, do phu hieu dung."""
    norm_md = unicodedata.normalize("NFC", markdown_text or "")
    body = _strip_frontmatter(norm_md)

    r1 = _check_rule_1_fence_and_latex(body)
    r2 = _check_rule_2_toc_anchors(body)
    r3 = _check_rule_3_infographics(
        body,
        expected_infographics=expected_infographics,
        existing_relative_paths=existing_relative_paths,
        asset_root=asset_root,
    )
    r4 = _check_rule_4_action_checklist(body, expected_action_titles=expected_action_titles)
    r5 = _check_rule_5_mermaid(body)

    # Quy tac 6: Chi so tinh toan ven (SHA-256, ty le nen, do phu hieu dung)
    sha256_hex = hashlib.sha256(norm_md.encode("utf-8")).hexdigest()
    summary_words = len(re.findall(r"\S+", body))
    compression_ratio = (
        round(summary_words / source_word_count, 4) if source_word_count > 0 else 0.0
    )
    total_eff = summarized_count + failed_count
    effective_coverage = (
        round((summarized_count / total_eff) * 100.0, 2) if total_eff > 0 else 100.0
    )

    r6_details: list[str] = []
    warnings: list[str] = []
    if summary_words == 0:
        r6_details.append("Noi dung Markdown sau bien dich rong (0 tu).")
    if source_word_count > 0 and compression_ratio > 1.2:
        warnings.append(
            f"Ty le nen ({compression_ratio:.2f}) lon hon 1.2 (ban tom tat dai hon nguon)."
        )
    if effective_coverage < 80.0:
        warnings.append(f"Do phu hoc lieu hieu dung thap ({effective_coverage:.1f}%).")

    r6 = RuleCheckResult(
        name="metrics_and_integrity",
        passed=len(r6_details) == 0,
        message=(
            f"SHA-256 hop le ({sha256_hex[:12]}...), {summary_words} tu, do phu {effective_coverage:.1f}%."
            if not r6_details
            else "; ".join(r6_details)
        ),
        details=r6_details,
    )

    rules = {
        r1.name: r1,
        r2.name: r2,
        r3.name: r3,
        r4.name: r4,
        r5.name: r5,
        r6.name: r6,
    }
    errors = [detail for rule in rules.values() if not rule.passed for detail in rule.details]
    all_passed = all(rule.passed for rule in rules.values())

    return VerificationReport(
        passed=all_passed,
        rules=rules,
        errors=errors,
        warnings=warnings,
        sha256=sha256_hex,
        summary_word_count=summary_words,
        source_word_count=source_word_count,
        compression_ratio=compression_ratio,
        effective_coverage_pct=effective_coverage,
    )
