"""Kiem thu cac tep chuan cong dong GitHub (Community Standards Checklist)."""

from __future__ import annotations

from pathlib import Path
import re
from urllib.parse import unquote

import yaml


ROOT = Path("/app")
GITHUB_DIR = ROOT / ".github"
ISSUE_TEMPLATE_DIR = GITHUB_DIR / "ISSUE_TEMPLATE"

VALID_ISSUE_FORM_TYPES = {"markdown", "input", "textarea", "dropdown", "checkboxes"}


def test_github_community_standard_files_exist() -> None:
    required_files = [
        ROOT / "README.md",
        ROOT / "LICENSE",
        ROOT / "CODE_OF_CONDUCT.md",
        ROOT / "CONTRIBUTING.md",
        ROOT / "SECURITY.md",
        GITHUB_DIR / "pull_request_template.md",
        ISSUE_TEMPLATE_DIR / "bug_report.yml",
        ISSUE_TEMPLATE_DIR / "feature_request.yml",
        ISSUE_TEMPLATE_DIR / "config.yml",
    ]
    for path in required_files:
        assert path.exists(), f"Thieu tep chuan cong dong GitHub: {path}"
        assert path.stat().st_size > 150, f"Tep qua ngan hoac rong: {path}"


def test_issue_form_templates_schema_valid() -> None:
    for filename in ("bug_report.yml", "feature_request.yml"):
        path = ISSUE_TEMPLATE_DIR / filename
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert isinstance(data, dict), f"{filename} phai la YAML mapping"
        assert isinstance(data.get("name"), str) and data["name"].strip()
        assert isinstance(data.get("description"), str) and data["description"].strip()
        assert isinstance(data.get("labels"), list) and len(data["labels"]) >= 1

        body = data.get("body")
        assert isinstance(body, list) and len(body) >= 3, f"{filename} thieu truong body"

        seen_ids: set[str] = set()
        for item in body:
            assert isinstance(item, dict)
            item_type = item.get("type")
            assert item_type in VALID_ISSUE_FORM_TYPES, (
                f"{filename} chua type khong hop le: {item_type}"
            )
            attrs = item.get("attributes")
            assert isinstance(attrs, dict), f"{filename} thieu attributes cho {item_type}"

            if item_type == "markdown":
                assert isinstance(attrs.get("value"), str) and attrs["value"].strip()
            else:
                item_id = item.get("id")
                assert isinstance(item_id, str) and item_id.strip()
                assert item_id not in seen_ids, f"{filename} trung id: {item_id}"
                seen_ids.add(item_id)
                assert isinstance(attrs.get("label"), str) and attrs["label"].strip()

                if item_type == "dropdown":
                    options = attrs.get("options")
                    assert isinstance(options, list) and len(options) >= 2
                elif item_type == "checkboxes":
                    options = attrs.get("options")
                    assert isinstance(options, list) and len(options) >= 1
                    for opt in options:
                        assert isinstance(opt, dict) and isinstance(opt.get("label"), str)


def test_issue_template_config_valid() -> None:
    config_path = ISSUE_TEMPLATE_DIR / "config.yml"
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert isinstance(data.get("blank_issues_enabled"), bool)

    contact_links = data.get("contact_links")
    assert isinstance(contact_links, list) and len(contact_links) >= 1
    for link in contact_links:
        assert isinstance(link, dict)
        assert isinstance(link.get("name"), str) and link["name"].strip()
        assert isinstance(link.get("url"), str) and link["url"].startswith("https://")
        assert isinstance(link.get("about"), str) and link["about"].strip()


def test_community_markdown_internal_links_are_valid() -> None:
    link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    md_files = [
        ROOT / "CODE_OF_CONDUCT.md",
        ROOT / "CONTRIBUTING.md",
        ROOT / "SECURITY.md",
        GITHUB_DIR / "pull_request_template.md",
    ]
    broken: list[str] = []

    for md_file in md_files:
        text = md_file.read_text(encoding="utf-8")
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

    assert broken == [], f"Phat hien lien ket noi bo bi hong: {broken}"


def test_community_documents_key_invariants() -> None:
    coc = (ROOT / "CODE_OF_CONDUCT.md").read_text(encoding="utf-8")
    assert "Contributor Covenant" in coc
    assert "2.1" in coc

    contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    for keyword in ("Docker-First", "Conventional Commits", "pytest", "Start Attempt"):
        assert keyword in contributing, f"CONTRIBUTING.md thieu muc quan trong: {keyword}"

    security = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    for keyword in ("1.0.x", "security/advisories/new", "vle.hcmue.edu.vn", "Fernet"):
        assert keyword in security, f"SECURITY.md thieu thong tin bao mat: {keyword}"

    pr_template = (GITHUB_DIR / "pull_request_template.md").read_text(encoding="utf-8")
    assert "Conventional Commits" in pr_template
    assert "pytest" in pr_template
