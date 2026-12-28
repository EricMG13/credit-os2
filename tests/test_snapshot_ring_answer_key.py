"""Independent frozen answer key for PR 2C-1b: Snapshot Ring & Instrument History Series."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow import rv_book
from deploy_workflow.rv_book import RvBookRead, RvRow, RvValue, TabRead
from react_frontend import market, market_history
from react_frontend.coverage_engine import snapshot_store as ss


def _key(**over: Any) -> ss.SnapshotKey:
    base: dict[str, Any] = {
        "library_revision": "lib-1",
        "market_read_at": "2026-12-05T10:00:00+00:00",
        "market_catalog_version": 1,
        "market_history_revision": 0,
        "standing_store_revision": "std-1",
        "run_portfolio_revisions": (("run-a", "1"),),
        "signal_store_revision": "sig-1",
        "utc_hour": "2026-12-05T10",
        "caller_watchlist_revision": "wl-1",
    }
    return ss.SnapshotKey(**(base | over))


def _book(as_of: date, rows: tuple[RvRow, ...]) -> RvBookRead:
    now = datetime(as_of.year, as_of.month, as_of.day, 10, 0, tzinfo=UTC)
    hdrs = {c: c for c in (*rows[0].values.keys(),)}
    tab = TabRead("Universe", "read", rows, hdrs, False, now, (), (), (), rv_book.TAB_KIND_UNIVERSE)
    return RvBookRead(now, (tab,), rv_book.SCHEMA_TWO_TAB_V2, as_of, "workbook_cell")


def _row(line: int, borrower: str, **f: str) -> RvRow:
    vals = {
        "Borrower Name": RvValue(borrower),
        "Currency": RvValue("USD"),
        "Ranking": RvValue(f.get("ranking", "1L")),
        "FIGI": RvValue(f.get("figi") or None),
        "Bloomberg": RvValue(f.get("bbg") or None),
        "Mid 3Y DM": RvValue(Decimal(f.get("dm", "420"))),
        "Quote Date": RvValue(f.get("quote", "2026-12-05")),
    }
    return RvRow("Universe", line, vals)


def test_r6d_snapshot_ring_lru_ttl_purge_and_cache_isolation(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    desk = market.Desk(root)
    now_box = [1000.0]
    ring = ss.SnapshotRing(
        8, 900.0, clock=lambda: now_box[0], history_revision_fn=desk.history_revision
    )
    desk.register_on_purge(ring.on_market_history_purged)
    try:
        revs = [
            ring.get_or_build(_key(library_revision=f"lib-{i}"), lambda v=i: {"i": v}).revision
            for i in range(9)
        ]
        with pytest.raises(ss.SnapshotExpired) as ev:
            ring.get(revs[0])
        assert ev.value.current_revision == revs[-1]
        ring.put_response(revs[-1], "acct:1", "/query", {"a": 1, "b": 2}, {"rows": [1]})
        assert ring.get_response(revs[-1], "acct:1", "/query", {"b": 2, "a": 1}) == {"rows": [1]}
        assert ring.get_response(revs[-1], "acct:2", "/query", {"a": 1, "b": 2}) is None
        assert ring.get_response(revs[-1], "acct:1", "/series", {"a": 1, "b": 2}) is None
        desk.set_retain_history(True)
        assert desk.purge_history() == 1
        with pytest.raises(ss.SnapshotExpired):
            ring.get(revs[-1])
        assert ring.get_response(revs[-1], "acct:1", "/query", {"a": 1, "b": 2}) is None
        fresh = ring.get_or_build(_key(market_history_revision=1), lambda: {"v": 1})
        assert ring.get(fresh.revision).payload == {"v": 1}
        now_box[0] += 900.0
        with pytest.raises(ss.SnapshotExpired):
            ring.get(fresh.revision)
    finally:
        desk.close()


def test_instrument_series_durable_no_lookahead_and_bbg_reassign(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    desk = market.Desk(root)
    try:
        assert desk.query_history(market_history.history_status) is None
        assert not (root / "_engine" / "market.sqlite").exists()
        desk.set_retain_history(True)
        b1 = _book(
            date(2026, 12, 1),
            (
                _row(2, "Alpha", figi="BBG000BLNNH6", dm="400", quote="2026-12-01"),
                _row(3, "Beta", bbg="BL1111111", dm="350", quote="2026-12-01", ranking="1L"),
                _row(4, "Future", figi="BBG000C12345", dm="500", quote="2026-12-03"),
            ),
        )
        b2 = _book(
            date(2026, 12, 5),
            (
                _row(2, "Alpha", figi="BBG000BLNNH6", dm="425", quote="2026-12-05"),
                _row(3, "Beta", bbg="BL1111111", dm="390", quote="2026-12-05", ranking="2L"),
            ),
        )
        with sqlite3.connect(root / "_engine" / "market.sqlite") as db:
            assert market_history.record_snapshot(db, b1) and market_history.record_snapshot(db, b2)
        series = desk.query_history(
            lambda db: market_history.instrument_series(db, measure="Mid 3Y DM")
        )
        assert series is not None
        assert [p.value for p in series["figi:BBG000BLNNH6"]] == [Decimal(400), Decimal(425)]
        assert "figi:BBG000C12345" not in series and "bbg:BL1111111" not in series
    finally:
        desk.close()
