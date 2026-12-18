-- SPDX-License-Identifier: Apache-2.0
-- VLE-Tool PostgreSQL 16 Schema (3NF - 9 tables + 12 custom indexes)
-- Dong bo 100% voi docs/04. Database design.md

-- ============================================================================
-- 1. nguoi_dung: Tai khoan ung dung VLE-Tool (Native JWT Auth)
-- ============================================================================
CREATE TABLE IF NOT EXISTS nguoi_dung (
    id              BIGSERIAL PRIMARY KEY,
    ten_dang_nhap   VARCHAR(50)  NOT NULL UNIQUE,
    mat_khau_hash   VARCHAR(255) NOT NULL,
    vai_tro         VARCHAR(20)  NOT NULL DEFAULT 'sinh_vien',
    ho_ten          VARCHAR(100) NOT NULL,
    email           VARCHAR(120) NOT NULL UNIQUE,
    dang_hoat_dong  BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_nguoi_dung_vai_tro CHECK (vai_tro IN ('sinh_vien', 'admin'))
);

-- ============================================================================
-- 2. khoa_hoc: Danh sach khoa hoc dong bo tu My Courses (vle.hcmue.edu.vn)
-- ============================================================================
CREATE TABLE IF NOT EXISTS khoa_hoc (
    id              BIGSERIAL PRIMARY KEY,
    nguoi_dung_id   BIGINT       NOT NULL REFERENCES nguoi_dung(id) ON DELETE CASCADE,
    vle_course_id   VARCHAR(100) NOT NULL,
    ma_khoa_hoc     VARCHAR(50)  NULL,
    ten_khoa_hoc    VARCHAR(255) NOT NULL,
    giang_vien      VARCHAR(255) NULL,
    hoc_ky          VARCHAR(50)  NULL,
    course_url      VARCHAR(500) NOT NULL,
    lan_quet_cuoi   TIMESTAMPTZ  NULL,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_khoa_hoc_user_vle UNIQUE (nguoi_dung_id, vle_course_id),
    CONSTRAINT ck_khoa_hoc_vle_url  CHECK (course_url LIKE 'https://vle.hcmue.edu.vn/%')
);

-- ============================================================================
-- 3. cau_hinh_tom_tat: Ho so phong cach tom tat Markdown
-- ============================================================================
CREATE TABLE IF NOT EXISTS cau_hinh_tom_tat (
    id               BIGSERIAL PRIMARY KEY,
    nguoi_dung_id    BIGINT       NULL REFERENCES nguoi_dung(id) ON DELETE CASCADE,
    ten_cau_hinh     VARCHAR(100) NOT NULL,
    phong_cach       VARCHAR(30)  NOT NULL,
    ngon_ngu_dau_ra  VARCHAR(10)  NOT NULL DEFAULT 'vi',
    do_chi_tiet      VARCHAR(20)  NOT NULL DEFAULT 'day_du',
    template_prompt  TEXT         NOT NULL,
    mac_dinh         BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_cau_hinh_phong_cach  CHECK (phong_cach IN ('chi_tiet', 'de_cuong', 'qa_flashcard', 'cornell')),
    CONSTRAINT ck_cau_hinh_ngon_ngu    CHECK (ngon_ngu_dau_ra IN ('vi', 'en')),
    CONSTRAINT ck_cau_hinh_do_chi_tiet CHECK (do_chi_tiet IN ('ngan', 'trung_binh', 'day_du'))
);

