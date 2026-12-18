"""Video & Voice parser (Part 1: Subtitle .vtt/.srt, safe FFmpeg WAV 16kHz, VAD & Whisper ASR)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import subprocess
from typing import Callable
import unicodedata
import wave

import numpy as np

from backend.core.config import get_settings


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
