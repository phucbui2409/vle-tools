"""DOM selectors and URL patterns for HCMUE VLE (LOOP LMS: vle.hcmue.edu.vn)."""

from __future__ import annotations

VLE_BASE_URL = "https://vle.hcmue.edu.vn"
VLE_LOGIN_URL = "https://vle.hcmue.edu.vn/users/users/login"
VLE_MY_COURSES_URL = "https://vle.hcmue.edu.vn/courses/courses/mycourses"

# Danh sach selector du phong (fallback) cho form dang nhap LOOP LMS
LOGIN_FORM_SELECTORS = {
    "username_inputs": [
        'input#input_email',
        'input[name="login"]',
        'input[name="username"]',
        'input[name="email"]',
        'input#username',
        'input[type="text"]',
    ],
    "password_inputs": [
        'input#input_password',
        'input[name="password"]',
        'input#password',
        'input[type="password"]',
    ],
    "submit_buttons": [
        'button[type="submit"]',
        'input[type="submit"]',
        'button:has-text("Sign In")',
        'button:has-text("Đăng nhập")',
    ],
}

# Selector trang /courses/courses/mycourses
MY_COURSES_SELECTORS = {
    "course_card": [
        ".vle-course-card",
        ".course-card",
        ".course-item",
        "[data-course-id]",
        ".card.course",
    ],
    "course_title": [
        ".course-title",
        ".card-title",
        "h3",
        "h4",
        "a[href*='/courses/']",
    ],
    "course_code": [
        ".course-code",
        "[data-course-code]",
    ],
    "instructor": [
        ".course-instructor",
        ".instructor-name",
        "[data-instructor]",
    ],
    "semester": [
        ".course-semester",
        ".semester-badge",
        "[data-semester]",
    ],
    "view_link": [
        "a.btn-view-course",
        "a[href*='/courses/view']",
        "a[href*='/course/view']",
        "a[href*='/courses/']",
    ],
}

# Selector cay chuong muc & tai nguyen trong trang chi tiet khoa hoc
COURSE_TREE_SELECTORS = {
    "section_container": [
        ".course-section",
        ".module-section",
        ".topic-section",
        "[data-section-id]",
    ],
    "section_title": [
        ".section-title",
        ".module-title",
        "h2",
        "h3",
    ],
    "section_desc": [
        ".section-summary",
        ".section-description",
    ],
    "resource_item": [
        ".resource-item",
        ".activity-item",
        ".lesson-item",
        "[data-resource-id]",
        "li.activity",
    ],
    "resource_link": [
        "a.resource-link",
        "a[href]",
    ],
    "resource_deadline": [
        ".deadline",
        ".due-date",
        "[data-deadline]",
    ],
}

# Cac nut hanh dong KHOI TAO LUOT THI bi CAM TUYET DOI click (Security invariant)
FORBIDDEN_EXAM_CLICK_KEYWORDS = (
    "start attempt",
    "attempt quiz",
    "re-attempt quiz",
    "continue the last attempt",
    "begin exam",
    "bắt đầu làm bài",
    "tiếp tục làm bài",
    "tham gia thi ngay",
    "làm bài ngay",
    "start quiz",
    "take exam",
)
