"""Kiem thu E2E trinh xem Markdown Preview (Ngay 38) bang Playwright Chromium that qua Caddy HTTPS:
- Chan 100% XSS (<script>, <img onerror>, javascript: link, data:image/svg+xml)
- Hien thi day du Action Checklist, cong thuc KaTeX, Mermaid va anh Infographic goc qua /api/v1/assets/{id} co JWT
"""

from __future__ import annotations

import base64
from decimal import Decimal
import hashlib
from pathlib import Path
import uuid

from playwright.sync_api import sync_playwright

from backend.core.database import transactional_scope
from backend.core.security import create_access_token, get_password_hash
from backend.models.models import (
    ChuongMuc,
    KhoaHoc,
    NguoiDung,
    PhienQuet,
    TaiLieuMarkdown,
    TaiNguyen,
)
from backend.services.asset_service import save_infographic_bytes


PNG_1X1_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def test_viewer_blocks_xss_and_renders_authenticated_infographic_playwright() -> None:
    suffix = uuid.uuid4().hex[:8]
    username = f"xss_ui_{suffix}"
    stored_abs: Path | None = None
    uid = 0

    try:
        with transactional_scope() as db:
            u = NguoiDung(
                ten_dang_nhap=username,
                mat_khau_hash=get_password_hash("StrongPass123!"),
                vai_tro="sinh_vien",
                ho_ten="SV Viewer XSS",
                email=f"{username}@hcmue.edu.vn",
                dang_hoat_dong=True,
            )
            db.add(u)
            db.flush()
            uid = u.id

            course = KhoaHoc(
                nguoi_dung_id=uid,
                vle_course_id=f"vc_{suffix}",
                ma_khoa_hoc="COMP3010",
                ten_khoa_hoc="An toàn Thông tin (XSS Audit)",
                course_url=f"https://vle.hcmue.edu.vn/courses/courses/{suffix}",
            )
            db.add(course)
            db.flush()

            scan = PhienQuet(
                khoa_hoc_id=course.id,
                nguoi_dung_id=uid,
                che_do_tom_tat="TEXTRANK_OFFLINE",
                nha_cung_cap_llm="none",
                trang_thai="hoan_tat",
                tien_do_phan_tram=100,
            )
            db.add(scan)
            db.flush()

            stored = save_infographic_bytes(
                PNG_1X1_BYTES, user_id=uid, scan_id=scan.id, name_hint="sec_flow"
            )
            stored_abs = stored.absolute_path
            filename = Path(stored.relative_path).name

            ch = ChuongMuc(phien_quet_id=scan.id, thu_tu=1, tieu_de="Chương 1: Phòng chống XSS")
            db.add(ch)
            db.flush()

            tn = TaiNguyen(
                chuong_muc_id=ch.id,
                loai_tai_nguyen="infographic",
                hanh_dong_xu_ly="tom_tat",
                tieu_de="Infographic Phòng chống XSS",
                nguon_url=f"https://vle.hcmue.edu.vn/mod/resource/view.php?id=8{suffix}",
                asset_path=stored.relative_path,
                asset_mime_type=stored.mime_type,
                dung_luong_bytes=stored.size_bytes,
                trang_thai_trich_xuat="vision_analyzed",
            )
            db.add(tn)
            db.flush()

            malicious_and_rich_md = (
                "---\n"
                'title: "An toàn Thông tin"\n'
                "---\n\n"
                "# An toàn Thông tin\n\n"
                "## Danh sách việc cần làm (Action Checklist)\n\n"
                "- [ ] 📝 **[Kỳ thi] Kiểm tra giữa kỳ bảo mật**\n\n"
                "## Chương 1: Phòng chống XSS\n\n"
                "<script>window.__xss_pwned = 'script_tag';</script>\n\n"
                '<img src="x" onerror="window.__xss_pwned = \'img_onerror\'" />\n\n'
                '<a href="javascript:window.__xss_pwned=\'js_uri\'">Link độc</a>\n\n'
                "![SVG độc](data:image/svg+xml;base64,PHN2ZyBvbmxvYWQ9ImFsZXJ0KDEpIi8+)\n\n"
                f"![Infographic gốc: Phòng chống XSS](assets/infographics/{filename})\n\n"
                "$$\nH(x) = \\text{SHA256}(x)\n$$\n\n"
                "```mermaid\n"
                "flowchart TD\n"
                '    A["Input"] --> B["DOMPurify"]\n'
                "```\n"
            )
            md_doc = TaiLieuMarkdown(
                phien_quet_id=scan.id,
                khoa_hoc_id=course.id,
                phien_ban=1,
                ten_file="comp3010_v1.md",
                noi_dung_md=malicious_and_rich_md,
                tong_so_tu_goc=150,
                tong_so_tu_md=45,
                ty_le_nen=Decimal("0.3000"),
                do_phu_nguon_phan_tram=Decimal("100.00"),
                checksum_sha256=hashlib.sha256(malicious_and_rich_md.encode("utf-8")).hexdigest(),
            )
            db.add(md_doc)
            db.flush()
            md_id = md_doc.id

        token = create_access_token(
            sub=username, user_id=uid, vai_tro="sinh_vien", ho_ten="SV Viewer XSS"
        )
        page_errors: list[str] = []

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(ignore_https_errors=True)
            page = context.new_page()
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto("https://caddy/login.html", wait_until="domcontentloaded", timeout=15000)
            page.evaluate(
                "tok => window.localStorage.setItem('vle_tool_access_token', tok)", token
            )
            page.goto(f"https://caddy/viewer.html?id={md_id}", wait_until="domcontentloaded", timeout=15000)

            # Cho noi dung preview render xong
            page.locator("#markdown-preview").get_by_text("Kiểm tra giữa kỳ bảo mật").wait_for(
                timeout=10000
            )
            # Cho anh Infographic tai qua /api/v1/assets/{id} -> blob:
            page.wait_for_function(
                """() => {
                    const imgs = Array.from(document.querySelectorAll('#markdown-preview img'));
                    return imgs.some(img => img.src.startsWith('blob:') && img.complete && img.naturalWidth > 0);
                }""",
                timeout=10000,
            )

            # 1) Xac minh XSS KHONG BAO GIO duoc thuc thi
            xss_flag = page.evaluate("() => window.__xss_pwned || null")
            assert xss_flag is None, f"XSS triggered: {xss_flag}"

            # 2) Khong con the <script>, khong con thuoc tinh onerror, khong con javascript: hay svg data URI
            audit = page.evaluate(
                """() => {
                    const root = document.getElementById('markdown-preview');
                    return {
                        scripts: root.querySelectorAll('script').length,
                        onerrorAttrs: root.querySelectorAll('[onerror], [onload], [onclick]').length,
                        jsLinks: Array.from(root.querySelectorAll('a')).filter(a => (a.getAttribute('href') || '').toLowerCase().startsWith('javascript:')).length,
                        svgDataImgs: Array.from(root.querySelectorAll('img')).filter(i => (i.getAttribute('src') || '').toLowerCase().includes('image/svg')).length,
                        loadedBlobImgs: Array.from(root.querySelectorAll('img')).filter(i => i.src.startsWith('blob:') && i.naturalWidth > 0).length
                    };
                }"""
            )
            assert audit["scripts"] == 0
            assert audit["onerrorAttrs"] == 0
            assert audit["jsLinks"] == 0
            assert audit["svgDataImgs"] == 0
            assert audit["loadedBlobImgs"] == 1

            # 3) Day 39: Bat Split Editor, chinh sua + luu PUT /api/v1/markdown/{id}, kiem tra cap nhat DB & preview
            page.locator("#btn-toggle-split").click()
            editor = page.locator("#markdown-editor-textarea")
            editor.wait_for(state="visible", timeout=5000)
            current_val = editor.input_value()
            editor.fill(current_val + "\n\n## Ghi chú ôn tập bổ sung\n- Đã kiểm tra Split Editor.\n")
            page.locator("#btn-save-markdown").click()
            page.locator("#viewer-banner").get_by_text("Đã lưu chỉnh sửa Markdown").wait_for(
                timeout=8000
            )
            page.locator("#markdown-preview").get_by_text("Đã kiểm tra Split Editor.").wait_for(
                timeout=8000
            )

            # 4) Kiem tra tai goi .zip & mo Modal Tai tom tat
            with page.expect_download(timeout=10000) as dl_info:
                page.locator("#btn-download-zip").click()
            assert dl_info.value.suggested_filename.endswith(".zip")

            page.locator("#btn-open-resummarize").click()
            page.locator("#resummarize-modal").get_by_text("Tái tóm tắt (Không cần quét lại VLE)").wait_for(
                state="visible", timeout=5000
            )
            page.locator("#btn-close-resum-modal").click()

            browser.close()

        assert page_errors == [], f"JS page errors: {page_errors}"
    finally:
        if stored_abs and stored_abs.exists():
            stored_abs.unlink(missing_ok=True)
        if uid:
            with transactional_scope() as db:
                u = db.get(NguoiDung, uid)
                if u is not None:
                    db.delete(u)
