"""Safe async file downloader with SSRF check, size limit, SHA-256, magic bytes & Zip-Slip guard."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import zipfile

import httpx

from backend.core.config import get_settings
from backend.core.url_guard import validate_vle_url
from backend.crawler.rate_limiter import (
    AuthLockoutProtectionError,
    TokenBucketRateLimiter,
    execute_with_backoff,
)


class UnsafeFileError(ValueError):
    """Nem ra khi tep vuot dung luong, sai magic bytes, Zip-Slip hoac Zip Bomb."""


MAGIC_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "pdf": (b"%PDF-",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpeg": (b"\xff\xd8\xff",),
    "webp": (b"RIFF",),
    "zip": (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"),
    "docx": (b"PK\x03\x04",),
    "pptx": (b"PK\x03\x04",),
    "xlsx": (b"PK\x03\x04",),
    "mp3": (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"),
    "wav": (b"RIFF",),
}


def detect_file_kind_from_magic(header_bytes: bytes) -> str | None:
    """Nhan dien dinh dang thuc te tu magic bytes dau tep."""
    if not header_bytes:
        return None
    if header_bytes.startswith(b"%PDF-"):
        return "pdf"
    if header_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if header_bytes.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if header_bytes.startswith(b"RIFF") and len(header_bytes) >= 12:
        if header_bytes[8:12] == b"WEBP":
            return "webp"
        if header_bytes[8:12] == b"WAVE":
            return "wav"
    if header_bytes.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        return "zip"
    if len(header_bytes) >= 12 and header_bytes[4:8] == b"ftyp":
        return "mp4"
    if header_bytes.startswith((b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
        return "mp3"
    stripped = header_bytes.lstrip().lower()
    if stripped.startswith((b"<!doctype html", b"<html", b"<?xml", b"<svg")):
        if stripped.startswith(b"<svg") or b"<svg" in stripped[:200]:
            return "svg"
        return "html"
    return None


def verify_magic_bytes(header_bytes: bytes, expected_kind: str) -> None:
    """Kiem chung magic bytes khop dinh dang khai bao; chan SVG gia danh anh raster."""
    expected = expected_kind.strip().lower()
    detected = detect_file_kind_from_magic(header_bytes)
    if expected in {"png", "jpeg", "jpg", "webp"}:
        norm_expected = "jpeg" if expected == "jpg" else expected
        if detected != norm_expected:
            raise UnsafeFileError(
                f"Magic bytes khong khop anh {norm_expected} (phat hien: {detected or 'unknown'})."
            )
        return
    if expected in {"docx", "pptx", "xlsx", "zip"}:
        if detected != "zip":
            raise UnsafeFileError(
                f"Tep {expected} phai co chu ky ZIP hop le (phat hien: {detected or 'unknown'})."
            )
        return
    if expected == "pdf" and detected != "pdf":
        raise UnsafeFileError(
            f"Magic bytes khong khop PDF (phat hien: {detected or 'unknown'})."
        )


def safe_extract_zip(
    zip_path: Path,
    dest_dir: Path,
    *,
    max_total_bytes: int = 100 * 1024 * 1024,
    max_compression_ratio: float = 100.0,
    max_files: int = 500,
) -> list[Path]:
    """Giai nen goi ZIP/SCORM an toan: chan Zip-Slip (../) va Zip Bomb (ratio <= 100:1)."""
    dest_resolved = dest_dir.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)
    extracted_files: list[Path] = []
    total_uncompressed = 0

    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > max_files:
            raise UnsafeFileError(f"Goi nen chua qua nhieu tep ({len(infos)} > {max_files}).")

        for info in infos:
            # 1. Chan Zip-Slip path traversal
            if info.filename.startswith(("/", "\\")) or ".." in Path(info.filename).parts:
                raise UnsafeFileError(f"Phat hien Zip-Slip path traversal: {info.filename}")

            target_path = (dest_resolved / info.filename).resolve()
            try:
                target_path.relative_to(dest_resolved)
            except ValueError as exc:
                raise UnsafeFileError(f"Duong dan giai nen thoat khoi sandbox: {info.filename}") from exc

            if info.is_dir():
                target_path.mkdir(parents=True, exist_ok=True)
                continue

            # 2. Chan Zip Bomb theo ty le nen va tong dung luong
            if info.compress_size > 0:
                ratio = info.file_size / info.compress_size
                if ratio > max_compression_ratio:
                    raise UnsafeFileError(
                        f"Phat hien Zip Bomb (ty le nen {ratio:.1f}:1 > {max_compression_ratio}:1)."
                    )
            total_uncompressed += info.file_size
            if total_uncompressed > max_total_bytes:
                raise UnsafeFileError(
                    f"Tong dung luong giai nen vuot gioi han ({total_uncompressed} > {max_total_bytes})."
                )

            target_path.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            with zf.open(info, "r") as src, target_path.open("wb") as dst:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > max_total_bytes:
                        raise UnsafeFileError("Du lieu giai nen thuc te vuot gioi han cho phep.")
                    dst.write(chunk)
            extracted_files.append(target_path)

    return extracted_files


@dataclass(frozen=True)
class DownloadedFile:
    url: str
    path: Path
    size_bytes: int
    sha256: str
    content_type: str
    detected_kind: str | None


async def download_file_safely(
    url: str,
    dest_path: Path,
    *,
    cookies: dict[str, str],
    rate_limiter: TokenBucketRateLimiter,
    max_bytes: int = 50 * 1024 * 1024,
    expected_kind: str | None = None,
    allow_media_hosts: bool = True,
    client: httpx.AsyncClient | None = None,
) -> DownloadedFile:
    """Tai tep streaming qua httpx co Allowlist SSRF, Rate Limiter, gioi han dung luong & SHA-256."""
    safe_url = validate_vle_url(url, allow_media_hosts=allow_media_hosts)
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    owns_client = client is None
    http_client = (
        httpx.AsyncClient(
            cookies=cookies,
            follow_redirects=True,
            timeout=30.0,
            verify=get_settings().vle_ssl_verify,
            headers={"User-Agent": "VLE-Tool/1.0 (+https://vle.hcmue.edu.vn)"},
        )
        if owns_client
        else client
    )

    try:
        async def _attempt_download() -> tuple[int, DownloadedFile | None]:
            await rate_limiter.acquire_async()
            async with http_client.stream("GET", safe_url) as resp:
                # Kiem tra lai URL cuoi sau khi redirect (chong SSRF redirect bypass)
                validate_vle_url(str(resp.url), allow_media_hosts=allow_media_hosts)

                if resp.status_code in (401, 403):
                    return resp.status_code, None
                if resp.status_code == 429 or resp.status_code >= 500:
                    return resp.status_code, None
                resp.raise_for_status()

                content_len_hdr = resp.headers.get("content-length")
                if content_len_hdr and content_len_hdr.isdigit() and int(content_len_hdr) > max_bytes:
                    raise UnsafeFileError(
                        f"Kich thuoc tep ({content_len_hdr} bytes) vuot gioi han {max_bytes} bytes."
                    )

                hasher = hashlib.sha256()
                total_size = 0
                header_sample = bytearray()
                try:
                    with dest_path.open("wb") as out:
                        async for chunk in resp.aiter_bytes(65536):
                            total_size += len(chunk)
                            if total_size > max_bytes:
                                raise UnsafeFileError(
                                    f"Tep tai ve vuot qua gioi han {max_bytes} bytes."
                                )
                            if len(header_sample) < 256:
                                header_sample.extend(chunk[: 256 - len(header_sample)])
                            hasher.update(chunk)
                            out.write(chunk)
                except Exception:
                    if dest_path.exists():
                        dest_path.unlink()
                    raise

                if expected_kind:
                    try:
                        verify_magic_bytes(bytes(header_sample), expected_kind)
                    except UnsafeFileError:
                        if dest_path.exists():
                            dest_path.unlink()
                        raise

                return resp.status_code, DownloadedFile(
                    url=str(resp.url),
                    path=dest_path,
                    size_bytes=total_size,
                    sha256=hasher.hexdigest(),
                    content_type=resp.headers.get("content-type", ""),
                    detected_kind=detect_file_kind_from_magic(bytes(header_sample)),
                )

        status_code, downloaded = await execute_with_backoff(
            _attempt_download,
            is_retryable_status=lambda r: r[0] == 429 or r[0] >= 500,
            is_auth_error_status=lambda r: r[0] in (401, 403),
            max_retries=3,
            base_seconds=0.2,
            max_seconds=5.0,
            jitter_max=0.1,
        )
        if downloaded is None:
            raise httpx.HTTPError(f"Tai tep that bai voi ma HTTP {status_code}: {safe_url}")
        return downloaded
    finally:
        if owns_client:
            await http_client.aclose()
