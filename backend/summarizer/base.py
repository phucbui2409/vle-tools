"""Giao dien chuan (Base Protocol & Dataclasses) cho cac dong co tom tat cua VLE-Tool."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


VALID_SUMMARY_STYLES = {"on_thi_chi_tiet", "de_cuong", "qa", "cornell"}
VALID_SUMMARY_LENGTHS = {"ngan", "trung_binh", "chi_tiet"}

LENGTH_TO_RATIO: dict[str, float] = {
    "ngan": 0.25,
    "trung_binh": 0.40,
    "chi_tiet": 0.55,
}


@dataclass(frozen=True)
class SummaryStyleConfig:
    phong_cach: str = "on_thi_chi_tiet"  # on_thi_chi_tiet | de_cuong | qa | cornell
    do_dai: str = "chi_tiet"             # ngan | trung_binh | chi_tiet
    ngon_ngu: str = "vi"                 # vi | en
    compression_ratio: float | None = None
    extra_instructions: str = ""

    @property
    def target_ratio(self) -> float:
        if self.compression_ratio is not None:
            return max(0.10, min(0.85, float(self.compression_ratio)))
        return LENGTH_TO_RATIO.get(self.do_dai, 0.40)


@dataclass(frozen=True)
class SummarySourceItem:
    title: str
    resource_type: str
    markdown: str
    chapter_title: str = ""
    resource_id: int | None = None
    vle_url: str = ""
    infographic_asset_id: int | None = None
    infographic_rel_path: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class SummaryOutput:
    markdown: str
    engine_used: str
    key_points: list[str] = field(default_factory=list)
    glossary_terms: list[tuple[str, str]] = field(default_factory=list)
    selected_sentence_indices: list[int] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0


class BaseSummarizer(ABC):
    """Lop co so cho moi che do tom tat (TEXTRANK_OFFLINE, LLM_MAP_REDUCE, HYBRID)."""

    engine_name: str = "base"

    @abstractmethod
    def summarize_text(
        self,
        text: str,
        *,
        config: SummaryStyleConfig | None = None,
        title: str | None = None,
    ) -> SummaryOutput:
        """Tom tat 1 don vi van ban Markdown thanh SummaryOutput."""

    def summarize_chapter(
        self,
        chapter_title: str,
        items: list[SummarySourceItem],
        *,
        config: SummaryStyleConfig | None = None,
    ) -> SummaryOutput:
        """Tom tat tap hop hoc lieu trong 1 chuong."""
        merged = "\n\n".join(
            f"### {item.title}\n\n{item.markdown}" for item in items if item.markdown.strip()
        )
        return self.summarize_text(merged, config=config, title=chapter_title)
