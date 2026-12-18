"""Video & Voice parser: Subtitle .vtt/.srt, FFmpeg WAV 16kHz, VAD, Whisper ASR, Keyframe SSIM/pHash & Timestamp Alignment."""

from __future__ import annotations

from dataclasses import dataclass, field
import io
import mimetypes
from pathlib import Path
import re
import subprocess
from typing import Callable
import unicodedata
import wave

import cv2
import numpy as np
from PIL import Image

from backend.core.config import get_settings
from backend.parsers.pdf_parser import ocr_image_vietnamese


class MediaLimitError(ValueError):
    """Nem ra khi tep Video/Voice vuot gioi han thoi luong, dung luong hoac timeout."""


@dataclass(frozen=True)
class TranscriptSegment:
    start_sec: float
    end_sec: float
    text: str


@dataclass(frozen=True)
class AudioTranscriptResult:
    source: str  # "subtitle" | "whisper_asr" | "custom_asr" | "gemini_native"
    segments: list[TranscriptSegment] = field(default_factory=list)
    speech_windows: list[tuple[float, float]] = field(default_factory=list)
    duration_sec: float = 0.0
    markdown: str = ""


_TS_PATTERN = re.compile(
    r"(?:(\d{1,2}):)?(\d{1,2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d{1,2}):)?(\d{1,2}):(\d{2})[.,](\d{3})"
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def format_timestamp_mmss(seconds: float) -> str:
    """Dinh dang moc thoi gian thanh [mm:ss] hoac [hh:mm:ss]."""
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"[{hours:02d}:{minutes:02d}:{secs:02d}]"
    return f"[{minutes:02d}:{secs:02d}]"


def _hms_to_seconds(h: str | None, m: str, s: str, ms: str) -> float:
    hours = int(h) if h else 0
    return hours * 3600.0 + int(m) * 60.0 + int(s) + int(ms) / 1000.0


def parse_subtitle_text(raw_content: str) -> list[TranscriptSegment]:
    """Phan tich phu de WebVTT (.vtt) hoac SubRip (.srt) thanh danh sach TranscriptSegment."""
    if not raw_content or not raw_content.strip():
        return []

    text = unicodedata.normalize("NFC", raw_content.replace("\r\n", "\n").replace("\r", "\n"))
    blocks = re.split(r"\n{2,}", text)
    segments: list[TranscriptSegment] = []

    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        if lines[0].upper().startswith(("WEBVTT", "NOTE", "STYLE")):
            continue

        ts_idx = -1
        ts_match = None
        for idx, ln in enumerate(lines):
            m = _TS_PATTERN.search(ln)
            if m:
                ts_idx = idx
                ts_match = m
                break
        if ts_match is None:
            continue

        start_s = _hms_to_seconds(*ts_match.groups()[:4])
        end_s = _hms_to_seconds(*ts_match.groups()[4:])
        cue_lines = lines[ts_idx + 1 :]
        body = _HTML_TAG_RE.sub("", " ".join(cue_lines)).strip()
        body = " ".join(body.split())
        if body:
            segments.append(TranscriptSegment(start_sec=start_s, end_sec=end_s, text=body))

    return segments


def format_segments_markdown(segments: list[TranscriptSegment]) -> str:
    lines = [f"- **{format_timestamp_mmss(seg.start_sec)}** {seg.text}" for seg in segments if seg.text.strip()]
    return "\n".join(lines).strip()


def probe_media_duration_seconds(media_path: Path, *, timeout_sec: int = 15) -> float:
    """Dung ffprobe (shell=False) do thoi luong media de chan DoS qua thoi luong cho phep."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    proc = subprocess.run(
        cmd,
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=True,
    )
    raw = (proc.stdout or "").strip()
    return float(raw) if raw and raw != "N/A" else 0.0


def extract_wav_16k_mono(
    media_path: Path,
    output_wav_path: Path,
    *,
    max_duration_min: int | None = None,
    max_file_size_mb: float | None = None,
    timeout_sec: int = 120,
) -> float:
    """Tach va chuan hoa am thanh ve WAV 16kHz mono bang FFmpeg (shell=False, co gioi han dung luong/thoi luong)."""
    settings = get_settings()
    limit_mb = max_file_size_mb if max_file_size_mb is not None else float(settings.max_file_size_mb)
    file_size_mb = media_path.stat().st_size / (1024 * 1024)
    if file_size_mb > limit_mb:
        raise MediaLimitError(
            f"Dung luong media ({file_size_mb:.2f} MB) vuot gioi han cho phep ({limit_mb:.2f} MB)."
        )

    limit_min = max_duration_min if max_duration_min is not None else settings.max_video_duration_min
    duration = probe_media_duration_seconds(media_path)
    if duration > limit_min * 60:
        raise MediaLimitError(
            f"Thoi luong media ({duration / 60:.1f} phut) vuot gioi han cho phep ({limit_min} phut)."
        )

    output_wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(media_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(output_wav_path),
    ]
    subprocess.run(
        cmd,
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=True,
    )
    return duration


def detect_speech_segments_vad(
    wav_path: Path,
    *,
    frame_ms: int = 30,
    rms_threshold: float = 0.015,
    min_speech_sec: float = 0.25,
    merge_gap_sec: float = 0.35,
) -> list[tuple[float, float]]:
    """Phat hien doan co tieng noi (uu tien Silero VAD neu da cai, du phong RMS Energy VAD)."""
    try:
        import torch  # type: ignore
        from silero_vad import get_speech_timestamps, load_silero_vad, read_audio  # type: ignore

        model = load_silero_vad()
        wav = read_audio(str(wav_path), sampling_rate=16000)
        ts = get_speech_timestamps(wav, model, sampling_rate=16000, return_seconds=True)
        return [(float(seg["start"]), float(seg["end"])) for seg in ts]
    except ImportError:
        pass

    # Fallback thuan NumPy: Energy-based VAD tren WAV 16kHz 16-bit PCM
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if len(samples) == 0:
        return []

    frame_len = max(1, int(sr * frame_ms / 1000))
    active_windows: list[tuple[float, float]] = []
    in_speech = False
    seg_start = 0.0

    for offset in range(0, len(samples), frame_len):
        chunk = samples[offset : offset + frame_len]
        rms = float(np.sqrt(np.mean(chunk * chunk))) if len(chunk) > 0 else 0.0
        t_sec = offset / float(sr)
        if rms >= rms_threshold:
            if not in_speech:
                in_speech = True
                seg_start = t_sec
        else:
            if in_speech:
                in_speech = False
                active_windows.append((seg_start, t_sec))

    if in_speech:
        active_windows.append((seg_start, len(samples) / float(sr)))

    # Gop cac cua so gan nhau va loai bo tieng nhieu qua ngan
    merged: list[tuple[float, float]] = []
    for start, end in active_windows:
        if merged and (start - merged[-1][1]) <= merge_gap_sec:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))

    return [(round(s, 2), round(e, 2)) for s, e in merged if (e - s) >= min_speech_sec]


def transcribe_wav_with_whisper(
    wav_path: Path,
    *,
    model_size: str = "medium",
    language: str = "vi",
) -> list[TranscriptSegment]:
    """Chay Faster-Whisper (co bat vad_filter) khi da cai dat trong moi truong ASR."""
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "faster-whisper chua duoc cai dat; su dung phu de .vtt/.srt, asr_fn hoac Gemini Native Multimodal."
        ) from exc

    model = WhisperModel(model_size, device="auto", compute_type="int8")
    raw_segments, _ = model.transcribe(str(wav_path), language=language, vad_filter=True)
    return [
        TranscriptSegment(
            start_sec=float(seg.start),
            end_sec=float(seg.end),
            text=unicodedata.normalize("NFC", seg.text or "").strip(),
        )
        for seg in raw_segments
        if (seg.text or "").strip()
    ]


def parse_audio_or_voice(
    media_path: Path | None = None,
    *,
    subtitle_text: str | None = None,
    work_dir: Path | None = None,
    max_duration_min: int | None = None,
    asr_fn: Callable[[Path, list[tuple[float, float]]], list[TranscriptSegment]] | None = None,
) -> AudioTranscriptResult:
    """Pipeline nhanh Am thanh: uu tien phu de .vtt/.srt -> neu khong co thi FFmpeg WAV 16k -> VAD -> ASR."""
    if subtitle_text and subtitle_text.strip():
        segs = parse_subtitle_text(subtitle_text)
        dur = segs[-1].end_sec if segs else 0.0
        return AudioTranscriptResult(
            source="subtitle",
            segments=segs,
            duration_sec=dur,
            markdown=format_segments_markdown(segs),
        )

    if media_path is None:
        return AudioTranscriptResult(source="subtitle", segments=[], markdown="")

    target_dir = work_dir or media_path.parent
    wav_path = target_dir / f"{media_path.stem}_16k.wav"
    duration = extract_wav_16k_mono(media_path, wav_path, max_duration_min=max_duration_min)
    speech_windows = detect_speech_segments_vad(wav_path)

    if not speech_windows:
        return AudioTranscriptResult(
            source="whisper_asr" if asr_fn is None else "custom_asr",
            segments=[],
            speech_windows=[],
            duration_sec=duration,
            markdown="",
        )

    if asr_fn is not None:
        segments = asr_fn(wav_path, speech_windows)
        src = "custom_asr"
    else:
        segments = transcribe_wav_with_whisper(wav_path)
        src = "whisper_asr"

    return AudioTranscriptResult(
        source=src,
        segments=segments,
        speech_windows=speech_windows,
        duration_sec=duration,
        markdown=format_segments_markdown(segments),
    )


# ---------------------------------------------------------------------------
# Part 2: Keyframe extraction (SSIM + pHash + Laplacian) & Timestamp Alignment
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class KeyframeSlide:
    index: int
    timestamp_sec: float
    sharpness: float
    ssim_prev: float | None
    phash_distance_prev: int | None
    visual_text: str
    image_bytes: bytes = b""


@dataclass(frozen=True)
class AlignedVideoSection:
    index: int
    start_sec: float
    end_sec: float | None
    visual_text: str
    speech_segments: list[TranscriptSegment] = field(default_factory=list)


@dataclass(frozen=True)
class VideoMultimodalResult:
    source: str  # "multimodal" | "gemini_native" | "audio_only"
    duration_sec: float
    audio: AudioTranscriptResult
    keyframes: list[KeyframeSlide] = field(default_factory=list)
    aligned_sections: list[AlignedVideoSection] = field(default_factory=list)
    markdown: str = ""


def compute_laplacian_sharpness(gray_frame: np.ndarray) -> float:
    """Do do net khung hinh qua phuong sai toan tu Laplacian (loai khung mo motion blur)."""
    if gray_frame.size == 0:
        return 0.0
    return float(cv2.Laplacian(gray_frame, cv2.CV_64F).var())


def compute_ssim_gray(gray_a: np.ndarray, gray_b: np.ndarray) -> float:
    """Tinh SSIM (Structural Similarity Index) giua hai khung hinh xam bang OpenCV/NumPy."""
    target_size = (256, 144)
    img1 = cv2.resize(gray_a, target_size, interpolation=cv2.INTER_AREA).astype(np.float64)
    img2 = cv2.resize(gray_b, target_size, interpolation=cv2.INTER_AREA).astype(np.float64)

    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2

    mu1 = cv2.GaussianBlur(img1, (11, 11), 1.5)
    mu2 = cv2.GaussianBlur(img2, (11, 11), 1.5)
    mu1_sq = mu1 * mu1
    mu2_sq = mu2 * mu2
    mu1_mu2 = mu1 * mu2

    sigma1_sq = cv2.GaussianBlur(img1 * img1, (11, 11), 1.5) - mu1_sq
    sigma2_sq = cv2.GaussianBlur(img2 * img2, (11, 11), 1.5) - mu2_sq
    sigma12 = cv2.GaussianBlur(img1 * img2, (11, 11), 1.5) - mu1_mu2

    numerator = (2.0 * mu1_mu2 + c1) * (2.0 * sigma12 + c2)
    denominator = (mu1_sq + mu2_sq + c1) * (sigma1_sq + sigma2_sq + c2)
    ssim_map = numerator / np.where(denominator == 0.0, 1e-12, denominator)
    return float(np.clip(np.mean(ssim_map), -1.0, 1.0))


def compute_phash(gray_frame: np.ndarray) -> int:
    """Tinh Perceptual Hash 64-bit (DCT 32x32 -> khoi tan so thap 8x8)."""
    resized = cv2.resize(gray_frame, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    dct = cv2.dct(resized)
    low_freq = dct[:8, :8]
    # Dung trung vi bo he so DC (0,0) de on dinh voi thay doi do sang nhe
    ac_values = low_freq.flatten()[1:]
    median_val = float(np.median(ac_values)) if ac_values.size > 0 else 0.0
    bits = (low_freq > median_val).flatten()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bool(bit))
    return value


def hamming_distance_64(hash_a: int, hash_b: int) -> int:
    """Khoang cach Hamming giua hai gia tri pHash 64-bit."""
    return (hash_a ^ hash_b).bit_count()


def extract_keyframes_from_video(
    video_path: Path,
    *,
    sample_interval_sec: float = 1.0,
    ssim_threshold: float = 0.85,
    phash_threshold: int = 10,
    sharpness_threshold: float = 15.0,
    max_keyframes: int = 60,
    vision_fn: Callable[[bytes, float], str] | None = None,
    ocr_engine: str = "tesseract",
) -> list[KeyframeSlide]:
    """Trich loc Keyframe moi khi chuyen slide (SSIM < 0.85 hoac pHash Hamming > 10 + loc do net Laplacian)."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Khong the mo tep video: {video_path}")

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        if fps <= 0.0:
            fps = 1.0
        frame_step = max(1, int(round(fps * max(sample_interval_sec, 0.1))))

        keyframes: list[KeyframeSlide] = []
        last_kept_gray: np.ndarray | None = None
        last_kept_phash: int | None = None

        frame_idx = 0
        while len(keyframes) < max_keyframes:
            ok, frame = cap.read()
            if not ok:
                break

            if frame_idx % frame_step == 0:
                timestamp_sec = round(frame_idx / fps, 2)
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                sharpness = compute_laplacian_sharpness(gray)

                if sharpness >= sharpness_threshold:
                    cur_phash = compute_phash(gray)
                    if last_kept_gray is None:
                        keep = True
                        ssim_val: float | None = None
                        phash_dist: int | None = None
                    else:
                        ssim_val = compute_ssim_gray(last_kept_gray, gray)
                        phash_dist = hamming_distance_64(last_kept_phash or 0, cur_phash)
                        keep = (ssim_val < ssim_threshold) or (phash_dist > phash_threshold)

                    if keep:
                        enc_ok, buf = cv2.imencode(".png", frame)
                        png_bytes = buf.tobytes() if enc_ok else b""

                        if vision_fn is not None:
                            visual_text = unicodedata.normalize("NFC", vision_fn(png_bytes, timestamp_sec) or "").strip()
                        else:
                            rgb_img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                            visual_text = ocr_image_vietnamese(rgb_img, ocr_engine=ocr_engine)

                        keyframes.append(
                            KeyframeSlide(
                                index=len(keyframes) + 1,
                                timestamp_sec=timestamp_sec,
                                sharpness=round(sharpness, 2),
                                ssim_prev=round(ssim_val, 4) if ssim_val is not None else None,
                                phash_distance_prev=phash_dist,
                                visual_text=visual_text,
                                image_bytes=png_bytes,
                            )
                        )
                        last_kept_gray = gray
                        last_kept_phash = cur_phash

            frame_idx += 1

        return keyframes
    finally:
        cap.release()


