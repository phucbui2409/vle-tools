"""Bo lam sach van ban, loai bo Header/Footer lap > 60% va khu lap gan giong 64-bit SimHash."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import re
import unicodedata


_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\ufeff]")
_PAGE_NUMBER_RE = re.compile(r"\b\d+\b")
_WORD_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


@dataclass(frozen=True)
class CleanResult:
    markdown: str
    removed_header_footer_lines: int = 0
    removed_duplicate_blocks: int = 0


def normalize_unicode_nfc(text: str) -> str:
    """Chuan hoa Unicode NFC, xoa ky tu dieu khien an va thu gon dong trong du thua."""
    if not text:
        return ""
    cleaned = unicodedata.normalize("NFC", text)
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _CONTROL_CHARS_RE.sub("", cleaned)
    # Loai bo khoang trang du cuoi dong
    cleaned = "\n".join(line.rstrip() for line in cleaned.split("\n"))
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _normalize_line_signature(line: str) -> str:
    """Chuan hoa 1 dong de phat hien header/footer lap (thay so trang bang <N>)."""
    norm = normalize_unicode_nfc(line).lower()
    norm = _PAGE_NUMBER_RE.sub("<n>", norm)
    return " ".join(norm.split())


def strip_repeating_headers_footers(
    pages: list[str],
    *,
    repeat_threshold: float = 0.60,
    edge_lines: int = 2,
    max_edge_line_chars: int = 120,
) -> tuple[list[str], int]:
    """Loai bo cac dong Header/Footer lap lai tren > 60% so trang/slide."""
    if len(pages) < 3:
        return [normalize_unicode_nfc(p) for p in pages], 0

    normalized_pages = [normalize_unicode_nfc(p) for p in pages]
    freq: Counter[str] = Counter()

    def _edge_indices(raw_lines: list[str]) -> set[int]:
        non_empty = [i for i, ln in enumerate(raw_lines) if ln.strip()]
        if not non_empty:
            return set()
        eff = 1 if len(non_empty) <= 4 else edge_lines
        return set(non_empty[:eff] + non_empty[-eff:])

    for page in normalized_pages:
        raw_lines = page.split("\n")
        e_idxs = _edge_indices(raw_lines)
        sigs = {
            _normalize_line_signature(raw_lines[idx])
            for idx in e_idxs
            if 3 <= len(raw_lines[idx].strip()) <= max_edge_line_chars
        }
        for sig in sigs:
            freq[sig] += 1

    total_pages = len(normalized_pages)
    repeating_sigs = {
        sig for sig, count in freq.items() if (count / total_pages) > repeat_threshold
    }
    if not repeating_sigs:
        return normalized_pages, 0

    cleaned_pages: list[str] = []
    removed_count = 0

    for page in normalized_pages:
        raw_lines = page.split("\n")
        e_idxs = _edge_indices(raw_lines)

        kept_lines: list[str] = []
        for idx, ln in enumerate(raw_lines):
            if (
                idx in e_idxs
                and len(ln.strip()) <= max_edge_line_chars
                and _normalize_line_signature(ln) in repeating_sigs
            ):
                removed_count += 1
                continue
            kept_lines.append(ln)
        cleaned_pages.append(normalize_unicode_nfc("\n".join(kept_lines)))

    return cleaned_pages, removed_count


def _extract_simhash_features(text: str) -> Counter[str]:
    norm = normalize_unicode_nfc(text).lower()
    tokens = _WORD_TOKEN_RE.findall(norm)
    if not tokens:
        return Counter()
    features: Counter[str] = Counter(tokens)
    # Bo sung bigram de phan biet thu tu tu trong tieng Viet
    for i in range(len(tokens) - 1):
        features[f"{tokens[i]}_{tokens[i + 1]}"] += 1
    return features


def compute_simhash64(text: str) -> int:
    """Tinh chu ky 64-bit SimHash xac dinh (dung blake2b 8-byte cho tung dac trung)."""
    features = _extract_simhash_features(text)
    if not features:
        return 0

    vector = [0] * 64
    for token, weight in features.items():
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest, "big", signed=False)
        for bit in range(64):
            if (h >> bit) & 1:
                vector[bit] += weight
            else:
                vector[bit] -= weight

    fingerprint = 0
    for bit in range(64):
        if vector[bit] > 0:
            fingerprint |= 1 << bit
    return fingerprint


def simhash_hamming_distance(hash_a: int, hash_b: int) -> int:
    """Tinh khoang cach Hamming giua hai chu ky SimHash 64-bit."""
    return (hash_a ^ hash_b).bit_count()


def deduplicate_blocks_simhash(
    blocks: list[str],
    *,
    max_hamming: int = 3,
    min_chars: int = 30,
) -> tuple[list[str], int]:
    """Khu lap cac doan van ban gan giong nhau bang 64-bit SimHash (mac dinh d_H <= 3)."""
    kept: list[str] = []
    seen_hashes: list[int] = []
    removed = 0

    for block in blocks:
        norm = normalize_unicode_nfc(block)
        if not norm:
            continue
        # Khong khu lap cac heading ngan hoac nhan ngan de bao toan cau truc muc luc
        if len(norm) < min_chars or norm.lstrip().startswith("#"):
            kept.append(norm)
            continue

        fp = compute_simhash64(norm)
        is_dup = any(simhash_hamming_distance(fp, prev) <= max_hamming for prev in seen_hashes)
        if is_dup:
            removed += 1
            continue
        seen_hashes.append(fp)
        kept.append(norm)

    return kept, removed


def clean_document_markdown(
    text: str = "",
    *,
    pages: list[str] | None = None,
    repeat_threshold: float = 0.60,
    deduplicate: bool = True,
    max_hamming: int = 3,
) -> CleanResult:
    """Pipeline lam sach chuan cho tai lieu: NFC -> xoa Header/Footer lap >60% -> khu lap SimHash."""
    removed_hf = 0
    if pages is not None:
        cleaned_pages, removed_hf = strip_repeating_headers_footers(
            pages, repeat_threshold=repeat_threshold
        )
        merged = "\n\n".join(p for p in cleaned_pages if p.strip())
    else:
        merged = normalize_unicode_nfc(text)

    if not deduplicate:
        return CleanResult(markdown=merged, removed_header_footer_lines=removed_hf)

    raw_blocks = re.split(r"\n{2,}", merged)
    kept_blocks, removed_dups = deduplicate_blocks_simhash(raw_blocks, max_hamming=max_hamming)
    return CleanResult(
        markdown="\n\n".join(kept_blocks).strip(),
        removed_header_footer_lines=removed_hf,
        removed_duplicate_blocks=removed_dups,
    )
