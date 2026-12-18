"""Kiem thu API Phien quet (POST/GET /scans), SSE Streaming (/events), Cancel (/cancel) va chong IDOR."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from backend.core.database import transactional_scope
from backend.core.redis_client import get_sync_redis, key_job_cancel
from backend.core.security import create_access_token, get_password_hash
from backend.main import app
from backend.models.models import KhoaHoc, NguoiDung
from backend.services import scan_service


def _create_user_and_token(prefix: str) -> tuple[int, str, dict[str, str]]:
    suffix = uuid.uuid4().hex[:8]
    username = f"{prefix}_{suffix}"
    with transactional_scope() as db:
        u = NguoiDung(
            ten_dang_nhap=username,
            mat_khau_hash=get_password_hash("StrongPass123!"),
            vai_tro="sinh_vien",
            ho_ten=f"User {prefix}",
            email=f"{username}@hcmue.edu.vn",
            dang_hoat_dong=True,
        )
        db.add(u)
        db.flush()
        uid = u.id
    token = create_access_token(
        sub=username,
        user_id=uid,
        vai_tro="sinh_vien",
        ho_ten=f"User {prefix}",
    )
    return uid, token, {"Authorization": f"Bearer {token}"}


def _create_course(user_id: int) -> int:
    suffix = uuid.uuid4().hex[:8]
    with transactional_scope() as db:
        c = KhoaHoc(
            nguoi_dung_id=user_id,
            vle_course_id=f"vc_{suffix}",
            ma_khoa_hoc="COMP2001",
            ten_khoa_hoc="Cơ sở dữ liệu nâng cao",
            course_url=f"https://vle.hcmue.edu.vn/courses/courses/{suffix}",
        )
        db.add(c)
        db.flush()
        return c.id


def _delete_users(*user_ids: int) -> None:
    with transactional_scope() as db:
        for uid in user_ids:
            u = db.get(NguoiDung, uid)
            if u is not None:
                db.delete(u)


def test_create_cancel_sse_and_anti_idor(monkeypatch) -> None:
    enqueued: list[tuple] = []

    async def fake_enqueue(fn_name: str, *args, **kwargs) -> str:
        enqueued.append((fn_name, args, kwargs))
        return "job-mock-001"

    monkeypatch.setattr(scan_service, "enqueue_worker_job", fake_enqueue)
    # Cap nhat tham chieu mac dinh trong create_scan_session
    orig_create = scan_service.create_scan_session

    async def patched_create(db, current_user, req, **kw):
        return await orig_create(db, current_user, req, enqueue_fn=fake_enqueue)

    monkeypatch.setattr("backend.routers.scans.create_scan_session", patched_create)

    uid_a, token_a, hdr_a = _create_user_and_token("scan_a")
    uid_b, token_b, hdr_b = _create_user_and_token("scan_b")
    course_a = _create_course(uid_a)

    client = TestClient(app)
    redis_client = get_sync_redis()
    scan_id = None

    try:
        # 1) User B khong duoc tao phien quet tren khoa hoc cua User A (chong IDOR)
        resp_idor_create = client.post(
            "/api/v1/scans",
            headers=hdr_b,
            json={"khoa_hoc_id": course_a, "che_do_tom_tat": "TEXTRANK_OFFLINE"},
        )
        assert resp_idor_create.status_code == 403

        # 2) User A tao phien quet thanh cong -> 201 + enqueue ARQ
        resp_create = client.post(
            "/api/v1/scans",
            headers=hdr_a,
            json={
                "khoa_hoc_id": course_a,
                "che_do_tom_tat": "TEXTRANK_OFFLINE",
                "nha_cung_cap_llm": "none",
                "pdf_engine": "pymupdf",
                "che_do_nhung_anh": "relative_zip",
            },
        )
        assert resp_create.status_code == 201
        created = resp_create.json()
        scan_id = created["id"]
        assert created["trang_thai"] == "cho_xu_ly"
        assert len(enqueued) == 1 and enqueued[0][0] == "run_scan_pipeline"

        # 3) Liet ke & chi tiet phien quet cua User A
        list_resp = client.get("/api/v1/scans", headers=hdr_a)
        assert list_resp.status_code == 200
        assert any(item["id"] == scan_id for item in list_resp.json())

        # 4) User B bi chan IDOR tren detail, cancel, stats va SSE
        assert client.get(f"/api/v1/scans/{scan_id}", headers=hdr_b).status_code == 403
        assert client.post(f"/api/v1/scans/{scan_id}/cancel", headers=hdr_b).status_code == 403
        assert client.get(f"/api/v1/scans/{scan_id}/stats", headers=hdr_b).status_code == 403
        assert client.get(f"/api/v1/scans/{scan_id}/events?token={token_b}").status_code == 403
        assert client.get(f"/api/v1/scans/{scan_id}/events").status_code == 401

        # 5) User A huy phien quet -> Redis co co job_cancel va DB chuyen da_huy
        cancel_resp = client.post(f"/api/v1/scans/{scan_id}/cancel", headers=hdr_a)
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["trang_thai"] == "da_huy"
        assert redis_client.get(key_job_cancel(scan_id)) == "1"

        # 6) SSE /events qua query ?token= (cho EventSource trinh duyet) tra event: progress & event: done
        with client.stream("GET", f"/api/v1/scans/{scan_id}/events?token={token_a}") as sse_resp:
            assert sse_resp.status_code == 200
            assert "text/event-stream" in sse_resp.headers["content-type"]
            body_text = "".join(sse_resp.iter_text())
            assert "event: progress" in body_text
            assert "event: done" in body_text
            assert '"status": "da_huy"' in body_text
    finally:
        if scan_id is not None:
            redis_client.delete(key_job_cancel(scan_id))
            redis_client.delete(f"job_progress_last:{scan_id}")
        _delete_users(uid_a, uid_b)