def align_keyframes_and_transcript(
    keyframes: list[KeyframeSlide],
    segments: list[TranscriptSegment],
    *,
    duration_sec: float | None = None,
) -> list[AlignedVideoSection]:
    """Hop nhat loi giang voi Keyframe theo khoang thoi gian [t_k, t_{k+1})."""
    sorted_kfs = sorted(keyframes, key=lambda k: k.timestamp_sec)
    sorted_segs = sorted(segments, key=lambda s: s.start_sec)

    if not sorted_kfs:
        if not sorted_segs:
            return []
        return [
            AlignedVideoSection(
                index=1,
                start_sec=0.0,
                end_sec=duration_sec,
                visual_text="",
                speech_segments=sorted_segs,
            )
        ]

    sections: list[AlignedVideoSection] = []
    first_t = sorted_kfs[0].timestamp_sec
    intro_segs = [s for s in sorted_segs if s.start_sec < first_t]
    if intro_segs:
        sections.append(
            AlignedVideoSection(
                index=0,
                start_sec=0.0,
                end_sec=first_t,
                visual_text="",
                speech_segments=intro_segs,
            )
        )

    for idx, kf in enumerate(sorted_kfs):
        start_t = kf.timestamp_sec
        end_t = sorted_kfs[idx + 1].timestamp_sec if idx + 1 < len(sorted_kfs) else duration_sec
        matched = [
            seg
            for seg in sorted_segs
            if seg.start_sec >= start_t and (idx + 1 == len(sorted_kfs) or seg.start_sec < sorted_kfs[idx + 1].timestamp_sec)
        ]
        sections.append(
            AlignedVideoSection(
                index=kf.index,
                start_sec=start_t,
                end_sec=end_t,
                visual_text=kf.visual_text,
                speech_segments=matched,
            )
        )

    return sections


