"""Pipeline 4 pha tich hop vao ARQ Worker: Quet & Loc 3 nhom -> Trich xuat -> Tom tat -> Bien dich + Verifier (ACID + SSE + Cancel)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import logging
from pathlib import Path
import re
import time
from typing import Any, Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.core.config import get_settings
from backend.core.database import transactional_scope
from backend.core.redis_client import get_sync_redis, key_job_cancel, key_job_progress
from backend.crawler.tree_crawler import parse_course_tree_html
from backend.crawler.vle_connector import storage_state_to_httpx_cookies
from backend.exporter.md_compiler import (
    ActionChecklistItem,
    CompiledChapter,
    CompiledLessonSection,
    CourseMarkdownInput,
    InfographicEmbedSpec,
    SkippedOrFailedItem,
    compile_course_markdown,
)
from backend.exporter.md_verifier import verify_compiled_markdown
from backend.models.models import (
    AuditLog,
    CauHinhTomTat,
    ChuongMuc,
    DoanNoiDung,
    KhoaHoc,
    PhienQuet,
    TaiLieuMarkdown,
    TaiNguyen,
)
from backend.parsers.chunker import chunk_markdown_semantically
from backend.parsers.cleaner import clean_document_markdown
from backend.parsers.html_parser import parse_html_lesson
from backend.parsers.infographic_parser import analyze_infographic_file, preserve_infographic_asset
from backend.parsers.office_parser import parse_office_file
from backend.parsers.pdf_parser import parse_pdf_file
from backend.parsers.video_parser import parse_audio_or_voice, parse_video_multimodal
from backend.services.vle_session_service import load_vle_session
from backend.summarizer.base import SummarySourceItem, SummaryStyleConfig
from backend.summarizer.hybrid import HybridSummarizer
from backend.summarizer.llm_client import LLMClient, LLMClientConfig
from backend.summarizer.map_reduce import LLMMapReduceSummarizer
from backend.summarizer.textrank import TextRankMMRSummarizer, extract_offline_glossary, split_vietnamese_sentences


logger = logging.getLogger("vle_worker.pipeline")


class ScanCancelledError(Exception):
    """Nem ra khi phien quet nhan tin hieu huy job_cancel:{scan_id} tren Redis."""


@dataclass(frozen=True)
class FetchedResourcePayload:
    """Du lieu tai nguyen da tai/cung cap cho bo trich xuat da phuong thuc."""

    raw_bytes: bytes | None = None
    html_text: str | None = None
    markdown_text: str | None = None
    subtitle_text: str | None = None
    local_file_path: Path | None = None
    mime_type: str | None = None
    filename: str | None = None


ResourceFetcher = Callable[[TaiNguyen, list[dict[str, Any]]], FetchedResourcePayload]


def _key_last_progress(scan_id: int) -> str:
    return f"job_progress_last:{scan_id}"


def is_scan_cancelled(scan_id: int, redis_client: Any | None = None) -> bool:
    """Kiem tra co huy phien quet job_cancel:{scan_id} tren Redis."""
    r = redis_client or get_sync_redis()
    try:
        val = r.get(key_job_cancel(scan_id))
        return bool(val)
    except Exception:
        return False


def publish_scan_progress(
    scan_id: int,
    *,
    phase: str,
    status: str,
    percent: int,
    message: str,
    detail: dict[str, Any] | None = None,
    redis_client: Any | None = None,
) -> dict[str, Any]:
    """Publish su kien tien do realtime qua Redis Pub/Sub (job_progress:{scan_id}) cho SSE."""
    r = redis_client or get_sync_redis()
    clamped = max(0, min(100, int(percent)))
    event = {
        "scan_id": scan_id,
        "phase": phase,
        "status": status,
        "percent": clamped,
        "message": message,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if detail:
        event["detail"] = detail
    payload = json.dumps(event, ensure_ascii=False)
    try:
        r.publish(key_job_progress(scan_id), payload)
        r.setex(_key_last_progress(scan_id), 3600, payload)
    except Exception as exc:
        logger.warning("Khong the publish tien do Redis cho scan %s: %s", scan_id, exc)
    return event


def _check_cancel_or_raise(scan_id: int, redis_client: Any | None = None) -> None:
    if is_scan_cancelled(scan_id, redis_client=redis_client):
        raise ScanCancelledError(f"Phien quet #{scan_id} da duoc yeu cau huy.")


def _update_scan_status(
    scan_id: int,
    *,
    status: str,
    percent: int,
    error_message: str | None = None,
    started_at: datetime | None = None,
    finished_at: datetime | None = None,
    duration_ms: int | None = None,
) -> None:
    with transactional_scope() as db:
        scan = db.get(PhienQuet, scan_id)
        if scan is None:
            return
        scan.trang_thai = status
        scan.tien_do_phan_tram = max(0, min(100, int(percent)))
        if error_message is not None:
            scan.thong_bao_loi = error_message
        if started_at is not None and scan.bat_dau_luc is None:
            scan.bat_dau_luc = started_at
        if finished_at is not None:
            scan.ket_thuc_luc = finished_at
        if duration_ms is not None:
            scan.thoi_gian_xu_ly_ms = max(0, int(duration_ms))


def _map_profile_to_style_config(profile: CauHinhTomTat | None) -> SummaryStyleConfig:
    if profile is None:
        return SummaryStyleConfig(phong_cach="on_thi_chi_tiet", do_dai="chi_tiet", ngon_ngu="vi")
    style_map = {
        "chi_tiet": "on_thi_chi_tiet",
        "de_cuong": "de_cuong",
        "qa_flashcard": "qa",
        "cornell": "cornell",
    }
    length_map = {
        "ngan": "ngan",
        "trung_binh": "trung_binh",
        "day_du": "chi_tiet",
    }
    return SummaryStyleConfig(
        phong_cach=style_map.get(profile.phong_cach, "on_thi_chi_tiet"),
        do_dai=length_map.get(profile.do_chi_tiet, "chi_tiet"),
        ngon_ngu=profile.ngon_ngu_dau_ra or "vi",
        extra_instructions=profile.template_prompt or "",
    )


def _slugify_filename(title: str, course_code: str | None, version: int) -> str:
    base = (course_code or title or "khoa_hoc").strip().lower()
    base = re.sub(r"[^\w\-]+", "_", base, flags=re.UNICODE).strip("_")[:80] or "khoa_hoc"
    return f"{base}_v{version}.md"


async def _extract_single_resource(
    tn: TaiNguyen,
    scan: PhienQuet,
    payload: FetchedResourcePayload,
    *,
    work_dir: Path,
) -> tuple[str, str, str | None, str | None, int | None]:
    """Trich xuat 1 TaiNguyen -> (clean_markdown, trang_thai_trich_xuat, asset_path, asset_mime_type, size_bytes)."""
    loai = tn.loai_tai_nguyen

    # Truong hop da cung cap san Markdown (vd: cache / fixture / text thuan)
    if payload.markdown_text is not None and loai != "infographic":
        cleaned = clean_document_markdown(payload.markdown_text).markdown
        size_b = len(payload.markdown_text.encode("utf-8"))
        return cleaned, "thanh_cong", None, None, size_b

    if loai == "html_page":
        html = payload.html_text or (payload.raw_bytes.decode("utf-8", errors="ignore") if payload.raw_bytes else "")
        parsed = parse_html_lesson(html)
        cleaned = clean_document_markdown(parsed.markdown).markdown
        return cleaned, "thanh_cong", None, None, len(html.encode("utf-8"))

    if loai == "infographic":
        raw_bytes = payload.raw_bytes
        if raw_bytes is None and payload.local_file_path and payload.local_file_path.exists():
            raw_bytes = payload.local_file_path.read_bytes()
        if not raw_bytes:
            raise ValueError("Khong co du lieu anh goc cho tai nguyen Infographic.")

        stored = await preserve_infographic_asset(
            raw_bytes,
            user_id=scan.nguoi_dung_id,
            scan_id=scan.id,
            name_hint=f"tn_{tn.id}",
        )
        # Phan tich anh (hoac dung markdown_text du phong neu co)
        if payload.markdown_text:
            text_md = clean_document_markdown(payload.markdown_text).markdown
        else:
            analyzed = analyze_infographic_file(stored.absolute_path)
            text_md = clean_document_markdown(analyzed.extracted_markdown).markdown
        return (
            text_md or f"Infographic: {tn.tieu_de}",
            "vision_analyzed",
            stored.relative_path,
            stored.mime_type,
            stored.size_bytes,
        )

    if loai == "pdf":
        pdf_path = payload.local_file_path
        if pdf_path is None and payload.raw_bytes is not None:
            pdf_path = work_dir / f"tn_{tn.id}.pdf"
            pdf_path.write_bytes(payload.raw_bytes)
        if pdf_path is None or not pdf_path.exists():
            raise ValueError("Khong co tep PDF de trich xuat.")
        res_pdf = parse_pdf_file(
            pdf_path,
            pdf_engine=scan.pdf_engine,
            enable_ocr=scan.bao_gom_ocr,
        )
        status = "ocr_fallback" if res_pdf.ocr_pages > 0 else "thanh_cong"
        cleaned = clean_document_markdown(res_pdf.markdown).markdown
        return cleaned, status, None, None, pdf_path.stat().st_size

    if loai in {"docx", "pptx", "xlsx"}:
        off_path = payload.local_file_path
        if off_path is None and payload.raw_bytes is not None:
            off_path = work_dir / f"tn_{tn.id}.{loai}"
            off_path.write_bytes(payload.raw_bytes)
        if off_path is None or not off_path.exists():
            raise ValueError(f"Khong co tep {loai} de trich xuat.")
        res_off = parse_office_file(off_path)
        cleaned = clean_document_markdown(res_off.markdown).markdown
        return cleaned, "thanh_cong", None, None, off_path.stat().st_size

    if loai in {"video", "voice"}:
        if not scan.phan_tich_video_voice:
            return f"*(Bỏ qua phân tích âm thanh/hình ảnh theo cấu hình phiên quét)*: {tn.tieu_de}", "bo_qua", None, None, 0
        if payload.subtitle_text and payload.local_file_path is None:
            audio_res = parse_audio_or_voice(subtitle_text=payload.subtitle_text)
            cleaned = clean_document_markdown(audio_res.markdown).markdown
            return cleaned, "asr_transcribed", None, None, len(payload.subtitle_text.encode("utf-8"))
        if payload.local_file_path and payload.local_file_path.exists():
            if loai == "video":
                v_res = parse_video_multimodal(
                    payload.local_file_path,
                    title=tn.tieu_de,
                    subtitle_text=payload.subtitle_text,
                    work_dir=work_dir,
                )
                return clean_document_markdown(v_res.markdown).markdown, "asr_transcribed", None, None, payload.local_file_path.stat().st_size
            a_res = parse_audio_or_voice(
                payload.local_file_path,
                subtitle_text=payload.subtitle_text,
                work_dir=work_dir,
            )
            return clean_document_markdown(a_res.markdown).markdown, "asr_transcribed", None, None, payload.local_file_path.stat().st_size
        raise ValueError("Khong co phu de hoac tep Video/Voice de trich xuat.")

    # Fallback HTML / text
    if payload.html_text:
        parsed = parse_html_lesson(payload.html_text)
        return clean_document_markdown(parsed.markdown).markdown, "thanh_cong", None, None, len(payload.html_text.encode("utf-8"))
    if payload.raw_bytes:
        text = payload.raw_bytes.decode("utf-8", errors="ignore")
        return clean_document_markdown(text).markdown, "thanh_cong", None, None, len(payload.raw_bytes)
    raise ValueError(f"Khong ho tro dinh dang hoac thieu du lieu cho '{loai}'.")


def _resolve_summarizer(scan: PhienQuet, llm_client: LLMClient | None = None):
    mode = (scan.che_do_tom_tat or "TEXTRANK_OFFLINE").upper()
    if mode == "TEXTRANK_OFFLINE":
        return TextRankMMRSummarizer(damping=0.85, lambda_mmr=0.70), "TEXTRANK_OFFLINE"

    active_client = llm_client
    if active_client is None and scan.nha_cung_cap_llm != "none":
        try:
            cfg = LLMClientConfig.from_settings(
                provider=scan.nha_cung_cap_llm,
                model=scan.ten_model_llm,
            )
            active_client = LLMClient(cfg)
        except Exception as exc:
            logger.warning(
                "Khong khoi tao duoc LLMClient (%s), tu dong du phong sang TEXTRANK_OFFLINE: %s",
                scan.nha_cung_cap_llm,
                exc,
            )
            active_client = None

    if active_client is None:
        return TextRankMMRSummarizer(damping=0.85, lambda_mmr=0.70), "TEXTRANK_OFFLINE"
    if mode == "HYBRID":
        return HybridSummarizer(active_client), "HYBRID"
    return LLMMapReduceSummarizer(active_client), "LLM_MAP_REDUCE"


async def _run_summarize_and_compile_phases(
    scan_id: int,
    *,
    llm_client: LLMClient | None = None,
    redis_client: Any | None = None,
    t0: float | None = None,
) -> dict[str, Any]:
    """Chay chung Pha 3 (Tom tat) va Pha 4 (Bien dich + 6-rule Verifier + Luu ACID) cho ca Scan va Resummarize."""
    start_ts = t0 if t0 is not None else time.monotonic()
    settings = get_settings()
    asset_root = Path(settings.asset_root)

    _check_cancel_or_raise(scan_id, redis_client=redis_client)
    _update_scan_status(scan_id, status="dang_tom_tat", percent=62)
    publish_scan_progress(
        scan_id,
        phase="summarize",
        status="dang_tom_tat",
        percent=62,
        message="Đang chạy động cơ tóm tắt học liệu...",
        redis_client=redis_client,
    )

    # Doc toan bo cay ChuongMuc + TaiNguyen + DoanNoiDung tu PostgreSQL
    with transactional_scope() as db:
        scan = db.execute(
            select(PhienQuet)
            .options(
                selectinload(PhienQuet.khoa_hoc),
                selectinload(PhienQuet.cau_hinh),
                selectinload(PhienQuet.chuong_mucs)
                .selectinload(ChuongMuc.tai_nguyens)
                .selectinload(TaiNguyen.doan_noi_dungs),
            )
            .where(PhienQuet.id == scan_id)
        ).scalar_one()

        style_cfg = _map_profile_to_style_config(scan.cau_hinh)
        summarizer, actual_engine = _resolve_summarizer(scan, llm_client=llm_client)

        course = scan.khoa_hoc
        course_title = course.ten_khoa_hoc
        course_code = course.ma_khoa_hoc or ""
        course_url = course.course_url
        semester = course.hoc_ky or ""
        lecturer = course.giang_vien or ""
        embed_mode = scan.che_do_nhung_anh
        user_id = scan.nguoi_dung_id

        chapters_data: list[dict[str, Any]] = []
        for ch in sorted(scan.chuong_mucs, key=lambda c: c.thu_tu):
            res_list = []
            for tn in sorted(ch.tai_nguyens, key=lambda t: t.id):
                chunks_sorted = sorted(tn.doan_noi_dungs, key=lambda d: d.thu_tu_doan)
                combined_clean = "\n\n".join(c.noi_dung_sach for c in chunks_sorted if c.noi_dung_sach.strip())
                res_list.append(
                    {
                        "id": tn.id,
                        "title": tn.tieu_de,
                        "loai": tn.loai_tai_nguyen,
                        "action": tn.hanh_dong_xu_ly,
                        "url": tn.nguon_url,
                        "deadline": tn.deadline_luc.strftime("%d/%m/%Y %H:%M") if tn.deadline_luc else None,
                        "status": tn.trang_thai_trich_xuat,
                        "error": tn.ghi_chu_loi,
                        "asset_path": tn.asset_path,
                        "asset_mime": tn.asset_mime_type,
                        "clean_markdown": combined_clean,
                        "chunk_ids": [c.id for c in chunks_sorted],
                    }
                )
            chapters_data.append(
                {
                    "id": ch.id,
                    "order": ch.thu_tu,
                    "title": ch.tieu_de,
                    "resources": res_list,
                }
            )

    action_items: list[ActionChecklistItem] = []
    skipped_items: list[SkippedOrFailedItem] = []
    failed_items: list[SkippedOrFailedItem] = []
    compiled_chapters: list[CompiledChapter] = []
    glossary_pool: list[tuple[str, str]] = []
    chapter_summary_pairs: list[tuple[str, str]] = []
    chapter_db_updates: dict[int, str] = {}
    source_word_count = 0
    summarized_count = 0
    expected_infographic_targets: list[str] = []
    existing_relative_paths: set[str] = set()

    total_ch = max(1, len(chapters_data))
    for ch_idx, ch in enumerate(chapters_data, start=1):
        _check_cancel_or_raise(scan_id, redis_client=redis_client)

        lessons: list[CompiledLessonSection] = []
        chapter_source_items: list[SummarySourceItem] = []

        for r in ch["resources"]:
            act = r["action"]
            if act in {"danh_dau_bai_thi", "danh_dau_nop_bai", "danh_dau_thao_luan"}:
                action_items.append(
                    ActionChecklistItem(
                        title=r["title"],
                        action_type=act,
                        vle_url=r["url"],
                        chapter_title=ch["title"],
                        deadline_text=r["deadline"],
                        resource_id=r["id"],
                    )
                )
                continue

            if act == "bo_qua" or r["status"] == "bo_qua":
                skipped_items.append(
                    SkippedOrFailedItem(
                        title=r["title"],
                        chapter_title=ch["title"],
                        status="bo_qua",
                        reason=r["error"] or "Bỏ qua theo bộ lọc tài nguyên (nhóm SKIP)",
                        vle_url=r["url"],
                    )
                )
                continue

            if r["status"] == "loi" or not r["clean_markdown"].strip():
                failed_items.append(
                    SkippedOrFailedItem(
                        title=r["title"],
                        chapter_title=ch["title"],
                        status="loi",
                        reason=r["error"] or "Không trích xuất được nội dung văn bản",
                        vle_url=r["url"],
                    )
                )
                continue

            source_word_count += len(re.findall(r"\S+", r["clean_markdown"]))
            summarized_count += 1
            chapter_source_items.append(
                SummarySourceItem(
                    title=r["title"],
                    resource_type=r["loai"],
                    markdown=r["clean_markdown"],
                    chapter_title=ch["title"],
                    resource_id=r["id"],
                    vle_url=r["url"],
                )
            )

            # Tom tat rieng tung hoc lieu (nhat la Infographic, Video, PDF de giu mach ranh mach)
            if hasattr(summarizer, "asummarize_text"):
                lesson_out = await summarizer.asummarize_text(
                    r["clean_markdown"], config=style_cfg, title=None
                )
            else:
                lesson_out = summarizer.summarize_text(
                    r["clean_markdown"], config=style_cfg, title=None
                )
            glossary_pool.extend(lesson_out.glossary_terms)

            info_spec: InfographicEmbedSpec | None = None
            if r["loai"] == "infographic" and r["asset_path"]:
                local_img = (asset_root / r["asset_path"]).resolve()
                filename = Path(r["asset_path"]).name
                rel_zip = f"assets/infographics/{filename}"
                img_bytes = local_img.read_bytes() if local_img.exists() else None
                info_spec = InfographicEmbedSpec(
                    title=r["title"],
                    relative_zip_path=rel_zip,
                    mime_type=r["asset_mime"] or "image/png",
                    resource_id=r["id"],
                    local_file_path=local_img if local_img.exists() else None,
                    image_bytes=img_bytes,
                )
                if embed_mode == "relative_zip":
                    expected_infographic_targets.append(rel_zip)
                    existing_relative_paths.add(rel_zip)

            lessons.append(
                CompiledLessonSection(
                    title=r["title"],
                    resource_type=r["loai"],
                    summary_markdown=lesson_out.markdown,
                    vle_url=r["url"],
                    infographic=info_spec,
                )
            )

        ch_summary_md = ""
        if chapter_source_items:
            if hasattr(summarizer, "asummarize_chapter"):
                ch_out = await summarizer.asummarize_chapter(
                    ch["title"], chapter_source_items, config=style_cfg
                )
            else:
                ch_out = summarizer.summarize_chapter(
                    ch["title"], chapter_source_items, config=style_cfg
                )
            ch_summary_md = ch_out.markdown
            glossary_pool.extend(ch_out.glossary_terms)
            chapter_summary_pairs.append((ch["title"], ch_summary_md))
            chapter_db_updates[ch["id"]] = ch_summary_md

        if lessons or ch_summary_md:
            compiled_chapters.append(
                CompiledChapter(
                    title=ch["title"],
                    order_index=ch["order"],
                    summary_markdown=ch_summary_md if not lessons else "",
                    lessons=lessons,
                )
            )

        pct = 62 + int((ch_idx / total_ch) * 23)
        publish_scan_progress(
            scan_id,
            phase="summarize",
            status="dang_tom_tat",
            percent=pct,
            message=f"Đã tóm tắt xong chương {ch_idx}/{total_ch}: {ch['title']}",
            redis_client=redis_client,
        )

    # Tang 3: Course Synthesis (neu dung LLM/Hybrid) hoac tong hop offline
    overview_md = ""
    mermaid_map = ""
    if hasattr(summarizer, "asynthesize_course") and chapter_summary_pairs:
        synth = await summarizer.asynthesize_course(
            course_title, chapter_summary_pairs, config=style_cfg
        )
        overview_md = synth.overview_markdown
        mermaid_map = synth.mermaid_map
        glossary_pool.extend(synth.glossary_terms)
    elif chapter_summary_pairs:
        overview_md = "\n".join(
            f"- **{ch_t}**: Đã tổng hợp và hệ thống hóa kiến thức trọng tâm."
            for ch_t, _ in chapter_summary_pairs
        )
        if not glossary_pool:
            all_text = "\n".join(md for _, md in chapter_summary_pairs)
            glossary_pool = extract_offline_glossary(split_vietnamese_sentences(all_text))

    # Pha 4: Bien dich Markdown & Kiem chung 6 quy tac
    _check_cancel_or_raise(scan_id, redis_client=redis_client)
    publish_scan_progress(
        scan_id,
        phase="compile_verify",
        status="dang_tom_tat",
        percent=90,
        message="Đang biên dịch tệp Markdown và chạy 6 quy tắc kiểm chứng chất lượng...",
        redis_client=redis_client,
    )

    compiled = compile_course_markdown(
        CourseMarkdownInput(
            course_title=course_title,
            course_code=course_code,
            vle_url=course_url,
            semester=semester,
            lecturer=lecturer,
            summary_engine=actual_engine,
            style=style_cfg.phong_cach,
            infographic_embed_mode=embed_mode,
            overview_markdown=overview_md,
            mermaid_map=mermaid_map,
            action_items=action_items,
            chapters=compiled_chapters,
            glossary_terms=glossary_pool,
            skipped_items=skipped_items,
            failed_items=failed_items,
            source_word_count=source_word_count,
        )
    )

    verification = verify_compiled_markdown(
        compiled.markdown,
        expected_infographics=expected_infographic_targets,
        existing_relative_paths=existing_relative_paths,
        expected_action_titles=[item.title for item in action_items],
        source_word_count=source_word_count,
        summarized_count=summarized_count,
        failed_count=len(failed_items),
    )

    # Giao dich ACID luu TaiLieuMarkdown + cap nhat ChuongMuc + PhienQuet + KhoaHoc + AuditLog
    elapsed_ms = max(0, int((time.monotonic() - start_ts) * 1000))
    now_utc = datetime.now(timezone.utc)
    clamped_ratio = Decimal(str(min(9.9999, max(0.0, verification.compression_ratio)))).quantize(
        Decimal("0.0001")
    )
    clamped_cov = Decimal(str(min(100.0, max(0.0, verification.effective_coverage_pct)))).quantize(
        Decimal("0.01")
    )

    with transactional_scope() as db:
        scan = db.get(PhienQuet, scan_id)
        if scan is None:
            raise ValueError(f"Khong tim thay PhienQuet #{scan_id}")

        for ch_id, ch_md in chapter_db_updates.items():
            ch_obj = db.get(ChuongMuc, ch_id)
            if ch_obj is not None:
                ch_obj.tom_tat_chuong = ch_md

        max_ver = db.execute(
            select(func.coalesce(func.max(TaiLieuMarkdown.phien_ban), 0)).where(
                TaiLieuMarkdown.phien_quet_id == scan_id
            )
        ).scalar_one()
        next_ver = int(max_ver) + 1

        md_record = TaiLieuMarkdown(
            phien_quet_id=scan.id,
            khoa_hoc_id=scan.khoa_hoc_id,
            phien_ban=next_ver,
            ten_file=_slugify_filename(course_title, course_code, next_ver),
            noi_dung_md=compiled.markdown,
            tong_so_tu_goc=source_word_count,
            tong_so_tu_md=verification.summary_word_count,
            ty_le_nen=clamped_ratio,
            do_phu_nguon_phan_tram=clamped_cov,
            checksum_sha256=verification.sha256,
        )
        db.add(md_record)
        db.flush()
        markdown_id = md_record.id

        course_obj = db.get(KhoaHoc, scan.khoa_hoc_id)
        if course_obj is not None:
            course_obj.lan_quet_cuoi = now_utc

        scan.trang_thai = "hoan_tat"
        scan.tien_do_phan_tram = 100
        scan.ket_thuc_luc = now_utc
        scan.thoi_gian_xu_ly_ms = elapsed_ms
        scan.thong_bao_loi = None if verification.passed else "; ".join(verification.errors[:3])

        db.add(
            AuditLog(
                actor_username=f"user:{user_id}",
                actor_role="system",
                action="SCAN_PIPELINE_COMPLETED",
                target_entity="phien_quet",
                target_id=str(scan.id),
                summary=(
                    f"markdown_id={markdown_id}, version={next_ver}, engine={actual_engine}, "
                    f"verifier_passed={verification.passed}, sha256={verification.sha256[:16]}"
                ),
            )
        )

    publish_scan_progress(
        scan_id,
        phase="done",
        status="hoan_tat",
        percent=100,
        message="Hoàn tất biên dịch và kiểm chứng tệp Markdown!",
        detail={
            "markdown_id": markdown_id,
            "version": next_ver,
            "verifier_passed": verification.passed,
            "sha256": verification.sha256,
        },
        redis_client=redis_client,
    )

    return {
        "status": "hoan_tat",
        "scan_id": scan_id,
        "markdown_id": markdown_id,
        "version": next_ver,
        "verifier_passed": verification.passed,
        "verification": verification.to_dict(),
    }


async def run_scan_pipeline(
    ctx: dict[str, Any],
    scan_id: int,
    *,
    selected_chapter_orders: list[int] | None = None,
    action_overrides: dict[str, str] | None = None,
    course_html: str | None = None,
    resource_fetcher: ResourceFetcher | None = None,
    llm_client: LLMClient | None = None,
    redis_client: Any | None = None,
) -> dict[str, Any]:
    """ARQ Task chinh: dieu phoi tron ven 4 pha (Quet & Loc 3 nhom -> Trich xuat -> Tom tat -> Bien dich/Verifier)."""
    t0 = time.monotonic()
    r = redis_client or get_sync_redis()
    settings = get_settings()
    work_dir = Path(settings.tmp_download_dir) / f"scan_{scan_id}"
    work_dir.mkdir(parents=True, exist_ok=True)

    try:
        _check_cancel_or_raise(scan_id, redis_client=r)
        _update_scan_status(scan_id, status="dang_quet", percent=5, started_at=datetime.now(timezone.utc))
        publish_scan_progress(
            scan_id,
            phase="crawl_filter",
            status="dang_quet",
            percent=5,
            message="Bắt đầu Pha 1: Quét cây mục lục & phân loại 3 nhóm tài nguyên...",
            redis_client=r,
        )

        # Doc thong tin phien quet & cookie VLE (neu co)
        with transactional_scope() as db:
            scan = db.execute(
                select(PhienQuet)
                .options(selectinload(PhienQuet.khoa_hoc), selectinload(PhienQuet.chuong_mucs))
                .where(PhienQuet.id == scan_id)
            ).scalar_one()
            user_id = scan.nguoi_dung_id
            course_url = scan.khoa_hoc.course_url
            bo_qua_mac_dinh = scan.bo_qua_mac_dinh
            has_existing_chapters = len(scan.chuong_mucs) > 0

        storage_state = load_vle_session(user_id)
        cookies = storage_state.get("cookies", []) if storage_state else []
        httpx_cookies = storage_state_to_httpx_cookies(storage_state) if storage_state else {}

        # Pha 1: Tao cay ChuongMuc & TaiNguyen neu chua duoc luu truoc
        from backend.crawler.file_downloader import download_file_safely
        from backend.crawler.rate_limiter import TokenBucketRateLimiter

        rate_limiter = TokenBucketRateLimiter(
            rate_per_second=settings.vle_rate_limit_rps,
            burst=settings.vle_rate_limit_burst,
        )

        if not has_existing_chapters:
            html_src = course_html
            if html_src is None:
                course_html_path = work_dir / "course_page.html"
                dl_res = await download_file_safely(
                    course_url,
                    course_html_path,
                    cookies=httpx_cookies,
                    rate_limiter=rate_limiter,
                    allow_media_hosts=False,
                )
                html_src = dl_res.path.read_text(encoding="utf-8", errors="ignore")

            parsed_sections = parse_course_tree_html(
                html_src,
                base_url=course_url,
                bo_qua_mac_dinh=bo_qua_mac_dinh,
                manual_overrides=action_overrides,
            )
            selected_set = set(selected_chapter_orders) if selected_chapter_orders is not None else None

            with transactional_scope() as db:
                for ch_node in parsed_sections:
                    if selected_set is not None and ch_node.thu_tu not in selected_set:
                        continue
                    ch_row = ChuongMuc(
                        phien_quet_id=scan_id,
                        thu_tu=ch_node.thu_tu,
                        tieu_de=ch_node.tieu_de,
                        mo_ta=ch_node.mo_ta,
                    )
                    db.add(ch_row)
                    db.flush()

                    for res_node in ch_node.tai_nguyens:
                        if res_node.hanh_dong_xu_ly == "bo_qua":
                            init_status = "bo_qua"
                        elif res_node.nhom_xu_ly == "ACTION_ONLY":
                            init_status = "chi_danh_dau"
                        else:
                            init_status = "thanh_cong"

                        db.add(
                            TaiNguyen(
                                chuong_muc_id=ch_row.id,
                                vle_resource_id=res_node.vle_resource_id,
                                loai_tai_nguyen=res_node.loai_tai_nguyen,
                                hanh_dong_xu_ly=res_node.hanh_dong_xu_ly,
                                tieu_de=res_node.tieu_de,
                                nguon_url=res_node.nguon_url,
                                deadline_luc=res_node.deadline_luc,
                                trang_thai_trich_xuat=init_status,
                                ghi_chu_loi=res_node.ly_do if init_status == "bo_qua" else None,
                            )
                        )

        publish_scan_progress(
            scan_id,
            phase="crawl_filter",
            status="dang_quet",
            percent=25,
            message="Hoàn tất Pha 1: Đã phân loại xong 3 nhóm tài nguyên (SKIP / ACTION_ONLY / SUMMARIZE).",
            redis_client=r,
        )

        # Pha 2: Trich xuat da phuong thuc & Lam sach + Chunking
        _check_cancel_or_raise(scan_id, redis_client=r)
        _update_scan_status(scan_id, status="dang_trich_xuat", percent=28)
        publish_scan_progress(
            scan_id,
            phase="extract",
            status="dang_trich_xuat",
            percent=28,
            message="Bắt đầu Pha 2: Trích xuất học liệu đa phương thức...",
            redis_client=r,
        )

        with transactional_scope() as db:
            target_ids = list(
                db.execute(
                    select(TaiNguyen.id)
                    .join(ChuongMuc, TaiNguyen.chuong_muc_id == ChuongMuc.id)
                    .where(
                        ChuongMuc.phien_quet_id == scan_id,
                        TaiNguyen.hanh_dong_xu_ly == "tom_tat",
                    )
                    .order_by(ChuongMuc.thu_tu, TaiNguyen.id)
                ).scalars()
            )

        total_res = max(1, len(target_ids))
        for idx, tn_id in enumerate(target_ids, start=1):
            _check_cancel_or_raise(scan_id, redis_client=r)

            with transactional_scope() as db:
                tn = db.get(TaiNguyen, tn_id)
                scan_row = db.get(PhienQuet, scan_id)
                if tn is None or scan_row is None:
                    continue

                try:
                    if resource_fetcher is not None:
                        payload = resource_fetcher(tn, cookies)
                    else:
                        dl_dest = work_dir / f"raw_tn_{tn.id}.bin"
                        dl_res = await download_file_safely(
                            tn.nguon_url,
                            dl_dest,
                            cookies=httpx_cookies,
                            rate_limiter=rate_limiter,
                            max_bytes=settings.max_video_size_mb * 1024 * 1024
                            if tn.loai_tai_nguyen in {"video", "voice"}
                            else settings.max_file_size_mb * 1024 * 1024,
                        )
                        payload = FetchedResourcePayload(
                            local_file_path=dl_res.path,
                            raw_bytes=dl_res.path.read_bytes(),
                            mime_type=dl_res.content_type,
                        )

                    clean_md, extract_status, asset_rel, asset_mime, size_b = await _extract_single_resource(
                        tn, scan_row, payload, work_dir=work_dir
                    )
                    tn.trang_thai_trich_xuat = extract_status
                    tn.asset_path = asset_rel
                    tn.asset_mime_type = asset_mime
                    tn.dung_luong_bytes = size_b
                    tn.content_hash = hashlib.sha256(clean_md.encode("utf-8")).hexdigest() if clean_md else None
                    tn.ghi_chu_loi = None

                    # Xoa chunk cu (neu chay lai) va luu Semantic Chunks moi
                    for old_chunk in list(tn.doan_noi_dungs):
                        db.delete(old_chunk)
                    db.flush()

                    chunks = chunk_markdown_semantically(clean_md, max_tokens=2000, overlap_tokens=150)
                    for ch_obj in chunks:
                        db.add(
                            DoanNoiDung(
                                tai_nguyen_id=tn.id,
                                thu_tu_doan=ch_obj.index,
                                tieu_de_muc=(ch_obj.breadcrumb or tn.tieu_de)[:300],
                                noi_dung_sach=ch_obj.text,
                                so_token=ch_obj.token_count,
                            )
                        )
                    msg = f"Đã trích xuất ({extract_status}): {tn.tieu_de}"
                except Exception as exc:
                    logger.warning("Loi trich xuat tai nguyen #%s (%s): %s", tn.id, tn.tieu_de, exc)
                    tn.trang_thai_trich_xuat = "loi"
                    tn.ghi_chu_loi = str(exc)[:500]
                    msg = f"Lỗi trích xuất '{tn.tieu_de}' — tiếp tục các học liệu khác."

            pct = 28 + int((idx / total_res) * 32)
            publish_scan_progress(
                scan_id,
                phase="extract",
                status="dang_trich_xuat",
                percent=pct,
                message=msg,
                redis_client=r,
            )

        # Pha 3 & Pha 4: Tom tat -> Bien dich -> Verifier -> Luu ACID
        return await _run_summarize_and_compile_phases(
            scan_id,
            llm_client=llm_client,
            redis_client=r,
            t0=t0,
        )

    except ScanCancelledError as exc:
        elapsed_ms = max(0, int((time.monotonic() - t0) * 1000))
        _update_scan_status(
            scan_id,
            status="da_huy",
            percent=0,
            error_message=str(exc),
            finished_at=datetime.now(timezone.utc),
            duration_ms=elapsed_ms,
        )
        publish_scan_progress(
            scan_id,
            phase="cancelled",
            status="da_huy",
            percent=0,
            message="Phiên quét đã được hủy an toàn theo yêu cầu người dùng.",
            redis_client=r,
        )
        return {"status": "da_huy", "scan_id": scan_id}

    except Exception as exc:
        logger.exception("Phien quet #%s that bai: %s", scan_id, exc)
        elapsed_ms = max(0, int((time.monotonic() - t0) * 1000))
        _update_scan_status(
            scan_id,
            status="that_bai",
            percent=0,
            error_message=str(exc)[:1000],
            finished_at=datetime.now(timezone.utc),
            duration_ms=elapsed_ms,
        )
        publish_scan_progress(
            scan_id,
            phase="failed",
            status="that_bai",
            percent=0,
            message=f"Phiên quét gặp lỗi: {exc}",
            redis_client=r,
        )
        return {"status": "that_bai", "scan_id": scan_id, "error": str(exc)}


async def run_resummarize_pipeline(
    ctx: dict[str, Any],
    scan_id: int,
    *,
    cau_hinh_id: int | None = None,
    che_do_tom_tat: str | None = None,
    nha_cung_cap_llm: str | None = None,
    ten_model_llm: str | None = None,
    che_do_nhung_anh: str | None = None,
    llm_client: LLMClient | None = None,
    redis_client: Any | None = None,
) -> dict[str, Any]:
    """Tai tom tat tu du lieu sach da luu trong PostgreSQL (KHONG quet lai VLE), tao phien ban Markdown moi."""
    t0 = time.monotonic()
    r = redis_client or get_sync_redis()
    try:
        r.delete(key_job_cancel(scan_id))
    except Exception:
        pass

    try:
        with transactional_scope() as db:
            scan = db.get(PhienQuet, scan_id)
            if scan is None:
                raise ValueError(f"Khong tim thay PhienQuet #{scan_id}")
            if cau_hinh_id is not None:
                scan.cau_hinh_id = cau_hinh_id
            if che_do_tom_tat is not None:
                scan.che_do_tom_tat = che_do_tom_tat
            if nha_cung_cap_llm is not None:
                scan.nha_cung_cap_llm = nha_cung_cap_llm
            if ten_model_llm is not None:
                scan.ten_model_llm = ten_model_llm
            if che_do_nhung_anh is not None:
                scan.che_do_nhung_anh = che_do_nhung_anh
            scan.trang_thai = "dang_tom_tat"
            scan.tien_do_phan_tram = 60
            scan.thong_bao_loi = None

        return await _run_summarize_and_compile_phases(
            scan_id,
            llm_client=llm_client,
            redis_client=r,
            t0=t0,
        )
    except ScanCancelledError as exc:
        _update_scan_status(
            scan_id,
            status="da_huy",
            percent=0,
            error_message=str(exc),
            finished_at=datetime.now(timezone.utc),
        )
        return {"status": "da_huy", "scan_id": scan_id}
    except Exception as exc:
        _update_scan_status(
            scan_id,
            status="that_bai",
            percent=0,
            error_message=str(exc)[:1000],
            finished_at=datetime.now(timezone.utc),
        )
        return {"status": "that_bai", "scan_id": scan_id, "error": str(exc)}
