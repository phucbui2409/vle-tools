# VLE-Tool (`v1.0.0`) — VLE HCMUE Course Scanner & Markdown Summarizer

Hệ thống web **Docker-First** hỗ trợ sinh viên Trường ĐH Sư phạm TP.HCM (`vle.hcmue.edu.vn`) tự động quét cấu trúc & học liệu đa phương thức trong **My Courses** và biên dịch thành **tệp Markdown (`.md` Base64 độc lập hoặc gói `.zip` lossless)** gọn sạch phục vụ ôn tập trên Obsidian, Notion, VS Code hoặc GitHub.

## Tính năng cốt lõi (`v1.0.0`)

- **Bộ lọc thông minh 3 nhóm tài nguyên:**
  - `SKIP`: Tự bỏ qua *Lời nói đầu*, *Giới thiệu chung*, *Khảo sát HTML*, hướng dẫn sử dụng VLE.
  - `ACTION_ONLY`: Đánh dấu *Kỳ thi / Trắc nghiệm* (`📝`), *Nộp bài* (`📤`), *Thảo luận* (`💬`) kèm hạn nộp & liên kết vào **Action Checklist ngay đầu tệp `.md`** (**bất biến an toàn: tuyệt đối không tự bấm nút Start Attempt**).
  - `EXTRACT_AND_SUMMARIZE`: Trích xuất và tóm tắt đầy đủ PDF (+ OCR tiếng Việt fallback & tùy chọn Docling), Video & Voice (Phụ đề `.vtt`/`.srt` hoặc FFmpeg WAV 16kHz + VAD + Whisper ASR + lọc Keyframe `SSIM`/`pHash` + hợp nhất Timestamp), Infographic (lưu ảnh gốc lossless, raster hóa SVG 2x chống XSS, OpenCV Content-Aware Tiling & **dán nguyên ảnh gốc ngay trên phần tóm tắt**), SCORM (`iframe` + chống vòng lặp SimHash), Office (DOCX, PPTX kèm Speaker Notes, XLSX) & HTML.
- **3 chế độ tóm tắt:** `TEXTRANK_OFFLINE` (TF-IDF Cosine + PageRank `d=0.85` + MMR `λ=0.7`, 100% miễn phí không cần API key), `LLM_MAP_REDUCE` 3 tầng (Gemini / OpenAI-compatible / Ollama, cô lập `<course_source_data>` chống Prompt Injection) và `HYBRID`.
- **Kiểm chứng chất lượng 6 quy tắc (`Markdown Verifier`) & Bảo mật Defense-in-Depth:** Zero-plaintext VLE password (cookie mã hóa Fernet AES-256 trên RAM Redis TTL 30 phút), Strict SSRF Allowlist `vle.hcmue.edu.vn`, DOMPurify chống XSS, chống IDOR/Zip-Slip/Image Bomb/Path Traversal và RBAC Quản trị viên.

## Khởi chạy nhanh (Docker-First)

```bash
# 1. Tạo tệp cấu hình môi trường từ mẫu
cp .env.example .env

# 2. Build và khởi chạy toàn bộ 5 container (postgres, redis, fastapi, worker, caddy)
docker compose up -d --build

# 3. Nạp dữ liệu khởi tạo mẫu (tài khoản dev admin/admin123 & 4 hồ sơ mẫu tóm tắt)
docker compose exec -T -e PYTHONPATH=/app fastapi python scripts/seed.py

# 4. Kiểm tra sức khỏe hệ thống & chạy bộ kiểm thử tự động
docker compose exec -T worker python -m pytest -v tests/
```

- **Truy cập Web UI:** `https://localhost:8443` (hoặc `http://localhost:8088` tự chuyển HTTPS; chấp nhận chứng chỉ self-signed nội bộ của Caddy trên môi trường local).
- **Tài liệu OpenAPI (Swagger):** `https://localhost:8443/docs`
- **Giao diện thiết kế tham chiếu (Figma):** https://www.figma.com/design/zuA7q3bhEr3cvWdEBxZ9wt

## Ngăn xếp công nghệ chính

- **Backend & Worker:** Python 3.12, FastAPI (JWT HS256, RBAC, SSE), ARQ Worker, Playwright Chromium, `httpx`, OpenCV, FFmpeg, PyMuPDF, `pdfplumber`, Tesseract OCR (`vie+eng`), `scikit-learn`, `networkx`
- **Dữ liệu & Hạ tầng:** PostgreSQL 16 (9 bảng 3NF + 12 chỉ mục), Redis 7 (RAM-only `--save "" --appendonly no`), Caddy 2 (Auto HTTPS + OWASP headers + SSE `flush_interval -1`), Docker Compose
- **Frontend:** 6 màn hình HTML5 + Tailwind CSS + Vanilla ES Modules DOM-safe (`Marked.js` + `DOMPurify` + `KaTeX` + `Mermaid.js` + `Highlight.js` + `Chart.js`)

## Tài liệu dự án

Xem chỉ mục đầy đủ tại [`docs/README.md`](./docs/README.md):

- [01. Tính năng sản phẩm](./docs/01.%20Product%20features.md)
- [02. Sơ đồ Use Case](./docs/02.%20Use%20case%20diagram.md)
- [03. Kiến trúc & Thuật toán](./docs/03.%20Architecture%20and%20algorithms.md)
- [04. Thiết kế Cơ sở dữ liệu](./docs/04.%20Database%20design.md)
- [05. Lưu đồ quy trình](./docs/05.%20Flow%20diagrams.md)
- [06. Bảo mật & Phân quyền](./docs/06.%20Security%20and%20authorization.md)
- [07. Ngăn xếp công nghệ](./docs/07.%20Technology%20stack.md)
- [08. Kế hoạch triển khai](./docs/08.%20Implementation%20plan.md)
- [09. Cấu trúc thư mục dự án](./docs/09.%20Project%20structure.md)
- [10. Hướng dẫn cài đặt & triển khai](./docs/10.%20Setup%20and%20deployment%20guide.md)
- [11. Hướng dẫn sử dụng](./docs/11.%20User%20guide.md)
- [12. Kế hoạch công việc hằng ngày](./docs/12.%20Daily%20work%20plan.md)
- [Lộ trình phát triển (Roadmap)](./docs/roadmap.md)
