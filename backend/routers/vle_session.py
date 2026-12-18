"""VLE HCMUE session connection endpoints (UC02): connect, status, disconnect."""

from __future__ import annotations

import asyncio
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.core.security import get_current_user
from backend.crawler.vle_connector import (
    ephemeral_http_login,
    ephemeral_playwright_login,
    parse_cookie_input_to_storage_state,
    verify_vle_session_http,
)
from backend.models.models import NguoiDung
from backend.schemas.vle import VleConnectRequest, VleSessionStatusResponse
from backend.services.audit_service import record_audit_log
from backend.services.vle_session_service import (
    get_vle_session_status,
    revoke_vle_session,
    save_vle_session,
)

router = APIRouter(prefix="/api/v1/vle", tags=["VLE Session"])


@router.post("/connect", response_model=VleSessionStatusResponse)
def connect_vle_session(
    payload: VleConnectRequest,
    current_user: NguoiDung = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VleSessionStatusResponse:
    """Ket noi phien VLE HCMUE (Nap Cookie hoac Dang nhap tam Playwright) va ma hoa luu Redis."""
    if payload.mode == "cookie":
        try:
            storage_state = parse_cookie_input_to_storage_state(payload.cookie_input or "")
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            ) from exc

        if payload.verify_live:
            try:
                valid = verify_vle_session_http(storage_state)
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Không thể kết nối tới vle.hcmue.edu.vn để xác thực phiên.",
                ) from exc
            if not valid:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Cookie phiên VLE không hợp lệ hoặc đã hết hạn.",
                )
    else:
        try:
            storage_state, _html, _name = ephemeral_http_login(
                payload.vle_username or "", payload.vle_password or ""
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
            ) from exc
        except Exception as exc:
            try:
                storage_state = asyncio.run(
                    ephemeral_playwright_login(
                        payload.vle_username or "", payload.vle_password or ""
                    )
                )
            except ValueError as pw_exc:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED, detail=str(pw_exc)
                ) from pw_exc
            except Exception as pw_exc:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Lỗi khi đăng nhập tạm thời tới vle.hcmue.edu.vn.",
                ) from pw_exc
        finally:
            payload.vle_password = None

    ttl = save_vle_session(current_user.id, storage_state)
    record_audit_log(
        db,
        actor_username=current_user.ten_dang_nhap,
        actor_role=current_user.vai_tro,
        action="CONNECT_VLE",
        target_entity="vle_session",
        target_id=current_user.id,
        summary=f"Ket noi phien VLE thanh cong (mode={payload.mode}, ttl={ttl}s)",
    )
    db.commit()

    return VleSessionStatusResponse(
        connected=True,
        expires_in_seconds=ttl,
        message="Đã kết nối phiên VLE HCMUE an toàn (mã hóa tạm 30 phút).",
    )


@router.get("/status", response_model=VleSessionStatusResponse)
def vle_session_status(
    current_user: NguoiDung = Depends(get_current_user),
) -> VleSessionStatusResponse:
    """Tra ve trang thai phien VLE hien tai cua nguoi dung (khong lo gia tri cookie)."""
    st = get_vle_session_status(current_user.id)
    return VleSessionStatusResponse(
        connected=st["connected"],
        expires_in_seconds=st["expires_in_seconds"],
        message="Đã kết nối VLE" if st["connected"] else "Chưa kết nối phiên VLE",
    )


@router.delete("/session", response_model=VleSessionStatusResponse)
def disconnect_vle_session(
    current_user: NguoiDung = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VleSessionStatusResponse:
    """Ngat ket noi va xoa lap tuc cookie VLE ma hoa khoi Redis RAM."""
    revoke_vle_session(current_user.id)
    record_audit_log(
        db,
        actor_username=current_user.ten_dang_nhap,
        actor_role=current_user.vai_tro,
        action="DISCONNECT_VLE",
        target_entity="vle_session",
        target_id=current_user.id,
        summary="Ngat ket noi va thu hoi phien VLE tam",
    )
    db.commit()
    return VleSessionStatusResponse(
        connected=False,
        expires_in_seconds=0,
        message="Đã ngắt kết nối và xóa phiên VLE khỏi bộ nhớ tạm.",
    )
