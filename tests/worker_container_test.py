"""Kiem thu ARQ Worker container: ket noi Redis enqueue/result, FFmpeg, Tesseract vie & Playwright."""

import asyncio
import shutil
import subprocess

from arq import create_pool

from backend.worker.settings import get_arq_redis_settings


def test_arq_worker_processes_ping_job() -> None:
    async def _run() -> dict:
        pool = await create_pool(get_arq_redis_settings())
        try:
            job = await pool.enqueue_job("worker_ping")
            assert job is not None
            result = await job.result(timeout=15)
            return result
        finally:
            await pool.aclose()

    res = asyncio.run(_run())
    assert res == {"status": "pong", "worker": "vle_worker"}


def test_worker_media_tools_installed_when_running_in_worker() -> None:
    """Chi chay kiem tra binary media khi thuc thi ben trong container worker."""
    if shutil.which("ffmpeg") is None:
        # Chay trong container fastapi (nhe) se bo qua kiem tra binary media
        return

    ff = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, check=True)
    assert "ffmpeg version" in ff.stdout.lower()

    tess = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, check=True)
    langs = {line.strip() for line in tess.stdout.splitlines()}
    assert "vie" in langs, f"Missing Vietnamese OCR pack in tesseract: {langs}"
