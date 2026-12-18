"""Dong co tom tat ngoai tuyen TEXTRANK_OFFLINE: Tach cau tieng Viet + TF-IDF Cosine + PageRank (d=0.85) + MMR (lambda=0.7)."""

from __future__ import annotations

import math
import re
import unicodedata

import networkx as nx
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from backend.parsers.chunker import count_tokens
from backend.summarizer.base import (
    BaseSummarizer,
    SummaryOutput,
    SummaryStyleConfig,
)


# Danh sach stopword tieng Viet pho bien de tranh cham diem cao cho cau toan hu tu
VIETNAMESE_STOPWORDS: frozenset[str] = frozenset(
    {
        "và", "của", "là", "có", "trong", "cho", "với", "được", "các", "một",
        "những", "này", "đó", "khi", "thì", "như", "từ", "đến", "về", "theo",
        "tại", "bằng", "để", "nếu", "vì", "do", "nhưng", "hoặc", "hay", "cũng",
        "đã", "đang", "sẽ", "vẫn", "còn", "rất", "hơn", "nhất", "không", "chỉ",
        "người", "ta", "chúng", "bạn", "mình", "rằng", "thế", "nào", "nên",
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    }
)

# Cac tu viet tat khong ket thuc cau
_ABBREV_PATTERN = re.compile(
    r"\b(ThS|PGS|GS|TS|CN|KS|BS|TP|ĐH|VD|Stt|STT|Trang|Tr|Ch|e\.g|i\.e|vs|Dr|Prof|Mr|Mrs|Ms)\.",
    re.IGNORECASE,
)
_DECIMAL_PATTERN = re.compile(r"(\d)\.(\d)")
_V_V_PATTERN = re.compile(r"\bv\.v\.", re.IGNORECASE)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+(?=[^\s])")
_KEY_CUE_RE = re.compile(
    r"\b(định nghĩa|định lý|công thức|nguyên lý|kết luận|lưu ý|quan trọng|tóm lại|đặc điểm|ưu điểm|nhược điểm)\b",
    re.IGNORECASE,
)
_GLOSSARY_RE = re.compile(
    r"^\s*(?:[-*•]\s*)?(?:\*\*)?([A-ZÀ-Ỵ0-9][^\n:–—]{2,55})(?:\*\*)?\s*(?::|là\s+khái\s+niệm|là\s+thuật\s+toán|là\s+quá\s+trình)\s+(.{18,220}?)(?:[.!?]|$)",
    re.IGNORECASE,
)


def split_vietnamese_sentences(text: str) -> list[str]:
    """Tach cau tieng Viet co bao ve tu viet tat (TP., TS., VD., v.v.) va so thap phan (3.14)."""
    if not text or not text.strip():
        return []

    norm = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    # Loai bo fenced code block tam thoi khoi danh sach cau van ban thuan
    norm = re.sub(r"```[\s\S]*?```", "\n", norm)
    # Bo cac dong phan cach bang Markdown (| :--- | --- |)
    raw_lines = [
        ln.strip()
        for ln in norm.split("\n")
        if ln.strip() and not re.match(r"^\|[\s:|-]+\|$", ln.strip())
    ]

    sentences: list[str] = []
    for line in raw_lines:
        # Bo ky hieu heading va bullet dau dong
        cleaned_line = re.sub(r"^#{1,6}\s+", "", line)
        cleaned_line = re.sub(r"^[-*•]\s+", "", cleaned_line)
        cleaned_line = re.sub(r"^\d+[.)]\s+", "", cleaned_line).strip()
        if not cleaned_line or len(cleaned_line) < 12:
            continue

        # Bao ve dau cham dac biet truoc khi tach cau
        protected = _V_V_PATTERN.sub("v<DOT>v<DOT>", cleaned_line)
        protected = _DECIMAL_PATTERN.sub(r"\1<DOT>\2", protected)
        protected = _ABBREV_PATTERN.sub(lambda m: f"{m.group(1)}<DOT>", protected)

        parts = _SENTENCE_SPLIT_RE.split(protected)
        for part in parts:
            restored = part.replace("<DOT>", ".").strip()
            restored = " ".join(restored.split())
            if len(restored) >= 12:
                sentences.append(restored)

    return sentences


