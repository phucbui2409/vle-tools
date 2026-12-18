"""Two-tier Resource Filter & Action Tagger (SKIP / ACTION_ONLY / EXTRACT_AND_SUMMARIZE)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
from urllib.parse import urlsplit

from backend.crawler.selectors import FORBIDDEN_EXAM_CLICK_KEYWORDS

VN_TZ = timezone(timedelta(hours=7))

VALID_RESOURCE_TYPES = {
    "html_page",
    "pdf",
    "docx",
    "pptx",
    "xlsx",
    "infographic",
    "video",
    "voice",
    "scorm",
    "survey",
    "assignment",
    "exam",
    "forum",
    "folder_zip",
    "external_link",
}

VALID_ACTIONS = {
    "tom_tat",
    "danh_dau_bai_thi",
    "danh_dau_nop_bai",
    "danh_dau_thao_luan",
    "bo_qua",
}

KNOWLEDGE_MEDIA_TYPES = {"pdf", "video", "voice", "infographic", "scorm", "pptx", "docx", "xlsx"}

# Tang 2: Regex tu khoa tieng Viet & tieng Anh
_SKIP_PATTERN = re.compile(
    r"(?i)(lời nói đầu|giới thiệu chung|giới thiệu khóa học|hướng dẫn sử dụng\s*vle|"
    r"hướng dẫn học tập|khảo sát|phiếu đánh giá|đánh giá khóa học|"
    r"\bpreface\b|\bsurvey\b|\bfeedback\b|\bquestionnaire\b|\bwelcome\b)"
)

_EXAM_PATTERN = re.compile(
    r"(?i)(kỳ thi|bài thi|kiểm tra|trắc nghiệm|thi giữa kỳ|thi cuối kỳ|"
    r"tham gia.*thi|\bexam\b|\bquiz\b|\bmidterm\b|\bfinal\s*test\b|\bassessment\b)"
)

_ASSIGNMENT_PATTERN = re.compile(
    r"(?i)(nộp bài|bài tập|tiểu luận|đồ án|nộp file|gửi bài|"
    r"\bassignment\b|\bsubmission\b|\bhomework\b|\bupload\s*file\b)"
)

_GRADED_FORUM_PATTERN = re.compile(
    r"(?i)(tính điểm|chuyên cần|bắt buộc|thảo luận có điểm|\bgraded\b|\battendance\b)"
)

_VN_DATE_PATTERN = re.compile(
    r"(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(\d{1,2}):(\d{2}))?"
)


@dataclass(frozen=True)
class ClassificationResult:
    loai_tai_nguyen: str
    hanh_dong_xu_ly: str
    nhom_xu_ly: str  # "SKIP" | "ACTION_ONLY" | "EXTRACT_AND_SUMMARIZE"
    ly_do: str
    allow_deep_navigation: bool


def detect_resource_type(
    title: str,
    url: str,
    *,
    dom_type_hint: str | None = None,
) -> str:
    """Tang 1: Nhan dien loai tai nguyen tu thuoc tinh DOM, URL pattern, duoi tep va tieu de."""
    if dom_type_hint:
        hint = dom_type_hint.strip().lower()
        if hint in VALID_RESOURCE_TYPES:
            return hint
        if hint == "quiz":
            return "exam"

    path = urlsplit(url).path.lower()
    t_lower = (title or "").lower()

    # Kiem tra phan mo rong tep
    if path.endswith(".pdf") or ".pdf" in t_lower:
        return "pdf"
    if path.endswith((".pptx", ".ppt")) or ".pptx" in t_lower:
        return "pptx"
    if path.endswith((".docx", ".doc")) or ".docx" in t_lower:
        return "docx"
    if path.endswith((".xlsx", ".xls")) or ".xlsx" in t_lower:
        return "xlsx"
    if path.endswith((".mp4", ".webm", ".mkv", ".mov", ".m3u8")) or "/video/" in path:
        return "video"
    if path.endswith((".mp3", ".m4a", ".wav", ".ogg", ".aac")) or "/audio/" in path or "/voice/" in path:
        return "voice"
    if path.endswith((".png", ".jpg", ".jpeg", ".webp", ".svg")) or "infographic" in t_lower or "infographic" in path:
        return "infographic"
    if path.endswith(".zip"):
        return "folder_zip"

    # Kiem tra URL pattern cua LOOP LMS
    if any(seg in path for seg in ("/scorm/", "/ispring/", "/articulate/")):
        return "scorm"
    if any(seg in path for seg in ("/survey/", "/feedback/")):
        return "survey"
    if any(seg in path for seg in ("/exam/", "/quiz/", "/test/")):
        return "exam"
    if any(seg in path for seg in ("/assignment/", "/assign/", "/submission/")):
        return "assignment"
    if any(seg in path for seg in ("/forum/", "/discussion/")):
        return "forum"

    # Du phong tu tieu de
    if "scorm" in t_lower:
        return "scorm"
    if "video" in t_lower:
        return "video"
    if "voice" in t_lower or "ghi âm" in t_lower or "audio" in t_lower:
        return "voice"
    if _EXAM_PATTERN.search(title or ""):
        return "exam"
    if _ASSIGNMENT_PATTERN.search(title or ""):
        return "assignment"
    if "khảo sát" in t_lower or "survey" in t_lower:
        return "survey"

    return "html_page"


def classify_resource(
    title: str,
    url: str,
    *,
    dom_type_hint: str | None = None,
    bo_qua_mac_dinh: bool = True,
    manual_action_override: str | None = None,
) -> ClassificationResult:
    """Phan loai 2 tang vao 3 nhom SKIP / ACTION_ONLY / EXTRACT_AND_SUMMARIZE."""
    loai = detect_resource_type(title, url, dom_type_hint=dom_type_hint)

    # Ap dung ghi de thu cong tu UI (UC04) neu hop le
    if manual_action_override:
        override = manual_action_override.strip().lower()
        if override not in VALID_ACTIONS:
            raise ValueError(f"Hanh dong ghi de khong hop le: {manual_action_override!r}")
        if override == "bo_qua":
            return ClassificationResult(
                loai_tai_nguyen=loai,
                hanh_dong_xu_ly="bo_qua",
                nhom_xu_ly="SKIP",
                ly_do="Bo qua theo tuy chinh thu cong",
                allow_deep_navigation=False,
            )
        if override in {"danh_dau_bai_thi", "danh_dau_nop_bai", "danh_dau_thao_luan"}:
            return ClassificationResult(
                loai_tai_nguyen=loai,
                hanh_dong_xu_ly=override,
                nhom_xu_ly="ACTION_ONLY",
                ly_do="Danh dau hanh dong theo tuy chinh thu cong",
                allow_deep_navigation=False,
            )
        # Bat bien an toan: khong cho phep dieu huong sau vao muc ky thi (tranh kich hoat luot thi)
        return ClassificationResult(
            loai_tai_nguyen=loai,
            hanh_dong_xu_ly="tom_tat",
            nhom_xu_ly="EXTRACT_AND_SUMMARIZE",
            ly_do="Tom tat sau theo tuy chinh thu cong",
            allow_deep_navigation=(loai != "exam"),
        )

    # 1. Uu tien ACTION_ONLY cho Ky thi & Nop bai tap (tuyet doi khong quet sau de thi)
    if loai == "exam" or (_EXAM_PATTERN.search(title or "") and loai not in KNOWLEDGE_MEDIA_TYPES):
        return ClassificationResult(
            loai_tai_nguyen="exam" if loai == "html_page" else loai,
            hanh_dong_xu_ly="danh_dau_bai_thi",
            nhom_xu_ly="ACTION_ONLY",
            ly_do="Muc tham gia ky thi — chi danh dau Checklist, cam vao lam bai",
            allow_deep_navigation=False,
        )

    if loai == "assignment" or (
        _ASSIGNMENT_PATTERN.search(title or "") and loai not in KNOWLEDGE_MEDIA_TYPES
    ):
        return ClassificationResult(
            loai_tai_nguyen="assignment" if loai == "html_page" else loai,
            hanh_dong_xu_ly="danh_dau_nop_bai",
            nhom_xu_ly="ACTION_ONLY",
            ly_do="Trang nop bai tap — chi danh dau Checklist kem han nop",
            allow_deep_navigation=False,
        )

    if loai == "forum":
        if _GRADED_FORUM_PATTERN.search(title or ""):
            return ClassificationResult(
                loai_tai_nguyen="forum",
                hanh_dong_xu_ly="danh_dau_thao_luan",
                nhom_xu_ly="ACTION_ONLY",
                ly_do="Dien dan thao luan tinh diem chuyen can",
                allow_deep_navigation=False,
            )
        if bo_qua_mac_dinh:
            return ClassificationResult(
                loai_tai_nguyen="forum",
                hanh_dong_xu_ly="bo_qua",
                nhom_xu_ly="SKIP",
                ly_do="Dien dan chung khong tinh diem",
                allow_deep_navigation=False,
            )

    # 2. Nhom SKIP mac dinh: Khao sat HTML, Loi noi dau, Gioi thieu chung
    if bo_qua_mac_dinh:
        if loai == "survey":
            return ClassificationResult(
                loai_tai_nguyen="survey",
                hanh_dong_xu_ly="bo_qua",
                nhom_xu_ly="SKIP",
                ly_do="Trang khao sat HTML (bo qua theo bo loc mac dinh)",
                allow_deep_navigation=False,
            )
        if loai not in KNOWLEDGE_MEDIA_TYPES and _SKIP_PATTERN.search(title or ""):
            return ClassificationResult(
                loai_tai_nguyen=loai,
                hanh_dong_xu_ly="bo_qua",
                nhom_xu_ly="SKIP",
                ly_do="Loi noi dau / Gioi thieu / Khao sat (bo qua theo bo loc mac dinh)",
                allow_deep_navigation=False,
            )

    # 3. Nhom EXTRACT_AND_SUMMARIZE: PDF, Video, Voice, Infographic, SCORM, PPTX, DOCX, HTML bai hoc
    return ClassificationResult(
        loai_tai_nguyen=loai,
        hanh_dong_xu_ly="tom_tat",
        nhom_xu_ly="EXTRACT_AND_SUMMARIZE",
        ly_do=f"Hoc lieu kien thuc ({loai}) — quet va tom tat day du y chinh",
        allow_deep_navigation=True,
    )


def parse_deadline_datetime(raw_value: str | None) -> datetime | None:
    """Trich moc thoi gian han nop (ISO 8601 hoac dinh dang Viet Nam DD/MM/YYYY HH:MM)."""
    if not raw_value or not raw_value.strip():
        return None
    text = raw_value.strip()

    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=VN_TZ)
    except ValueError:
        pass

    match = _VN_DATE_PATTERN.search(text)
    if match:
        day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        hour = int(match.group(4)) if match.group(4) else 23
        minute = int(match.group(5)) if match.group(5) else 59
        try:
            return datetime(year, month, day, hour, minute, tzinfo=VN_TZ)
        except ValueError:
            return None
    return None


def is_forbidden_exam_click(element_text: str | None) -> bool:
    """Bao ve bat bien: chan tuyet doi moi hanh dong bam nut khoi tao luot thi."""
    if not element_text:
        return False
    lowered = element_text.strip().lower()
    return any(kw in lowered for kw in FORBIDDEN_EXAM_CLICK_KEYWORDS)
