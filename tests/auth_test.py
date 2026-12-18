"""Kiem thu API Xac thuc UC01 va bo loc Audit Log Redaction ([REDACTED])."""

import logging
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.core.database import transactional_scope
from backend.main import app
from backend.models.models import AuditLog, NguoiDung
from backend.services.audit_service import (
    SensitiveLogRedactionFilter,
    record_audit_log,
    redact_sensitive_text,
)

client = TestClient(app)


def test_log_redaction_masks_passwords_cookies_tokens() -> None:
    raw = (
        "password=SuperSecret123 cookie=PHPSESSID=abc999xyz "
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig api_key='AIzaSy12345'"
    )
    redacted = redact_sensitive_text(raw)
    assert "SuperSecret123" not in redacted
    assert "abc999xyz" not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "AIzaSy12345" not in redacted
    assert "[REDACTED]" in redacted

    # Verify logging.Filter works on LogRecord
    filt = SensitiveLogRedactionFilter()
    rec = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="User login password=%s",
        args=("MySecretPass",),
        exc_info=None,
    )
    assert filt.filter(rec) is True
    assert "MySecretPass" not in rec.getMessage()


def test_auth_full_lifecycle_and_anti_enumeration() -> None:
    username = "auth_test_sv01"
    email = "auth_test_sv01@hcmue.edu.vn"

    with transactional_scope() as db:
        db.execute(delete(AuditLog).where(AuditLog.actor_username == username))
        db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap == username))

    try:
        # 1. Register
        r_reg = client.post(
            "/api/v1/auth/register",
            json={
                "ten_dang_nhap": username,
                "mat_khau": "InitialPass123!",
                "ho_ten": "Sinh Vien Auth Test",
                "email": email,
            },
        )
        assert r_reg.status_code == 201, r_reg.text
        reg_data = r_reg.json()
        assert reg_data["vai_tro"] == "sinh_vien"
        assert "mat_khau_hash" not in reg_data

        # Duplicate register -> 409
        r_dup = client.post(
            "/api/v1/auth/register",
            json={
                "ten_dang_nhap": username,
                "mat_khau": "InitialPass123!",
                "ho_ten": "Dup",
                "email": email,
            },
        )
        assert r_dup.status_code == 409

        # 2. Anti-user-enumeration: wrong user & wrong password return identical 401 message
        r_wrong_user = client.post(
            "/api/v1/auth/login",
            json={"ten_dang_nhap": "nonexistent_999", "mat_khau": "whatever123"},
        )
        r_wrong_pass = client.post(
            "/api/v1/auth/login",
            json={"ten_dang_nhap": username, "mat_khau": "WrongPass999!"},
        )
        assert r_wrong_user.status_code == 401
        assert r_wrong_pass.status_code == 401
        assert r_wrong_user.json()["detail"] == r_wrong_pass.json()["detail"]

        # 3. Login by email -> 200 + JWT
        r_login = client.post(
            "/api/v1/auth/login",
            json={"ten_dang_nhap": email, "mat_khau": "InitialPass123!"},
        )
        assert r_login.status_code == 200, r_login.text
        token = r_login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 4. GET /me
        r_me = client.get("/api/v1/auth/me", headers=headers)
        assert r_me.status_code == 200
        assert r_me.json()["ten_dang_nhap"] == username

        # 5. Change password (wrong old -> 400, valid -> 200)
        r_cp_bad = client.post(
            "/api/v1/auth/change-password",
            headers=headers,
            json={"mat_khau_cu": "WrongOld!", "mat_khau_moi": "NewStrongPass99!"},
        )
        assert r_cp_bad.status_code == 400

        r_cp_ok = client.post(
            "/api/v1/auth/change-password",
            headers=headers,
            json={"mat_khau_cu": "InitialPass123!", "mat_khau_moi": "NewStrongPass99!"},
        )
        assert r_cp_ok.status_code == 200

        # Old password no longer works, new password works
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"ten_dang_nhap": username, "mat_khau": "InitialPass123!"},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"ten_dang_nhap": username, "mat_khau": "NewStrongPass99!"},
            ).status_code
            == 200
        )

        # 6. Logout
        r_logout = client.post("/api/v1/auth/logout", headers=headers)
        assert r_logout.status_code == 200

        # 7. Audit logs recorded & sensitive data redacted
        with transactional_scope() as db:
            record_audit_log(
                db,
                actor_username=username,
                actor_role="sinh_vien",
                action="TEST_REDACT",
                target_entity="nguoi_dung",
                summary="Attempt with cookie=PHPSESSID=secretval123",
            )
        with transactional_scope() as db:
            logs = (
                db.execute(select(AuditLog).where(AuditLog.actor_username == username))
                .scalars()
                .all()
            )
            actions = {log.action for log in logs}
            assert {"REGISTER", "LOGIN", "CHANGE_PASSWORD", "LOGOUT", "TEST_REDACT"}.issubset(
                actions
            )
            for log in logs:
                assert "secretval123" not in log.summary
    finally:
        with transactional_scope() as db:
            db.execute(delete(AuditLog).where(AuditLog.actor_username == username))
            db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap == username))
