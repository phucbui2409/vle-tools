"""Kiem thu Bo loc phan loai 2 tang / 3 nhom (SKIP / ACTION_ONLY / EXTRACT_AND_SUMMARIZE)."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from bs4 import BeautifulSoup
import pytest

from backend.crawler.resource_filter import (
    classify_resource,
    is_forbidden_exam_click,
    parse_deadline_datetime,
)

FIXTURES_DIR = Path("/app/tests/fixtures")


def test_classifies_course_tree_fixture_into_3_groups_accurately() -> None:
    html = (FIXTURES_DIR / "course_tree.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")

    results: dict[str, tuple[str, str, bool]] = {}
    for item in soup.select(".resource-item"):
        res_id = item["data-resource-id"]
        dom_type = item.get("data-type")
        link = item.select_one("a.resource-link")
        title = link.get_text(" ", strip=True)
        url = "https://vle.hcmue.edu.vn" + link["href"]
        res = classify_resource(title, url, dom_type_hint=dom_type)
        results[res_id] = (res.nhom_xu_ly, res.hanh_dong_xu_ly, res.allow_deep_navigation)

    # Nhom 1: SKIP (Loi noi dau, Gioi thieu chung, Khao sat HTML)
    assert results["res-01"] == ("SKIP", "bo_qua", False)
    assert results["res-02"] == ("SKIP", "bo_qua", False)
    assert results["res-03"] == ("SKIP", "bo_qua", False)

    # Nhom 3: EXTRACT_AND_SUMMARIZE (PDF, Video, Infographic, Voice, SCORM, PPTX)
    for rid in ("res-11", "res-12", "res-13", "res-14", "res-21", "res-22"):
        assert results[rid] == ("EXTRACT_AND_SUMMARIZE", "tom_tat", True)

    # Nhom 2: ACTION_ONLY (Nop bai tap, Ky thi — cam deep nav, Dien dan chuyen can)
    assert results["res-15"] == ("ACTION_ONLY", "danh_dau_nop_bai", False)
    assert results["res-23"] == ("ACTION_ONLY", "danh_dau_bai_thi", False)
    assert results["res-24"] == ("ACTION_ONLY", "danh_dau_thao_luan", False)


def test_knowledge_pdf_titled_gioi_thieu_is_not_skipped() -> None:
    res = classify_resource(
        "Giới thiệu chung về Lý thuyết Đồ thị.pdf",
        "https://vle.hcmue.edu.vn/courses/10588/files/intro_graph.pdf",
    )
    assert res.loai_tai_nguyen == "pdf"
    assert res.nhom_xu_ly == "EXTRACT_AND_SUMMARIZE"
    assert res.hanh_dong_xu_ly == "tom_tat"


def test_manual_override_and_exam_deep_navigation_invariant() -> None:
    # Override a preface page to summarize
    r1 = classify_resource(
        "Lời nói đầu môn học",
        "https://vle.hcmue.edu.vn/courses/10421/page/preface",
        manual_action_override="tom_tat",
    )
    assert r1.nhom_xu_ly == "EXTRACT_AND_SUMMARIZE" and r1.allow_deep_navigation is True

    # Even if user overrides an exam item, allow_deep_navigation MUST stay False
    r_exam = classify_resource(
        "Kỳ thi cuối kỳ",
        "https://vle.hcmue.edu.vn/courses/10421/exam/final",
        dom_type_hint="exam",
        manual_action_override="tom_tat",
    )
    assert r_exam.allow_deep_navigation is False

    with pytest.raises(ValueError):
        classify_resource("Test", "https://vle.hcmue.edu.vn/p", manual_action_override="invalid")


def test_parse_deadline_and_forbidden_exam_button_guard() -> None:
    dt_iso = parse_deadline_datetime("2026-10-15T23:59:00+07:00")
    assert dt_iso == datetime(2026, 10, 15, 23, 59, tzinfo=timezone(timedelta(hours=7)))

    dt_vn = parse_deadline_datetime("Hạn nộp: 15/10/2026 23:59")
    assert dt_vn == datetime(2026, 10, 15, 23, 59, tzinfo=timezone(timedelta(hours=7)))

    assert parse_deadline_datetime("Không có hạn") is None

    assert is_forbidden_exam_click("Bắt đầu làm bài") is True
    assert is_forbidden_exam_click("Start Attempt Now") is True
    assert is_forbidden_exam_click("Tải xuống PDF") is False
