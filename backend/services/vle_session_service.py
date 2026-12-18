"""Encrypted Ephemeral VLE Session Vault on Redis RAM (Zero-Plaintext Credentials)."""

from __future__ import annotations

import json
from typing import Any

from backend.core.config import get_settings
from backend.core.redis_client import get_sync_redis, key_vle_session
from backend.core.security import decrypt_ephemeral_payload, encrypt_ephemeral_payload


def save_vle_session(
    user_id: int,
    storage_state: dict[str, Any],
    *,
    ttl_seconds: int | None = None,
) -> int:
    """Ma hoa storageState (cookies VLE) bang Fernet va luu tam tren Redis voi TTL tu huy.

    Tuyet doi khong ghi mat khau truong vao payload.
    """
    if not isinstance(storage_state, dict) or not storage_state.get("cookies"):
        raise ValueError("storage_state phai la dict hop le chua danh sach cookies.")

    # Loai bo bat ky khoa nhay cam nao vo tinh dinh kem ngoai cookies/origins
    sanitized_state = {
        "cookies": storage_state["cookies"],
        "origins": storage_state.get("origins", []),
    }
    raw_json = json.dumps(sanitized_state, ensure_ascii=False, separators=(",", ":"))
    ciphertext = encrypt_ephemeral_payload(raw_json)

    settings = get_settings()
    ttl = ttl_seconds if ttl_seconds is not None else settings.vle_session_ttl_seconds
    client = get_sync_redis()
    client.setex(key_vle_session(user_id), ttl, ciphertext)
    return ttl


def load_vle_session(user_id: int) -> dict[str, Any] | None:
    """Doc va giai ma storageState VLE trong RAM; tra None neu chua ket noi hoac het TTL."""
    client = get_sync_redis()
    ciphertext = client.get(key_vle_session(user_id))
    if not ciphertext:
        return None
    plaintext = decrypt_ephemeral_payload(ciphertext)
    return json.loads(plaintext)


def get_vle_session_status(user_id: int) -> dict[str, Any]:
    """Tra ve trang thai ket noi va thoi gian song con lai (khong lo gia tri cookie)."""
    client = get_sync_redis()
    ttl = client.ttl(key_vle_session(user_id))
    if ttl is None or ttl <= 0:
        return {"connected": False, "expires_in_seconds": 0}
    return {"connected": True, "expires_in_seconds": int(ttl)}


def revoke_vle_session(user_id: int) -> bool:
    """Xoa lap tuc phien VLE ma hoa khoi Redis RAM (Ngat ket noi / Dang xuat)."""
    client = get_sync_redis()
    deleted = client.delete(key_vle_session(user_id))
    return bool(deleted)
