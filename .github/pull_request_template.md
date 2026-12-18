<!-- SPDX-License-Identifier: Apache-2.0 -->

## Mô tả thay đổi

<!-- Tóm tắt ngắn gọn thay đổi này làm gì và giải quyết vấn đề gì. -->

## Issue liên quan

<!-- VD: Closes #12, Fixes #34 (xóa hoặc ghi "Không có" nếu không gắn Issue) -->
- Closes #

## Loại thay đổi

- [ ] `feat`: Tính năng mới
- [ ] `fix`: Sửa lỗi
- [ ] `refactor`: Tái cấu trúc mã nguồn (không đổi hành vi)
- [ ] `test`: Bổ sung hoặc cập nhật kiểm thử
- [ ] `docs`: Cập nhật tài liệu
- [ ] `chore`: Cấu hình, hạ tầng Docker hoặc dọn dẹp

## Phạm vi ảnh hưởng

- [ ] Backend API (`backend/routers/`, `backend/services/`, `backend/core/`)
- [ ] Crawler / Parsers / Summarizer / Exporter (`backend/crawler/`, `parsers/`, `summarizer/`, `exporter/`)
- [ ] Worker nền (`backend/worker/`)
- [ ] Cơ sở dữ liệu (`db/`, `backend/models/`)
- [ ] Giao diện Web (`web/`)
- [ ] Hạ tầng & Cấu hình (`docker-compose.yml`, `Caddyfile`, `Makefile`)
- [ ] Tài liệu & Chuẩn cộng đồng (`docs/`, `README.md`, `.github/`)

## Kết quả kiểm thử

<!-- Ghi rõ lệnh đã chạy và kết quả (VD: 117/117 passed) hoặc ảnh chụp minh họa nếu có thay đổi UI. -->

- [ ] `docker compose exec -T worker python -m pytest -v tests/` — Pass 100%
- [ ] `make lint` (Python AST & `tests/docs_test.py`) — Pass 100%
- [ ] Kiểm thử thủ công trên trình duyệt (nếu thay đổi giao diện hoặc luồng người dùng)

## Checklist trước khi merge

- [ ] Tiêu đề và lịch sử commit tuân thủ chuẩn Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `refactor:`, `chore:`).
- [ ] Nhánh làm việc đã đồng bộ mới nhất với nhánh đích (`test` hoặc `main`) và không có xung đột.
- [ ] Không chứa tệp nhạy cảm hoặc tệp tạm (`.env`, cookie VLE, API key, `tmp_downloads/`, `*.log`, `__pycache__/`).
- [ ] Giữ nguyên các bất biến bảo mật của VLE-Tool (Zero-plaintext password, SSRF Allowlist `vle.hcmue.edu.vn`, không tự bấm `Start Attempt`, chống IDOR/XSS, `shell=False`).
- [ ] Đã bổ sung/cập nhật kiểm thử tự động và tài liệu tương ứng (nếu cần).
