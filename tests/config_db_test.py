"""Kiem thu Fail-Fast Settings va SQLAlchemy 2.0 transactional_scope (commit/rollback)."""

import base64
import os
import pytest
from pydantic import ValidationError
from sqlalchemy import text

from backend.core.config import Settings
from backend.core.database import check_database_connection, transactional_scope


def _strong_fernet_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode("utf-8")


def test_fail_fast_short_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="32 bytes"):
        Settings(app_env="development", jwt_secret="too-short-secret")


def test_fail_fast_invalid_fernet_key() -> None:
    with pytest.raises(ValidationError, match="Fernet"):
        Settings(app_env="development", vle_session_enc_key="not-a-valid-fernet-key")


def test_fail_fast_production_rejects_default_secrets() -> None:
    # Default JWT secret must fail in production
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(
            app_env="production",
            vle_session_enc_key=_strong_fernet_key(),
            postgres_password="strong-prod-password-99!",
        )

    # Default Fernet key must fail in production
    with pytest.raises(ValidationError, match="VLE_SESSION_ENC_KEY"):
        Settings(
            app_env="production",
            jwt_secret="A" * 48,
            postgres_password="strong-prod-password-99!",
        )

    # Default weak DB password must fail in production
    with pytest.raises(ValidationError, match="POSTGRES_PASSWORD"):
        Settings(
            app_env="production",
            jwt_secret="A" * 48,
            vle_session_enc_key=_strong_fernet_key(),
            postgres_password="postgres",
        )


def test_production_accepts_strong_secrets() -> None:
    cfg = Settings(
        app_env="production",
        jwt_secret="S" * 48,
        vle_session_enc_key=_strong_fernet_key(),
        postgres_password="StrongProdPassword!2026",
        vle_extra_media_hosts="cdn.hcmue.edu.vn, media.hcmue.edu.vn",
    )
    assert cfg.app_env == "production"
    assert cfg.allowed_media_hosts == {
        "vle.hcmue.edu.vn",
        "cdn.hcmue.edu.vn",
        "media.hcmue.edu.vn",
    }


def test_database_connection_and_transactional_scope_commit_rollback() -> None:
    assert check_database_connection() is True

    test_user = "tx_scope_user_commit"
    rollback_user = "tx_scope_user_rollback"

    # Cleanup before test
    with transactional_scope() as db:
        db.execute(
            text("DELETE FROM nguoi_dung WHERE ten_dang_nhap IN (:u1, :u2)"),
            {"u1": test_user, "u2": rollback_user},
        )

    # 1. Commit succeeds and persists
    with transactional_scope() as db:
        db.execute(
            text(
                "INSERT INTO nguoi_dung (ten_dang_nhap, mat_khau_hash, vai_tro, ho_ten, email) "
                "VALUES (:u, 'hash', 'sinh_vien', 'Commit User', 'commit_tx@hcmue.edu.vn')"
            ),
            {"u": test_user},
        )

    with transactional_scope() as db:
        cnt = db.execute(
            text("SELECT COUNT(*) FROM nguoi_dung WHERE ten_dang_nhap = :u"),
            {"u": test_user},
        ).scalar_one()
        assert cnt == 1

    # 2. Exception triggers atomic ROLLBACK
    with pytest.raises(RuntimeError, match="boom"):
        with transactional_scope() as db:
            db.execute(
                text(
                    "INSERT INTO nguoi_dung (ten_dang_nhap, mat_khau_hash, vai_tro, ho_ten, email) "
                    "VALUES (:u, 'hash', 'sinh_vien', 'Rollback User', 'rollback_tx@hcmue.edu.vn')"
                ),
                {"u": rollback_user},
            )
            raise RuntimeError("boom")

    with transactional_scope() as db:
        cnt_rb = db.execute(
            text("SELECT COUNT(*) FROM nguoi_dung WHERE ten_dang_nhap = :u"),
            {"u": rollback_user},
        ).scalar_one()
        assert cnt_rb == 0

    # Cleanup after test
    with transactional_scope() as db:
        db.execute(
            text("DELETE FROM nguoi_dung WHERE ten_dang_nhap = :u"),
            {"u": test_user},
        )