-- ============================================================================
-- 4. phien_quet: Phien quet & tom tat khoa hoc (ARQ Worker Job)
-- ============================================================================
CREATE TABLE IF NOT EXISTS phien_quet (
    id                    BIGSERIAL PRIMARY KEY,
    khoa_hoc_id           BIGINT       NOT NULL REFERENCES khoa_hoc(id) ON DELETE CASCADE,
    nguoi_dung_id         BIGINT       NOT NULL REFERENCES nguoi_dung(id) ON DELETE CASCADE,
    cau_hinh_id           BIGINT       NULL REFERENCES cau_hinh_tom_tat(id) ON DELETE SET NULL,
    che_do_tom_tat        VARCHAR(30)  NOT NULL DEFAULT 'LLM_MAP_REDUCE',
    nha_cung_cap_llm      VARCHAR(30)  NOT NULL DEFAULT 'none',
    ten_model_llm         VARCHAR(100) NULL,
    pdf_engine            VARCHAR(20)  NOT NULL DEFAULT 'pymupdf',
    che_do_nhung_anh      VARCHAR(20)  NOT NULL DEFAULT 'relative_zip',
    bo_qua_mac_dinh       BOOLEAN      NOT NULL DEFAULT TRUE,
    bao_gom_ocr           BOOLEAN      NOT NULL DEFAULT TRUE,
    phan_tich_video_voice BOOLEAN      NOT NULL DEFAULT TRUE,
    trang_thai            VARCHAR(25)  NOT NULL DEFAULT 'cho_xu_ly',
    tien_do_phan_tram     INT          NOT NULL DEFAULT 0,
    thong_bao_loi         TEXT         NULL,
    thoi_gian_xu_ly_ms    INT          NULL,
    bat_dau_luc           TIMESTAMPTZ  NULL,
    ket_thuc_luc          TIMESTAMPTZ  NULL,
    created_at            TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_phien_quet_che_do      CHECK (che_do_tom_tat IN ('LLM_MAP_REDUCE', 'TEXTRANK_OFFLINE', 'HYBRID')),
    CONSTRAINT ck_phien_quet_llm_prov    CHECK (nha_cung_cap_llm IN ('gemini', 'openai', 'ollama', 'none')),
    CONSTRAINT ck_phien_quet_pdf_engine  CHECK (pdf_engine IN ('pymupdf', 'docling')),
    CONSTRAINT ck_phien_quet_nhung_anh   CHECK (che_do_nhung_anh IN ('relative_zip', 'base64_inline')),
    CONSTRAINT ck_phien_quet_trang_thai  CHECK (trang_thai IN ('cho_xu_ly', 'dang_quet', 'dang_trich_xuat', 'dang_tom_tat', 'hoan_tat', 'that_bai', 'da_huy')),
    CONSTRAINT ck_phien_quet_tien_do     CHECK (tien_do_phan_tram BETWEEN 0 AND 100),
    CONSTRAINT ck_phien_quet_thoi_gian   CHECK (thoi_gian_xu_ly_ms IS NULL OR thoi_gian_xu_ly_ms >= 0)
);

-- ============================================================================
-- 5. chuong_muc: Cau truc chuong / tuan / chuyen de (cay nhieu tang)
-- ============================================================================
CREATE TABLE IF NOT EXISTS chuong_muc (
    id              BIGSERIAL PRIMARY KEY,
    phien_quet_id   BIGINT       NOT NULL REFERENCES phien_quet(id) ON DELETE CASCADE,
    parent_id       BIGINT       NULL REFERENCES chuong_muc(id) ON DELETE CASCADE,
    thu_tu          INT          NOT NULL,
    tieu_de         VARCHAR(300) NOT NULL,
    mo_ta           TEXT         NULL,
    tom_tat_chuong  TEXT         NULL,
    CONSTRAINT ck_chuong_muc_thu_tu CHECK (thu_tu >= 0)
);

-- ============================================================================
-- 6. tai_nguyen: Hoc lieu, Muc danh dau (Ky thi/Nop bai) & Muc bo qua
-- ============================================================================
CREATE TABLE IF NOT EXISTS tai_nguyen (
    id                    BIGSERIAL PRIMARY KEY,
    chuong_muc_id         BIGINT        NOT NULL REFERENCES chuong_muc(id) ON DELETE CASCADE,
    vle_resource_id       VARCHAR(120)  NULL,
    loai_tai_nguyen       VARCHAR(25)   NOT NULL,
    hanh_dong_xu_ly       VARCHAR(25)   NOT NULL DEFAULT 'tom_tat',
    tieu_de               VARCHAR(300)  NOT NULL,
    nguon_url             VARCHAR(1000) NOT NULL,
    deadline_luc          TIMESTAMPTZ   NULL,
    asset_path            VARCHAR(500)  NULL,
    asset_mime_type       VARCHAR(50)   NULL,
    content_hash          CHAR(64)      NULL,
    dung_luong_bytes      BIGINT        NULL,
    trang_thai_trich_xuat VARCHAR(25)   NOT NULL DEFAULT 'thanh_cong',
    ghi_chu_loi           TEXT          NULL,
    created_at            TIMESTAMPTZ   NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_tai_nguyen_loai CHECK (loai_tai_nguyen IN (
        'html_page', 'pdf', 'docx', 'pptx', 'xlsx', 'infographic',
        'video', 'voice', 'scorm', 'survey', 'assignment', 'exam',
        'forum', 'folder_zip', 'external_link'
    )),
    CONSTRAINT ck_tai_nguyen_hanh_dong CHECK (hanh_dong_xu_ly IN (
        'tom_tat', 'danh_dau_bai_thi', 'danh_dau_nop_bai', 'danh_dau_thao_luan', 'bo_qua'
    )),
    CONSTRAINT ck_tai_nguyen_mime CHECK (
        asset_mime_type IS NULL OR asset_mime_type IN ('image/png', 'image/jpeg', 'image/webp')
    ),
    CONSTRAINT ck_tai_nguyen_dung_luong CHECK (dung_luong_bytes IS NULL OR dung_luong_bytes >= 0),
    CONSTRAINT ck_tai_nguyen_trang_thai CHECK (trang_thai_trich_xuat IN (
        'thanh_cong', 'ocr_fallback', 'vision_analyzed', 'asr_transcribed',
        'chi_danh_dau', 'bo_qua', 'loi'
    ))
);

