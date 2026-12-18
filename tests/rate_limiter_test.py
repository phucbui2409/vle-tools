"""Kiem thu Token Bucket Rate Limiter, Exponential Backoff, File Downloader, Magic Bytes & Zip-Slip/Bomb."""

import asyncio
from pathlib import Path
import random
import zipfile

import httpx
import pytest

from backend.core.url_guard import SSRFBlockedError
from backend.crawler.file_downloader import (
    UnsafeFileError,
    detect_file_kind_from_magic,
    download_file_safely,
    safe_extract_zip,
    verify_magic_bytes,
)
from backend.crawler.rate_limiter import (
    AuthLockoutProtectionError,
    TokenBucketRateLimiter,
    compute_backoff_delay,
    execute_with_backoff,
)


def test_token_bucket_rate_limiter_enforces_rate_and_burst() -> None:
    limiter = TokenBucketRateLimiter(rate_per_second=10.0, burst=2)
    # 2 burst requests are immediate
    assert limiter.acquire_sync() == 0.0
    assert limiter.acquire_sync() == 0.0
    # 3rd request must wait ~0.1s
    waited = limiter.acquire_sync()
    assert waited >= 0.08


def test_exponential_backoff_and_auth_lockout_stop() -> None:
    rng = random.Random(42)
    d0 = compute_backoff_delay(0, base_seconds=1.0, max_seconds=30.0, jitter_max=0.5, rng=rng)
    d1 = compute_backoff_delay(1, base_seconds=1.0, max_seconds=30.0, jitter_max=0.5, rng=rng)
    d5 = compute_backoff_delay(5, base_seconds=1.0, max_seconds=30.0, jitter_max=0.5, rng=rng)
    assert 1.0 <= d0 <= 1.5
    assert 2.0 <= d1 <= 2.5
    assert 30.0 <= d5 <= 30.5

    # Retries 429 and succeeds on 3rd attempt
    attempts = {"count": 0}
    sleeps: list[float] = []

    async def fake_sleep(sec: float) -> None:
        sleeps.append(sec)

    async def flaky_call() -> int:
        attempts["count"] += 1
        return 429 if attempts["count"] < 3 else 200

    res = asyncio.run(
        execute_with_backoff(
            flaky_call,
            is_retryable_status=lambda code: code == 429,
            is_auth_error_status=lambda code: code in (401, 403),
            max_retries=3,
            sleep_fn=fake_sleep,
        )
    )
    assert res == 200 and len(sleeps) == 2

    # 401/403 immediately raises AuthLockoutProtectionError without retry
    async def auth_fail_call() -> int:
        return 403

    with pytest.raises(AuthLockoutProtectionError):
        asyncio.run(
            execute_with_backoff(
                auth_fail_call,
                is_retryable_status=lambda code: code == 429,
                is_auth_error_status=lambda code: code in (401, 403),
                sleep_fn=fake_sleep,
            )
        )


def test_magic_bytes_detection_and_svg_disguise_rejection() -> None:
    assert detect_file_kind_from_magic(b"%PDF-1.7\n...") == "pdf"
    assert detect_file_kind_from_magic(b"\x89PNG\r\n\x1a\nrest") == "png"
    assert detect_file_kind_from_magic(b"<svg onload=alert(1)></svg>") == "svg"

    verify_magic_bytes(b"%PDF-1.5\nbody", "pdf")
    verify_magic_bytes(b"\x89PNG\r\n\x1a\nbody", "png")

    with pytest.raises(UnsafeFileError):
        verify_magic_bytes(b"<svg onload=alert(1)></svg>", "png")


def test_safe_extract_zip_blocks_zip_slip_and_zip_bomb(tmp_path: Path) -> None:
    # 1. Valid zip extracts cleanly
    good_zip = tmp_path / "good.zip"
    with zipfile.ZipFile(good_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("imsmanifest.xml", "<manifest></manifest>")
        zf.writestr("slides/slide1.html", "<h1>Slide 1</h1>")
    files = safe_extract_zip(good_zip, tmp_path / "out_good")
    assert len(files) == 2

    # 2. Zip-Slip path traversal blocked
    evil_zip = tmp_path / "evil_slip.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../../etc/pwned.txt", "evil")
    with pytest.raises(UnsafeFileError, match="Zip-Slip"):
        safe_extract_zip(evil_zip, tmp_path / "out_evil")

    # 3. Zip Bomb compression ratio > 100:1 blocked
    bomb_zip = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("zeros.txt", b"0" * (2 * 1024 * 1024))
    with pytest.raises(UnsafeFileError, match="Zip Bomb"):
        safe_extract_zip(bomb_zip, tmp_path / "out_bomb", max_compression_ratio=100.0)


def test_download_file_safely_validates_ssrf_size_and_magic(tmp_path: Path) -> None:
    pdf_bytes = b"%PDF-1.7\nHello VLE HCMUE Course PDF content"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/good.pdf":
            return httpx.Response(200, content=pdf_bytes, headers={"content-type": "application/pdf"})
        if request.url.path == "/huge.pdf":
            return httpx.Response(200, content=b"%PDF-" + b"X" * 2048)
        if request.url.path == "/redirect-ssrf":
            return httpx.Response(302, headers={"location": "https://evil.com/steal.pdf"})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    limiter = TokenBucketRateLimiter(rate_per_second=100.0, burst=10)

    async def _run() -> None:
        async with httpx.AsyncClient(transport=transport, follow_redirects=True) as mock_client:
            # 1. Valid PDF download
            dl = await download_file_safely(
                "https://vle.hcmue.edu.vn/good.pdf",
                tmp_path / "good.pdf",
                cookies={"PHPSESSID": "abc"},
                rate_limiter=limiter,
                max_bytes=1024,
                expected_kind="pdf",
                client=mock_client,
            )
            assert dl.size_bytes == len(pdf_bytes)
            assert dl.detected_kind == "pdf"
            assert len(dl.sha256) == 64

            # 2. Exceeding max_bytes rejected & temp file cleaned up
            with pytest.raises(UnsafeFileError):
                await download_file_safely(
                    "https://vle.hcmue.edu.vn/huge.pdf",
                    tmp_path / "huge.pdf",
                    cookies={"PHPSESSID": "abc"},
                    rate_limiter=limiter,
                    max_bytes=512,
                    expected_kind="pdf",
                    client=mock_client,
                )
            assert not (tmp_path / "huge.pdf").exists()

            # 3. Redirect to external host blocked by SSRF guard
            with pytest.raises(SSRFBlockedError):
                await download_file_safely(
                    "https://vle.hcmue.edu.vn/redirect-ssrf",
                    tmp_path / "ssrf.pdf",
                    cookies={"PHPSESSID": "abc"},
                    rate_limiter=limiter,
                    client=mock_client,
                )

    asyncio.run(_run())
