"""Kiem thu Controlled Tree Crawler (dedup, SSRF, 3-group filter) & API /api/v1/courses (chong IDOR)."""

from pathlib import Path
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete

from backend.core.database import transactional_scope
from backend.crawler.tree_crawler import parse_course_tree_html
from backend.main import app
from backend.models.models import AuditLog, NguoiDung
from backend.routers import courses as courses_router_module
from backend.services.vle_session_service import revoke_vle_session, save_vle_session

FIXTURES_DIR = Path("/app/tests/fixtures")


def test_parse_course_tree_deduplicates_urls_and_respects_section_selection() -> None:
    html = (FIXTURES_DIR / "course_tree.html").read_text(encoding="utf-8")
    # Append a duplicate PDF URL + an external SSRF URL into section 1
    dup_and_ssrf = html.replace(
        "</ul>\n    </section>",
        (
            '<li class="resource-item" data-resource-id="res-dup" data-type="pdf">'
            '<a class="resource-link" href="/courses/10421/files/chuong1_http_html5.pdf?utm_source=x#p1">Dup PDF</a>'
            "</li>"
            '<li class="resource-item" data-resource-id="res-ssrf" data-type="pdf">'
            '<a class="resource-link" href="https://evil.com/pwn.pdf">Evil SSRF</a>'
            "</li></ul>\n    </section>"
        ),
        1,
    )

    sections = parse_course_tree_html(dup_and_ssrf)
    assert len(sections) == 3
    all_urls = [r.nguon_url for s in sections for r in s.tai_nguyens]
    # Duplicate and SSRF URL must not appear
    assert len(all_urls) == len(set(all_urls)) == 12
    assert all(u.startswith("https://vle.hcmue.edu.vn/") for u in all_urls)

    # Filter to only section sec-1
    only_sec1 = parse_course_tree_html(html, selected_section_keys={"sec-1"})
    assert len(only_sec1) == 1 and only_sec1[0].section_key == "sec-1"


def test_courses_api_sync_toc_delete_and_anti_idor(monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)
    users = [("course_sv_a", "course_sv_a@hcmue.edu.vn"), ("course_sv_b", "course_sv_b@hcmue.edu.vn")]

    with transactional_scope() as db:
        db.execute(delete(AuditLog).where(AuditLog.actor_username.in_([u[0] for u in users])))
        db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap.in_([u[0] for u in users])))

    mycourses_html = (FIXTURES_DIR / "mycourses.html").read_text(encoding="utf-8")
    course_tree_html = (FIXTURES_DIR / "course_tree.html").read_text(encoding="utf-8")

    def fake_fetch(url: str, storage_state: dict) -> str:
        if "mycourses" in url:
            return mycourses_html
        return course_tree_html

    monkeypatch.setattr(courses_router_module, "fetch_vle_html_with_session", fake_fetch)

    try:
        tokens = {}
        ids = {}
        for uname, uemail in users:
            r_reg = client.post(
                "/api/v1/auth/register",
                json={"ten_dang_nhap": uname, "mat_khau": "CoursePass123!", "ho_ten": uname, "email": uemail},
            )
            assert r_reg.status_code == 201
            ids[uname] = r_reg.json()["id"]
            tokens[uname] = client.post(
                "/api/v1/auth/login", json={"ten_dang_nhap": uname, "mat_khau": "CoursePass123!"}
            ).json()["access_token"]
            revoke_vle_session(ids[uname])

        h_a = {"Authorization": f"Bearer {tokens['course_sv_a']}"}
        h_b = {"Authorization": f"Bearer {tokens['course_sv_b']}"}

        # Sync without VLE session -> 401 VLE_SESSION_EXPIRED
        assert client.post("/api/v1/courses/sync", headers=h_a).status_code == 401

        # Save VLE session for user A and sync twice (idempotent UPSERT)
        save_vle_session(ids["course_sv_a"], {"cookies": [{"name": "PHPSESSID", "value": "ok"}]})
        r_sync1 = client.post("/api/v1/courses/sync", headers=h_a)
        assert r_sync1.status_code == 200 and r_sync1.json()["synced_count"] == 2
        r_sync2 = client.post("/api/v1/courses/sync", headers=h_a)
        assert r_sync2.status_code == 200 and r_sync2.json()["synced_count"] == 2

        courses_a = client.get("/api/v1/courses", headers=h_a).json()
        assert len(courses_a) == 2
        course_id_a = courses_a[0]["id"]

        # Preview TOC for user A
        r_toc = client.get(f"/api/v1/courses/{course_id_a}/toc", headers=h_a)
        assert r_toc.status_code == 200
        toc_data = r_toc.json()
        assert toc_data["summary_counts"] == {
            "SKIP": 3,
            "ACTION_ONLY": 3,
            "EXTRACT_AND_SUMMARIZE": 6,
        }

        # Anti-IDOR: user B cannot see, preview TOC, or delete user A's course
        assert client.get("/api/v1/courses", headers=h_b).json() == []
        save_vle_session(ids["course_sv_b"], {"cookies": [{"name": "PHPSESSID", "value": "ok_b"}]})
        assert client.get(f"/api/v1/courses/{course_id_a}/toc", headers=h_b).status_code == 404
        assert client.delete(f"/api/v1/courses/{course_id_a}", headers=h_b).status_code == 404

        # User A deletes own course -> 200
        assert client.delete(f"/api/v1/courses/{course_id_a}", headers=h_a).status_code == 200
        assert len(client.get("/api/v1/courses", headers=h_a).json()) == 1
    finally:
        for uid in ids.values():
            revoke_vle_session(uid)
        with transactional_scope() as db:
            db.execute(delete(AuditLog).where(AuditLog.actor_username.in_([u[0] for u in users])))
            db.execute(delete(NguoiDung).where(NguoiDung.ten_dang_nhap.in_([u[0] for u in users])))
