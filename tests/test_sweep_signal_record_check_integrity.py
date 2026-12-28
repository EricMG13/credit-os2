"""SIGNAL-Q-004: record_check names a removed source only; any other IntegrityError propagates."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from deploy_workflow.signal.store import (
    Check,
    Missing,
    open_db,
    propose_source,
    record_check,
)

CHECK = Check(datetime(2026, 12, 18, tzinfo=UTC), True, "ok", None, None, 0)


def test_an_integrity_error_with_the_source_present_is_not_reported_as_missing(
    tmp_path: Path,
) -> None:
    db = open_db(tmp_path)
    sid = propose_source(db, "A", "news", "https://a.example/f", "x")
    db.execute(
        "CREATE TEMP TRIGGER boom BEFORE INSERT ON source_checks"
        " BEGIN SELECT RAISE(ABORT, 'boom'); END"
    )
    with pytest.raises(sqlite3.IntegrityError, match="boom"):
        record_check(db, sid, CHECK)


def test_a_removed_source_is_still_missing(tmp_path: Path) -> None:
    db = open_db(tmp_path)
    with pytest.raises(Missing):
        record_check(db, 999, CHECK)
