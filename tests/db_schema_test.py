"""Kiem thu luoc do CSDL PostgreSQL 16 (9 bang 3NF, 12 chi muc, rang buoc CHECK/UNIQUE/FK)."""

import os
import sys
import psycopg


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgres@postgres:5432/vle_tool",
).replace("postgresql+psycopg://", "postgresql://")

EXPECTED_TABLES = {
    "nguoi_dung",
    "khoa_hoc",
    "cau_hinh_tom_tat",
    "phien_quet",
    "chuong_muc",
    "tai_nguyen",
    "doan_noi_dung",
    "tai_lieu_markdown",
    "audit_log",
}

EXPECTED_INDEXES = {
    "idx_khoa_hoc_nguoi_dung",
    "idx_phien_quet_nguoi_dung",
    "idx_phien_quet_khoa_hoc",
    "idx_phien_quet_trang_thai",
    "idx_chuong_muc_phien_thu_tu",
    "idx_tai_nguyen_chuong_muc",
    "idx_tai_nguyen_hanh_dong",
    "idx_tai_nguyen_content_hash",
    "idx_doan_noi_dung_tai_nguyen",
    "idx_markdown_khoa_hoc_created",
    "idx_audit_log_created_at",
    "idx_audit_log_action",
}


def assert_check_violation(conn: psycopg.Connection, sql: str, params: tuple, label: str) -> None:
    with conn.cursor() as cur:
        try:
            cur.execute("SAVEPOINT sp_check")
            cur.execute(sql, params)
            raise AssertionError(f"Expected constraint violation for: {label}")
        except psycopg.errors.IntegrityError:
            cur.execute("ROLLBACK TO SAVEPOINT sp_check")
            print(f"[PASS] Constraint blocked invalid data: {label}")
        finally:
            cur.execute("RELEASE SAVEPOINT sp_check")


