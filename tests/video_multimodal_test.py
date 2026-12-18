"""Kiem thu Video & Voice Phan 2: loc Keyframe SSIM/pHash + Laplacian, OCR/Vision, hop nhat Timestamp & Gemini Native."""

from __future__ import annotations

from pathlib import Path
import subprocess

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend.parsers.video_parser import (
    KeyframeSlide,
    TranscriptSegment,
    align_keyframes_and_transcript,
    compute_laplacian_sharpness,
    compute_phash,
    compute_ssim_gray,
    extract_keyframes_from_video,
    hamming_distance_64,
    parse_video_multimodal,
)


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()


def _make_slide_bgr(header: str, body: str, variant: int) -> np.ndarray:
    """Tao khung hinh slide 960x540 ro net voi bo cuc hinh hoc khac nhau cho tung slide."""
    img = Image.new("RGB", (960, 540), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    title_font = _load_font(44)
    body_font = _load_font(34)

    if variant == 1:
        draw.rectangle([0, 0, 960, 110], fill=(20, 45, 95))
        draw.rectangle([50, 360, 320, 490], fill=(220, 235, 255), outline=(20, 45, 95), width=4)
        draw.text((40, 30), header, fill=(255, 255, 255), font=title_font)
        draw.text((50, 180), body, fill=(10, 10, 10), font=body_font)
    elif variant == 2:
        draw.rectangle([0, 0, 260, 540], fill=(25, 110, 80))
        draw.ellipse([650, 280, 900, 500], fill=(230, 250, 240), outline=(25, 110, 80), width=5)
        draw.text((300, 60), header, fill=(15, 70, 50), font=title_font)
        draw.text((300, 170), body, fill=(15, 15, 15), font=body_font)
    else:
        draw.rectangle([0, 420, 960, 540], fill=(120, 35, 45))
        draw.polygon([(700, 80), (900, 360), (520, 360)], fill=(255, 235, 235), outline=(120, 35, 45))
        draw.text((40, 50), header, fill=(120, 35, 45), font=title_font)
        draw.text((40, 170), body, fill=(10, 10, 10), font=body_font)

    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def _create_test_video_mp4(out_path: Path) -> None:
    """Tao tep .mp4 7 giay: 2s Slide 1 + 1s khung mo + 2s Slide 2 + 2s Slide 3."""
    slide1 = _make_slide_bgr("SLIDE 1: DO THI", "Dinh nghia dinh va canh", variant=1)
    # Khung chuyen canh bi mo manh (Laplacian variance rat thap)
    blur_frame = cv2.GaussianBlur(slide1, (81, 81), 35)
    slide2 = _make_slide_bgr("SLIDE 2: DIJKSTRA", "Duong di ngan nhat", variant=2)
    slide3 = _make_slide_bgr("SLIDE 3: KRUSKAL", "Cay khung nho nhat", variant=3)

    fps = 5.0
    raw_avi = out_path.with_suffix(".avi")
    writer = cv2.VideoWriter(str(raw_avi), cv2.VideoWriter_fourcc(*"MJPG"), fps, (960, 540))
    try:
        timeline = [
            (slide1, 10),     # 0.0s .. 2.0s
            (blur_frame, 5),  # 2.0s .. 3.0s (bi loc bo vi mo)
            (slide2, 10),     # 3.0s .. 5.0s
            (slide3, 10),     # 5.0s .. 7.0s
        ]
        for frame, count in timeline:
            for _ in range(count):
                writer.write(frame)
    finally:
        writer.release()

    # Dong goi sang MP4 chuan bang ffmpeg (shell=False) de ffprobe/OpenCV doc chuan thoi luong
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(raw_avi),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(out_path),
        ],
        shell=False,
        check=True,
        capture_output=True,
    )
    raw_avi.unlink(missing_ok=True)


