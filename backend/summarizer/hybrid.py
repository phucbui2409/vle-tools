"""Che do tom tat HYBRID: rut gon tien xu ly bang TextRank Offline (bao toan code/bang/LaTeX) roi tinh chinh bang LLM Map-Reduce."""

from __future__ import annotations

import asyncio
import unicodedata

from backend.parsers.chunker import count_tokens, split_markdown_into_atomic_blocks
from backend.summarizer.base import (
    BaseSummarizer,
    SummaryOutput,
    SummarySourceItem,
    SummaryStyleConfig,
)
from backend.summarizer.llm_client import LLMClient
from backend.summarizer.map_reduce import CourseSynthesisResult, LLMMapReduceSummarizer
from backend.summarizer.textrank import TextRankMMRSummarizer


class HybridSummarizer(BaseSummarizer):
    """Ket hop TextRank+MMR (giam ~40-50% token thua) voi LLM Map-Reduce de giu chat luong cao voi chi phi thap."""

    engine_name: str = "HYBRID"

    def __init__(
        self,
        llm_client: LLMClient,
        *,
        pre_compress_ratio: float = 0.55,
        min_tokens_for_precompress: int = 120,
        chunk_max_tokens: int = 2000,
        chunk_overlap_tokens: int = 150,
        max_concurrency: int = 4,
    ) -> None:
        self.pre_compress_ratio = max(0.25, min(0.85, pre_compress_ratio))
        self.min_tokens_for_precompress = max(20, min_tokens_for_precompress)
        self.textrank = TextRankMMRSummarizer(damping=0.85, lambda_mmr=0.70, min_sentences=2)
        self.llm_engine = LLMMapReduceSummarizer(
            llm_client,
            chunk_max_tokens=chunk_max_tokens,
            chunk_overlap_tokens=chunk_overlap_tokens,
            max_concurrency=max_concurrency,
        )

    def precompress_markdown(self, raw_markdown: str) -> str:
        """Rut gon van ban dai bang TextRank+MMR nhung LUON bao toan nguyen ven heading, code block, bang va LaTeX $$...$$."""
        norm = unicodedata.normalize("NFC", raw_markdown or "").strip()
        if not norm or count_tokens(norm) < self.min_tokens_for_precompress:
            return norm

        blocks = split_markdown_into_atomic_blocks(norm)
        prose_indices: list[int] = []
        prose_texts: list[str] = []
        for idx, blk in enumerate(blocks):
            if blk.kind == "paragraph":
                prose_indices.append(idx)
                prose_texts.append(blk.text)

        if not prose_texts:
            return norm

        # Chay TextRank tren toan bo khoi van xuoi de chon loc cac cau trong tam nhat
        combined_prose = "\n\n".join(prose_texts)
        tr_cfg = SummaryStyleConfig(
            phong_cach="on_thi_chi_tiet",
            compression_ratio=self.pre_compress_ratio,
        )
        tr_out = self.textrank.summarize_text(combined_prose, config=tr_cfg)
        selected_set = {s.strip() for s in tr_out.key_points if s.strip()}

        rebuilt: list[str] = []
        inserted_prose_fallback = False
        for blk in blocks:
            if blk.kind in {"heading", "code", "latex", "table"}:
                # Tuyet doi bao toan nguyen ven cau truc hoc thuat
                rebuilt.append(blk.text)
            else:
                kept_sents = [s for s in tr_out.key_points if s in blk.text]
                if kept_sents:
                    rebuilt.append(" ".join(kept_sents))
                    inserted_prose_fallback = True
                elif not selected_set:
                    rebuilt.append(blk.text)

        if not inserted_prose_fallback and tr_out.key_points:
            rebuilt.append("\n".join(f"- {s}" for s in tr_out.key_points))

        return "\n\n".join(part for part in rebuilt if part.strip()).strip()

    async def asummarize_text(
        self,
        text: str,
        *,
        config: SummaryStyleConfig | None = None,
        title: str | None = None,
    ) -> SummaryOutput:
        compressed = self.precompress_markdown(text)
        out = await self.llm_engine.asummarize_text(compressed, config=config, title=title)
        return SummaryOutput(
            markdown=out.markdown,
            engine_used=self.engine_name,
            key_points=out.key_points,
            glossary_terms=out.glossary_terms,
            selected_sentence_indices=out.selected_sentence_indices,
            tokens_in=out.tokens_in,
            tokens_out=out.tokens_out,
        )

    async def asummarize_chapter(
        self,
        chapter_title: str,
        items: list[SummarySourceItem],
        *,
        config: SummaryStyleConfig | None = None,
    ) -> SummaryOutput:
        merged = "\n\n".join(
            f"## {item.title} ({item.resource_type})\n\n{item.markdown}"
            for item in items
            if item.markdown.strip()
        )
        return await self.asummarize_text(merged, config=config, title=chapter_title)

    async def asynthesize_course(
        self,
        course_title: str,
        chapter_summaries: list[tuple[str, str]],
        *,
        config: SummaryStyleConfig | None = None,
    ) -> CourseSynthesisResult:
        return await self.llm_engine.asynthesize_course(
            course_title, chapter_summaries, config=config
        )

    def summarize_text(
        self,
        text: str,
        *,
        config: SummaryStyleConfig | None = None,
        title: str | None = None,
    ) -> SummaryOutput:
        return asyncio.run(self.asummarize_text(text, config=config, title=title))

    def summarize_chapter(
        self,
        chapter_title: str,
        items: list[SummarySourceItem],
        *,
        config: SummaryStyleConfig | None = None,
    ) -> SummaryOutput:
        return asyncio.run(self.asummarize_chapter(chapter_title, items, config=config))

    def synthesize_course(
        self,
        course_title: str,
        chapter_summaries: list[tuple[str, str]],
        *,
        config: SummaryStyleConfig | None = None,
    ) -> CourseSynthesisResult:
        return asyncio.run(
            self.asynthesize_course(course_title, chapter_summaries, config=config)
        )