def render_aligned_video_markdown(
    sections: list[AlignedVideoSection],
    *,
    title: str | None = None,
) -> str:
    """Ket xuat noi dung Video da hop nhat Hinh anh (Slide/Bang) + Loi giang (Audio) thanh Markdown."""
    blocks: list[str] = []
    if title:
        blocks.append(f"## {unicodedata.normalize('NFC', title).strip()}")

    for sec in sections:
        start_lbl = format_timestamp_mmss(sec.start_sec)
        end_lbl = f" – {format_timestamp_mmss(sec.end_sec)}" if sec.end_sec is not None else ""
        if sec.index == 0:
            header = f"### {start_lbl}{end_lbl} Mở đầu (Lời giảng)"
        else:
            header = f"### {start_lbl}{end_lbl} Khung hình #{sec.index}"
        lines = [header]

        if sec.visual_text.strip():
            lines.append("**Nội dung trên Slide / Bảng:**")
            lines.append(sec.visual_text.strip())

        if sec.speech_segments:
            lines.append("**Lời giảng đồng bộ:**")
            lines.append(format_segments_markdown(sec.speech_segments))

        blocks.append("\n\n".join(lines))

    return "\n\n".join(blocks).strip()


def parse_video_multimodal(
    video_path: Path,
    *,
    title: str | None = None,
    subtitle_text: str | None = None,
    work_dir: Path | None = None,
    max_duration_min: int | None = None,
    max_file_size_mb: float | None = None,
    sample_interval_sec: float = 1.0,
    ssim_threshold: float = 0.85,
    phash_threshold: int = 10,
    sharpness_threshold: float = 15.0,
    max_keyframes: int = 60,
    asr_fn: Callable[[Path, list[tuple[float, float]]], list[TranscriptSegment]] | None = None,
    vision_fn: Callable[[bytes, float], str] | None = None,
    ocr_engine: str = "tesseract",
    prefer_gemini_native: bool = False,
    gemini_native_fn: Callable[[Path, str], str] | None = None,
) -> VideoMultimodalResult:
    """Pipeline day du cho Video bai giang: kiem soat DoS -> fast-path Gemini Native hoac 2 nhanh Audio + Visual Keyframes."""
    settings = get_settings()
    limit_mb = max_file_size_mb if max_file_size_mb is not None else float(settings.max_file_size_mb)
    file_size_mb = video_path.stat().st_size / (1024 * 1024)
    if file_size_mb > limit_mb:
        raise MediaLimitError(
            f"Dung luong video ({file_size_mb:.2f} MB) vuot gioi han ({limit_mb:.2f} MB)."
        )

    limit_min = max_duration_min if max_duration_min is not None else settings.max_video_duration_min
    duration = probe_media_duration_seconds(video_path)
    if duration > limit_min * 60:
        raise MediaLimitError(
            f"Thoi luong video ({duration / 60:.1f} phut) vuot gioi han ({limit_min} phut)."
        )

    # Fast-path Gemini Native Multimodal (khi bat co va co adapter Gemini)
    if prefer_gemini_native and gemini_native_fn is not None:
        mime_type = mimetypes.guess_type(str(video_path))[0] or "video/mp4"
        native_md = unicodedata.normalize("NFC", gemini_native_fn(video_path, mime_type) or "").strip()
        audio_stub = AudioTranscriptResult(source="gemini_native", duration_sec=duration, markdown=native_md)
        return VideoMultimodalResult(
            source="gemini_native",
            duration_sec=duration,
            audio=audio_stub,
            keyframes=[],
            aligned_sections=[],
            markdown=native_md,
        )

    audio_res = parse_audio_or_voice(
        media_path=video_path if not subtitle_text else None,
        subtitle_text=subtitle_text,
        work_dir=work_dir,
        max_duration_min=limit_min,
        asr_fn=asr_fn,
    )
    keyframes = extract_keyframes_from_video(
        video_path,
        sample_interval_sec=sample_interval_sec,
        ssim_threshold=ssim_threshold,
        phash_threshold=phash_threshold,
        sharpness_threshold=sharpness_threshold,
        max_keyframes=max_keyframes,
        vision_fn=vision_fn,
        ocr_engine=ocr_engine,
    )
    aligned = align_keyframes_and_transcript(
        keyframes,
        audio_res.segments,
        duration_sec=duration or audio_res.duration_sec or None,
    )
    markdown = render_aligned_video_markdown(aligned, title=title)
    return VideoMultimodalResult(
        source="multimodal" if keyframes else "audio_only",
        duration_sec=duration or audio_res.duration_sec,
        audio=audio_res,
        keyframes=keyframes,
        aligned_sections=aligned,
        markdown=markdown,
    )
