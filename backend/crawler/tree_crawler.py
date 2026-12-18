"""Controlled Course Tree Crawler (BFS/DFS, URL Canonicalization, VisitedURLs & 3-group filter)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from bs4 import BeautifulSoup
import httpx

from backend.core.config import get_settings
from backend.core.url_guard import canonicalize_vle_url, validate_vle_url
from backend.crawler.resource_filter import (
    classify_resource,
    parse_deadline_datetime,
)
from backend.crawler.selectors import COURSE_TREE_SELECTORS, VLE_BASE_URL
from backend.crawler.vle_connector import storage_state_to_httpx_cookies


@dataclass
class CrawledResourceNode:
    vle_resource_id: str
    tieu_de: str
    nguon_url: str
    loai_tai_nguyen: str
    hanh_dong_xu_ly: str
    nhom_xu_ly: str
    ly_do: str
    allow_deep_navigation: bool
    deadline_luc: datetime | None = None


@dataclass
class CrawledSectionNode:
    section_key: str
    thu_tu: int
    tieu_de: str
    mo_ta: str | None = None
    tai_nguyens: list[CrawledResourceNode] = field(default_factory=list)


def _first_match(node: Any, selectors: list[str]) -> Any:
    for sel in selectors:
        found = node.select_one(sel)
        if found is not None:
            return found
    return None


def parse_course_tree_html(
    html: str,
    *,
    base_url: str = VLE_BASE_URL,
    bo_qua_mac_dinh: bool = True,
    manual_overrides: dict[str, str] | None = None,
    selected_section_keys: set[str] | None = None,
) -> list[CrawledSectionNode]:
    """Duyet cay chuong muc & tai nguyen cua 1 khoa hoc co chuan hoa URL & chong trung lap."""
    soup = BeautifulSoup(html, "html.parser")
    sections_dom = []
    for sel in COURSE_TREE_SELECTORS["section_container"]:
        sections_dom = soup.select(sel)
        if sections_dom:
            break

    overrides = manual_overrides or {}
    visited_urls: set[str] = set()
    sections: list[CrawledSectionNode] = []

    for idx, sec_el in enumerate(sections_dom):
        sec_key = str(sec_el.get("data-section-id") or f"sec-{idx}").strip()
        if selected_section_keys is not None and sec_key not in selected_section_keys:
            continue

        order_raw = sec_el.get("data-order")
        thu_tu = int(order_raw) if (order_raw is not None and str(order_raw).isdigit()) else idx

        title_el = _first_match(sec_el, COURSE_TREE_SELECTORS["section_title"])
        sec_title = title_el.get_text(" ", strip=True) if title_el else f"Chương {idx + 1}"

        desc_el = _first_match(sec_el, COURSE_TREE_SELECTORS["section_desc"])
        sec_desc = desc_el.get_text(" ", strip=True) if desc_el else None

        res_elements = []
        for sel in COURSE_TREE_SELECTORS["resource_item"]:
            res_elements = sec_el.select(sel)
            if res_elements:
                break

        resources: list[CrawledResourceNode] = []
        for r_idx, res_el in enumerate(res_elements):
            link_el = _first_match(res_el, COURSE_TREE_SELECTORS["resource_link"])
            if link_el is None or not link_el.get("href"):
                continue

            raw_href = str(link_el.get("href")).strip()
            try:
                canonical_url = canonicalize_vle_url(raw_href, base_url=base_url)
            except Exception:
                # Loai bo link vi pham SSRF Allowlist
                continue

            # Chong vong lap & tai trung URL trong cung cay khoa hoc
            if canonical_url in visited_urls:
                continue
            visited_urls.add(canonical_url)

            res_id = str(res_el.get("data-resource-id") or f"{sec_key}-res-{r_idx}").strip()
            dom_type = res_el.get("data-type")
            title = link_el.get_text(" ", strip=True) or f"Tài nguyên {r_idx + 1}"

            deadline_el = _first_match(res_el, COURSE_TREE_SELECTORS["resource_deadline"])
            deadline_raw = None
            if deadline_el is not None:
                deadline_raw = deadline_el.get("data-deadline") or deadline_el.get_text(
                    " ", strip=True
                )
            deadline_dt = parse_deadline_datetime(str(deadline_raw) if deadline_raw else None)

            override_action = overrides.get(res_id) or overrides.get(canonical_url)
            cls_res = classify_resource(
                title,
                canonical_url,
                dom_type_hint=str(dom_type) if dom_type else None,
                bo_qua_mac_dinh=bo_qua_mac_dinh,
                manual_action_override=override_action,
            )

            resources.append(
                CrawledResourceNode(
                    vle_resource_id=res_id[:120],
                    tieu_de=title[:300],
                    nguon_url=canonical_url,
                    loai_tai_nguyen=cls_res.loai_tai_nguyen,
                    hanh_dong_xu_ly=cls_res.hanh_dong_xu_ly,
                    nhom_xu_ly=cls_res.nhom_xu_ly,
                    ly_do=cls_res.ly_do,
                    allow_deep_navigation=cls_res.allow_deep_navigation,
                    deadline_luc=deadline_dt,
                )
            )

        sections.append(
            CrawledSectionNode(
                section_key=sec_key,
                thu_tu=thu_tu,
                tieu_de=sec_title[:300],
                mo_ta=sec_desc,
                tai_nguyens=resources,
            )
        )

    sections.sort(key=lambda s: s.thu_tu)
    return sections


def fetch_vle_html_with_session(
    url: str,
    storage_state: dict[str, Any],
    *,
    timeout: float = 20.0,
) -> str:
    """Tai trang HTML tren vle.hcmue.edu.vn bang cookies phien da giai ma trong RAM."""
    safe_url = validate_vle_url(url)
    cookies = storage_state_to_httpx_cookies(storage_state)
    with httpx.Client(
        cookies=cookies,
        follow_redirects=True,
        timeout=timeout,
        verify=get_settings().vle_ssl_verify,
        headers={"User-Agent": "VLE-Tool/1.0 (+https://vle.hcmue.edu.vn)"},
    ) as client:
        resp = client.get(safe_url)
        validate_vle_url(str(resp.url))
        resp.raise_for_status()
        return resp.text
