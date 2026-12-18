<!-- SPDX-License-Identifier: Apache-2.0 -->

# Hướng dẫn Đóng góp (Contributing to VLE-Tool)

Cảm ơn bạn đã quan tâm và đóng góp cho **VLE-Tool** (`VLE HCMUE Course Scanner & Markdown Summarizer`)! Mọi đóng góp — từ báo lỗi, đề xuất cải tiến, bổ sung tài liệu, viết kiểm thử đến gửi Pull Request — đều được chào đón.

Trước khi bắt đầu, vui lòng đọc qua:
- [Quy tắc Ứng xử Cộng đồng (`CODE_OF_CONDUCT.md`)](./CODE_OF_CONDUCT.md)
- [Chính sách Bảo mật (`SECURITY.md`)](./SECURITY.md)
- [Chỉ mục Tài liệu Dự án (`docs/README.md`)](./docs/README.md)
- [Giấy phép Apache 2.0 (`LICENSE`)](./LICENSE)

---

## 1. Các hình thức đóng góp

- **Báo lỗi (Bug Report):** Mở Issue mới bằng biểu mẫu **Báo lỗi (Bug Report)** khi phát hiện lỗi trích xuất học liệu, lỗi giao diện, lỗi Docker hoặc sai sót tài liệu.
- **Đề xuất tính năng (Feature Request):** Mở Issue mới bằng biểu mẫu **Đề xuất tính năng (Feature Request)** để thảo luận trước khi triển khai các thay đổi lớn.
- **Đóng góp mã nguồn / kiểm thử / tài liệu:** Fork kho mã nguồn, tạo nhánh riêng cho từng thay đổi và mở Pull Request theo quy trình bên dưới.

> [!IMPORTANT]
> Nếu bạn phát hiện **lỗ hổng bảo mật** (ví dụ: rò rỉ cookie phiên VLE, SSRF, XSS, IDOR, Path Traversal), **tuyệt đối không mở Issue công khai**. Hãy báo cáo riêng tư theo hướng dẫn tại [`SECURITY.md`](./SECURITY.md).

---

## 2. Thiết lập môi trường phát triển (Docker-First)

VLE-Tool vận hành theo mô hình **Docker-First** gồm 5 dịch vụ (`postgres`, `redis`, `fastapi`, `worker`, `caddy`). Xem chi tiết hơn tại [`docs/10. Setup and deployment guide.md`](./docs/10.%20Setup%20and%20deployment%20guide.md).

### Bước 1: Fork & Clone mã nguồn

```bash
git clone https://github.com/<tai-khoan-cua-ban>/vle-tools.git
cd vle-tools
git remote add upstream https://github.com/phucbui2409/vle-tools.git
```

### Bước 2: Khởi tạo cấu hình và chạy hệ thống

```bash
# Tạo tệp biến môi trường từ mẫu (không commit .env lên Git)
cp .env.example .env

# Build và khởi chạy toàn bộ 5 container
docker compose up -d --build

# Nạp dữ liệu mẫu khởi tạo (idempotent)
docker compose exec -T -e PYTHONPATH=/app fastapi python scripts/seed.py
```

Hoặc sử dụng các lệnh rút gọn trong [`Makefile`](./Makefile): `make up`, `make seed`, `make logs`, `make test`, `make lint`.

### Bước 3: Chạy kiểm thử và kiểm tra cú pháp

```bash
# Chạy toàn bộ bộ kiểm thử tự động (pytest) trong container worker
docker compose exec -T worker python -m pytest -v tests/

# Kiểm tra cú pháp Python AST và tính toàn vẹn liên kết tài liệu
docker compose exec -T worker python -c "import ast, pathlib; [ast.parse(p.read_text(encoding='utf-8'), filename=str(p)) for root in ('backend', 'tests') for p in pathlib.Path(root).rglob('*.py')]; print('Python AST lint OK')"
docker compose exec -T worker python -m pytest -q tests/docs_test.py
```

---

## 3. Quy trình Git, Phân nhánh & Commit

### Quy ước phân nhánh (Branching)

- **`main`:** Nhánh ổn định, chỉ nhận mã nguồn đã kiểm thử đầy đủ thông qua Pull Request / Merge.
- **`test`:** Nhánh tích hợp để kiểm thử tổng thể trước khi phát hành lên `main`.
- **Nhánh làm việc riêng:** Luôn đồng bộ code mới nhất từ `test` (hoặc `main`) rồi tạo nhánh mới đặt tên rõ ràng theo mục đích:
  - `feat/<ten-tinh-nang>` — Thêm tính năng mới (VD: `feat/scorm-parser`, `feat/community-standards`)
  - `fix/<ten-loi>` — Sửa lỗi (VD: `fix/pdf-ocr-fallback`)
  - `test/<ten-chuc-nang>` — Bổ sung hoặc cập nhật kiểm thử
  - `docs/<ten-tai-lieu>` — Cập nhật tài liệu
  - `chore/<ten-cong-viec>` — Cấu hình, dọn dẹp, bảo trì

