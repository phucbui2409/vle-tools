<!-- SPDX-License-Identifier: Apache-2.0 -->

# Lộ trình phát triển (Roadmap)

Tài liệu liệt kê trung thực phạm vi đang thiết kế cho bản phát hành đầu tiên (**`v1.0.0` MVP**) và các tính năng dự kiến mở rộng cho các phiên bản tiếp theo của **VLE-Tool**.

---

## Giai đoạn hiện tại: Chuẩn bị & Triển khai `v1.0.0` (MVP)

- **Hoàn thành (Đã có):**
  - Bộ 13 tài liệu đặc tả đầy đủ trong `docs/` (Chức năng, Ma trận lọc 3 nhóm, Use Case, Kiến trúc & 6 nhóm Thuật toán đa phương thức, CSDL 3NF 9 bảng + Redis TTL, Lưu đồ quy trình, Bảo mật Defense-in-Depth & Media/Exam Sandbox, Công nghệ, Kế hoạch triển khai 14 ngày, Cấu trúc mã nguồn, Hướng dẫn cài đặt & sử dụng).
- **Mục tiêu hoàn thiện trong `v1.0.0`:**
  - **Hạ tầng Docker-First (5 service + Asset Volume):** `caddy`, `fastapi`, `worker`, `postgres`, `redis` (kèm profile `local-llm` cho `ollama`).
  - **Kết nối & Lọc thông minh 3 nhóm trên VLE HCMUE:** Cookie Import / Ephemeral Playwright Login (AES-256-GCM TTL 30p), Strict Allowlist `vle.hcmue.edu.vn`, Token Bucket ($\le 2$ req/s), **Resource Filter 2 tầng** tự động bỏ qua Lời nói đầu/Giới thiệu/Khảo sát (`SKIP`), chỉ đánh dấu gom **Action Checklist** cho Kỳ thi & Nộp bài tập (`ACTION_ONLY` — tuyệt đối không bấm Start Attempt), và quét sâu học liệu (`EXTRACT_AND_SUMMARIZE`).
  - **Trích xuất đa phương thức chuyên sâu:**
    - **PDF:** `PyMuPDF` + `pdfplumber` / tùy chọn `Docling` + fallback `PaddleOCR`/`Tesseract (vie+eng)`.
    - **Video & Voice:** `FFmpeg` + `Silero VAD` + `Faster-Whisper`/`PhoWhisper` (âm thanh) hợp nhất theo mốc thời gian với `PySceneDetect`/`OpenCV` (`SSIM`+`pHash`) + `Vision LLM` + `PaddleOCR` (hình ảnh slide), kèm Fast-Path Gemini Native Multimodal.
    - **Infographic:** Lưu ảnh gốc nguyên vẹn (chống SVG-XSS/Image Bomb) + `OpenCV Content-Aware Vertical Tiling` + `Vision LLM` + `PaddleOCR` → **dán lại ảnh gốc y chang** ngay trên phần tóm tắt bài học đó (chế độ `.zip` hoặc `.md` Base64).
    - **SCORM, PPTX/DOCX/XLSX & HTML:** Playwright duyệt `iframe` SCORM (SimHash dừng lặp), `python-pptx` (kèm Speaker Notes), `python-docx`, `Readability` + `Markdownify`.
  - **Tóm tắt, Biên dịch & Kiểm chứng:** 3 chế độ `LLM_MAP_REDUCE`, `TEXTRANK_OFFLINE` (PageRank + MMR) và `HYBRID`; `Markdown Verifier` 6 tiêu chí; Split Editor/Preview (`Marked` + `DOMPurify` + `KaTeX` + `Mermaid`) và Tái tóm tắt không cần quét lại VLE.

---

## Kế hoạch phiên bản tiếp theo (Chưa triển khai)

1. **`v1.1` — Tiện ích trình duyệt (Chrome/Edge Extension) kết nối 1-Click & Quét tăng cường (Incremental Diff Sync):**
   - Tiện ích nhỏ giúp gửi cookie phiên `vle.hcmue.edu.vn` sang VLE-Tool cục bộ chỉ bằng 1 click.
   - Quét tăng cường đối chiếu `content_hash` (`SHA-256`): chỉ phân tích bổ sung những bài học/Infographic/Video giảng viên mới đăng thêm và cập nhật bảng Checklist deadline mới.
2. **`v1.2` — Xuất Flashcards Anki (`.apkg`) & Đồng bộ Lịch nhắc hạn nộp (`.ics` / Google Calendar):**
   - Chuyển hóa *Glossary* & *Câu hỏi ôn tập* thành bộ thẻ Anki `.apkg`, đồng thời xuất thẳng bảng **Checklist Kỳ thi & Nộp bài tập** thành tệp lịch `.ics` để nhắc hạn trên điện thoại.
3. **`v2.0` — Trợ lý hỏi đáp đa phương thức theo khóa học (Multimodal Course RAG với `pgvector`):**
   - Lưu vector nhúng (*embeddings*) cho từng bản ghi `doan_noi_dung` bằng **`pgvector`** trên PostgreSQL 16 để sinh viên hỏi đáp trực tiếp trên toàn khóa học kèm trích dẫn chính xác số trang PDF, mốc giờ `[mm:ss]` của Video hoặc ảnh Infographic liên quan.
4. **`v2.1` — Mở rộng Adapter cho các LMS khác (Moodle, Canvas, Google Classroom):**
   - Tách bộ phân tích DOM thành chuẩn `LMSAdapter` để tái sử dụng toàn bộ lõi lọc 3 nhóm + trích xuất đa phương thức + tóm tắt cho các nền tảng học trực tuyến khác.
