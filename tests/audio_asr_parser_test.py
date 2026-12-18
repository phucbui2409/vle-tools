"""Kiem thu nhanh Am thanh cho Video/Voice: .vtt/.srt, FFmpeg WAV 16kHz that, VAD & gioi han thoi luong."""

from pathlib import Path
import subprocess
import wave

import pytest

from backend.parsers.video_parser import (
    MediaLimitError,
    TranscriptSegment,
    detect_speech_segments_vad,
    extract_wav_16k_mono,
    format_timestamp_mmss,
    parse_audio_or_voice,
    parse_subtitle_text,
)

FIXTURES_DIR = Path("/app/tests/fixtures")


def test_parse_vtt_and_srt_subtitles() -> None:
    vtt_raw = (FIXTURES_DIR / "sample.vtt").read_text(encoding="utf-8")
    res = parse_audio_or_voice(subtitle_text=vtt_raw)
    assert res.source == "subtitle"
    assert len(res.segments) == 3
    assert format_timestamp_mmss(res.segments[2].start_sec) == "[01:05]"
    assert "<b>" not in res.segments[1].text
    assert "vòng đời Request-Response" in res.segments[1].text
    assert "**[01:05]**" in res.markdown

    srt_raw = "1\n00:00:02,000 --> 00:00:04,500\nĐịnh lý đồ thị Euler.\n"
    srt_segs = parse_subtitle_text(srt_raw)
    assert len(srt_segs) == 1 and srt_segs[0].start_sec == 2.0


def test_real_ffmpeg_wav_16k_extraction_vad_and_duration_limit(tmp_path: Path) -> None:
    # Dung ffmpeg tao tep audio gom: 1s im lang + 1.5s tin hieu am thanh + 1s im lang
    media_mp3 = tmp_path / "voice_sample.mp3"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo:d=1.0",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100:duration=1.5",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo:d=1.0",
            "-filter_complex",
            "[0:a][1:a][2:a]concat=n=3:v=0:a=1[out]",
            "-map",
            "[out]",
            str(media_mp3),
        ],
        shell=False,
        check=True,
        capture_output=True,
    )

    wav_out = tmp_path / "out_16k.wav"
    dur = extract_wav_16k_mono(media_mp3, wav_out, max_duration_min=10)
    assert 3.0 <= dur <= 4.0

    # Kiem tra chuan WAV 16kHz mono
    with wave.open(str(wav_out), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getframerate() == 16000

    # Kiem tra VAD phat hien chinh xac cua so tin hieu khoang [1.0s, 2.5s] va cat khoang lang
    windows = detect_speech_segments_vad(wav_out)
    assert len(windows) == 1
    assert 0.8 <= windows[0][0] <= 1.2
    assert 2.3 <= windows[0][1] <= 2.7

    # Kiem tra pipeline full voi mock ASR callback
    def fake_asr(wav_p: Path, speech_wins: list[tuple[float, float]]) -> list[TranscriptSegment]:
        return [
            TranscriptSegment(
                start_sec=speech_wins[0][0],
                end_sec=speech_wins[0][1],
                text="Nội dung thuyết minh đã nhận dạng từ Voice.",
            )
        ]

    res = parse_audio_or_voice(media_mp3, work_dir=tmp_path, asr_fn=fake_asr)
    assert res.source == "custom_asr"
    assert len(res.segments) == 1
    assert "Nội dung thuyết minh" in res.markdown

    # Kiem tra chan media vuot qua thoi luong hoac dung luong cho phep (DoS guard)
    with pytest.raises(MediaLimitError):
        extract_wav_16k_mono(media_mp3, tmp_path / "blocked.wav", max_duration_min=0)
    with pytest.raises(MediaLimitError):
        extract_wav_16k_mono(media_mp3, tmp_path / "blocked_size.wav", max_file_size_mb=0.001)
