"""Kiem thu bcrypt cost 12, JWT HS256, Fernet encryption va RBAC get_current_user/require_admin."""

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete

from backend.core.database import transactional_scope
from backend.core.security import (
    create_access_token,
    decode_access_token,
    decrypt_ephemeral_payload,
    encrypt_ephemeral_payload,
    get_current_user,
    get_password_hash,
    require_admin,
    verify_password,
)
from backend.models.models import NguoiDung


def test_bcrypt_hash_cost_12_and_verify() -> None:
    hashed = get_password_hash("StrongPass!2026")
    assert hashed.startswith("$2b$12$")
    assert verify_password("StrongPass!2026", hashed) is True
    assert verify_password("WrongPass", hashed) is False
    assert verify_password("", hashed) is False
    assert verify_password("StrongPass!2026", "not-a-bcrypt-hash") is False


def test_jwt_create_decode_and_expired() -> None:
    token = create_access_token(
        sub="sv_test", user_id=99, vai_tro="sinh_vien", ho_ten="Test SV", expires_minutes=10
    )
    payload = decode_access_token(token)
    assert payload["sub"] == "sv_test"
    assert payload["user_id"] == 99
    assert payload["vai_tro"] == "sinh_vien"

    expired = create_access_token(
        sub="sv_exp", user_id=99, vai_tro="sinh_vien", ho_ten="Exp SV", expires_minutes=-5
    )
    with pytest.raises(Exception) as exc_info:
        decode_access_token(expired)
    assert getattr(exc_info.value, "status_code", None) == 401


def test_fernet_encrypt_decrypt_roundtrip() -> None:
    raw = '{"cookies": [{"name": "PHPSESSID", "value": "secret123"}]}'
    cipher = encrypt_ephemeral_payload(raw)
    assert "PHPSESSID" not in cipher
    assert "secret123" not in cipher
    assert decrypt_ephemeral_payload(cipher) == raw

    with pytest.raises(ValueError):
        decrypt_ephemeral_payload("invalid-ciphertext")


def test_rbac_dependencies_get_current_user_and_require_admin() -> None:
    test_app = FastAPI()

    @test_app.get("/me")
    def _me(user: NguoiDung = Depends(get_current_user)):
        return {"username": user.ten_dang_nhap, "role": user.vai_tro}

    @test_app.get("/admin-only")
    def _admin(user: NguoiDung = Depends(require_admin)):
        return {"admin": user.ten_dang_nhap}

    usernames = ("sec_sv_active", "sec_sv_locked", "sec_admin_active")
    with transactional_scope() as db:
        db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap.in_(usernames)))

    try:
        with transactional_scope() as db:
            u_sv = NguoiDung(
                ten_dang_nhap="sec_sv_active",
                mat_khau_hash=get_password_hash("Pass123!"),
                vai_tro="sinh_vien",
                ho_ten="SV Active",
                email="sec_sv_active@hcmue.edu.vn",
                dang_hoat_dong=True,
            )
            u_locked = NguoiDung(
                ten_dang_nhap="sec_sv_locked",
                mat_khau_hash=get_password_hash("Pass123!"),
                vai_tro="sinh_vien",
                ho_ten="SV Locked",
                email="sec_sv_locked@hcmue.edu.vn",
                dang_hoat_dong=False,
            )
            u_admin = NguoiDung(
                ten_dang_nhap="sec_admin_active",
                mat_khau_hash=get_password_hash("Pass123!"),
                vai_tro="admin",
                ho_ten="Admin Active",
                email="sec_admin_active@hcmue.edu.vn",
                dang_hoat_dong=True,
            )
            db.add_all([u_sv, u_locked, u_admin])
            db.flush()
            sv_id, locked_id, admin_id = u_sv.id, u_locked.id, u_admin.id

        client = TestClient(test_app)

        # Missing token -> 401
        assert client.get("/me").status_code == 401
        # Invalid token -> 401
        assert client.get("/me", headers={"Authorization": "Bearer bad.token.here"}).status_code == 401

        # Locked user -> 401
        locked_tok = create_access_token(
            sub="sec_sv_locked", user_id=locked_id, vai_tro="sinh_vien", ho_ten="SV Locked"
        )
        assert client.get("/me", headers={"Authorization": f"Bearer {locked_tok}"}).status_code == 401

        # Active student -> 200 on /me, 403 on /admin-only
        sv_tok = create_access_token(
            sub="sec_sv_active", user_id=sv_id, vai_tro="sinh_vien", ho_ten="SV Active"
        )
        r_me = client.get("/me", headers={"Authorization": f"Bearer {sv_tok}"})
        assert r_me.status_code == 200 and r_me.json()["role"] == "sinh_vien"
        assert client.get("/admin-only", headers={"Authorization": f"Bearer {sv_tok}"}).status_code == 403

        # Active admin -> 200 on /admin-only
        admin_tok = create_access_token(
            sub="sec_admin_active", user_id=admin_id, vai_tro="admin", ho_ten="Admin Active"
        )
        r_adm = client.get("/admin-only", headers={"Authorization": f"Bearer {admin_tok}"})
        assert r_adm.status_code == 200 and r_adm.json()["admin"] == "sec_admin_active"
    finally:
        with transactional_scope() as db:
            db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap.in_(usernames)))