def test_ssim_phash_and_laplacian_metrics() -> None:
    s1 = cv2.cvtColor(_make_slide_bgr("SLIDE 1", "Noi dung A", 1), cv2.COLOR_BGR2GRAY)
    s2 = cv2.cvtColor(_make_slide_bgr("SLIDE 2", "Noi dung B", 2), cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(s1, (81, 81), 35)

    assert compute_ssim_gray(s1, s1) > 0.999
    assert compute_ssim_gray(s1, s2) < 0.85
    assert hamming_distance_64(compute_phash(s1), compute_phash(s1)) == 0
    assert hamming_distance_64(compute_phash(s1), compute_phash(s2)) > 5

    sharp_clear = compute_laplacian_sharpness(s1)
    sharp_blur = compute_laplacian_sharpness(blurred)
    assert sharp_clear > 100.0
    assert sharp_blur < 5.0


def test_video_keyframe_filtering_ocr_alignment_and_gemini_fastpath(tmp_path: Path) -> None:
    video_path = tmp_path / "lecture_slides.mp4"
    _create_test_video_mp4(video_path)

    # 1) Kiem tra loc Keyframe (giu dung 3 slide sac net, bo khung mo va khung lap)
    kfs = extract_keyframes_from_video(
        video_path,
        sample_interval_sec=1.0,
        ssim_threshold=0.85,
        phash_threshold=10,
        sharpness_threshold=15.0,
    )
    assert len(kfs) == 3
    assert kfs[0].timestamp_sec == 0.0
    assert 2.5 <= kfs[1].timestamp_sec <= 3.5
    assert 4.5 <= kfs[2].timestamp_sec <= 5.5
    assert "SLIDE 1" in kfs[0].visual_text.upper() or "DO THI" in kfs[0].visual_text.upper()
    assert "DIJKSTRA" in kfs[1].visual_text.upper()
    assert "KRUSKAL" in kfs[2].visual_text.upper()

    # 2) Kiem tra pipeline full: hop nhat loi giang theo khoang [t_k, t_{k+1})
    subtitle_vtt = """WEBVTT

00:00:00.400 --> 00:00:01.800
Chào các bạn, đầu tiên ta ôn khái niệm đồ thị gồm đỉnh và cạnh.

00:00:03.200 --> 00:00:04.700
Sang slide hai, thuật toán Dijkstra tìm đường đi ngắn nhất với trọng số không âm.

00:00:05.300 --> 00:00:06.800
Cuối cùng là Kruskal tìm cây khung nhỏ nhất bằng Union-Find.
"""
    vision_calls: list[float] = []

    def fake_vision(png_bytes: bytes, ts: float) -> str:
        assert len(png_bytes) > 500
        vision_calls.append(ts)
        return f"Slide phân tích Vision tại {ts:.1f}s"

    result = parse_video_multimodal(
        video_path,
        title="Bài giảng Lý thuyết Đồ thị",
        subtitle_text=subtitle_vtt,
        vision_fn=fake_vision,
        sample_interval_sec=1.0,
    )
    assert result.source == "multimodal"
    assert len(vision_calls) == 3
    assert len(result.aligned_sections) == 3

    # Moi slide phai chua dung 1 cau loi giang thuoc khoang [t_k, t_{k+1})
    assert "đỉnh và cạnh" in result.aligned_sections[0].speech_segments[0].text
    assert "Dijkstra" in result.aligned_sections[1].speech_segments[0].text
    assert "Kruskal" in result.aligned_sections[2].speech_segments[0].text
    assert "## Bài giảng Lý thuyết Đồ thị" in result.markdown
    assert "Khung hình #2" in result.markdown
    assert "Union-Find" in result.markdown

    # 3) Kiem tra Fast-path Gemini Native Multimodal
    native_res = parse_video_multimodal(
        video_path,
        prefer_gemini_native=True,
        gemini_native_fn=lambda p, mime: f"[Gemini Native:{mime}] Tóm tắt trực tiếp {p.name}",
    )
    assert native_res.source == "gemini_native"
    assert "video/mp4" in native_res.markdown
    assert native_res.keyframes == []


def test_align_handles_intro_speech_before_first_keyframe() -> None:
    kfs = [
        KeyframeSlide(index=1, timestamp_sec=5.0, sharpness=200.0, ssim_prev=None, phash_distance_prev=None, visual_text="Slide A"),
        KeyframeSlide(index=2, timestamp_sec=15.0, sharpness=200.0, ssim_prev=0.4, phash_distance_prev=20, visual_text="Slide B"),
    ]
    segs = [
        TranscriptSegment(start_sec=1.0, end_sec=4.0, text="Giới thiệu mở đầu"),
        TranscriptSegment(start_sec=6.0, end_sec=12.0, text="Giải thích Slide A"),
        TranscriptSegment(start_sec=16.0, end_sec=22.0, text="Giải thích Slide B"),
    ]
    sections = align_keyframes_and_transcript(kfs, segs, duration_sec=25.0)
    assert len(sections) == 3
    assert sections[0].index == 0 and sections[0].speech_segments[0].text == "Giới thiệu mở đầu"
    assert sections[1].index == 1 and sections[1].speech_segments[0].text == "Giải thích Slide A"
    assert sections[2].index == 2 and sections[2].speech_segments[0].text == "Giải thích Slide B"
