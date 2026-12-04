"""Keeps docs/milestone3 in step with the files the release is built from (#196)."""

import json
import re
import runpy

import pytest

from app.core.config import PROJECT_ROOT

DOCS = PROJECT_ROOT / "docs" / "milestone3"
FILES: dict[str, str] = runpy.run_path(str(PROJECT_ROOT / "scripts" / "sync_milestone3.py"))["FILES"]
README = (DOCS / "README.md").read_text()


@pytest.mark.parametrize("copy, source", sorted(FILES.items()))
def test_copy_matches_its_source(copy, source):
    assert (DOCS / copy).read_bytes() == (PROJECT_ROOT / source).read_bytes(), (
        f"docs/milestone3/{copy} is out of date: run python scripts/sync_milestone3.py"
    )


def test_every_demo_data_file_is_copied():
    sources = {p.name for p in (PROJECT_ROOT / "demo-data").glob("*.json")}
    copies = {p.name for p in (DOCS / "demo-data").glob("*.json")}
    assert copies == sources


def test_every_file_the_readme_links_to_exists():
    for target in re.findall(r"\]\(([^)#:]+)\)", README):
        assert (DOCS / target).exists(), f"README links to missing {target}"


def test_readme_lists_every_demo_account():
    users = json.loads((PROJECT_ROOT / "demo-data" / "users.json").read_text())
    for user in users:
        assert f"`{user['email']}`" in README, f"{user['email']} missing from docs/milestone3/README.md"
