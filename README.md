# VLE-Tool — VLE HCMUE Course Scanner & Markdown Summarizer

Hệ thống web hỗ trợ sinh viên Trường ĐH Sư phạm TP.HCM (`vle.hcmue.edu.vn`) tự động quét cấu trúc & học liệu khóa học trong **My Courses** (HTML, PDF/OCR, PPTX, DOCX, SCORM) và tổng hợp thành **01 tệp Markdown (`.md`)** gọn sạch phục vụ ôn tập trên Notion, Obsidian, VS Code hoặc GitHub.

## Giao diện thiết kế (Figma)

- **VLE-Tool — Web UI (Essential Flow):** https://www.figma.com/design/zuA7q3bhEr3cvWdEBxZ9wt

## Ngăn xếp công nghệ chính

- **Backend & Worker:** Python 3.12, FastAPI (JWT Auth, SSE), ARQ Worker, Playwright + `httpx`, PyMuPDF + Tesseract OCR (`vie+eng`), LLM Map–Reduce / TextRank Offline
- **Dữ liệu & Hạ tầng:** PostgreSQL 16 (3NF), Redis 7 (Encrypted VLE Session TTL 30p, Queue & Pub/Sub), Caddy 2, Docker Compose
- **Frontend:** HTML5, Tailwind CSS, Vanilla JS (`Marked.js` + `DOMPurify` + `KaTeX` + `Mermaid.js`)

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
