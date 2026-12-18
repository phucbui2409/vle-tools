"""Kiem thu SCORM iframe parser bang Playwright Chromium that va co che dung vong lap bang SimHash."""

from __future__ import annotations

from pathlib import Path

from backend.parsers.scorm_parser import (
    extract_scorm_slides_from_html_sequence,
    parse_scorm_page_with_playwright,
)


def test_scorm_playwright_iframe_traversal_and_simhash_loop_stop(tmp_path: Path) -> None:
    # Tao goi SCORM mini gom 1 trang cha + 1 iframe co 3 slide va vong lap vo han (slide 3 -> slide 1)
    iframe_html = """<!doctype html>
<html lang="vi">
<head><meta charset="utf-8"><title>SCORM Content</title></head>
<body>
  <article id="slide-root">
    <h1 id="slide-title">Slide 1: Khái niệm Mạng máy tính</h1>
    <p id="slide-body">Mạng máy tính kết nối nhiều thiết bị đầu cuối nhằm chia sẻ tài nguyên, truyền tải gói tin và đảm bảo độ tin cậy theo mô hình phân tầng OSI bảy lớp.</p>
  </article>
  <button id="btn-next" class="scorm-next" type="button">Tiếp theo</button>
  <script>
    const slides = [
      {
        title: "Slide 1: Khái niệm Mạng máy tính",
        body: "Mạng máy tính kết nối nhiều thiết bị đầu cuối nhằm chia sẻ tài nguyên, truyền tải gói tin và đảm bảo độ tin cậy theo mô hình phân tầng OSI bảy lớp."
      },
      {
        title: "Slide 2: Giao thức TCP và UDP",
        body: "TCP thiết lập kết nối bắt tay ba bước SYN, SYN-ACK, ACK, kiểm soát tắc nghẽn và đảm bảo thứ tự gói tin; trong khi UDP truyền không kết nối với độ trễ rất thấp."
      },
      {
        title: "Slide 3: Định tuyến IP và BGP",
        body: "Bộ định tuyến sử dụng bảng định tuyến và giao thức OSPF hoặc BGP để xác định đường đi tối ưu qua nhiều hệ thống tự trị trên Internet toàn cầu."
      }
    ];
    let idx = 0;
    document.getElementById("btn-next").addEventListener("click", () => {
      idx = (idx + 1) % slides.length; // Vong lap vo han: quay lai slide 0 sau slide 2
      document.getElementById("slide-title").textContent = slides[idx].title;
      document.getElementById("slide-body").textContent = slides[idx].body;
    });
  </script>
</body>
</html>
"""
    host_html = """<!doctype html>
<html lang="vi">
<head><meta charset="utf-8"><title>VLE SCORM Player</title></head>
<body>
  <header>Thanh điều hướng VLE</header>
  <iframe id="scorm_object" src="./scorm_frame.html" width="900" height="600"></iframe>
</body>
</html>
"""
    (tmp_path / "scorm_frame.html").write_text(iframe_html, encoding="utf-8")
    host_path = tmp_path / "scorm_host.html"
    host_path.write_text(host_html, encoding="utf-8")

    result = parse_scorm_page_with_playwright(
        host_path.as_uri(),
        package_title="Bài giảng SCORM Mạng máy tính",
        max_slides=20,
        wait_after_click_ms=100,
    )

    assert len(result.slides) == 3
    assert result.stopped_reason == "simhash_loop"
    assert "bảy lớp" in result.slides[0].markdown
    assert "SYN-ACK" in result.slides[1].markdown
    assert "BGP" in result.slides[2].markdown
    assert "## Bài giảng SCORM Mạng máy tính" in result.markdown


def test_scorm_never_clicks_forbidden_exam_start_button(tmp_path: Path) -> None:
    trap_html = """<!doctype html>
<html lang="vi">
<head><meta charset="utf-8"><title>SCORM Quiz Trap</title></head>
<body>
  <main>
    <h1>Tổng kết chương</h1>
    <p>Hoàn thành nội dung lý thuyết chương 1 về cấu trúc dữ liệu cơ bản.</p>
    <button id="btn-next" class="scorm-next" onclick="document.body.setAttribute('data-clicked', 'yes')">
      Next - Start Attempt
    </button>
  </main>
</body>
</html>
"""
    trap_path = tmp_path / "trap.html"
    trap_path.write_text(trap_html, encoding="utf-8")

    result = parse_scorm_page_with_playwright(
        trap_path.as_uri(),
        package_title="SCORM Guard",
        max_slides=5,
    )
    assert len(result.slides) == 1
    assert result.stopped_reason == "forbidden_exam_button"


def test_scorm_html_sequence_helper_stops_on_duplicate() -> None:
    s1 = "<main><h1>Slide A</h1><p>Thuật toán tìm kiếm nhị phân chia đôi khoảng tìm kiếm trên mảng đã sắp xếp tăng dần với độ phức tạp logarit.</p></main>"
    s2 = "<main><h1>Slide B</h1><p>Cây cân bằng AVL duy trì hiệu chiều cao giữa cây con trái và cây con phải không vượt quá một đơn vị.</p></main>"
    res = extract_scorm_slides_from_html_sequence([s1, s2, s1], package_title="SCORM Unit")
    assert len(res.slides) == 2
    assert res.stopped_reason == "simhash_loop"