def run_tests() -> None:
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            # 1. Verify all 9 tables exist
            cur.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
            )
            actual_tables = {row[0] for row in cur.fetchall()}
            assert EXPECTED_TABLES == actual_tables, (
                f"Table mismatch! Missing={EXPECTED_TABLES - actual_tables}, "
                f"Extra={actual_tables - EXPECTED_TABLES}"
            )
            print(f"[PASS] All 9 tables exist: {sorted(actual_tables)}")

            # 2. Verify all 12 custom indexes exist
            cur.execute(
                "SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"
            )
            actual_indexes = {row[0] for row in cur.fetchall()}
            missing_idx = EXPECTED_INDEXES - actual_indexes
            assert not missing_idx, f"Missing indexes: {missing_idx}"
            print(f"[PASS] All 12 custom indexes exist.")

        # 3. Verify CHECK / UNIQUE / FK / CASCADE inside a rolled-back transaction
        with conn.cursor() as cur:
            # Insert valid user
            cur.execute(
                """
                INSERT INTO nguoi_dung (ten_dang_nhap, mat_khau_hash, vai_tro, ho_ten, email)
                VALUES (%s, %s, %s, %s, %s) RETURNING id
                """,
                ("schema_test_u1", "$2b$12$dummyhash", "sinh_vien", "Test User", "schema_u1@hcmue.edu.vn"),
            )
            user_id = cur.fetchone()[0]

            # Invalid vai_tro
            assert_check_violation(
                conn,
                "INSERT INTO nguoi_dung (ten_dang_nhap, mat_khau_hash, vai_tro, ho_ten, email) "
                "VALUES (%s, %s, %s, %s, %s)",
                ("schema_test_bad", "hash", "superadmin", "Bad", "bad@hcmue.edu.vn"),
                "invalid vai_tro",
            )

            # SSRF URL blocked by CHECK on khoa_hoc.course_url
            assert_check_violation(
                conn,
                "INSERT INTO khoa_hoc (nguoi_dung_id, vle_course_id, ten_khoa_hoc, course_url) "
                "VALUES (%s, %s, %s, %s)",
                (user_id, "C999", "Evil Course", "http://127.0.0.1/admin"),
                "SSRF course_url outside vle.hcmue.edu.vn",
            )

            # Valid course
            cur.execute(
                """
                INSERT INTO khoa_hoc (nguoi_dung_id, vle_course_id, ma_khoa_hoc, ten_khoa_hoc, course_url)
                VALUES (%s, %s, %s, %s, %s) RETURNING id
                """,
                (user_id, "C101", "COMP1802", "Thiet Ke Web", "https://vle.hcmue.edu.vn/courses/101"),
            )
            course_id = cur.fetchone()[0]

            # Duplicate (nguoi_dung_id, vle_course_id) blocked
            assert_check_violation(
                conn,
                "INSERT INTO khoa_hoc (nguoi_dung_id, vle_course_id, ten_khoa_hoc, course_url) "
                "VALUES (%s, %s, %s, %s)",
                (user_id, "C101", "Dup Course", "https://vle.hcmue.edu.vn/courses/101"),
                "duplicate (nguoi_dung_id, vle_course_id)",
            )

            # Invalid phien_quet progress > 100
            assert_check_violation(
                conn,
                "INSERT INTO phien_quet (khoa_hoc_id, nguoi_dung_id, tien_do_phan_tram) VALUES (%s, %s, %s)",
                (course_id, user_id, 150),
                "tien_do_phan_tram > 100",
            )

            # Valid scan + section + resource + chunk + markdown
            cur.execute(
                """
                INSERT INTO phien_quet (khoa_hoc_id, nguoi_dung_id, che_do_tom_tat, pdf_engine, che_do_nhung_anh)
                VALUES (%s, %s, 'TEXTRANK_OFFLINE', 'docling', 'base64_inline') RETURNING id
                """,
                (course_id, user_id),
            )
            scan_id = cur.fetchone()[0]

            cur.execute(
                "INSERT INTO chuong_muc (phien_quet_id, thu_tu, tieu_de) VALUES (%s, 1, 'Chuong 1') RETURNING id",
                (scan_id,),
            )
            mod_id = cur.fetchone()[0]

            # Block SVG MIME type on Infographic (SVG-XSS protection)
            assert_check_violation(
                conn,
                """
                INSERT INTO tai_nguyen (chuong_muc_id, loai_tai_nguyen, hanh_dong_xu_ly, tieu_de, nguon_url, asset_mime_type)
                VALUES (%s, 'infographic', 'tom_tat', 'Bad SVG', 'https://vle.hcmue.edu.vn/info.svg', 'image/svg+xml')
                """,
                (mod_id,),
                "image/svg+xml blocked on tai_nguyen.asset_mime_type",
            )

            # Valid infographic + exam action item + skip survey
            cur.execute(
                """
                INSERT INTO tai_nguyen (
                    chuong_muc_id, loai_tai_nguyen, hanh_dong_xu_ly, tieu_de, nguon_url,
                    asset_path, asset_mime_type, trang_thai_trich_xuat
                ) VALUES (
                    %s, 'infographic', 'tom_tat', 'Infographic 1',
                    'https://vle.hcmue.edu.vn/info1.png', '1/1/info1.png', 'image/png', 'vision_analyzed'
                ) RETURNING id
                """,
                (mod_id,),
            )
            res_id = cur.fetchone()[0]

            cur.execute(
                """
                INSERT INTO tai_nguyen (
                    chuong_muc_id, loai_tai_nguyen, hanh_dong_xu_ly, tieu_de, nguon_url, trang_thai_trich_xuat
                ) VALUES (
                    %s, 'exam', 'danh_dau_bai_thi', 'Ky thi giua ky',
                    'https://vle.hcmue.edu.vn/quiz/1', 'chi_danh_dau'
                )
                """,
                (mod_id,),
            )

            cur.execute(
                """
                INSERT INTO doan_noi_dung (tai_nguyen_id, thu_tu_doan, tieu_de_muc, noi_dung_sach, so_token)
                VALUES (%s, 1, 'Chuong 1 > Infographic 1', 'Noi dung sach', 12)
                """,
                (res_id,),
            )

            cur.execute(
                """
                INSERT INTO tai_lieu_markdown (
                    phien_quet_id, khoa_hoc_id, phien_ban, ten_file, noi_dung_md,
                    tong_so_tu_goc, tong_so_tu_md, ty_le_nen, do_phu_nguon_phan_tram, checksum_sha256
                ) VALUES (
                    %s, %s, 1, 'COMP1802_summary_v1.md', '# Summary',
                    100, 25, 0.2500, 100.00, repeat('a', 64)
                )
                """,
                (scan_id, course_id),
            )

            # Test ON DELETE CASCADE from khoa_hoc
            cur.execute("DELETE FROM khoa_hoc WHERE id = %s", (course_id,))
            for tbl in ("phien_quet", "chuong_muc", "tai_nguyen", "doan_noi_dung", "tai_lieu_markdown"):
                cur.execute(f"SELECT COUNT(*) FROM {tbl}")
                assert cur.fetchone()[0] == 0, f"CASCADE failed on table {tbl}"
            print("[PASS] ON DELETE CASCADE cleaned all child tables.")

        conn.rollback()
    print("=== ALL DB SCHEMA TESTS PASSED 100% ===")


if __name__ == "__main__":
    try:
        run_tests()
    except Exception as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        sys.exit(1)
