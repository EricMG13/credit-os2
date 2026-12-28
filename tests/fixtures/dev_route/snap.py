"""SNAP oracle (FG5-13), answer key for plan factory-gaps-p3 section 3.

The builder does not edit it.

Stdlib only; never imports tools/. A snapshot is every row of the four registry tables, each
ordered by its primary key, read through a fresh read-only URI connection (not connect_registry).
Usage in a test:

    with held_reader(path):            # second connection, opened before the operation
        before = snap(path)
        ...operation under test...
        after = snap(path)
    assert after == before
    assert_control_differs(path)       # one permitted write changes the snapshot
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

TABLES: dict[str, str] = {
    "active_routes": "cohort",
    "route_events": "decision_id",
    "applied_trials": "cohort, trial_sha256",
    "canary_claims": "cohort, attempt_id",
}


def _uri(path: Path) -> str:
    return f"{path.resolve(strict=True).as_uri()}?mode=ro"


def snap(path: Path) -> dict[str, list[tuple[object, ...]]]:
    db = sqlite3.connect(_uri(path), uri=True, timeout=10)
    try:
        return {
            table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY {key}")]
            for table, key in TABLES.items()
        }
    finally:
        db.close()


@contextmanager
def held_reader(path: Path) -> Iterator[sqlite3.Connection]:
    """Open a second read-only connection before the operation; hold it until the end."""
    db = sqlite3.connect(_uri(path), uri=True, timeout=10)
    try:
        db.execute("SELECT count(*) FROM route_events").fetchone()
        yield db
    finally:
        db.close()


def assert_control_differs(path: Path) -> None:
    """Control: one permitted write (a new route_events row) must change the snapshot."""
    before = snap(path)
    db = sqlite3.connect(path, timeout=10)
    try:
        db.execute(
            "INSERT INTO route_events VALUES(?,?,?,?,?,?,?)",
            ("SNAP-CONTROL", "control", "owner-override", None, "{}", "control", 1),
        )
        db.commit()
    finally:
        db.close()
    after = snap(path)
    if after == before:
        raise AssertionError("SNAP control: a permitted write did not change the snapshot")
