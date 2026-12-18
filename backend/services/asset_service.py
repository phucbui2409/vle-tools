"""Safe Asset Volume storage for lossless Infographic images (Path Traversal & IDOR safe)."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import shutil

from backend.core.config import get_settings
from backend.crawler.file_downloader import UnsafeFileError, detect_file_kind_from_magic

ALLOWED_IMAGE_MIMES: dict[str, tuple[str, str]] = {
    "png": ("image/png", ".png"),
    "jpeg": ("image/jpeg", ".jpg"),
    "webp": ("image/webp", ".webp"),
}

_SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9_-]+")


class AssetPathError(ValueError):
    """Nem ra khi asset_path co dau hieu Path Traversal hoac nam ngoai ASSET_ROOT."""


@dataclass(frozen=True)
class StoredAsset:
    relative_path: str
    absolute_path: Path
    mime_type: str
    size_bytes: int
    sha256: str


def _get_asset_root(asset_root_override: Path | None = None) -> Path:
    root = asset_root_override if asset_root_override is not None else Path(get_settings().asset_root)
    return root.resolve()


def resolve_safe_asset_path(
    relative_path: str,
    *,
    asset_root_override: Path | None = None,
) -> Path:
    """Giai phan giai duong dan tuong doi trong ASSET_ROOT, chan tuyet doi Path Traversal (../)."""
    if not relative_path or relative_path.startswith(("/", "\\")) or ".." in Path(relative_path).parts:
        raise AssetPathError(f"Duong dan asset khong hop le: {relative_path!r}")
    root = _get_asset_root(asset_root_override)
    resolved = (root / relative_path).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise AssetPathError(f"Asset thoat khoi thu muc goc cho phep: {relative_path!r}") from exc
    return resolved


def save_infographic_bytes(
    raw_bytes: bytes,
    *,
    user_id: int,
    scan_id: int,
    name_hint: str = "infographic",
    max_pixels: int | None = None,
    asset_root_override: Path | None = None,
) -> StoredAsset:
    """Luu anh goc Infographic (PNG/JPEG/WEBP), chan SVG-XSS & Image Bomb (MAX_IMAGE_PIXELS)."""
    if not raw_bytes:
        raise UnsafeFileError("Du lieu anh Infographic rong.")

    detected = detect_file_kind_from_magic(raw_bytes[:256])
    if detected == "svg":
        raise UnsafeFileError(
            "Tu choi luu SVG tho vi nguy co SVG-XSS; bat buoc raster hoa sang PNG truoc."
        )
    if detected not in ALLOWED_IMAGE_MIMES:
        raise UnsafeFileError(
            f"Dinh dang anh Infographic khong hop le ({detected or 'unknown'}); chi chap nhan PNG/JPEG/WEBP."
        )

    # Kiem tra chong Decompression Bomb (Image Bomb) neu co Pillow trong container
    pixel_limit = max_pixels if max_pixels is not None else get_settings().max_image_pixels
    try:
        import io
        from PIL import Image

        prev_limit = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = pixel_limit
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                w, h = img.size
                if w * h > pixel_limit:
                    raise UnsafeFileError(
                        f"Anh vuot qua gioi han pixel cho phep ({w}x{h} > {pixel_limit})."
                    )
                img.verify()
        except Image.DecompressionBombError as exc:
            raise UnsafeFileError("Phat hien Image Bomb (DecompressionBombError).") from exc
        finally:
            Image.MAX_IMAGE_PIXELS = prev_limit
    except ImportError:
        pass

    mime_type, ext = ALLOWED_IMAGE_MIMES[detected]
    digest = hashlib.sha256(raw_bytes).hexdigest()
    safe_stem = _SAFE_NAME_RE.sub("_", name_hint.strip()).strip("_")[:48] or "infographic"
    rel_path = f"{int(user_id)}/{int(scan_id)}/{safe_stem}_{digest[:10]}{ext}"

    abs_path = resolve_safe_asset_path(rel_path, asset_root_override=asset_root_override)
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    abs_path.write_bytes(raw_bytes)

    return StoredAsset(
        relative_path=rel_path,
        absolute_path=abs_path,
        mime_type=mime_type,
        size_bytes=len(raw_bytes),
        sha256=digest,
    )


def encode_asset_to_data_uri(
    relative_path: str,
    mime_type: str,
    *,
    asset_root_override: Path | None = None,
) -> str:
    """Ma hoa anh goc Infographic thanh Base64 Data URI cho che do 01 tep .md doc lap."""
    if mime_type not in {"image/png", "image/jpeg", "image/webp"}:
        raise UnsafeFileError(f"MIME type khong duoc phep nhung Base64: {mime_type!r}")
    abs_path = resolve_safe_asset_path(relative_path, asset_root_override=asset_root_override)
    raw = abs_path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime_type};base64,{b64}"


def delete_scan_assets(
    user_id: int,
    scan_id: int,
    *,
    asset_root_override: Path | None = None,
) -> None:
    """Don sach thu muc anh cua 1 phien quet khi xoa phien/khoa hoc."""
    rel = f"{int(user_id)}/{int(scan_id)}"
    target = resolve_safe_asset_path(rel, asset_root_override=asset_root_override)
    if target.exists() and target.is_dir():
        shutil.rmtree(target, ignore_errors=True)
