"""API Router dieu phoi Phien quet (Scans), SSE Realtime Progress, Cancel, Resummarize & Stats."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from typing import AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.core.redis_client import create_async_redis, key_job_progress
from backend.core.security import decode_access_token, get_current_user
from backend.models.models import NguoiDung
from backend.schemas.scan import (
    CreateScanRequest,
    ResummarizeRequest,
    ResummarizeResponse,
    ScanCancelResponse,
    ScanDetailResponse,
    ScanStatsResponse,
    ScanSummaryItem,
)
from backend.services.scan_service import (
    TERMINAL_SCAN_STATES,
    cancel_scan_session,
    create_scan_session,
    get_owned_scan_or_404,
    get_scan_detail,
    get_scan_stats,
    list_user_scans,
    trigger_resummarize,
)


router = APIRouter(prefix="/api/v1/scans", tags=["Scans"])


def _resolve_sse_user(
    request: Request,
    token: str | None,
    db: Session,
) -> NguoiDung:
    """Xac thuc SSE qua Authorization Bearer hoac query ?token= (vi EventSource trinh duyet khong dat duoc custom header)."""
    raw_token = token
    if not raw_token:
        auth_hdr = request.headers.get("Authorization", "")
        if auth_hdr.lower().startswith("bearer "):
            raw_token = auth_hdr[7:].strip()

    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Thiếu JWT xác thực cho luồng SSE.",
        )

    payload = decode_access_token(raw_token)
    user_id = int(payload.get("user_id", 0))
    user = db.get(NguoiDung, user_id)
    if user is None or not user.dang_hoat_dong:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tài khoản không tồn tại hoặc đã bị khóa.",
        )
    return user


@router.post("", response_model=ScanSummaryItem, status_code=status.HTTP_201_CREATED)
async def create_scan(
    payload: CreateScanRequest,
    db: Session = Depends(get_db),
    current_user: NguoiDung = Depends(get_current_user),
) -> ScanSummaryItem:
    return await create_scan_session(db, current_user, payload)


@router.get("", response_model=list[ScanSummaryItem])
def list_scans(
    trang_thai: str | None = Query(default=None),
    khoa_hoc_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: NguoiDung = Depends(get_current_user),
) -> list[ScanSummaryItem]:
    return list_user_scans(
        db,
        current_user,
        trang_thai=trang_thai,
        khoa_hoc_id=khoa_hoc_id,
        limit=limit,
    )


@router.get("/{scan_id}", response_model=ScanDetailResponse)
def read_scan_detail(
    scan_id: int,
    db: Session = Depends(get_db),
    current_user: NguoiDung = Depends(get_current_user),
) -> ScanDetailResponse:
    return get_scan_detail(db, scan_id, current_user)


@router.get("/{scan_id}/stats", response_model=ScanStatsResponse)
def read_scan_stats(
    scan_id: int,
    db: Session = Depends(get_db),
    current_user: NguoiDung = Depends(get_current_user),
) -> ScanStatsResponse:
    return get_scan_stats(db, scan_id, current_user)


@router.post("/{scan_id}/cancel", response_model=ScanCancelResponse)
def cancel_scan(
    scan_id: int,
    db: Session = Depends(get_db),
    current_user: NguoiDung = Depends(get_current_user),
) -> ScanCancelResponse:
    new_status, message = cancel_scan_session(db, scan_id, current_user)
    return ScanCancelResponse(scan_id=scan_id, trang_thai=new_status, message=message)


@router.post("/{scan_id}/resummarize", response_model=ResummarizeResponse, status_code=status.HTTP_202_ACCEPTED)
async def resummarize_scan(
    scan_id: int,
    payload: ResummarizeRequest,
    db: Session = Depends(get_db),
    current_user: NguoiDung = Depends(get_current_user),
) -> ResummarizeResponse:
    job_id, new_status = await trigger_resummarize(db, scan_id, current_user, payload)
    return ResummarizeResponse(
        scan_id=scan_id,
        job_id=job_id,
        trang_thai=new_status,
        message="Đã đưa yêu cầu tái tóm tắt vào hàng đợi (sử dụng lại dữ liệu sạch đã trích xuất).",
    )


@router.get("/{scan_id}/events")
async def stream_scan_events(
    scan_id: int,
    request: Request,
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Server-Sent Events (SSE) theo doi tien do 4 pha realtime qua Redis Pub/Sub (co kiem tra chong IDOR)."""
    current_user = _resolve_sse_user(request, token, db)
    scan = get_owned_scan_or_404(db, scan_id, current_user)

    initial_snapshot = {
        "scan_id": scan.id,
        "phase": "snapshot",
        "status": scan.trang_thai,
        "percent": scan.tien_do_phan_tram,
        "message": scan.thong_bao_loi or f"Trạng thái hiện tại: {scan.trang_thai}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    is_already_terminal = scan.trang_thai in TERMINAL_SCAN_STATES

    async def event_generator() -> AsyncGenerator[str, None]:
        # Gui snapshot ban dau ngay lap tuc
        yield f"event: progress\ndata: {json.dumps(initial_snapshot, ensure_ascii=False)}\n\n"
        if is_already_terminal:
            yield f"event: done\ndata: {json.dumps(initial_snapshot, ensure_ascii=False)}\n\n"
            return

        async_redis = create_async_redis()
        pubsub = async_redis.pubsub()
        channel = key_job_progress(scan_id)
        try:
            await pubsub.subscribe(channel)
            # Kiem tra snapshot gan nhat luu tren Redis (tranh mat su kien vua phat)
            last_raw = await async_redis.get(f"job_progress_last:{scan_id}")
            if last_raw:
                yield f"event: progress\ndata: {last_raw}\n\n"
                try:
                    last_obj = json.loads(last_raw)
                    if last_obj.get("status") in TERMINAL_SCAN_STATES:
                        yield f"event: done\ndata: {last_raw}\n\n"
                        return
                except Exception:
                    pass

            idle_ticks = 0
            while True:
                if await request.is_disconnected():
                    break
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if msg and msg.get("type") == "message":
                    idle_ticks = 0
                    data_str = str(msg["data"])
                    yield f"event: progress\ndata: {data_str}\n\n"
                    try:
                        parsed = json.loads(data_str)
                        if parsed.get("status") in TERMINAL_SCAN_STATES:
                            yield f"event: done\ndata: {data_str}\n\n"
                            break
                    except Exception:
                        pass
                else:
                    idle_ticks += 1
                    if idle_ticks >= 15:
                        idle_ticks = 0
                        yield ": keep-alive\n\n"
                    await asyncio.sleep(0.05)
        finally:
            try:
                await pubsub.unsubscribe(channel)
                await pubsub.close()
            finally:
                await async_redis.aclose()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
