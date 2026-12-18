<!-- SPDX-License-Identifier: Apache-2.0 -->

# Chính sách Bảo mật (Security Policy)

Dự án **VLE-Tool** xử lý phiên xác thực tạm thời của sinh viên trên cổng `vle.hcmue.edu.vn` và trích xuất học liệu đa phương thức không tin cậy (HTML, PDF, Video/Audio, Infographic, SCORM, Office). Do đó, bảo mật và quyền riêng tư của người dùng là ưu tiên cao nhất.

---

## 1. Các phiên bản được hỗ trợ (Supported Versions)

Bảng dưới đây cho biết các phiên bản **VLE-Tool** hiện đang được tiếp nhận và phát hành bản vá bảo mật:

| Phiên bản | Trạng thái hỗ trợ |
|---|---|
| `1.0.x` (nhánh `main`) | :white_check_mark: Đang hỗ trợ |
| `< 1.0.0` | :x: Không còn hỗ trợ |

---

## 2. Cách báo cáo lỗ hổng bảo mật (Reporting a Vulnerability)

> [!CAUTION]
> **Vui lòng KHÔNG mở GitHub Issue công khai, Pull Request công khai hoặc đăng chi tiết khai thác công khai** khi bạn phát hiện một lỗ hổng bảo mật.

Hãy báo cáo riêng tư theo một trong hai kênh sau:

1. **GitHub Private Vulnerability Reporting (Khuyến nghị):**
   Mở báo cáo bảo mật riêng tư trực tiếp tại:
   [https://github.com/phucbui2409/vle-tools/security/advisories/new](https://github.com/phucbui2409/vle-tools/security/advisories/new)
2. **Email trực tiếp tới Maintainer:**
   Gửi về địa chỉ **buithienphuc24092007@gmail.com** với tiêu đề `[SECURITY] VLE-Tool - <Mô tả ngắn gọn>`.

### Thông tin nên có trong báo cáo

- Loại lỗ hổng và thành phần bị ảnh hưởng (ví dụ: FastAPI router, ARQ worker, parser, Caddyfile, Frontend DOMPurify).
- Các bước tái hiện tối thiểu (Proof of Concept) hoặc điều kiện kích hoạt.
- Đánh giá mức độ tác động tiềm tàng.
- Đề xuất hướng khắc phục (nếu có).

> [!WARNING]
> **Không đính kèm mật khẩu tài khoản VLE thật, cookie phiên `vle.hcmue.edu.vn` thật, JWT production hoặc API key cá nhân** trong báo cáo lỗi. Hãy luôn dùng dữ liệu giả lập hoặc đã che mờ (`[REDACTED]`).

---

## 3. Quy trình xử lý & Thời gian phản hồi

- **Xác nhận tiếp nhận:** Trong vòng **48 giờ** kể từ khi nhận được báo cáo.
- **Đánh giá & phân loại mức độ:** Trong vòng **7 ngày**, maintainer sẽ xác minh lỗ hổng, trao đổi làm rõ (nếu cần) và thông báo kế hoạch khắc phục dự kiến.
- **Phát hành bản vá & công bố có trách nhiệm (Coordinated Disclosure):** Bản vá sẽ được kiểm thử kèm test hồi quy trong `tests/e2e_security_test.py` trước khi phát hành phiên bản mới và công bố Security Advisory (ghi nhận người báo cáo nếu bạn đồng ý).

---

## 4. Phạm vi bảo mật trọng tâm của VLE-Tool

Kiến trúc phòng thủ theo chiều sâu 5 lớp được mô tả chi tiết tại [`docs/06. Security and authorization.md`](./docs/06.%20Security%20and%20authorization.md). Các khu vực được ưu tiên xử lý cao nhất bao gồm:

- **Bảo vệ phiên VLE (Zero-Plaintext):** Mật khẩu VLE không bao giờ được lưu trữ; cookie phiên mã hóa Fernet AES-256 chỉ lưu trên RAM Redis (`--save "" --appendonly no`, TTL 30 phút) và bị che mờ trong log.
- **Chống SSRF & An toàn kỳ thi:** Domain Allowlist nghiêm ngặt (`vle.hcmue.edu.vn`), chặn IP nội bộ/metadata và đảm bảo crawler không bao giờ kích hoạt nút `Start Attempt` trên các bài kiểm tra/kỳ thi (`ACTION_ONLY`).
- **Xác thực, RBAC & Chống IDOR:** Kiểm soát quyền sở hữu `nguoi_dung_id` trên mọi endpoint REST API, luồng SSE và endpoint tải ảnh gốc Infographic (`/api/v1/assets/{tai_nguyen_id}`), ngăn chặn Path Traversal.
- **An toàn Media, Parser & AI:** Ngăn chặn SVG-XSS, Image Bomb, Zip-Slip/Zip Bomb, Command Injection (`shell=False`), XSS qua Markdown Preview (`DOMPurify` + CSP) và Prompt Injection (`<course_source_data>`).

---

## 5. Khuyến nghị vận hành an toàn cho người tự triển khai

Khi tự triển khai **VLE-Tool** ngoài môi trường phát triển cá nhân (`APP_ENV=production`):

1. Tạo mới các khóa bí mật mạnh riêng biệt trong `.env` (`JWT_SECRET` tối thiểu 32 bytes ngẫu nhiên, `VLE_SESSION_ENC_KEY` chuẩn Fernet 32-byte URL-safe base64, mật khẩu PostgreSQL/Redis mạnh).
2. **Đổi ngay hoặc vô hiệu hóa** tài khoản mẫu dev (`admin` / `admin123` từ `scripts/seed.py`) trước khi đưa vào sử dụng thực tế.
3. Không mở trực tiếp cổng `postgres`, `redis`, `fastapi` ra Internet; luôn đi qua lớp reverse proxy **Caddy HTTPS** với đầy đủ security headers (HSTS, CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`).
4. Ưu tiên đăng nhập VLE bằng chế độ nạp Cookie phiên tạm và bấm **"Ngắt kết nối VLE"** ngay sau khi hoàn tất quét khóa học.
