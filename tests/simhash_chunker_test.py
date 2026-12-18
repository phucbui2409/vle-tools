"""Kiem thu bo lam sach Unicode/Header-Footer/SimHash va Structure-Aware Semantic Chunker."""

from __future__ import annotations

import unicodedata

from backend.parsers.chunker import chunk_markdown_semantically
from backend.parsers.cleaner import (
    clean_document_markdown,
    compute_simhash64,
    deduplicate_blocks_simhash,
    normalize_unicode_nfc,
    simhash_hamming_distance,
    strip_repeating_headers_footers,
)


def test_unicode_nfc_and_repeating_header_footer_removal() -> None:
    # Chuoi NFD (dau roi) + ky tu an zero-width space
    nfd_text = unicodedata.normalize("NFD", "Học liệu tiếng Việt\u200b chuẩn")
    assert normalize_unicode_nfc(nfd_text) == "Học liệu tiếng Việt chuẩn"

    pages = [
        f"Trường ĐH Sư phạm TP.HCM - VLE\nNội dung riêng biệt của trang {i}: Giải thích định lý số {i}.\nTrang {i} / 5"
        for i in range(1, 6)
    ]
    cleaned_pages, removed = strip_repeating_headers_footers(pages, repeat_threshold=0.60)
    assert removed == 10  # 5 dong header + 5 dong footer
    for idx, page in enumerate(cleaned_pages, start=1):
        assert "Trường ĐH Sư phạm" not in page
        assert f"Trang {idx} / 5" not in page
        assert f"định lý số {idx}" in page


def test_simhash_deduplication_within_hamming_threshold() -> None:
    base = (
        "Thuật toán sắp xếp trộn Merge Sort áp dụng chiến lược chia để trị, "
        "tách mảng thành hai nửa bằng nhau, đệ quy sắp xếp rồi trộn tuyến tính với độ phức tạp O(n log n)."
    )
    near_dup = (
        "Thuật toán sắp xếp trộn Merge Sort áp dụng chiến lược chia để trị, "
        "tách mảng thành hai nửa bằng nhau, đệ quy sắp xếp rồi trộn tuyến tính với độ phức tạp O(n log n)!"
    )
    distinct = (
        "Bảng băm Hash Table sử dụng hàm băm để ánh xạ khóa sang chỉ số mảng, "
        "cho phép truy xuất trung bình O(1) và xử lý xung đột bằng chaining hoặc open addressing."
    )

    d_near = simhash_hamming_distance(compute_simhash64(base), compute_simhash64(near_dup))
    d_diff = simhash_hamming_distance(compute_simhash64(base), compute_simhash64(distinct))
    assert d_near <= 3
    assert d_diff > 10

    kept, removed = deduplicate_blocks_simhash([base, near_dup, distinct], max_hamming=3)
    assert len(kept) == 2
    assert removed == 1

    full_clean = clean_document_markdown(f"{base}\n\n{near_dup}\n\n{distinct}")
    assert full_clean.removed_duplicate_blocks == 1
    assert "Hash Table" in full_clean.markdown


def test_semantic_chunker_preserves_code_tables_latex_and_breadcrumbs() -> None:
    doc = """# Chương 1: Độ phức tạp thuật toán

## 1.1 Khái niệm Big-O

Độ phức tạp thời gian mô tả tốc độ tăng trưởng số phép toán sơ cấp theo kích thước đầu vào n khi n tiến ra vô cùng trong phân tích thuật toán hiện đại.

| Thuật toán | Tốt nhất | Trung bình | Xấu nhất | Bộ nhớ |
| :--- | :---: | :---: | :---: | :---: |
| QuickSort | O(n log n) | O(n log n) | O(n^2) | O(log n) |
| MergeSort | O(n log n) | O(n log n) | O(n log n) | O(n) |
| HeapSort | O(n log n) | O(n log n) | O(n log n) | O(1) |

## 1.2 Cài đặt minh họa

Dưới đây là hàm tìm kiếm nhị phân lặp chuẩn xác không gây tràn số nguyên khi tính chỉ số giữa của mảng dữ liệu đã sắp xếp.

```python
def binary_search(arr: list[int], target: int) -> int:
    lo, hi = 0, len(arr) - 1
    while lo <= hi:
        mid = lo + (hi - lo) // 2
        if arr[mid] == target:
            return mid
        if arr[mid] < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1
```

## 1.3 Công thức truy hồi Master Theorem

Với bài toán chia để trị tổng quát, thời gian thực thi thỏa mãn phương trình truy hồi sau đây.

$$
T(n) = a T\\left(\\frac{n}{b}\\right) + f(n), \\quad a \\ge 1, \\; b > 1
$$

Khi so sánh hàm chi phí kết hợp với ngưỡng tới hạn ta suy ra ngay cận tiệm cận chặt cho thuật toán.
"""

    # Dung max_tokens nho (140) de bat buoc chia thanh nhieu chunk nhung van bao toan moi khoi nguyen tu
    chunks = chunk_markdown_semantically(
        doc,
        max_tokens=140,
        overlap_tokens=40,
        root_breadcrumb="Cấu trúc dữ liệu",
    )

    assert len(chunks) >= 3
    for ch in chunks:
        # Khong bao gio cat ngang fenced code block
        assert ch.text.count("```") % 2 == 0
        # Khong bao gio cat ngang display LaTeX $$...$$
        assert ch.text.count("$$") % 2 == 0
        assert ch.breadcrumb.startswith("Cấu trúc dữ liệu > Chương 1: Độ phức tạp thuật toán")

    # Bang Markdown nam tron ven trong 1 chunk duy nhat
    table_chunks = [c for c in chunks if "| QuickSort |" in c.text]
    assert len(table_chunks) == 1
    assert "| HeapSort |" in table_chunks[0].text
    assert "| Thuật toán |" in table_chunks[0].text

    # Code block nam tron ven trong 1 chunk
    code_chunks = [c for c in chunks if "def binary_search" in c.text]
    assert len(code_chunks) == 1
    assert "return -1" in code_chunks[0].text

    # Cong thuc LaTeX nam tron ven trong 1 chunk
    latex_chunks = [c for c in chunks if "T(n) = a T" in c.text]
    assert len(latex_chunks) == 1
    assert "b > 1" in latex_chunks[0].text

    # Co it nhat 1 chunk sau co overlap ngu canh
    assert any(c.has_overlap for c in chunks[1:])