def build_tfidf_cosine_matrix(sentences: list[str]) -> np.ndarray:
    """Xay dung ma tran tuong dong Cosine tren dac trung TF-IDF (unigram + bigram) cho tieng Viet."""
    n = len(sentences)
    if n == 0:
        return np.zeros((0, 0), dtype=np.float64)
    if n == 1:
        return np.ones((1, 1), dtype=np.float64)

    vectorizer = TfidfVectorizer(
        lowercase=True,
        ngram_range=(1, 2),
        sublinear_tf=True,
        token_pattern=r"(?u)\b[^\W_]{2,}\b",
        stop_words=list(VIETNAMESE_STOPWORDS),
    )
    try:
        tfidf = vectorizer.fit_transform(sentences)
        if tfidf.shape[1] == 0:
            raise ValueError("Empty vocabulary after stopword filtering")
    except ValueError:
        # Fallback khi toan bo tu la stopword hoac ky tu dac biet
        fallback_vec = TfidfVectorizer(lowercase=True, token_pattern=r"(?u)\b\w+\b")
        try:
            tfidf = fallback_vec.fit_transform(sentences)
        except ValueError:
            return np.eye(n, dtype=np.float64)

    sim_matrix = cosine_similarity(tfidf).astype(np.float64)
    np.clip(sim_matrix, 0.0, 1.0, out=sim_matrix)
    return sim_matrix


def score_sentences_textrank(
    sentences: list[str],
    sim_matrix: np.ndarray,
    *,
    damping: float = 0.85,
    edge_threshold: float = 0.05,
) -> np.ndarray:
    """Chay PageRank (d = 0.85) tren do thi tuong dong cau va cong bonus nhe cho cau dinh nghia/cong thuc."""
    n = len(sentences)
    if n == 0:
        return np.array([], dtype=np.float64)
    if n == 1:
        return np.array([1.0], dtype=np.float64)

    graph = nx.Graph()
    graph.add_nodes_from(range(n))
    for i in range(n):
        for j in range(i + 1, n):
            weight = float(sim_matrix[i, j])
            if weight >= edge_threshold:
                graph.add_edge(i, j, weight=weight)

    if graph.number_of_edges() == 0:
        # Do thi roi rac: dung diem trung binh tuong dong + uu tien vi tri mo dau
        scores = np.array([1.0 / n for _ in range(n)], dtype=np.float64)
    else:
        pr = nx.pagerank(graph, alpha=damping, weight="weight", max_iter=200, tol=1e-6)
        scores = np.array([float(pr.get(i, 0.0)) for i in range(n)], dtype=np.float64)

    # Chuan hoa diem PageRank ve [0, 1]
    max_s = float(np.max(scores)) if scores.size > 0 else 0.0
    if max_s > 0.0:
        scores = scores / max_s

    # Bonus nhe cho cau chua tu khoa hoc thuat cot loi (dinh nghia, dinh ly, cong thuc)
    for idx, sent in enumerate(sentences):
        if _KEY_CUE_RE.search(sent):
            scores[idx] = min(1.0, scores[idx] + 0.08)

    return scores


def select_sentences_mmr(
    scores: np.ndarray,
    sim_matrix: np.ndarray,
    *,
    top_k: int,
    lambda_param: float = 0.7,
    max_redundancy: float = 0.75,
) -> list[int]:
    """Chon top_k cau bang Maximal Marginal Relevance (lambda = 0.7) va sap xep lai theo thu tu xuat hien goc."""
    n = len(scores)
    if n == 0 or top_k <= 0:
        return []
    k = min(top_k, n)

    selected: list[int] = []
    candidates = set(range(n))

    while len(selected) < k and candidates:
        # Loai truong hop 2 cau trung lap gan nhu y het tu keo diem PageRank cua nhau len qua cao
        non_redundant = [
            idx
            for idx in sorted(candidates)
            if not selected or max(float(sim_matrix[idx, s]) for s in selected) < max_redundancy
        ]
        pool = non_redundant if non_redundant else sorted(candidates)

        best_idx = -1
        best_mmr = -1e9
        for idx in pool:
            relevance = float(scores[idx])
            if not selected:
                redundancy = 0.0
            else:
                redundancy = max(float(sim_matrix[idx, s]) for s in selected)
            mmr_score = lambda_param * relevance - (1.0 - lambda_param) * redundancy
            if mmr_score > best_mmr:
                best_mmr = mmr_score
                best_idx = idx
        if best_idx < 0:
            break
        selected.append(best_idx)
        candidates.remove(best_idx)

    # Giu dung thu tu cau goc de mach kien thuc tu nhien
    return sorted(selected)


