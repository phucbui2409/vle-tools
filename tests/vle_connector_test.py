"""Kiem thu VLE Connector (cookie parser, My Courses DOM parser) va API /api/v1/vle/* (UC02)."""

import json
from pathlib import Path
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete

from backend.core.database import transactional_scope
from backend.crawler.vle_connector import (
    parse_cookie_input_to_storage_state,
    parse_my_courses_html,
    storage_state_to_httpx_cookies,
)
from backend.main import app
from backend.models.models import AuditLog, NguoiDung
from backend.routers import vle_session as vle_router_module
from backend.services.vle_session_service import load_vle_session, revoke_vle_session

FIXTURES_DIR = Path("/app/tests/fixtures")


def test_parse_cookie_header_and_storage_state_json() -> None:
    st1 = parse_cookie_input_to_storage_state("Cookie: PHPSESSID=abc123; loop_lang=vi")
    assert len(st1["cookies"]) == 2
    assert storage_state_to_httpx_cookies(st1) == {"PHPSESSID": "abc123", "loop_lang": "vi"}

    # JSON storageState filters out foreign domains
    raw_json = json.dumps(
        {
            "cookies": [
                {"name": "PHPSESSID", "value": "vle_ok", "domain": "vle.hcmue.edu.vn"},
                {"name": "EVIL", "value": "drop_me", "domain": "evil.com"},
            ]
        }
    )
    st2 = parse_cookie_input_to_storage_state(raw_json)
    assert len(st2["cookies"]) == 1
    assert st2["cookies"][0]["name"] == "PHPSESSID"

    with pytest.raises(ValueError):
        parse_cookie_input_to_storage_state("   ")


def test_parse_my_courses_html_fixture_and_ignore_ssrf_links() -> None:
    html = (FIXTURES_DIR / "mycourses.html").read_text(encoding="utf-8")
    # Inject an evil external card to ensure SSRF guard skips it
    evil_card = (
        '<article class="vle-course-card" data-course-id="666">'
        '<h3 class="course-title">Evil</h3>'
        '<a class="btn-view-course" href="https://evil.com/steal">Go</a></article>'
    )
    courses = parse_my_courses_html(html + evil_card)
    assert len(courses) == 2
    assert courses[0].vle_course_id == "10421"
    assert courses[0].ma_khoa_hoc == "COMP1802"
    assert courses[0].ten_khoa_hoc == "Thiết kế Web và Ứng dụng"
    assert courses[0].course_url == "https://vle.hcmue.edu.vn/courses/view/10421"
    # Second course URL must have tracking utm_source and fragment stripped
    assert courses[1].vle_course_id == "10588"
    assert courses[1].course_url == "https://vle.hcmue.edu.vn/courses/view/10588"


def test_vle_session_api_connect_status_disconnect(monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)
    username = "vle_conn_sv01"
    email = "vle_conn_sv01@hcmue.edu.vn"

    with transactional_scope() as db:
        db.execute(delete(AuditLog).where(AuditLog.actor_username == username))
        db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap == username))

    try:
        r_reg = client.post(
            "/api/v1/auth/register",
            json={
                "ten_dang_nhap": username,
                "mat_khau": "VleConnPass123!",
                "ho_ten": "VLE Conn SV",
                "email": email,
            },
        )
        assert r_reg.status_code == 201
        user_id = r_reg.json()["id"]
        revoke_vle_session(user_id)

        token = client.post(
            "/api/v1/auth/login",
            json={"ten_dang_nhap": username, "mat_khau": "VleConnPass123!"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Initial status: disconnected
        st0 = client.get("/api/v1/vle/status", headers=headers)
        assert st0.status_code == 200 and st0.json()["connected"] is False

        # Mock live HTTP verification to return False first -> 401
        monkeypatch.setattr(vle_router_module, "verify_vle_session_http", lambda st: False)
        r_bad = client.post(
            "/api/v1/vle/connect",
            headers=headers,
            json={"mode": "cookie", "cookie_input": "PHPSESSID=expired_cookie", "verify_live": True},
        )
        assert r_bad.status_code == 401

        # Mock live HTTP verification to return True -> 200 & encrypted in Redis
        monkeypatch.setattr(vle_router_module, "verify_vle_session_http", lambda st: True)
        r_ok = client.post(
            "/api/v1/vle/connect",
            headers=headers,
            json={"mode": "cookie", "cookie_input": "PHPSESSID=valid_cookie_xyz", "verify_live": True},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["connected"] is True
        assert "valid_cookie_xyz" not in r_ok.text

        loaded = load_vle_session(user_id)
        assert loaded is not None and loaded["cookies"][0]["value"] == "valid_cookie_xyz"

        # Status now connected
        st1 = client.get("/api/v1/vle/status", headers=headers)
        assert st1.status_code == 200 and st1.json()["connected"] is True

        # Disconnect revokes immediately
        r_del = client.delete("/api/v1/vle/session", headers=headers)
        assert r_del.status_code == 200 and r_del.json()["connected"] is False
        assert load_vle_session(user_id) is None
    finally:
        with transactional_scope() as db:
            db.execute(delete(AuditLog).where(AuditLog.actor_username == username))
            db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap == username))
