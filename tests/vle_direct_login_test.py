"""Kiem thu luong dang nhap 1 buoc bang tai khoan VLE HCMUE (khong can dang ky, tu dong lien ket VLE & dong bo My Courses)."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs
import uuid

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import delete, select

from backend.core.database import transactional_scope
from backend.core.security import get_password_hash, verify_password
from backend.crawler.vle_connector import ephemeral_http_login
from backend.main import app
from backend.models.models import AuditLog, KhoaHoc, NguoiDung
from backend.routers import auth as auth_router
from backend.services.vle_session_service import get_vle_session_status, revoke_vle_session


LOGIN_PAGE_HTML = """<!doctype html>
<html><body>
<form action="/users/users/login" method="post">
  <input name="_method" type="hidden" value="POST" />
  <input name="_csrfToken" type="hidden" value="csrf_token_demo_123" />
  <input id="training-type" name="training_type" type="hidden" value="student_training" />
  <input id="input_email" name="login" type="text" />
  <input id="input_password" name="password" type="password" />
  <button type="submit">Sign In</button>
</form>
</body></html>
"""

MY_COURSES_FIXTURE = (Path("/app/tests/fixtures/mycourses.html")).read_text(encoding="utf-8")


def test_ephemeral_http_login_cakephp_form_success_and_wrong_password() -> None:
    def mock_vle_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path == "/users/users/login":
            return httpx.Response(
                200,
                text=LOGIN_PAGE_HTML,
                headers={"Set-Cookie": "CAKEPHP=sess_init_01; Path=/; Secure"},
            )
        if request.method == "POST" and path == "/users/users/login":
            form = parse_qs(request.content.decode("utf-8"))
            assert form.get("_csrfToken") == ["csrf_token_demo_123"]
            assert form.get("training_type") == ["student_training"]
            if form.get("password") == ["ValidVlePass!"]:
                return httpx.Response(
                    302,
                    headers={
                        "Location": "https://vle.hcmue.edu.vn/courses/courses/mycourses",
                        "Set-Cookie": "CAKEPHP=sess_authed_999; Path=/; Secure",
                    },
                )
            # Sai mat khau -> giu nguyen o trang login
            return httpx.Response(200, text=LOGIN_PAGE_HTML)
        if request.method == "GET" and path == "/courses/courses/mycourses":
            return httpx.Response(
                200,
                text='<div class="user-name">Trần Minh Khôi</div>' + MY_COURSES_FIXTURE,
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(mock_vle_handler)
    state, html, display_name = ephemeral_http_login(
        "4801104999", "ValidVlePass!", transport=transport
    )
    assert display_name == "Trần Minh Khôi"
    assert any(c["name"] == "CAKEPHP" and c["value"] == "sess_authed_999" for c in state["cookies"])
    assert "course-card" in html or "mycourses" in html.lower() or "Lý thuyết" in html

    with pytest.raises(ValueError):
        ephemeral_http_login("4801104999", "WrongPass!", transport=transport)


def test_vle_direct_login_auto_provisions_user_links_vle_and_syncs_courses(monkeypatch) -> None:
    suffix = uuid.uuid4().hex[:8]
    vle_username = f"4801{suffix}"
    vle_password = "RealVlePassword123!"
    created_uid: int | None = None

    def fake_vle_login(username: str, password: str):
        if username == vle_username and password == vle_password:
            return (
                {
                    "cookies": [
                        {
                            "name": "CAKEPHP",
                            "value": f"cake_{suffix}",
                            "domain": "vle.hcmue.edu.vn",
                            "path": "/",
                            "secure": True,
                            "httpOnly": False,
                        }
                    ],
                    "origins": [],
                },
                MY_COURSES_FIXTURE,
                "Nguyễn Minh Tú",
            )
        raise ValueError("Tài khoản hoặc mật khẩu VLE HCMUE không chính xác.")

    monkeypatch.setattr(auth_router, "ephemeral_http_login", fake_vle_login)
    client = TestClient(app)

    try:
        # 1) Sai mat khau VLE -> 401 & KHONG tao tai khoan rac trong DB
        r_bad = client.post(
            "/api/v1/auth/vle-login",
            json={"ten_dang_nhap": vle_username, "mat_khau": "WrongPassword!"},
        )
        assert r_bad.status_code == 401
        with transactional_scope() as db:
            assert (
                db.execute(
                    select(NguoiDung).where(NguoiDung.ten_dang_nhap == vle_username)
                ).scalar_one_or_none()
                is None
            )

        # 2) Dang nhap 1 buoc thanh cong -> tu tao user + tu lien ket VLE + tu dong bo My Courses
        r_ok = client.post(
            "/api/v1/auth/vle-login",
            json={
                "ten_dang_nhap": vle_username,
                "mat_khau": vle_password,
                "auto_sync_courses": True,
            },
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        created_uid = body["user"]["id"]
        assert body["user"]["ten_dang_nhap"] == vle_username
        assert body["user"]["ho_ten"] == "Nguyễn Minh Tú"
        assert body["user"]["vai_tro"] == "sinh_vien"
        assert body["vle_connected"] is True
        assert body["vle_expires_in_seconds"] > 0
        assert body["synced_courses_count"] >= 1

        # Zero-Plaintext invariant: mat khau trong DB la random hash, KHONG phai mat khau VLE
        with transactional_scope() as db:
            u_db = db.get(NguoiDung, created_uid)
            assert u_db is not None
            assert verify_password(vle_password, u_db.mat_khau_hash) is False

        # Kiem tra API /vle/status va /courses hoat dong ngay voi JWT vua cap
        hdr = {"Authorization": f"Bearer {body['access_token']}"}
        st_resp = client.get("/api/v1/vle/status", headers=hdr)
        assert st_resp.status_code == 200 and st_resp.json()["connected"] is True

        courses_resp = client.get("/api/v1/courses", headers=hdr)
        assert courses_resp.status_code == 200
        assert len(courses_resp.json()) == body["synced_courses_count"]

        # 3) Dang nhap lai lan 2 -> tai su dung dung user id (khong tao trung)
        r_ok2 = client.post(
            "/api/v1/auth/vle-login",
            json={"ten_dang_nhap": vle_username, "mat_khau": vle_password},
        )
        assert r_ok2.status_code == 200
        assert r_ok2.json()["user"]["id"] == created_uid

        # 4) Kiem tra dang nhap Cookie 1 buoc (verify_live=False)
        r_ck = client.post(
            "/api/v1/auth/vle-cookie-login",
            json={
                "cookie_input": f"CAKEPHP=cookie_direct_{suffix}",
                "ten_tai_khoan": vle_username,
                "verify_live": False,
                "auto_sync_courses": False,
            },
        )
        assert r_ck.status_code == 200
        assert r_ck.json()["user"]["id"] == created_uid
        assert r_ck.json()["vle_connected"] is True
    finally:
        if created_uid is not None:
            revoke_vle_session(created_uid)
            with transactional_scope() as db:
                db.execute(delete(AuditLog).where(AuditLog.actor_username == vle_username))
                db.execute(delete(KhoaHoc).where(KhoaHoc.nguoi_dung_id == created_uid))
                u = db.get(NguoiDung, created_uid)
                if u is not None:
                    db.delete(u)


def test_local_admin_can_still_sign_in_via_vle_login_endpoint() -> None:
    suffix = uuid.uuid4().hex[:8]
    adm_un = f"adm_vle_{suffix}"
    adm_pw = "AdminLocalPass123!"
    adm_id = 0
    try:
        with transactional_scope() as db:
            a = NguoiDung(
                ten_dang_nhap=adm_un,
                mat_khau_hash=get_password_hash(adm_pw),
                vai_tro="admin",
                ho_ten="Quản trị cục bộ",
                email=f"{adm_un}@hcmue.edu.vn",
                dang_hoat_dong=True,
            )
            db.add(a)
            db.flush()
            adm_id = a.id

        client = TestClient(app)
        resp = client.post(
            "/api/v1/auth/vle-login",
            json={"ten_dang_nhap": adm_un, "mat_khau": adm_pw},
        )
        assert resp.status_code == 200
        assert resp.json()["user"]["vai_tro"] == "admin"
        assert get_vle_session_status(adm_id)["connected"] is False
    finally:
        if adm_id:
            with transactional_scope() as db:
                db.execute(delete(AuditLog).where(AuditLog.actor_username == adm_un))
                u = db.get(NguoiDung, adm_id)
                if u:
                    db.delete(u)


def test_login_and_dashboard_html_remove_registration_and_cookie_ui() -> None:
    login_html = Path("/app/web/login.html").read_text(encoding="utf-8")
    assert 'id="register-form"' not in login_html
    assert 'id="tab-register"' not in login_html
    assert 'id="cookie-login-form"' not in login_html
    assert 'id="tab-vle-cookie"' not in login_html
    assert 'id="login-form"' in login_html

    index_html = Path("/app/web/index.html").read_text(encoding="utf-8")
    assert 'id="form-vle-cookie"' not in index_html
    assert 'id="tab-vle-cookie"' not in index_html
    assert 'id="form-vle-ephemeral"' in index_html
