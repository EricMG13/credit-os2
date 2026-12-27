from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date
from unittest.mock import Mock

import pytest
from test_snapshot_ring_answer_key import _book, _key, _row

from react_frontend import market_history
from react_frontend.coverage_engine import snapshot_store as ss


def test_snapshot_revision_changes_for_each_input() -> None:
    key = _key()
    other = type(key)(
        "b",
        None,
        2,
        1,
        "b",
        (),
        "b",
        "b",
        "b",
        market_history_state=(True, 1, "b", "b"),
        market_book_version=1,
        credit_bands_revision="b",
        release_primary_deals=True,
    )
    for field, value in vars(other).items():
        assert _key(**{field: value}).revision_id() != key.revision_id()


def test_snapshot_copies_expiry_and_purge_floor() -> None:
    clock = Mock(return_value=0.0)
    stored = [0]  # the committed revision a purge raises before its hook runs
    ring = ss.SnapshotRing(ttl_seconds=10, clock=clock, history_revision_fn=lambda: stored[0])
    payload: dict[str, list[int]] = {"rows": [1]}
    older = ring.get_or_build(_key(), lambda: payload)
    clock.return_value = 1.0
    newer = ring.get_or_build(_key(library_revision="new"), dict)
    payload["rows"].append(2)
    older.payload["rows"].append(3)
    assert ring.get(older.revision).payload == {"rows": [1]}
    ring.put_response(older.revision, "a", "query", {}, payload)
    payload["rows"].append(4)
    cached = ring.get_response(older.revision, "a", "query", {})
    assert cached is not None
    cached["rows"].clear()
    assert ring.get_response(older.revision, "a", "query", {}) == {"rows": [1, 2]}
    assert ring.latest_revision() == newer.revision
    clock.return_value = 10.0
    with pytest.raises(ss.SnapshotExpired) as expired:
        ring.get(older.revision)
    assert expired.value.current_revision == newer.revision
    stored[0] = 1
    ring.on_market_history_purged(1)
    with pytest.raises(ss.SnapshotExpired):
        ring.get_or_build(_key(), lambda: pytest.fail("pre-purge builder ran"))
    assert not ring.latest_revision()


def test_canonical_bloomberg_reassignment_is_withheld() -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        market_history.ensure_history_schema(db)
        for day, rank in ((1, "1L"), (5, "2L")):
            as_of = date(2026, 12, day)
            row = _row(2, "Beta", bbg="BL1111111", ranking=rank, quote=str(as_of))
            assert market_history.record_snapshot(db, _book(as_of, (row,)))
            series = market_history.instrument_series(db, measure="Mid 3Y DM")
            assert set(series) == ({"bbg:BL1111111"} if day == 1 else set())
