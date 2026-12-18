"""SQLAlchemy 2.0 database engine, session factory and ACID transactional scope."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.core.config import get_settings


class Base(DeclarativeBase):
    """Lop co so chung cho toan bo 9 ORM models."""


settings = get_settings()

engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    future=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    class_=Session,
)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency cung cap SQLAlchemy Session cho moi HTTP request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def transactional_scope(db: Session | None = None) -> Generator[Session, None, None]:
    """Boc thao tac nhieu buoc trong 1 giao dich ACID nguyen tu (commit/rollback).

    Neu truyen san ``db`` thi su dung session do (va dong lai khi tu tao moi).
    """
    owns_session = db is None
    session = SessionLocal() if owns_session else db
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        if owns_session:
            session.close()


def check_database_connection() -> bool:
    """Kiem tra ket noi song toi PostgreSQL."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return True
