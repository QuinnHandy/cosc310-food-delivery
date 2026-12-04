"""Fails the test run if any test changes the committed data/ files (#180).

`committed_data_guard` is a session fixture that applies to every test automatically (it is
imported in tests/conftest.py). It hashes every data/*.json file before the first test and
again after the last one. If a file changed, was created or was deleted, pytest reports an
error at the end of the run and exits with a failure. The error is attached to the last test
that ran, which is not necessarily the one that wrote the file.

Tests must write to a temporary copy of the data (the `app_data` fixture in
tests/app_data_helpers.py); that is what keeps this guard quiet.

It looks at every data/*.json file on disk, including Git-ignored ones that running the app
creates (carts.json, sessions.json). Do not run the app against data/ while the tests run,
or its own writes will fail the run.
"""

import hashlib
from pathlib import Path

import pytest

from app.core.config import PROJECT_ROOT

COMMITTED_DATA = PROJECT_ROOT / "data"


def hash_data_files(data_dir: Path | None = None) -> dict[str, str]:
    """Maps the name of every data/*.json file to the SHA-256 of its exact bytes."""
    data_dir = COMMITTED_DATA if data_dir is None else data_dir
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(data_dir.glob("*.json"))
    }


def describe_changes(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """One line per file that was changed, created or deleted between two hash maps."""
    lines = []
    for name in sorted(before.keys() | after.keys()):
        if name not in before:
            lines.append(f"created: data/{name}")
        elif name not in after:
            lines.append(f"deleted: data/{name}")
        elif before[name] != after[name]:
            lines.append(f"changed: data/{name}")
    return lines


def fail_if_data_changed(before: dict[str, str], data_dir: Path | None = None) -> None:
    """Fails the run, naming every file that is different from the `before` hashes."""
    changes = describe_changes(before, hash_data_files(data_dir))
    if changes:
        pytest.fail(
            "The test run changed the committed data files (#180):\n  "
            + "\n  ".join(changes)
            + "\nSome test wrote to data/ instead of the temporary copy from the app_data fixture. "
            "This is reported on the last test of the run, which is not necessarily the culprit: "
            "run the test files one at a time (`python -m pytest tests/<file>.py`) to find the one "
            "that fails. Undo the damage with `git restore -- data/` (delete a created file by hand).",
            pytrace=False,
        )


@pytest.fixture(scope="session", autouse=True)
def committed_data_guard():
    before = hash_data_files()
    yield
    fail_if_data_changed(before)
