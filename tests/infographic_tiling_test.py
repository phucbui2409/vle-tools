"""Kiem thu OpenCV Content-Aware Vertical Tiling & phan tich OCR/Vision cho Infographic doc dai."""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from backend.parsers.infographic_parser import (
    analyze_infographic_file,
    slice_infographic_content_aware,
)


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(fp).exists():
            return ImageFont.truetype(fp, size=size)
    return ImageFont.load_default()


def _create_tall_infographic(path: Path) -> list[tuple[int, int]]:
    """Tao Infographic doc W=800, H=2600 (H/W=3.25) gom 4 khoi noi dung cach nhau boi dai trang."""
    w, h = 800, 2600
    img = Image.new("RGB", (w, h), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font_h = _load_font(34)
    font_b = _load_font(26)

    blocks = [
        (100, 480, "BUOC 1: KET NOI HTTP", "Client gui request HTTPS toi may chu"),
        (720, 1100, "BUOC 2: XAC THUC JWT", "Kiem tra chu ky HS256 va quyen RBAC"),
        (1340, 1720, "BUOC 3: TRICH XUAT", "Phan tich PDF, Video, Voice, Infographic"),
        (1960, 2400, "BUOC 4: XUAT MARKDOWN", "Dan anh goc y chang kem tom tat chi tiet"),
    ]
    text_bands: list[tuple[int, int]] = []
    for y0, y1, title, desc in blocks:
        draw.rectangle([40, y0, w - 40, y1], fill=(241, 245, 249), outline=(30, 64, 175), width=4)
        draw.text((80, y0 + 70), title, fill=(15, 23, 42), font=font_h)
        draw.text((80, y0 + 170), desc, fill=(30, 41, 59), font=font_b)
        text_bands.append((y0 + 60, y0 + 230))

    img.save(str(path), format="PNG")
    return text_bands


def test_content_aware_tiling_avoids_slicing_through_text_lines(tmp_path: Path) -> None:
    tall_path = tmp_path / "tall_infographic.png"
    text_bands = _create_tall_infographic(tall_path)

    with Image.open(str(tall_path)) as img:
        tiles = slice_infographic_content_aware(img)

    # H/W = 3.25 > 2.0 -> phai cat thanh nhieu lat
    assert len(tiles) >= 2
    assert tiles[0].y_start == 0
    assert tiles[-1].y_end == 2600

    # Moi duong cat y_end (tru day anh) khong duoc cat ngang qua vung chu
    for tile in tiles[:-1]:
        cut_y = tile.y_end
        for band_top, band_bot in text_bands:
            assert not (band_top < cut_y < band_bot), (
                f"Cut line y={cut_y} sliced through text band [{band_top}, {band_bot}]!"
            )


def test_analyze_tall_infographic_with_real_ocr_and_vision_deduplication(tmp_path: Path) -> None:
    tall_path = tmp_path / "tall_infographic.png"
    _create_tall_infographic(tall_path)

    vision_calls: list[int] = []

    def mock_vision(tile_img: Image.Image, tile_idx: int) -> str:
        vision_calls.append(tile_idx)
        return f"Sơ đồ lát {tile_idx + 1}: Luồng dữ liệu theo thứ tự tuần tự."

    res = analyze_infographic_file(tall_path, vision_analyze_fn=mock_vision)
    assert res.aspect_ratio > 2.0
    assert res.tile_count >= 2
    assert res.used_vision is True
    assert len(vision_calls) == res.tile_count

    upper = res.extracted_markdown.upper()
    assert "HTTP" in upper
    assert "JWT" in upper and "HS256" in upper
    assert "PDF" in upper and "INFOGRAPHIC" in upper
    assert "MARKDOWN" in upper
    assert "SƠ ĐỒ LÁT 1" in upper


def test_short_infographic_is_not_sliced(tmp_path: Path) -> None:
    short_img = Image.new("RGB", (800, 600), color=(255, 255, 255))
    tiles = slice_infographic_content_aware(short_img)
    assert len(tiles) == 1
    assert (tiles[0].y_start, tiles[0].y_end) == (0, 600)
