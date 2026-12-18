"""Kiem thu RBAC Cong Quan tri (UC12-UC14): sinh_vien bi chan 403, admin quan ly Users, Config, Queue & Audit Logs."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import delete

from backend.core.database import transactional_scope
from backend.core.redis_client import get_sync_redis
from backend.core.security import create_access_token, get_password_hash
from backend.main import app
from backend.models.models import AuditLog, NguoiDung
from backend.routers.admin import RUNTIME_CONFIG_REDIS_KEY


def _make_user(prefix: str, role: str) -> tuple[int, str, dict[str, str]]:
    suffix = uuid.uuid4().hex[:8]
    username = f"{prefix}_{suffix}"
    with transactional_scope() as db:
        u = NguoiDung(
            ten_dang_nhap=username,
            mat_khau_hash=get_password_hash("InitPass123!"),
            vai_tro=role,
            ho_ten=f"User {prefix}",
            email=f"{username}@hcmue.edu.vn",
            dang_hoat_dong=True,
        )
        db.add(u)
        db.flush()
        uid = u.id
    tok = create_access_token(sub=username, user_id=uid, vai_tro=role, ho_ten=f"User {prefix}")
    return uid, username, {"Authorization": f"Bearer {tok}"}


def test_student_is_forbidden_403_on_all_admin_endpoints() -> None:
    sv_id, _sv_name, sv_hdr = _make_user("rbac_sv", "sinh_vien")
    client = TestClient(app)

    try:
        # Khong co JWT -> 401
        assert client.get("/api/v1/admin/users").status_code == 401

        # sinh_vien -> 403 Forbidden tren toan bo /api/v1/admin/*
        assert client.get("/api/v1/admin/users", headers=sv_hdr).status_code == 403
        assert (
            client.patch(
                f"/api/v1/admin/users/{sv_id}/status",
                headers=sv_hdr,
                json={"dang_hoat_dong": False},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/admin/users/{sv_id}/reset-password",
                headers=sv_hdr,
                json={"mat_khau_moi": "NewStrongPass123!"},
            ).status_code
            == 403
        )
        assert client.get("/api/v1/admin/config", headers=sv_hdr).status_code == 403
        assert (
            client.put("/api/v1/admin/config", headers=sv_hdr, json={"vle_rate_limit_rps": 1.5}).status_code
            == 403
        )
        assert client.get("/api/v1/admin/queue", headers=sv_hdr).status_code == 403
        assert client.get("/api/v1/admin/audit-logs", headers=sv_hdr).status_code == 403
    finally:
        with transactional_scope() as db:
            u = db.get(NguoiDung, sv_id)
            if u:
                db.delete(u)


def test_admin_manages_users_config_queue_and_audit_logs() -> None:
    adm_id, adm_name, adm_hdr = _make_user("rbac_adm", "admin")
    sv_id, sv_name, sv_hdr = _make_user("rbac_target", "sinh_vien")
    client = TestClient(app)
    redis_client = get_sync_redis()
    orig_cfg = redis_client.get(RUNTIME_CONFIG_REDIS_KEY)

    try:
        # 1) Liet ke nguoi dung + tim kiem (khong lo mat_khau_hash)
        r_list = client.get(f"/api/v1/admin/users?search={sv_name}", headers=adm_hdr)
        assert r_list.status_code == 200
        users = r_list.json()
        assert len(users) == 1 and users[0]["ten_dang_nhap"] == sv_name
        assert "mat_khau_hash" not in users[0]

        # 2) Admin khong duoc tu khoa chinh minh (400)
        assert (
            client.patch(
                f"/api/v1/admin/users/{adm_id}/status",
                headers=adm_hdr,
                json={"dang_hoat_dong": False},
            ).status_code
            == 400
        )

        # 3) Khoa tai khoan sinh vien -> sinh vien lap tuc bi chan 401 tren /auth/me
        r_lock = client.patch(
            f"/api/v1/admin/users/{sv_id}/status",
            headers=adm_hdr,
            json={"dang_hoat_dong": False},
        )
        assert r_lock.status_code == 200 and r_lock.json()["dang_hoat_dong"] is False
        assert client.get("/api/v1/auth/me", headers=sv_hdr).status_code in (401, 403)

        # Mo khoa lai & cap lai mat khau moi
        assert (
            client.patch(
                f"/api/v1/admin/users/{sv_id}/status",
                headers=adm_hdr,
                json={"dang_hoat_dong": True},
            ).status_code
            == 200
        )
        new_pw = "ResetSecret999!"
        r_reset = client.post(
            f"/api/v1/admin/users/{sv_id}/reset-password",
            headers=adm_hdr,
            json={"mat_khau_moi": new_pw},
        )
        assert r_reset.status_code == 200

        # Sinh vien dang nhap duoc bang mat khau moi
        r_login = client.post(
            "/api/v1/auth/login",
            json={"ten_dang_nhap": sv_name, "mat_khau": new_pw},
        )
        assert r_login.status_code == 200

        # 4) Doc & cap nhat cau hinh he thong
        r_cfg_put = client.put(
            "/api/v1/admin/config",
            headers=adm_hdr,
            json={"vle_rate_limit_rps": 1.5, "default_pdf_engine": "docling"},
        )
        assert r_cfg_put.status_code == 200
        assert r_cfg_put.json()["vle_rate_limit_rps"] == 1.5
        assert r_cfg_put.json()["default_pdf_engine"] == "docling"

        # 5) Xem trang thai hang doi ARQ Worker
        r_q = client.get("/api/v1/admin/queue", headers=adm_hdr)
        assert r_q.status_code == 200
        assert r_q.json()["redis_connected"] is True

        # 6) Tra cuu Audit Logs & kiem chung KHONG ro ri mat khau moi
        r_logs = client.get(f"/api/v1/admin/audit-logs?actor={adm_name}", headers=adm_hdr)
        assert r_logs.status_code == 200
        logs = r_logs.json()
        actions = {row["action"] for row in logs}
        assert {"ADMIN_USER_STATUS_CHANGED", "ADMIN_PASSWORD_RESET", "ADMIN_CONFIG_UPDATED"}.issubset(
            actions
        )
        assert all(new_pw not in row["summary"] for row in logs)
    finally:
        if orig_cfg is None:
            redis_client.delete(RUNTIME_CONFIG_REDIS_KEY)
        else:
            redis_client.set(RUNTIME_CONFIG_REDIS_KEY, orig_cfg)
        with transactional_scope() as db:
            db.execute(delete(AuditLog).where(AuditLog.actor_username.in_([adm_name, sv_name])))
            for uid in (adm_id, sv_id):
                u = db.get(NguoiDung, uid)
                if u:
                    db.delete(u)
