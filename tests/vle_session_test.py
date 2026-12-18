"""Kiem thu kho luu phien VLE ma hoa Fernet tren Redis RAM (TTL 1800s, khong plaintext, tu huy khi logout)."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete

from backend.core.database import transactional_scope
from backend.core.redis_client import get_sync_redis, key_vle_session
from backend.main import app
from backend.models.models import AuditLog, NguoiDung
from backend.services.vle_session_service import (
    get_vle_session_status,
    load_vle_session,
    revoke_vle_session,
    save_vle_session,
)


def test_vle_session_encrypted_storage_ttl_and_revoke() -> None:
    test_user_id = 999_888
    revoke_vle_session(test_user_id)

    sample_state = {
        "cookies": [
            {
                "name": "PHPSESSID",
                "value": "ultra_secret_vle_cookie_value_999",
                "domain": "vle.hcmue.edu.vn",
                "path": "/",
                "secure": True,
                "httpOnly": True,
            }
        ],
        "origins": [],
        "password": "MUST_BE_STRIPPED_OUT",
    }

    ttl = save_vle_session(test_user_id, sample_state)
    assert ttl == 1800

    # 1. Verify raw value in Redis is encrypted ciphertext (no plaintext leakage)
    raw_in_redis = get_sync_redis().get(key_vle_session(test_user_id))
    assert raw_in_redis is not None
    assert "PHPSESSID" not in raw_in_redis
    assert "ultra_secret_vle_cookie_value_999" not in raw_in_redis
    assert "MUST_BE_STRIPPED_OUT" not in raw_in_redis

    # 2. Verify TTL status
    status = get_vle_session_status(test_user_id)
    assert status["connected"] is True
    assert 1700 <= status["expires_in_seconds"] <= 1800

    # 3. Verify decrypt roundtrip & stripped password field
    loaded = load_vle_session(test_user_id)
    assert loaded is not None
    assert loaded["cookies"][0]["value"] == "ultra_secret_vle_cookie_value_999"
    assert "password" not in loaded

    # 4. Verify instant revocation
    assert revoke_vle_session(test_user_id) is True
    assert load_vle_session(test_user_id) is None
    assert get_vle_session_status(test_user_id) == {"connected": False, "expires_in_seconds": 0}


def test_save_vle_session_rejects_empty_cookies() -> None:
    with pytest.raises(ValueError):
        save_vle_session(999_887, {"cookies": []})


def test_logout_automatically_revokes_vle_session() -> None:
    client = TestClient(app)
    username = "vle_logout_sv"
    email = "vle_logout_sv@hcmue.edu.vn"

    with transactional_scope() as db:
        db.execute(delete(AuditLog).where(AuditLog.actor_username == username))
        db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap == username))

    try:
        r_reg = client.post(
            "/api/v1/auth/register",
            json={
                "ten_dang_nhap": username,
                "mat_khau": "LogoutPass123!",
                "ho_ten": "Logout Test SV",
                "email": email,
            },
        )
        assert r_reg.status_code == 201
        user_id = r_reg.json()["id"]

        r_login = client.post(
            "/api/v1/auth/login",
            json={"ten_dang_nhap": username, "mat_khau": "LogoutPass123!"},
        )
        token = r_login.json()["access_token"]

        save_vle_session(
            user_id,
            {"cookies": [{"name": "PHPSESSID", "value": "sess_before_logout", "domain": "vle.hcmue.edu.vn"}]},
        )
        assert get_vle_session_status(user_id)["connected"] is True

        r_out = client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r_out.status_code == 200
        assert get_vle_session_status(user_id)["connected"] is False
    finally:
        with transactional_scope() as db:
            db.execute(delete(AuditLog).where(AuditLog.actor_username == username))
            db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap == username))