def extract_offline_glossary(sentences: list[str], *, max_terms: int = 8) -> list[tuple[str, str]]:
    """Trich tu dong cac thuat ngu co cau truc 'Thuat ngu: giai thich' hoac 'X la khai niem...'."""
    terms: list[tuple[str, str]] = []
    seen: set[str] = set()
    for sent in sentences:
        m = _GLOSSARY_RE.match(sent)
        if not m:
            continue
        term = m.group(1).strip(" -*•")
        definition = m.group(2).strip()
        key = term.lower()
        if key in seen or len(term) < 2 or len(definition) < 12:
            continue
        seen.add(key)
        terms.append((term, definition))
        if len(terms) >= max_terms:
            break
    return terms


def _format_summary_by_style(
    selected_sentences: list[str],
    *,
    style: str,
    title: str | None = None,
) -> str:
    """Dinh dang cac cau da chon theo phong cach hoc tap cua nguoi dung."""
    lines: list[str] = []
    if title:
        lines.append(f"### {unicodedata.normalize('NFC', title).strip()}")
        lines.append("")

    if not selected_sentences:
        return "\n".join(lines).strip()

    if style == "de_cuong":
        for idx, sent in enumerate(selected_sentences, start=1):
            lines.append(f"{idx}. {sent}")
    elif style == "qa":
        for idx, sent in enumerate(selected_sentences, start=1):
            lines.append(f"- **Ý trọng tâm #{idx}:** {sent}")
    elif style == "cornell":
        lines.append("| Ý gợi nhớ (Cue) | Nội dung ghi chú chi tiết (Notes) |")
        lines.append("| :--- | :--- |")
        for idx, sent in enumerate(selected_sentences, start=1):
            cue = f"Điểm #{idx}"
            safe_sent = sent.replace("|", "\\|")
            lines.append(f"| **{cue}** | {safe_sent} |")
    else:  # on_thi_chi_tiet (mac dinh)
        for sent in selected_sentences:
            lines.append(f"- {sent}")

    return "\n".join(lines).strip()


class TextRankMMRSummarizer(BaseSummarizer):
    """Dong co tom tat trich xuat ngoai tuyen: TF-IDF Cosine + PageRank (d=0.85) + MMR (lambda=0.7)."""

    engine_name: str = "TEXTRANK_OFFLINE"

    def __init__(
        self,
        *,
        damping: float = 0.85,
        lambda_mmr: float = 0.70,
        min_sentences: int = 3,
        max_sentences: int = 25,
    ) -> None:
        self.damping = damping
        self.lambda_mmr = lambda_mmr
        self.min_sentences = min_sentences
        self.max_sentences = max_sentences

    def summarize_text(
        self,
        text: str,
        *,
        config: SummaryStyleConfig | None = None,
        title: str | None = None,
        top_k: int | None = None,
    ) -> SummaryOutput:
        cfg = config or SummaryStyleConfig()
        sentences = split_vietnamese_sentences(text)
        tokens_in = count_tokens(text)

        if not sentences:
            return SummaryOutput(
                markdown="",
                engine_used=self.engine_name,
                key_points=[],
                glossary_terms=[],
                selected_sentence_indices=[],
                tokens_in=tokens_in,
                tokens_out=0,
            )

        if top_k is not None:
            target_k = max(1, min(len(sentences), top_k))
        else:
            raw_k = int(math.ceil(len(sentences) * cfg.target_ratio))
            target_k = max(min(self.min_sentences, len(sentences)), min(self.max_sentences, raw_k))

        sim_matrix = build_tfidf_cosine_matrix(sentences)
        scores = score_sentences_textrank(sentences, sim_matrix, damping=self.damping)
        selected_indices = select_sentences_mmr(
            scores,
            sim_matrix,
            top_k=target_k,
            lambda_param=self.lambda_mmr,
        )
        selected_sentences = [sentences[i] for i in selected_indices]
        markdown = _format_summary_by_style(selected_sentences, style=cfg.phong_cach, title=title)
        glossary = extract_offline_glossary(sentences)

        return SummaryOutput(
            markdown=markdown,
            engine_used=self.engine_name,
            key_points=selected_sentences,
            glossary_terms=glossary,
            selected_sentence_indices=selected_indices,
            tokens_in=tokens_in,
            tokens_out=count_tokens(markdown),
        )
