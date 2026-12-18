"""Kiem thu bo fixture HTML an danh va cau hinh selector cho VLE HCMUE."""

from pathlib import Path
from bs4 import BeautifulSoup

from backend.crawler.selectors import (
    COURSE_TREE_SELECTORS,
    FORBIDDEN_EXAM_CLICK_KEYWORDS,
    MY_COURSES_SELECTORS,
    VLE_MY_COURSES_URL,
)

FIXTURES_DIR = Path("/app/tests/fixtures")


def test_mycourses_fixture_matches_selectors_and_is_anonymized() -> None:
    html = (FIXTURES_DIR / "mycourses.html").read_text(encoding="utf-8")
    assert VLE_MY_COURSES_URL.endswith("/courses/courses/mycourses")
    assert "PHPSESSID" not in html
    assert "password" not in html.lower()

    soup = BeautifulSoup(html, "lxml")
    cards = soup.select(MY_COURSES_SELECTORS["course_card"][0])
    assert len(cards) == 2
    assert cards[0].get("data-course-id") == "10421"
    assert cards[1].get("data-course-code") == "COMP1401"


def test_course_tree_fixture_covers_all_vle_resource_groups() -> None:
    html = (FIXTURES_DIR / "course_tree.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "lxml")

    sections = soup.select(COURSE_TREE_SELECTORS["section_container"][0])
    assert len(sections) == 3

    items = soup.select(COURSE_TREE_SELECTORS["resource_item"][0])
    types = {item.get("data-type") for item in items}
    expected_types = {
        "html_page",
        "survey",
        "pdf",
        "video",
        "infographic",
        "voice",
        "assignment",
        "scorm",
        "pptx",
        "exam",
        "forum",
    }
    assert expected_types.issubset(types)

    # Xac minh tu khoa cam click Start Quiz bao phu nut trong fixture ky thi
    exam_btn = soup.select_one(".btn-start-quiz")
    assert exam_btn is not None
    btn_text = exam_btn.get_text(strip=True).lower()
    assert any(kw in btn_text for kw in FORBIDDEN_EXAM_CLICK_KEYWORDS)
