"""Kiem thu giao dien Dang nhap, tai nguyen JS/CSS qua Caddy HTTPS va luong Auth end-to-end."""

import httpx
from sqlalchemy import delete

from backend.core.database import transactional_scope
from backend.models.models import AuditLog, NguoiDung


def test_static_frontend_shell_assets_served_over_https() -> None:
    expected_assets = [
        ("/login.html", "VLE-Tool HCMUE"),
        ("/index.html", "/js/pages/dashboard.js"),
        ("/css/app.css", "vle-shell-header"),
        ("/js/core/api.js", "Authorization"),
        ("/js/core/auth.js", "enforceRouteGuard"),
        ("/js/login.js", "/api/v1/auth/vle-login"),
        ("/js/pages/layout.js", "initAppShell"),
        ("/js/pages/dashboard.js", "initAppShell"),
        ("/profiles.html", "/js/pages/profiles.js"),
        ("/js/pages/profiles.js", "initAppShell"),
        ("/stats.html", "/js/pages/stats.js"),
        ("/js/pages/stats.js", "initAppShell"),
        ("/admin.html", "/js/pages/admin.js"),
        ("/js/pages/admin.js", "requireAdmin: true"),
    ]
    with httpx.Client(verify=False, timeout=5.0) as client:
        for path, marker in expected_assets:
            resp = client.get(f"https://caddy{path}")
            assert resp.status_code == 200, f"Asset {path} failed with {resp.status_code}"
            assert marker in resp.text, f"Marker {marker!r} missing in {path}"
            # Verify DOM-safe coding: no unsafe innerHTML assignments in auth/layout scripts
            if path.endswith(".js"):
                assert ".innerHTML" not in resp.text, f"Unsafe innerHTML found in {path}"


def test_login_and_me_flow_through_caddy_https() -> None:
    username = "ui_https_sv01"
    email = "ui_https_sv01@hcmue.edu.vn"

    with transactional_scope() as db:
        db.execute(delete(AuditLog).where(AuditLog.actor_username == username))
        db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap == username))

    try:
        with httpx.Client(verify=False, timeout=5.0) as client:
            r_reg = client.post(
                "https://caddy/api/v1/auth/register",
                json={
                    "ten_dang_nhap": username,
                    "mat_khau": "HttpsUiPass123!",
                    "ho_ten": "UI HTTPS Test",
                    "email": email,
                },
            )
            assert r_reg.status_code == 201

            r_login = client.post(
                "https://caddy/api/v1/auth/login",
                json={"ten_dang_nhap": username, "mat_khau": "HttpsUiPass123!"},
            )
            assert r_login.status_code == 200
            token = r_login.json()["access_token"]

            r_me = client.get(
                "https://caddy/api/v1/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r_me.status_code == 200
            assert r_me.json()["ten_dang_nhap"] == username
    finally:
        with transactional_scope() as db:
            db.execute(delete(AuditLog).where(AuditLog.actor_username == username))
            db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap == username))
