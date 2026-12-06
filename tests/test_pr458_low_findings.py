"""PR 458 low findings: pin side table and epoch, purge secure-delete, ring floor."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow import rv_book
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.rv_book import RvBookRead, RvRow, RvValue, TabRead
from react_frontend import market
from react_frontend.coverage_engine import signal_projection as sp
from react_frontend.coverage_engine import snapshot_store as ss

MAIN_STATE_COLUMNS = (
    "id", "revision", "read_requested", "openfigi", "book_path", "book_read_at",
    "catalog_version", "book_version", "attempt_seq", "book_seq", "check_started",
    "check_seen", "schema_version", "workbook_as_of_date", "date_source", "book_notices_json",
    "pinned_signal_generation",
)  # fmt: skip
# Main's own pin-generation read (main's react_frontend/market.py `_PINS_GENERATION_SQL`).
MAIN_PINS_GENERATION_SQL = """SELECT MAX(pinned_signal_generation,
    (SELECT COALESCE(MAX(generation), 0) FROM pinned_signal_identities))
    FROM state WHERE id = 1"""


def _row(line: int, borrower: str, dm: str, *, figi: str) -> RvRow:
    vals = {
        "Borrower Name": RvValue(borrower),
        "Company": RvValue(borrower),
        "Currency": RvValue("USD"),
        "Loan Type": RvValue("TLB"),
        "Ranking": RvValue("1L"),
        "Maturity": RvValue(date(2030, 6, 15)),
        "Mid 3Y DM": RvValue(Decimal(dm)),
        "FIGI": RvValue(figi),
    }
    return RvRow("Universe", line, vals)


def _book(as_of: date, read_at: datetime, rows: tuple[RvRow, ...]) -> RvBookRead:
    tab = TabRead("Universe", "ok", rows, {}, False, read_at, (), (), (), rv_book.TAB_KIND_UNIVERSE)
    return RvBookRead(read_at, (tab,), rv_book.SCHEMA_TWO_TAB_V2, as_of, "header")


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


def _store(root: Path) -> Path:
    return root / "_engine" / "market.sqlite"


def _pin_state(root: Path) -> tuple[int, str]:
    with closing(sqlite3.connect(_store(root))) as db:
        row = db.execute("SELECT generation, epoch FROM pinned_signal_state").fetchone()
    return int(row[0]), str(row[1])


def _pins(root: Path) -> tuple[MarketIssuer, ...]:
    return market.Desk(root).pinned_signal_identities()


def test_projection_reset_epoch_replaces_pins_but_same_epoch_lower_generation_refused(
    tmp_path: Path,
) -> None:
    desk = market.Desk(tmp_path)
    old = (MarketIssuer("k1", "Old"),)
    desk.update_pinned_signal_identities(old, generation=50, epoch="A")
    desk.update_pinned_signal_identities((MarketIssuer("k2", "Same"),), generation=3, epoch="A")
    assert _pins(tmp_path) == old
    desk.update_pinned_signal_identities((), generation=1, epoch="B")
    assert _pins(tmp_path) == ()
    assert _pin_state(tmp_path) == (1, "B")
    assert desk.pinned_signal_identities() == ()


def test_publisher_lost_file_starts_a_new_epoch(tmp_path: Path) -> None:
    pub = sp.SignalProjectionPublisher(tmp_path)
    assert pub.publish_candidate(pub.next_generation(), {})
    first = sp._load_projection(pub._path)
    assert first is not None and first.epoch
    assert pub.publish_candidate(pub.next_generation(), {})
    second = sp._load_projection(pub._path)
    assert second is not None and second.epoch == first.epoch
    pub._path.unlink()
    pub2 = sp.SignalProjectionPublisher(tmp_path)
    assert pub2.publish_candidate(pub2.next_generation(), {})
    third = sp._load_projection(pub2._path)
    assert third is not None and third.epoch and third.epoch != first.epoch


def _proj(generation: int, epoch: str) -> sp.SignalProjection:
    return sp.SignalProjection(generation, "t", {}, (), 0, epoch)


def test_reader_replaces_last_good_on_epoch_change() -> None:
    reader = sp.SignalProjectionReader()
    try:
        served = [_proj(50, "A"), _proj(1, "B")]
        load: Any = lambda _p: served.pop(0)
        path = Path("unused")
        assert reader.read(path, reader_fn=load).projection == _proj(50, "A")
        assert reader.read(path, reader_fn=load).projection == _proj(1, "B")
        served.append(_proj(0, "B"))
        assert reader.read(path, reader_fn=load).projection == _proj(1, "B")
    finally:
        reader.close()


def test_store_written_by_main_after_a_rollback_is_migrated_back(tmp_path: Path) -> None:
    market.Desk(tmp_path).update_pinned_signal_identities((), generation=1)
    with closing(sqlite3.connect(_store(tmp_path))) as db:
        db.execute("DROP TABLE pinned_signal_state")
        db.execute("UPDATE state SET pinned_signal_generation = 7")
        db.commit()
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
    market.Desk(tmp_path).update_pinned_signal_identities((), generation=None)
    with closing(sqlite3.connect(_store(tmp_path))) as db:
        columns = tuple(r[1] for r in db.execute("PRAGMA table_info(state)"))
    assert columns == MAIN_STATE_COLUMNS
    assert _pin_state(tmp_path)[0] == 7
    assert market._shape_current(sqlite3.connect(_store(tmp_path)))


def test_other_extra_state_column_is_still_refused(tmp_path: Path) -> None:
    market.Desk(tmp_path).update_pinned_signal_identities((), generation=1)
    with closing(sqlite3.connect(_store(tmp_path))) as db:
        db.execute("ALTER TABLE state ADD COLUMN surprise INTEGER")
        db.commit()
    with pytest.raises(sqlite3.DatabaseError):
        market.Desk(tmp_path).update_pinned_signal_identities((), generation=2)


def test_purge_leaves_no_history_bytes_in_the_store_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = "ZEBRAFOXTROT-HISTORY-ONLY"
    day = [date(2026, 9, 30)]

    def read(_p: object, *, read_at: datetime | None = None) -> Any:
        name = marker if day[0] < date(2026, 12, 1) else "Alpha"
        stamp = datetime(day[0].year, day[0].month, day[0].day, 12, tzinfo=UTC)
        return _book(day[0], stamp, (_row(3, name, "320", figi="BBG000ALPHA1"),))

    monkeypatch.setattr(rv_book, "read_rv_book", read)
    tick = [datetime(2026, 9, 30, 12, tzinfo=UTC)]
    xlsx = tmp_path / "rv.xlsx"
    xlsx.write_bytes(b"placeholder")
    desk = market.Desk(tmp_path, clock=lambda: tick[0])
    desk.configure(market.Options(path=str(xlsx), interval_minutes=15, enabled=True))
    desk.refresh_due()
    desk.set_retain_history(True)
    for when in (datetime(2026, 10, 1, 12, tzinfo=UTC), datetime(2026, 12, 5, 12, tzinfo=UTC)):
        tick[0], day[0] = when, when.date()
        desk.refresh_due()
    assert marker.encode() in _store(tmp_path).read_bytes()
    desk.purge_history()
    for path in _store(tmp_path).parent.glob("market.sqlite*"):
        assert marker.encode() not in path.read_bytes(), path.name
    book = desk.snapshot().book
    assert book is not None and len(book.rows()) == 1


def test_purge_compacts_outside_the_desk_lock_after_the_hooks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _history_desk(tmp_path, monkeypatch)
    events: list[str] = []
    desk.register_on_purge(lambda _rev: events.append("hook"))
    real_connect = sqlite3.connect

    def traced(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        db = real_connect(*args, **kwargs)

        def trace(statement: str) -> None:
            if statement.strip().upper().startswith("VACUUM"):
                events.append("vacuum-locked" if desk._lock.locked() else "vacuum")

        db.set_trace_callback(trace)
        return db

    monkeypatch.setattr(market.sqlite3, "connect", traced)
    desk.purge_history()
    assert events == ["hook", "vacuum"]


def test_ring_recovers_when_the_store_goes_backwards() -> None:
    revision = [5]
    ring = ss.SnapshotRing(history_revision_fn=lambda: revision[0])
    ring.on_market_history_purged(5)
    revision[0] = 2
    key = _key(market_history_revision=2)
    built: list[int] = []
    first = ring.get_or_build(key, lambda: built.append(1) or {"v": 1})
    again = ring.get_or_build(key, lambda: built.append(2) or {"v": 2})
    assert first.payload == again.payload == {"v": 1} and built == [1]


def _epoch(n: int) -> str:
    return f"{n:020d}-{'0' * 31}{n % 10}"


def test_desk_refuses_a_stale_projection_of_an_older_epoch(tmp_path: Path) -> None:
    desk = market.Desk(tmp_path)
    old, new = (MarketIssuer("k-old", "Old"),), (MarketIssuer("k-new", "New"),)
    desk.update_pinned_signal_identities(old, generation=50, epoch=_epoch(1))
    desk.update_pinned_signal_identities(new, generation=1, epoch=_epoch(2))
    assert _pin_state(tmp_path) == (1, _epoch(2))
    desk.update_pinned_signal_identities(old, generation=50, epoch=_epoch(1))
    assert _pin_state(tmp_path) == (1, _epoch(2))
    assert desk.pinned_signal_identities() == new
    assert _pins(tmp_path) == new


def test_desk_still_resets_on_a_legacy_or_unordered_epoch(tmp_path: Path) -> None:
    desk = market.Desk(tmp_path)
    desk.update_pinned_signal_identities((MarketIssuer("k1", "One"),), generation=5, epoch=None)
    desk.update_pinned_signal_identities((), generation=1, epoch=_epoch(3))
    assert _pin_state(tmp_path) == (1, _epoch(3))


def test_publisher_epochs_are_ordered_by_a_publish_stamp(tmp_path: Path) -> None:
    pub = sp.SignalProjectionPublisher(tmp_path)
    assert pub.publish_candidate(pub.next_generation(), {})
    first = sp._load_projection(pub._path)
    pub._path.unlink()
    pub2 = sp.SignalProjectionPublisher(tmp_path)
    assert pub2.publish_candidate(pub2.next_generation(), {})
    second = sp._load_projection(pub2._path)
    assert first is not None and second is not None
    assert market.epoch_is_newer(second.epoch, first.epoch)
    assert not market.epoch_is_newer(first.epoch, second.epoch)


def test_reader_keeps_the_newer_read_when_an_older_read_finishes_late() -> None:
    import threading

    reader = sp.SignalProjectionReader()
    try:
        old, new = _proj(50, _epoch(1)), _proj(1, _epoch(2))
        assert reader.read(Path("unused"), reader_fn=lambda _p: old).projection == old
        new_done, started = threading.Event(), threading.Event()
        out: dict[str, Any] = {}

        def late_old(_p: Path) -> sp.SignalProjection:
            started.set()
            new_done.wait(2.0)
            return old

        def slow() -> None:
            out["a"] = reader.read(Path("unused"), reader_fn=late_old, deadline_s=1.0)

        t = threading.Thread(target=slow)
        t.start()
        assert started.wait(2.0)
        assert reader.read(Path("unused"), reader_fn=lambda _p: new).projection == new
        new_done.set()
        t.join()
        assert out["a"].projection == new
        assert reader.read(Path("unused"), reader_fn=lambda _p: None).projection == new
    finally:
        reader.close()


def _history_desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> market.Desk:
    day = [date(2026, 9, 30)]

    def read(_p: object, *, read_at: datetime | None = None) -> Any:
        stamp = datetime(day[0].year, day[0].month, day[0].day, 12, tzinfo=UTC)
        return _book(day[0], stamp, (_row(3, "Alpha", "320", figi="BBG000ALPHA1"),))

    monkeypatch.setattr(rv_book, "read_rv_book", read)
    tick = [datetime(2026, 9, 30, 12, tzinfo=UTC)]
    xlsx = tmp_path / "rv.xlsx"
    xlsx.write_bytes(b"placeholder")
    desk = market.Desk(tmp_path, clock=lambda: tick[0])
    desk.configure(market.Options(path=str(xlsx), interval_minutes=15, enabled=True))
    desk.refresh_due()
    desk.set_retain_history(True)
    for when in (datetime(2026, 10, 1, 12, tzinfo=UTC), datetime(2026, 12, 5, 12, tzinfo=UTC)):
        tick[0], day[0] = when, when.date()
        desk.refresh_due()
    return desk


class _VacuumFails(sqlite3.Connection):
    def execute(self, sql: str, *args: Any) -> Any:
        if sql.strip().upper().startswith("VACUUM"):
            raise sqlite3.OperationalError("disk I/O error")
        return super().execute(sql, *args)


def test_committed_purge_reports_success_when_compaction_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    desk = _history_desk(tmp_path, monkeypatch)
    hooks: list[int] = []
    desk.register_on_purge(hooks.append)
    real = sqlite3.connect
    monkeypatch.setattr(
        market.sqlite3, "connect", lambda *a, **k: real(*a, **k, factory=_VacuumFails)
    )
    with caplog.at_level("WARNING"):
        revision = desk.purge_history()
    assert hooks == [revision]
    warned = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert any("compaction" in m and "disk I/O error" in m for m in warned)
    status = desk.admin_status()
    assert status["compactionPending"] is True
    monkeypatch.setattr(market.sqlite3, "connect", real)
    desk.set_retain_history(True)
    assert "compactionPending" in desk.admin_status()
    desk.purge_history()
    assert "compactionPending" not in desk.admin_status()


def test_purge_that_removed_no_rows_does_not_vacuum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = market.Desk(tmp_path)
    desk.set_retain_history(True)
    statements: list[str] = []
    real = sqlite3.connect

    def traced(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        db = real(*args, **kwargs)
        db.set_trace_callback(statements.append)
        return db

    monkeypatch.setattr(market.sqlite3, "connect", traced)
    desk.purge_history()
    assert not [s for s in statements if s.strip().upper().startswith("VACUUM")]


def test_main_reads_the_pin_generation_from_a_migrated_store(tmp_path: Path) -> None:
    desk = market.Desk(tmp_path)
    desk.update_pinned_signal_identities((MarketIssuer("k1", "One"),), generation=7, epoch="A")
    desk.update_pinned_signal_identities((), generation=9, epoch="A")
    with closing(sqlite3.connect(_store(tmp_path))) as db:
        assert db.execute(MAIN_PINS_GENERATION_SQL).fetchone()[0] == 9
        columns = tuple(r[1] for r in db.execute("PRAGMA table_info(state)"))
    assert columns == MAIN_STATE_COLUMNS


def test_main_advanced_generation_survives_the_return_to_this_store(tmp_path: Path) -> None:
    desk = market.Desk(tmp_path)
    desk.update_pinned_signal_identities((), generation=4, epoch="A")
    with closing(sqlite3.connect(_store(tmp_path))) as db:
        db.execute("UPDATE state SET pinned_signal_generation = 12 WHERE id = 1")
        db.commit()
    again = market.Desk(tmp_path)
    again.update_pinned_signal_identities((MarketIssuer("k1", "Old"),), generation=11, epoch="A")
    assert _pins(tmp_path) == ()


def test_default_ring_ignores_the_backwards_store_reset() -> None:
    ring = ss.SnapshotRing()
    ring.on_market_history_purged(5)
    key = _key(market_history_revision=5)
    built: list[int] = []
    ring.get_or_build(key, lambda: built.append(1) or {"v": 1})
    assert ring._purged_revision == 5
    ring.get_or_build(key, lambda: built.append(2) or {"v": 2})
    assert built == [1]