```bash
git fetch upstream
git checkout -b feat/ten-tinh-nang upstream/test
```

### Quy ước Commit (Conventional Commits)

Mỗi commit cần nhỏ gọn, tập trung vào **một mục đích duy nhất** và sử dụng tiền tố chuẩn:

| Tiền tố | Mục đích | Ví dụ |
|---|---|---|
| `feat:` | Thêm chức năng mới | `feat: add speaker notes extraction for pptx` |
| `fix:` | Sửa lỗi | `fix: handle empty vtt subtitle gracefully` |
| `test:` | Thêm hoặc cập nhật bộ kiểm thử | `test: add infographic_tiling_test.py` |
| `docs:` | Cập nhật tài liệu | `docs: update docker deployment guide` |
| `refactor:` | Tái cấu trúc mã không đổi hành vi | `refactor: simplify textrank scoring pipeline` |
| `chore:` | Cập nhật cấu hình, CI hoặc dọn dẹp | `chore: add github issue and pr templates` |

---

## 4. Tiêu chuẩn mã nguồn, Kiểm thử & Bất biến bảo mật

Mọi đóng góp mã nguồn vào **VLE-Tool** cần tuân thủ các nguyên tắc sau:

1. **Kiến trúc tách lớp:** Tách phần xử lý thuần (*Functional Core* trong `backend/parsers/`, `backend/summarizer/`, `backend/exporter/`) khỏi hạ tầng I/O (*Imperative Shell* trong `backend/routers/`, `backend/services/`, `backend/worker/`). Xem cấu trúc chi tiết tại [`docs/09. Project structure.md`](./docs/09.%20Project%20structure.md).
2. **Làm tới đâu kiểm thử tới đó:**
   - Mọi tính năng mới hoặc lỗi đã sửa phải đi kèm kiểm thử tự động trong `tests/` (`<ten_chuc_nang>_test.py`).
   - Toàn bộ bộ kiểm thử (`pytest -v tests/`) và kiểm tra cú pháp/tài liệu phải đạt **100% pass** trước khi mở Pull Request.
3. **Bất biến bảo mật không được phá vỡ** (chi tiết tại [`docs/06. Security and authorization.md`](./docs/06.%20Security%20and%20authorization.md)):
   - **Zero-plaintext VLE password:** Tuyệt đối không lưu mật khẩu `vle.hcmue.edu.vn` vào CSDL, Redis hay tệp log; không commit `.env`, cookie hoặc API key.
   - **An toàn kỳ thi (`ACTION_ONLY`):** Crawler tuyệt đối **không** bấm nút `Start Attempt` / khởi tạo lượt làm bài thi hoặc trắc nghiệm trên VLE.
   - **Chống SSRF, XSS, IDOR & Command Injection:** Giữ nguyên Domain Allowlist `vle.hcmue.edu.vn`, kiểm tra `nguoi_dung_id` ở mọi truy vấn tài nguyên/asset, lọc HTML preview qua `DOMPurify`, và luôn gọi tiến trình ngoài (`ffmpeg`, `yt-dlp`, ...) với `shell=False`.
4. **Dọn dẹp trước khi commit:** Không đưa tệp tạm (`tmp_downloads/`, `assets_data/`, `*.log`, `*.cookie`, `__pycache__/`) vào commit.

---

## 5. Mở Pull Request

1. Đẩy nhánh của bạn lên fork:
   ```bash
   git push origin feat/ten-tinh-nang
   ```
2. Tạo Pull Request nhắm vào nhánh `test` (hoặc `main` đối với cập nhật tài liệu/hotfix theo hướng dẫn của maintainer).
3. Điền đầy đủ thông tin trong [mẫu Pull Request](./.github/pull_request_template.md): mô tả thay đổi, liên kết Issue, kết quả chạy `pytest` và checklist bảo mật.
4. Phản hồi góp ý từ reviewer một cách xây dựng; sau khi PR được merge, bạn có thể xóa nhánh làm việc đã dùng xong.

---

## 6. Bản quyền đóng góp

Khi gửi đóng góp vào kho mã nguồn này, bạn đồng ý rằng đóng góp của mình sẽ được phát hành theo cùng giấy phép **Apache License 2.0** ([`LICENSE`](./LICENSE)) của dự án.
