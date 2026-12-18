"""Idempotent database seed script for VLE-Tool (dev admin + 4 default summary profiles)."""

from __future__ import annotations

import sys
import bcrypt
from sqlalchemy import select

from backend.core.database import transactional_scope
from backend.models.models import CauHinhTomTat, NguoiDung


DEFAULT_PROFILES: list[dict] = [
    {
        "ten_cau_hinh": "Ôn thi chi tiết",
        "phong_cach": "chi_tiet",
        "ngon_ngu_dau_ra": "vi",
        "do_chi_tiet": "day_du",
        "mac_dinh": True,
        "template_prompt": (
            "Tom tat day du chi tiet de on thi: giu nguyen dinh nghia, dinh ly, "
            "cong thuc LaTeX, bang so sanh, vi du minh hoa, moc thoi gian [mm:ss] voi Video/Voice "
            "va phan tich day du so lieu/quy trinh voi Infographic. Chi dua thong tin tu nguon."
        ),
    },
    {
        "ten_cau_hinh": "Đề cương cốt lõi",
        "phong_cach": "de_cuong",
        "ngon_ngu_dau_ra": "vi",
        "do_chi_tiet": "trung_binh",
        "mac_dinh": False,
        "template_prompt": (
            "Tom tat co dong dang de cuong gach dau dong theo cay muc luc chuong, "
            "tap trung vao cac y cot loi, tu khoa quan trong va cong thuc can nho."
        ),
    },
    {
        "ten_cau_hinh": "Hỏi - Đáp (Q&A / Flashcards)",
        "phong_cach": "qa_flashcard",
        "ngon_ngu_dau_ra": "vi",
        "do_chi_tiet": "day_du",
        "mac_dinh": False,
        "template_prompt": (
            "Chuyen hoa noi dung bai hoc thanh cac cap Cau hoi - Tra loi (Q&A) "
            "phuc vu tu luyen tap va tao the ghi nho (Flashcards), kem giai thich ngan gon."
        ),
    },
    {
        "ten_cau_hinh": "Ghi chú Cornell",
        "phong_cach": "cornell",
        "ngon_ngu_dau_ra": "vi",
        "do_chi_tiet": "trung_binh",
        "mac_dinh": False,
        "template_prompt": (
            "Trinh bay theo phuong phap Cornell: gom 3 phan ro rang cho moi chuong — "
            "1) Tu khoa / Cau hoi goi nho (Cues), 2) Ghi chu chi tiet (Notes), 3) Tom tat cuoi trang (Summary)."
        ),
    },
]


def _hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def seed_all() -> dict[str, int]:
    """Nap tai khoan admin dev va 4 ho so mau he thong (idempotent)."""
    created_users = 0
    created_profiles = 0

    with transactional_scope() as db:
        # 1. Dev admin account (only if absent)
        admin = db.execute(
            select(NguoiDung).where(NguoiDung.ten_dang_nhap == "admin")
        ).scalar_one_or_none()
        if admin is None:
            db.add(
                NguoiDung(
                    ten_dang_nhap="admin",
                    mat_khau_hash=_hash_password("admin123"),
                    vai_tro="admin",
                    ho_ten="Quản trị viên VLE-Tool",
                    email="admin@vletool.local",
                    dang_hoat_dong=True,
                )
            )
            created_users += 1

        # 2. 4 default system summary profiles (nguoi_dung_id IS NULL)
        for profile in DEFAULT_PROFILES:
            existing = db.execute(
                select(CauHinhTomTat).where(
                    CauHinhTomTat.nguoi_dung_id.is_(None),
                    CauHinhTomTat.phong_cach == profile["phong_cach"],
                )
            ).scalar_one_or_none()
            if existing is None:
                db.add(CauHinhTomTat(nguoi_dung_id=None, **profile))
                created_profiles += 1

    return {"created_users": created_users, "created_profiles": created_profiles}


if __name__ == "__main__":
    try:
        result = seed_all()
        print(
            f"[SEED OK] created_users={result['created_users']}, "
            f"created_profiles={result['created_profiles']}"
        )
    except Exception as exc:
        print(f"[SEED FAIL] {exc}", file=sys.stderr)
        sys.exit(1)
