"""Kiem thu dong co tom tat ngoai tuyen TEXTRANK_OFFLINE (TF-IDF Cosine + PageRank d=0.85 + MMR lambda=0.7)."""

from __future__ import annotations

from backend.summarizer.base import SummarySourceItem, SummaryStyleConfig
from backend.summarizer.textrank import (
    TextRankMMRSummarizer,
    build_tfidf_cosine_matrix,
    score_sentences_textrank,
    select_sentences_mmr,
    split_vietnamese_sentences,
)


def test_split_vietnamese_sentences_preserves_abbreviations_and_decimals() -> None:
    text = (
        "TS. Nguyễn Văn A giảng dạy tại ĐH. Sư phạm TP.HCM về hằng số pi gần bằng 3.14 trong hình học. "
        "VD. các thuật toán tìm đường đi ngắn nhất, cây khung nhỏ nhất, v.v. đều ứng dụng đồ thị có trọng số! "
        "Bạn đã nắm rõ định lý này chưa?"
    )
    sents = split_vietnamese_sentences(text)
    assert len(sents) == 3
    assert "TS. Nguyễn Văn A" in sents[0]
    assert "TP.HCM" in sents[0]
    assert "3.14" in sents[0]
    assert "VD." in sents[1] and "v.v." in sents[1]


def test_textrank_pagerank_and_mmr_diversity_and_original_order() -> None:
    # 2 cau trung lap gan nhu y het nhau ve Dijkstra + 2 cau khac biet quan trong + 1 cau nhieu lac de
    sentences = [
        "Thuật toán Dijkstra tìm đường đi ngắn nhất từ một đỉnh nguồn tới mọi đỉnh trên đồ thị có trọng số không âm bằng hàng đợi ưu tiên.",
        "Thuật toán Dijkstra tìm đường đi ngắn nhất từ một đỉnh nguồn đến mọi đỉnh trên đồ thị trọng số không âm sử dụng hàng đợi ưu tiên.",
        "Khi dùng Min-Heap nhị phân, độ phức tạp thời gian của thuật toán Dijkstra trên đồ thị thưa là O((V + E) log V).",
        "Hôm nay trời mưa nhẹ bên ngoài sân trường và căn tin bán nhiều món ăn sáng rất ngon miệng.",
        "Định lý: Nếu đồ thị xuất hiện cạnh có trọng số âm, thuật toán Bellman-Ford phải thay thế Dijkstra để đảm bảo đường đi ngắn nhất chính xác.",
    ]

    sim = build_tfidf_cosine_matrix(sentences)
    # 2 cau trung lap phai co do tuong dong rat cao
    assert sim[0, 1] > 0.70
    # Cau lac de (index 3) phai co tuong dong rat thap voi cac cau do thi
    assert sim[0, 3] < 0.05

    scores = score_sentences_textrank(sentences, sim, damping=0.85)
    assert scores[3] < scores[0]
    assert scores[3] < scores[4]

    # Chon 3 cau bang MMR (lambda=0.7): khong chon ca 0 va 1 cung luc, uu tien da dang 2 va 4, loai 3
    picked = select_sentences_mmr(scores, sim, top_k=3, lambda_param=0.70)
    assert picked == sorted(picked)  # Giu nguyen thu tu xuat hien goc
    assert 3 not in picked           # Loai cau nhieu lac de
    assert not (0 in picked and 1 in picked)  # MMR loai cau trung lap
    assert 2 in picked and 4 in picked


def test_textrank_summarizer_styles_glossary_and_chapter_offline() -> None:
    summarizer = TextRankMMRSummarizer(damping=0.85, lambda_mmr=0.70, min_sentences=2)

    items = [
        SummarySourceItem(
            title="Bài 1: Khái niệm Bảng băm",
            resource_type="pdf",
            chapter_title="Chương 3: Bảng băm",
            markdown=(
                "Bảng băm: Cấu trúc dữ liệu ánh xạ khóa sang chỉ số mảng thông qua hàm băm nhằm truy xuất trung bình O(1).\n"
                "Xung đột băm: Hiện tượng hai khóa khác nhau cho cùng một giá trị chỉ số đầu ra từ hàm băm.\n"
                "Phương pháp nối kết trực tiếp Chaining lưu các phần tử trùng chỉ số trong danh sách liên kết tại cùng ô mảng.\n"
                "Phương pháp thăm dò tuyến tính Linear Probing tìm ô trống kế tiếp trong bảng băm khi xảy ra xung đột.\n"
                "Hệ số tải load factor được giữ dưới ngưỡng 0.75 bằng thao tác băm lại rehashing để bảo toàn hiệu năng truy xuất O(1)."
            ),
        ),
        SummarySourceItem(
            title="Bài 2: Ứng dụng Bảng băm",
            resource_type="html_page",
            chapter_title="Chương 3: Bảng băm",
            markdown=(
                "Bảng băm được ứng dụng rộng rãi trong chỉ mục cơ sở dữ liệu, bộ nhớ đệm cache và kiểm tra trùng lặp dữ liệu.\n"
                "Lưu ý quan trọng: Hàm băm tốt cần phân bố khóa đồng đều trên toàn không gian địa chỉ để tránh suy biến về O(n)."
            ),
        ),
    ]

    for style, marker in [
        ("on_thi_chi_tiet", "- "),
        ("de_cuong", "1. "),
        ("qa", "Ý trọng tâm #1"),
        ("cornell", "| Ý gợi nhớ (Cue) |"),
    ]:
        out = summarizer.summarize_chapter(
            "Chương 3: Bảng băm",
            items,
            config=SummaryStyleConfig(phong_cach=style, do_dai="trung_binh"),
        )
        assert out.engine_used == "TEXTRANK_OFFLINE"
        assert out.selected_sentence_indices == sorted(out.selected_sentence_indices)
        assert out.tokens_in > 0 and out.tokens_out > 0
        assert "### Chương 3: Bảng băm" in out.markdown
        assert marker in out.markdown
        assert any(term.lower() == "bảng băm" for term, _ in out.glossary_terms)