-- ============================================================================
-- 7. doan_noi_dung: Van ban sach sau trich xuat & Semantic Chunking
-- ============================================================================
CREATE TABLE IF NOT EXISTS doan_noi_dung (
    id              BIGSERIAL PRIMARY KEY,
    tai_nguyen_id   BIGINT       NOT NULL REFERENCES tai_nguyen(id) ON DELETE CASCADE,
    thu_tu_doan     INT          NOT NULL,
    tieu_de_muc     VARCHAR(300) NULL,
    noi_dung_sach   TEXT         NOT NULL,
    so_token        INT          NOT NULL,
    tom_tat_doan    TEXT         NULL,
    CONSTRAINT uq_doan_tai_nguyen_thu_tu UNIQUE (tai_nguyen_id, thu_tu_doan),
    CONSTRAINT ck_doan_thu_tu            CHECK (thu_tu_doan > 0),
    CONSTRAINT ck_doan_so_token          CHECK (so_token >= 0)
);

-- ============================================================================
-- 8. tai_lieu_markdown: Tep Markdown hoan chinh dau ra (ho tro nhieu phien ban)
-- ============================================================================
CREATE TABLE IF NOT EXISTS tai_lieu_markdown (
    id                      BIGSERIAL PRIMARY KEY,
    phien_quet_id           BIGINT       NOT NULL REFERENCES phien_quet(id) ON DELETE CASCADE,
    khoa_hoc_id             BIGINT       NOT NULL REFERENCES khoa_hoc(id) ON DELETE CASCADE,
    phien_ban               INT          NOT NULL DEFAULT 1,
    ten_file                VARCHAR(255) NOT NULL,
    noi_dung_md             TEXT         NOT NULL,
    tong_so_tu_goc          INT          NOT NULL,
    tong_so_tu_md           INT          NOT NULL,
    ty_le_nen               NUMERIC(5,4) NOT NULL,
    do_phu_nguon_phan_tram  NUMERIC(5,2) NOT NULL,
    checksum_sha256         CHAR(64)     NOT NULL,
    created_at              TIMESTAMPTZ  NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_markdown_phien_ban  UNIQUE (phien_quet_id, phien_ban),
    CONSTRAINT ck_markdown_phien_ban  CHECK (phien_ban > 0),
    CONSTRAINT ck_markdown_tu_goc     CHECK (tong_so_tu_goc >= 0),
    CONSTRAINT ck_markdown_tu_md      CHECK (tong_so_tu_md >= 0),
    CONSTRAINT ck_markdown_ty_le_nen  CHECK (ty_le_nen >= 0),
    CONSTRAINT ck_markdown_do_phu     CHECK (do_phu_nguon_phan_tram BETWEEN 0 AND 100)
);

-- ============================================================================
-- 9. audit_log: Nhat ky kiem toan he thong
-- ============================================================================
CREATE TABLE IF NOT EXISTS audit_log (
    id              BIGSERIAL PRIMARY KEY,
    actor_username  VARCHAR(50)   NOT NULL,
    actor_role      VARCHAR(20)   NOT NULL,
    action          VARCHAR(50)   NOT NULL,
    target_entity   VARCHAR(50)   NOT NULL,
    target_id       VARCHAR(64)   NULL,
    summary         VARCHAR(1000) NOT NULL,
    created_at      TIMESTAMPTZ   NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_audit_actor_role CHECK (actor_role IN ('sinh_vien', 'admin', 'system'))
);

-- ============================================================================
-- 12 Chi muc trong yeu (Indexing Strategy - docs/04. Database design.md)
-- ============================================================================
CREATE INDEX IF NOT EXISTS idx_khoa_hoc_nguoi_dung       ON khoa_hoc(nguoi_dung_id, lan_quet_cuoi DESC);
CREATE INDEX IF NOT EXISTS idx_phien_quet_nguoi_dung     ON phien_quet(nguoi_dung_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_phien_quet_khoa_hoc       ON phien_quet(khoa_hoc_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_phien_quet_trang_thai     ON phien_quet(trang_thai);

CREATE INDEX IF NOT EXISTS idx_chuong_muc_phien_thu_tu   ON chuong_muc(phien_quet_id, parent_id, thu_tu);
CREATE INDEX IF NOT EXISTS idx_tai_nguyen_chuong_muc     ON tai_nguyen(chuong_muc_id);
CREATE INDEX IF NOT EXISTS idx_tai_nguyen_hanh_dong      ON tai_nguyen(hanh_dong_xu_ly, deadline_luc);
CREATE INDEX IF NOT EXISTS idx_tai_nguyen_content_hash   ON tai_nguyen(content_hash);
CREATE INDEX IF NOT EXISTS idx_doan_noi_dung_tai_nguyen  ON doan_noi_dung(tai_nguyen_id, thu_tu_doan);

CREATE INDEX IF NOT EXISTS idx_markdown_khoa_hoc_created ON tai_lieu_markdown(khoa_hoc_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_log_created_at      ON audit_log(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_log_action          ON audit_log(action);
