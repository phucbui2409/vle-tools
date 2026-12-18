"""Kiem thu tinh toan ven tai lieu du an, lien ket noi bo docs/, .gitignore & docker-compose (Ngay 44)."""

from __future__ import annotations

from pathlib import Path
import re
from urllib.parse import unquote


ROOT = Path("/app")
DOCS_DIR = ROOT / "docs"


def test_all_required_docs_exist_and_non_empty() -> None:
    expected_files = [
        ROOT / "README.md",
        DOCS_DIR / "README.md",
        DOCS_DIR / "01. Product features.md",
        DOCS_DIR / "02. Use case diagram.md",
        DOCS_DIR / "03. Architecture and algorithms.md",
        DOCS_DIR / "04. Database design.md",
        DOCS_DIR / "05. Flow diagrams.md",
        DOCS_DIR / "06. Security and authorization.md",
        DOCS_DIR / "07. Technology stack.md",
        DOCS_DIR / "08. Implementation plan.md",
        DOCS_DIR / "09. Project structure.md",
        DOCS_DIR / "10. Setup and deployment guide.md",
        DOCS_DIR / "11. User guide.md",
        DOCS_DIR / "12. Daily work plan.md",
        DOCS_DIR / "roadmap.md",
    ]
    for path in expected_files:
        assert path.exists(), f"Thieu tai lieu bat buoc: {path}"
        assert path.stat().st_size > 200, f"Tai lieu qua ngan hoac rong: {path}"


def test_internal_markdown_links_in_docs_are_valid() -> None:
    link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    md_files = [ROOT / "README.md", *sorted(DOCS_DIR.glob("*.md"))]
    broken: list[str] = []

    for md_file in md_files:
        text = md_file.read_text(encoding="utf-8")
        # Bo qua code block de khong bat nham link vi du
        text = re.sub(r"```[\s\S]*?```", "", text)
        for match in link_re.finditer(text):
            raw_target = match.group(1).strip()
            if (
                not raw_target
                or raw_target.startswith(("http://", "https://", "mailto:", "#"))
                or "://" in raw_target
            ):
                continue
            path_part = unquote(raw_target.split("#", 1)[0]).strip()
            if not path_part:
                continue
            resolved = (md_file.parent / path_part).resolve()
            if not resolved.exists():
                broken.append(f"{md_file.name} -> {raw_target}")

    assert broken == [], f"Phat hien lien ket tai lieu bi hong: {broken}"


def test_gitignore_and_docker_compose_security_invariants() -> None:
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (".env", "__pycache__", ".pytest_cache", "tmp_downloads", "*.log"):
        assert pattern in gitignore, f".gitignore thieu quy tac chan: {pattern}"

    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    for svc in ("postgres:", "redis:", "fastapi:", "worker:", "caddy:"):
        assert svc in compose, f"docker-compose.yml thieu service: {svc}"
    assert "--save" in compose and "--appendonly" in compose
