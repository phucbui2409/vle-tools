"""VLE HCMUE connector: cookie/storageState normalization, ephemeral Playwright login & My Courses parser."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any
from urllib.parse import urlsplit

import httpx

from backend.core.url_guard import canonicalize_vle_url, is_allowed_vle_url, validate_vle_url
from backend.crawler.selectors import (
    LOGIN_FORM_SELECTORS,
    MY_COURSES_SELECTORS,
    VLE_BASE_URL,
    VLE_LOGIN_URL,
    VLE_MY_COURSES_URL,
)


@dataclass(frozen=True)
class ParsedCourseItem:
    vle_course_id: str
    ma_khoa_hoc: str | None
    ten_khoa_hoc: str
    giang_vien: str | None
    hoc_ky: str | None
    course_url: str


def parse_cookie_input_to_storage_state(
    raw_cookie_or_json: str,
    *,
    domain: str = "vle.hcmue.edu.vn",
) -> dict[str, Any]:
    """Chuyen chuoi header Cookie (PHPSESSID=...) hoac storageState JSON sang chuan Playwright."""
    text = (raw_cookie_or_json or "").strip()
    if not text:
        raise ValueError("Du lieu cookie khong duoc de trong.")

    # Truong hop 1: Nguoi dung dan Playwright storageState JSON hoac mang cookie JSON
    if text.startswith("{") or text.startswith("["):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError("Chuoi JSON cookie/storageState khong hop le.") from exc

        raw_cookies = parsed.get("cookies", []) if isinstance(parsed, dict) else parsed
        if not isinstance(raw_cookies, list) or not raw_cookies:
            raise ValueError("storageState JSON khong chua danh sach cookies hop le.")

        cookies: list[dict[str, Any]] = []
        for item in raw_cookies:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            value = str(item.get("value", "")).strip()
            c_domain = str(item.get("domain", domain)).strip().lstrip(".").lower()
            if not name or not value:
                continue
            # Chi giu cookie thuoc mien vle.hcmue.edu.vn de chong ro ri sang mien khac
            if c_domain != domain and not c_domain.endswith(f".{domain}"):
                continue
            cookies.append(
                {
                    "name": name,
                    "value": value,
                    "domain": c_domain,
                    "path": str(item.get("path", "/")),
                    "secure": bool(item.get("secure", True)),
                    "httpOnly": bool(item.get("httpOnly", False)),
                }
            )
        if not cookies:
            raise ValueError(f"Khong tim thay cookie nao thuoc ten mien {domain}.")
        return {"cookies": cookies, "origins": []}

    # Truong hop 2: Chuoi header Cookie dang "PHPSESSID=abc; loop_token=xyz"
    if text.lower().startswith("cookie:"):
        text = text.split(":", 1)[1].strip()

    cookies = []
    for part in text.split(";"):
        segment = part.strip()
        if "=" not in segment:
            continue
        name, value = segment.split("=", 1)
        name = name.strip()
        value = value.strip()
        if not name or not value:
            continue
        cookies.append(
            {
                "name": name,
                "value": value,
                "domain": domain,
                "path": "/",
                "secure": True,
                "httpOnly": False,
            }
        )

    if not cookies:
        raise ValueError("Khong phan tich duoc cap key=value nao tu chuoi cookie.")
    return {"cookies": cookies, "origins": []}


def storage_state_to_httpx_cookies(storage_state: dict[str, Any]) -> dict[str, str]:
    """Trich dict {name: value} de dung lai cho httpx AsyncClient."""
    result: dict[str, str] = {}
    for cookie in storage_state.get("cookies", []):
        if isinstance(cookie, dict) and cookie.get("name") and cookie.get("value"):
            result[str(cookie["name"])] = str(cookie["value"])
    return result


def _first_match(node: Any, selectors: list[str]) -> Any:
    for sel in selectors:
        found = node.select_one(sel)
        if found is not None:
            return found
    return None


def _extract_course_id_from_url(url: str) -> str:
    parsed = urlsplit(url)
    # Uu tien id so o cuoi path (/courses/view/10421) hoac query ?id=10421
    match = re.search(r"/(\d+)(?:$|[/?])", parsed.path)
    if match:
        return match.group(1)
    q_match = re.search(r"(?:^|&)id=([^&]+)", parsed.query)
    if q_match:
        return q_match.group(1)
    return parsed.path.strip("/").replace("/", "_") or "unknown"


def parse_my_courses_html(html: str, *, base_url: str = VLE_BASE_URL) -> list[ParsedCourseItem]:
    """Phan tich DOM trang /courses/courses/mycourses thanh danh sach khoa hoc hop le."""
    from bs4 import BeautifulSoup  # Import cuc bo de fastapi nhe van chay duoc ham khac

    soup = BeautifulSoup(html, "html.parser")
    cards = []
    for sel in MY_COURSES_SELECTORS["course_card"]:
        cards = soup.select(sel)
        if cards:
            break

    courses: list[ParsedCourseItem] = []
    seen_ids: set[str] = set()

    for card in cards:
        link_el = _first_match(card, MY_COURSES_SELECTORS["view_link"])
        if link_el is None or not link_el.get("href"):
            continue

        raw_href = str(link_el.get("href")).strip()
        try:
            canonical_url = canonicalize_vle_url(raw_href, base_url=base_url)
        except Exception:
            # Bo qua lien ket nam ngoai Allowlist vle.hcmue.edu.vn
            continue

        title_el = _first_match(card, MY_COURSES_SELECTORS["course_title"])
        title = title_el.get_text(" ", strip=True) if title_el else ""
        if not title:
            title = link_el.get_text(" ", strip=True) or "Khóa học VLE"

        vle_id = str(card.get("data-course-id") or "").strip() or _extract_course_id_from_url(
            canonical_url
        )
        if vle_id in seen_ids:
            continue
        seen_ids.add(vle_id)

        code_el = _first_match(card, MY_COURSES_SELECTORS["course_code"])
        code = (
            str(card.get("data-course-code") or "").strip()
            or (code_el.get_text(" ", strip=True) if code_el else None)
            or None
        )

        inst_el = _first_match(card, MY_COURSES_SELECTORS["instructor"])
        instructor = inst_el.get_text(" ", strip=True) if inst_el else None

        sem_el = _first_match(card, MY_COURSES_SELECTORS["semester"])
        semester = sem_el.get_text(" ", strip=True) if sem_el else None

        courses.append(
            ParsedCourseItem(
                vle_course_id=vle_id[:100],
                ma_khoa_hoc=code[:50] if code else None,
                ten_khoa_hoc=title[:255],
                giang_vien=instructor[:255] if instructor else None,
                hoc_ky=semester[:50] if semester else None,
                course_url=canonical_url,
            )
        )

    return courses


def verify_vle_session_http(storage_state: dict[str, Any], *, timeout: float = 12.0) -> bool:
    """Xac thuc phien cookie bang request GET toi trang My Courses (Allowlist host)."""
    target_url = validate_vle_url(VLE_MY_COURSES_URL)
    cookies = storage_state_to_httpx_cookies(storage_state)
    if not cookies:
        return False

    with httpx.Client(
        cookies=cookies,
        follow_redirects=True,
        timeout=timeout,
        headers={"User-Agent": "VLE-Tool/1.0 (+https://vle.hcmue.edu.vn)"},
    ) as client:
        resp = client.get(target_url)
        final_url = str(resp.url)
        if not is_allowed_vle_url(final_url):
            return False
        # Neu bi redirect ve trang login thi phien khong hop le
        if resp.status_code != 200 or "/login" in urlsplit(final_url).path.lower():
            return False
        return True


async def ephemeral_playwright_login(username: str, password: str) -> dict[str, Any]:
    """Dang nhap tam thoi vao vle.hcmue.edu.vn bang Playwright va xoa ngay mat khau khoi RAM."""
    from playwright.async_api import async_playwright

    validate_vle_url(VLE_LOGIN_URL)
    storage_state: dict[str, Any]
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context()
            page = await context.new_page()

            # Chan moi request ra ngoai ten mien vle.hcmue.edu.vn (SSRF Guard)
            async def _route_guard(route):
                if is_allowed_vle_url(route.request.url, allow_media_hosts=True):
                    await route.continue_()
                else:
                    await route.abort()

            await page.route("**/*", _route_guard)
            await page.goto(VLE_LOGIN_URL, wait_until="domcontentloaded", timeout=25000)

            for sel in LOGIN_FORM_SELECTORS["username_inputs"]:
                if await page.locator(sel).count() > 0:
                    await page.fill(sel, username)
                    break

            for sel in LOGIN_FORM_SELECTORS["password_inputs"]:
                if await page.locator(sel).count() > 0:
                    await page.fill(sel, password)
                    break

            for sel in LOGIN_FORM_SELECTORS["submit_buttons"]:
                if await page.locator(sel).count() > 0:
                    await page.click(sel)
                    break

            await page.wait_for_load_state("networkidle", timeout=25000)
            await page.goto(VLE_MY_COURSES_URL, wait_until="domcontentloaded", timeout=25000)
            if "/login" in urlsplit(page.url).path.lower():
                raise ValueError("Dang nhap VLE HCMUE that bai (sai tai khoan hoac mat khau).")

            storage_state = await context.storage_state()
            await browser.close()
    finally:
        # Xoa ngay bien tham chieu mat khau khoi RAM
        password = ""
        del password

    return storage_state
