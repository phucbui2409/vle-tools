"""Kiem thu dong bo 9 SQLAlchemy ORM models voi PostgreSQL va tinh idempotent cua seed.py."""

import bcrypt
from sqlalchemy import inspect, select

from backend.core.database import Base, engine, transactional_scope
from backend.models.models import ALL_MODELS, CauHinhTomTat, NguoiDung
from scripts.seed import DEFAULT_PROFILES, seed_all


def test_orm_models_match_postgres_tables_and_columns() -> None:
    assert len(ALL_MODELS) == 9
    inspector = inspect(engine)
    db_tables = set(inspector.get_table_names(schema="public"))
    orm_tables = set(Base.metadata.tables.keys())
    assert orm_tables == db_tables, f"ORM vs DB mismatch: {orm_tables ^ db_tables}"

    for table_name, orm_table in Base.metadata.tables.items():
        db_cols = {col["name"] for col in inspector.get_columns(table_name, schema="public")}
        orm_cols = {col.name for col in orm_table.columns}
        assert orm_cols == db_cols, (
            f"Column mismatch in table '{table_name}': "
            f"ORM-only={orm_cols - db_cols}, DB-only={db_cols - orm_cols}"
        )


def test_seed_script_is_idempotent_and_creates_expected_records() -> None:
    # Run seed twice to guarantee idempotency
    seed_all()
    second = seed_all()
    assert second["created_users"] == 0
    assert second["created_profiles"] == 0

    with transactional_scope() as db:
        admin = db.execute(
            select(NguoiDung).where(NguoiDung.ten_dang_nhap == "admin")
        ).scalar_one()
        assert admin.vai_tro == "admin"
        assert admin.dang_hoat_dong is True
        assert bcrypt.checkpw(b"admin123", admin.mat_khau_hash.encode("utf-8"))

        profiles = (
            db.execute(
                select(CauHinhTomTat).where(CauHinhTomTat.nguoi_dung_id.is_(None))
            )
            .scalars()
            .all()
        )
        assert len(profiles) == len(DEFAULT_PROFILES) == 4
        styles = {p.phong_cach for p in profiles}
        assert styles == {"chi_tiet", "de_cuong", "qa_flashcard", "cornell"}
        defaults = [p for p in profiles if p.mac_dinh]
        assert len(defaults) == 1 and defaults[0].phong_cach == "chi_tiet"
