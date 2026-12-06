"""B and C: which stored snapshots block a dated correction or a back-dated insert."""

from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, date, datetime
from typing import Any

import pytest

from react_frontend import market_history
from tests.test_market_history_answer_key import _book, _row


def _db() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:", isolation_level=None)
    market_history.ensure_history_schema(db)
    return db


def _dated(day: date, read: datetime, dm: str) -> Any:
    return _book(day, read, (_row(3, "Alpha", dm, figi="BBG000ALPHA1"),))


def _undated(read: datetime, dm: str) -> Any:
    return _book(None, read, (_row(3, "Alpha", dm, figi="BBG000ALPHA1"),), date_source="read_time")


def _dms(db: sqlite3.Connection) -> dict[str, str]:
    rows = db.execute("SELECT workbook_as_of_date, metrics_json FROM rv_history_instruments")
    return dict(rows.fetchall())


def _at(month: int, day: int, hour: int) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=UTC)


def test_an_undated_later_read_does_not_block_a_dated_same_day_correction() -> None:
    db = _db()
    assert market_history.record_snapshot(db, _dated(date(2026, 12, 5), _at(12, 5, 10), "365"))
    assert market_history.record_snapshot(db, _undated(_at(12, 6, 9), "370"))
    assert market_history.record_snapshot(db, _dated(date(2026, 12, 5), _at(12, 6, 10), "368"))
    assert "368" in _dms(db)["2026-12-05"]


def test_a_later_dated_snapshot_still_blocks_a_correction_and_says_why(
    caplog: pytest.LogCaptureFixture,
) -> None:
    db = _db()
    assert market_history.record_snapshot(db, _dated(date(2026, 12, 4), _at(12, 4, 10), "365"))
    assert market_history.record_snapshot(db, _dated(date(2026, 12, 5), _at(12, 5, 10), "370"))
    with caplog.at_level(logging.WARNING):
        refused = market_history.record_snapshot(
            db, _dated(date(2026, 12, 4), _at(12, 6, 10), "368")
        )
    assert not refused
    assert "365" in _dms(db)["2026-12-04"]
    assert any("2026-12-04" in r.getMessage() for r in caplog.records)


def test_a_back_dated_insert_is_refused_and_logged(caplog: pytest.LogCaptureFixture) -> None:
    db = _db()
    assert market_history.record_snapshot(db, _dated(date(2026, 12, 5), _at(12, 5, 10), "365"))
    with caplog.at_level(logging.WARNING):
        inserted = market_history.record_snapshot(
            db, _dated(date(2026, 9, 30), _at(12, 6, 10), "320")
        )
    assert not inserted
    assert set(_dms(db)) == {"2026-12-05"}
    assert db.execute("SELECT COUNT(*) FROM rv_snapshots").fetchone()[0] == 1
    assert any("2026-09-30" in r.getMessage() for r in caplog.records)


def test_a_far_future_dated_book_is_refused_and_does_not_block_later_books(
    caplog: pytest.LogCaptureFixture,
) -> None:
    db = _db()
    with caplog.at_level(logging.WARNING):
        typo = market_history.record_snapshot(db, _dated(date(2027, 12, 5), _at(12, 6, 9), "365"))
    assert not typo
    assert any(
        "2027-12-05" in r.getMessage() and "2026-12-06" in r.getMessage() for r in caplog.records
    )
    for n in (6, 7, 8):
        assert market_history.record_snapshot(db, _dated(date(2026, 12, n), _at(12, 6, 9), str(n)))
    assert set(_dms(db)) == {"2026-12-06", "2026-12-07", "2026-12-08"}


def test_a_book_dated_four_days_ahead_is_still_stored() -> None:
    db = _db()
    assert market_history.record_snapshot(db, _dated(date(2026, 12, 10), _at(12, 6, 9), "365"))


def test_composite_rating_is_stored_on_the_sp_fitch_scale_in_both_forms() -> None:
    db = _db()
    rows = (
        _row(3, "Alpha", "300", figi="BBG000ALPHA1", rating="Ba2"),
        _row(4, "Beta", "310", figi="BBG000BETA001", rating="Ba2 / BB"),
        _row(5, "Gamma", "320", figi="BBG000GAMMA01", rating="BB"),
    )
    assert market_history.record_snapshot(db, _book(date(2026, 12, 5), _at(12, 5, 9), rows))
    stored = db.execute(
        "SELECT borrower_name, composite_rating, composite_rank FROM rv_history_instruments"
        " ORDER BY borrower_name"
    ).fetchall()
    assert stored == [("Alpha", "BB", 12), ("Beta", "BB", 12), ("Gamma", "BB", 12)]
