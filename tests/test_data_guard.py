"""The committed-data guard (#180): hashing, change detection, and a whole pytest run that fails."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.config import PROJECT_ROOT
from data_guard import (
    COMMITTED_DATA,
    describe_changes,
    fail_if_data_changed,
    hash_data_files,
)

TESTS_DIR = Path(__file__).resolve().parent


# ---- hashing ----


def test_hashes_every_json_file_in_the_folder_and_nothing_else(tmp_path):
    (tmp_path / "orders.json").write_text("[]", encoding="utf-8")
    (tmp_path / "users.json").write_text("[1]", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ignored", encoding="utf-8")
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / "deep.json").write_text("[]", encoding="utf-8")

    assert set(hash_data_files(tmp_path)) == {"orders.json", "users.json"}


def test_the_same_bytes_give_the_same_hash_and_one_changed_byte_does_not(tmp_path):
    path = tmp_path / "orders.json"
    path.write_text("[]", encoding="utf-8")
    first = hash_data_files(tmp_path)
    assert hash_data_files(tmp_path) == first

    path.write_text("[ ]", encoding="utf-8")  # only whitespace differs
    assert hash_data_files(tmp_path) != first


def test_an_empty_folder_has_no_hashes(tmp_path):
    assert hash_data_files(tmp_path) == {}


def test_the_committed_data_files_are_hashed():
    names = set(hash_data_files())
    assert {"users.json", "restaurants.json", "menus.json", "orders.json"} <= names
    assert hash_data_files(COMMITTED_DATA) == hash_data_files()


# ---- describing changes ----


def test_no_difference_is_no_changes():
    hashes = {"orders.json": "a", "users.json": "b"}
    assert describe_changes(hashes, dict(hashes)) == []


def test_a_changed_created_and_deleted_file_are_each_named():
    before = {"orders.json": "a", "users.json": "b"}
    after = {"orders.json": "different", "carts.json": "c"}
    assert describe_changes(before, after) == [
        "created: data/carts.json",
        "changed: data/orders.json",
        "deleted: data/users.json",
    ]


# ---- failing the run ----


def test_unchanged_data_does_not_fail(tmp_path):
    (tmp_path / "orders.json").write_text("[]", encoding="utf-8")
    before = hash_data_files(tmp_path)
    fail_if_data_changed(before, tmp_path)  # does not raise


@pytest.mark.parametrize(
    "change, expected",
    [
        (lambda d: (d / "orders.json").write_text("[1]", encoding="utf-8"), "changed: data/orders.json"),
        (lambda d: (d / "carts.json").write_text("[]", encoding="utf-8"), "created: data/carts.json"),
        (lambda d: (d / "orders.json").unlink(), "deleted: data/orders.json"),
    ],
    ids=["changed", "created", "deleted"],
)
def test_any_change_fails_and_names_the_file(tmp_path, change, expected):
    (tmp_path / "orders.json").write_text("[]", encoding="utf-8")
    before = hash_data_files(tmp_path)
    change(tmp_path)
    with pytest.raises(pytest.fail.Exception) as error:
        fail_if_data_changed(before, tmp_path)
    assert expected in str(error.value)


def test_the_guard_applies_to_every_test_without_asking(request):
    assert "committed_data_guard" in request.fixturenames


# ---- a whole pytest run that touches the data must fail ----

NESTED_CONFTEST = """
import os
import sys
from pathlib import Path

sys.path.insert(0, os.environ["REAL_TESTS_DIR"])
import data_guard

data_guard.COMMITTED_DATA = Path(os.environ["FAKE_DATA_DIR"])
from data_guard import committed_data_guard  # noqa: F401
"""

NESTED_TEST = """
import os
from pathlib import Path


def test_touches_the_data():
    data = Path(os.environ["FAKE_DATA_DIR"])
    mode = os.environ["MODE"]
    if mode == "change":
        (data / "orders.json").write_text("[1]", encoding="utf-8")
    elif mode == "create":
        (data / "carts.json").write_text("[]", encoding="utf-8")
    elif mode == "delete":
        (data / "orders.json").unlink()
"""


def run_nested_pytest(tmp_path, mode: str) -> subprocess.CompletedProcess:
    """Runs a separate pytest session whose guard watches a fake data/ folder, never the real one."""
    project = tmp_path / "project"
    project.mkdir()
    fake_data = tmp_path / "fake-data"
    fake_data.mkdir()
    (fake_data / "orders.json").write_text("[]", encoding="utf-8")
    (project / "conftest.py").write_text(NESTED_CONFTEST, encoding="utf-8")
    (project / "test_nested.py").write_text(NESTED_TEST, encoding="utf-8")
    env = {
        **os.environ,
        "PYTHONPATH": str(PROJECT_ROOT),
        "REAL_TESTS_DIR": str(TESTS_DIR),
        "FAKE_DATA_DIR": str(fake_data),
        "MODE": mode,
    }
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_a_run_that_leaves_the_data_alone_passes(tmp_path):
    result = run_nested_pytest(tmp_path, "none")
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "mode, expected",
    [
        ("change", "changed: data/orders.json"),
        ("create", "created: data/carts.json"),
        ("delete", "deleted: data/orders.json"),
    ],
)
def test_a_run_that_touches_the_data_fails(tmp_path, mode, expected):
    result = run_nested_pytest(tmp_path, mode)
    assert result.returncode != 0
    assert expected in result.stdout
