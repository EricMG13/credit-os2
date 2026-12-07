"""Own tests for the RV desk's store, migration, decoding and paths (S4 Phase B, T5a1).

What `test_rv_desk_answer_key.py` (K5a1) does not cover. Expected values are written here from the
plan's rules, not read from production output. Threads wait on events with timeouts of at most
5 seconds.
"""

from __future__ import annotations

import errno
import json
import os
import shutil
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import build_rv_book

START = datetime(2026, 12, 1, 10, tzinfo=UTC)
LINKS_REFUSED = "Market file paths cannot use links."


def _clock() -> datetime:
    return START


class Clock:
    def __init__(self, now: datetime = START) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def _desk(root: Path, clock: Any = _clock) -> Any:
    from react_frontend.market import RvDesk

    return RvDesk(root, clock)


def _options(path: Path, enabled: bool = True) -> Any:
    from react_frontend.market import Options

    return Options(str(path), 60, enabled)


def _store(root: Path) -> Path:
    return root / "_engine" / "market.sqlite"


# --- The post-open link check, and the path-check order ----------------------------------------


def test_read_rv_book_refuses_a_file_with_a_second_hard_link(tmp_path: Path) -> None:
    # G-21: was read_market_file on a flat CSV; the flat reader is gone, the RV book's read is it.
    from deploy_workflow.market_file import MarketFileError
    from deploy_workflow.rv_book import read_rv_book

    book = build_rv_book(tmp_path / "desk.xlsx")
    os.link(book, tmp_path / "other-name.xlsx")
    with pytest.raises(MarketFileError) as refused:
        read_rv_book(book, read_at=datetime(2026, 12, 1, 10, tzinfo=UTC))
    assert str(refused.value) == LINKS_REFUSED
    assert str(tmp_path) not in str(refused.value)


def test_the_open_refuses_a_second_link_even_when_validation_is_skipped(tmp_path: Path) -> None:
    from deploy_workflow import market_file

    book = build_rv_book(tmp_path / "book.xlsx")
    os.link(book, tmp_path / "second.xlsx")
    with pytest.raises(market_file.MarketFileError) as refused:
        market_file._read_bytes(book)
    assert str(refused.value) == LINKS_REFUSED


def test_a_csv_is_refused_with_the_xlsx_text_before_any_other_check(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketFileError, validate_rv_book_path

    for value in (tmp_path / "missing.csv", "relative.CSV", tmp_path / "up" / ".." / "a.Csv"):
        with pytest.raises(MarketFileError) as refused:
            validate_rv_book_path(value)
        assert str(refused.value) == "Use an XLSX workbook as the RV book."


# --- The store ---------------------------------------------------------------------------------


def _read_once(root: Path, book: Path) -> Any:
    desk = _desk(root)
    desk.configure(_options(book))
    desk.refresh_due()
    return desk


def test_a_desk_creates_no_store_before_configure(tmp_path: Path) -> None:
    root = tmp_path / "root"
    desk = _desk(root)
    assert desk.snapshot().book is None
    assert desk.admin_status()["history"] == []
    assert dict(desk.bands())["leverage"] == (5.5, 7.0)
    desk.refresh_due()
    assert not _store(root).exists()
    assert desk.admin_status()["reader"] == "not started"


def test_an_explicit_admin_write_before_configure_creates_the_store_but_a_read_does_not(
    tmp_path: Path,
) -> None:
    # P-12 covers reads, polls and status only; an admin write (here the mapping) may create it.
    root = tmp_path / "root"
    desk = _desk(root)
    desk.snapshot()
    desk.admin_status()
    desk.refresh_due()
    assert not _store(root).exists()  # a read, a status and a poll create nothing

    desk.set_mapping([])  # the explicit write succeeds
    assert _store(root).exists()
    with sqlite3.connect(_store(root)) as db:
        assert db.execute("SELECT catalog_version FROM state").fetchone() == (1,)


def test_a_new_store_is_version_2_with_the_catalog_counter_at_zero(tmp_path: Path) -> None:
    root = tmp_path / "root"
    book = build_rv_book(tmp_path / "book.xlsx")
    desk = _desk(root)
    desk.configure(_options(book))
    with sqlite3.connect(_store(root)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        state = db.execute(
            "SELECT revision, read_requested, openfigi, book_path, book_read_at, catalog_version"
            " FROM state"
        ).fetchall()
    assert state == [(2, 1, 0, None, None, 0)]


def test_a_store_of_a_newer_version_is_a_database_error(tmp_path: Path) -> None:
    root = tmp_path / "root"
    _store(root).parent.mkdir(parents=True)
    with sqlite3.connect(_store(root)) as db:
        db.execute("PRAGMA user_version = 3")
    with pytest.raises(sqlite3.DatabaseError):
        _desk(root).snapshot()


def test_two_desks_opening_one_old_store_migrate_it_once(tmp_path: Path) -> None:
    root = tmp_path / "root"
    _store(root).parent.mkdir(parents=True)
    from react_frontend.market import DEFAULT_BANDS

    options = {
        "path": str(tmp_path / "old.csv"),
        "interval_minutes": 60,
        "enabled": False,
        "bands": {key: list(band) for key, band in DEFAULT_BANDS.items()},
    }
    with sqlite3.connect(_store(root)) as db:
        db.execute(
            "CREATE TABLE options (id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE reads (id INTEGER PRIMARY KEY, read_at TEXT NOT NULL, path TEXT NOT NULL,"
            " row_count INTEGER, error TEXT)"
        )
        db.execute("INSERT INTO options VALUES (1, ?)", (json.dumps(options),))
    start = threading.Barrier(2, timeout=5)
    failures: list[BaseException] = []

    def open_store() -> None:
        try:
            desk = _desk(root)
            start.wait()
            desk.snapshot()
        except BaseException as error:  # noqa: BLE001 (handed to the test thread)
            failures.append(error)

    threads = [threading.Thread(target=open_store, daemon=True) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert not any(thread.is_alive() for thread in threads)
    assert failures == []
    with sqlite3.connect(_store(root)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        assert db.execute("SELECT revision, read_requested FROM state").fetchall() == [(1, 1)]


# Each shape this store had at version 2, oldest first: the extra reads / state columns it carried
# and whether it had the name_inputs table (hand-built, independent of the production tables).
_OLD_SHAPES = {
    "first": ("", "", False),
    "book_version": ("", ", book_version INTEGER NOT NULL DEFAULT 0", False),
    "attempt_seq": (
        ", seq INTEGER NOT NULL DEFAULT 0",
        ", book_version INTEGER NOT NULL DEFAULT 0, attempt_seq INTEGER NOT NULL DEFAULT 0",
        False,
    ),
    "check_started": (
        ", seq INTEGER NOT NULL DEFAULT 0",
        (
            ", book_version INTEGER NOT NULL DEFAULT 0, attempt_seq INTEGER NOT NULL DEFAULT 0,"
            " book_seq INTEGER NOT NULL DEFAULT 0, check_started TEXT"
        ),
        True,
    ),
}
_TAB_COLUMNS = (
    "position INTEGER PRIMARY KEY, tab TEXT NOT NULL UNIQUE, result TEXT NOT NULL,"
    " kept INTEGER NOT NULL, rows_read_at TEXT, headers_json TEXT NOT NULL,"
    " rows_json TEXT NOT NULL, averages_json TEXT NOT NULL, index_json TEXT NOT NULL,"
    " notes_json TEXT NOT NULL"
)


def _old_store(root: Path, shape: str, *, seq: int = 7) -> None:
    """A version 2 store as an earlier commit left it, holding one read and a state row."""
    reads_more, state_more, inputs = _OLD_SHAPES[shape]
    _store(root).parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(_store(root)) as db:
        db.execute(
            "CREATE TABLE options (id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE reads (id INTEGER PRIMARY KEY, read_at TEXT NOT NULL, path TEXT NOT NULL,"
            f" row_count INTEGER, error TEXT{reads_more})"
        )
        db.execute(
            "CREATE TABLE state (id INTEGER PRIMARY KEY CHECK (id = 1), revision INTEGER NOT NULL,"
            " read_requested INTEGER NOT NULL, openfigi INTEGER NOT NULL DEFAULT 0,"
            " book_path TEXT, book_read_at TEXT, catalog_version INTEGER NOT NULL DEFAULT 0"
            f"{state_more})"
        )
        db.execute(f"CREATE TABLE tabs ({_TAB_COLUMNS})")
        db.execute(
            "CREATE TABLE mapping (position INTEGER PRIMARY KEY, tab TEXT NOT NULL,"
            " folded TEXT NOT NULL UNIQUE, l1 TEXT NOT NULL, l2 TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE aliases (position INTEGER PRIMARY KEY, name TEXT NOT NULL,"
            " borrower_name TEXT NOT NULL, name_key TEXT NOT NULL, borrower_key TEXT NOT NULL,"
            " UNIQUE (name_key, borrower_key))"
        )
        db.execute(
            "CREATE TABLE identifiers (issuer TEXT NOT NULL, tab TEXT NOT NULL,"
            " line INTEGER NOT NULL, bloomberg TEXT, figi TEXT, stored_at TEXT NOT NULL,"
            " PRIMARY KEY (issuer, tab, line))"
        )
        if inputs:
            db.execute(
                "CREATE TABLE name_inputs (issuer TEXT PRIMARY KEY, inputs_json TEXT NOT NULL)"
            )
        db.execute("CREATE TABLE figi_checks (figi TEXT PRIMARY KEY, result_json TEXT NOT NULL)")
        db.execute(
            "CREATE TABLE check_runs (id INTEGER PRIMARY KEY CHECK (id = 1),"
            " ran_at TEXT NOT NULL, book_read_at TEXT, failures_json TEXT NOT NULL)"
        )
        db.execute("INSERT INTO state (id, revision, read_requested) VALUES (1, 2, 0)")
        db.execute(
            "INSERT INTO reads (id, read_at, path, row_count, error) VALUES (1, ?, ?, 3, NULL)",
            (START.isoformat(), "/old/book.xlsx"),
        )
        if reads_more:
            db.execute("UPDATE reads SET seq = ?", (seq,))
        db.execute("PRAGMA user_version = 2")


def _columns(root: Path) -> dict[str, list[str]]:
    with sqlite3.connect(_store(root)) as db:
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {n: [c[1] for c in db.execute(f'PRAGMA table_info("{n}")')] for n in names}


@pytest.mark.parametrize("shape", list(_OLD_SHAPES))
def test_an_older_version_2_store_is_brought_up_to_shape_and_keeps_its_data(
    tmp_path: Path, shape: str
) -> None:
    from deploy_workflow.market_file import MarketIssuer

    root = tmp_path / "root"
    _old_store(root, shape)
    book = build_rv_book(tmp_path / "book.xlsx")
    desk = _desk(root)
    desk.configure(_options(book))
    desk.refresh_due()
    assert desk.snapshot().book is not None
    status = desk.admin_status((MarketIssuer("id:kestrel", "Kestrel Ridge Holdco"),))
    assert status["history"]
    _desk(tmp_path / "fresh").configure(_options(book))
    assert _columns(root) == _columns(tmp_path / "fresh")
    with sqlite3.connect(_store(root)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        first = db.execute("SELECT path, row_count, seq FROM reads WHERE id = 1").fetchone()
        assert first == ("/old/book.xlsx", 3, 7 if _OLD_SHAPES[shape][0] else 1)
        assert db.execute("SELECT COUNT(*) FROM reads").fetchone()[0] >= 2
        assert db.execute("SELECT issuer FROM name_inputs").fetchall() == [("id:kestrel",)]
        assert db.execute("SELECT check_started, check_seen FROM state").fetchone() == (None, None)


@pytest.mark.parametrize("shape", ["first", "book_version"])
def test_the_repair_starts_the_attempt_sequence_after_the_stored_reads(
    tmp_path: Path, shape: str
) -> None:
    root = tmp_path / "root"
    _old_store(root, shape)
    _desk(root).snapshot()
    with sqlite3.connect(_store(root)) as db:
        state = db.execute("SELECT attempt_seq, book_seq, book_version FROM state").fetchone()
        assert state == (1, 0, 0)
        assert db.execute("SELECT seq FROM reads WHERE id = 1").fetchone() == (1,)


def test_an_up_to_date_store_is_opened_without_a_write_lock(tmp_path: Path) -> None:
    from react_frontend.market import _migrate

    root = tmp_path / "root"
    _desk(root).configure(_options(build_rv_book(tmp_path / "book.xlsx")))
    holder = sqlite3.connect(_store(root), isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")  # another writer holds the lock
    try:
        reader = sqlite3.connect(_store(root), isolation_level=None, timeout=0.1)
        try:
            _migrate(reader)  # raises "database is locked" if it tries to write
        finally:
            reader.close()
    finally:
        holder.execute("ROLLBACK")
        holder.close()


def test_two_desks_opening_one_older_version_2_store_repair_it_once(tmp_path: Path) -> None:
    root = tmp_path / "root"
    _old_store(root, "first")
    start = threading.Barrier(4, timeout=5)
    failures: list[BaseException] = []

    def open_store() -> None:
        try:
            desk = _desk(root)
            start.wait()
            desk.snapshot()
        except BaseException as error:  # noqa: BLE001 (handed to the test thread)
            failures.append(error)

    threads = [threading.Thread(target=open_store, daemon=True) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert not any(thread.is_alive() for thread in threads)
    assert failures == []
    with sqlite3.connect(_store(root)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        assert db.execute("SELECT id, seq FROM reads").fetchall() == [(1, 1)]
        assert db.execute("SELECT attempt_seq FROM state").fetchone() == (1,)


def test_a_version_2_table_that_is_not_a_leading_run_of_its_columns_is_refused(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    _old_store(root, "first")
    with sqlite3.connect(_store(root)) as db:
        db.execute("ALTER TABLE state RENAME COLUMN catalog_version TO other_counter")
    with pytest.raises(sqlite3.DatabaseError, match="another shape"):
        _desk(root).snapshot()
    assert "other_counter" in _columns(root)["state"]
    assert "book_version" not in _columns(root)["state"]


# --- The stored book ---------------------------------------------------------------------------


def test_stored_blocks_come_back_with_their_headers_columns_and_rows(tmp_path: Path) -> None:
    from deploy_workflow.rv_book import read_rv_book

    book = build_rv_book(tmp_path / "book.xlsx")
    read = read_rv_book(book, read_at=START)
    desk = _read_once(tmp_path / "root", book)
    stored = desk.snapshot().book
    assert any(tab.sector_averages for tab in read.tabs)
    assert any(tab.index_statistics for tab in read.tabs)
    for tab in read.tabs:
        again = stored.tab(tab.tab)
        assert again.sector_averages == tab.sector_averages
        assert again.index_statistics == tab.index_statistics
        assert again.notes == tab.notes
        assert dict(again.headers) == dict(tab.headers)
    averages = [block for tab in stored.tabs for block in tab.sector_averages]
    assert averages[0].headers["Size"] == "Size ($Mn)"
    assert all(isinstance(block.rows, tuple) for block in averages)


def test_a_stored_book_that_cannot_be_decoded_is_a_database_error_for_the_reader_of_it(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    desk = _read_once(root, build_rv_book(tmp_path / "book.xlsx"))
    with sqlite3.connect(_store(root)) as db:
        db.execute("UPDATE tabs SET rows_json = '[1]' WHERE tab = 'software'")
    with pytest.raises(sqlite3.DatabaseError):
        desk.snapshot()
    with pytest.raises(sqlite3.DatabaseError):
        desk.admin_status()


def test_an_undecodable_stored_tab_chains_its_decode_error_as_the_cause(tmp_path: Path) -> None:
    # C-S4 / #318: a corrupt store is an outage with its cause chained, whichever value is damaged.
    root = tmp_path / "root"
    desk = _read_once(root, build_rv_book(tmp_path / "book.xlsx"))
    with sqlite3.connect(_store(root)) as db:
        db.execute("UPDATE tabs SET rows_json = '{' WHERE tab = 'software'")
        # a new book_version, so the warm cache does not skip the decode
        db.execute("UPDATE state SET book_version = book_version + 1 WHERE id = 1")
    with pytest.raises(sqlite3.DatabaseError) as raised:
        desk.snapshot()
    assert isinstance(raised.value.__cause__, json.JSONDecodeError)
    assert str(tmp_path) not in str(raised.value)
    assert "{" not in str(raised.value)


def test_a_read_over_an_undecodable_stored_book_commits_with_no_earlier_rows(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = tmp_path / "root"
    book = build_rv_book(tmp_path / "book.xlsx")
    desk = _read_once(root, book)
    with sqlite3.connect(_store(root)) as db:
        db.execute("UPDATE tabs SET rows_json = 'not json' WHERE tab = 'telecoms'")
        db.execute("UPDATE state SET read_requested = 1")
    caplog.set_level("WARNING", logger="react_frontend.market")
    desk.refresh_due()
    assert any("could not be decoded" in record.getMessage() for record in caplog.records)
    assert str(tmp_path) not in caplog.text
    status = desk.admin_status()
    assert status["last_error"] is None
    assert len(status["history"]) == 2
    assert desk.snapshot().book.tab("telecoms").kept is False
    assert len(desk.snapshot().book.tab("telecoms").rows) == 40


# --- configure -----------------------------------------------------------------------------------


def test_configure_checks_the_path_with_no_lock_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import market

    book = build_rv_book(tmp_path / "book.xlsx")
    desk = _desk(tmp_path / "root")
    held: list[bool] = []
    answered = threading.Event()
    original = market.validate_rv_book_path

    def checking(value: str | Path) -> Path:
        held.append(desk._lock.locked())
        thread = threading.Thread(target=lambda: (desk.admin_status(), answered.set()), daemon=True)
        thread.start()
        assert answered.wait(5), "the status waited for the path check"
        return original(value)

    monkeypatch.setattr(market, "validate_rv_book_path", checking)
    desk.configure(_options(book))
    assert held == [False]
    assert desk.admin_status()["options"]["path"] == str(book)


def test_configure_asks_again_when_another_save_lands_during_the_path_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import market

    root = tmp_path / "root"
    mine = build_rv_book(tmp_path / "mine.xlsx")
    theirs = build_rv_book(tmp_path / "theirs.xlsx")
    desk = _desk(root)
    other = _desk(root)
    original = market.validate_rv_book_path
    seen: list[str] = []

    def interrupted(value: str | Path) -> Path:
        first = not seen
        seen.append(str(value))
        if first:
            other.configure(_options(theirs, enabled=False))
        return original(value)

    monkeypatch.setattr(market, "validate_rv_book_path", interrupted)
    desk.configure(_options(mine))
    assert seen == [str(mine), str(theirs), str(mine)]
    assert desk.admin_status()["options"]["path"] == str(mine)
    with sqlite3.connect(_store(root)) as db:
        assert db.execute("SELECT revision FROM state").fetchone() == (3,)


def test_a_refused_path_leaves_the_stored_options_and_revision_alone(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketFileError

    root = tmp_path / "root"
    kept = build_rv_book(tmp_path / "kept.xlsx")
    desk = _desk(root)
    desk.configure(_options(kept, enabled=False))
    with pytest.raises(MarketFileError):
        desk.configure(_options(tmp_path / "missing.xlsx"))
    with sqlite3.connect(_store(root)) as db:
        assert db.execute("SELECT revision FROM state").fetchone() == (2,)
    assert desk.admin_status()["options"]["path"] == str(kept)


def test_changing_only_the_interval_neither_raises_the_revision_nor_requests_a_read(
    tmp_path: Path,
) -> None:
    from react_frontend.market import Options

    root = tmp_path / "root"
    book = build_rv_book(tmp_path / "book.xlsx")
    desk = _read_once(root, book)
    desk.configure(Options(str(book), 120, True))
    with sqlite3.connect(_store(root)) as db:
        assert db.execute("SELECT revision, read_requested FROM state").fetchone() == (2, 0)
    assert desk.admin_status()["options"]["interval_minutes"] == 120


# --- The read protocol ---------------------------------------------------------------------------


def test_a_superseded_read_logs_no_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from deploy_workflow import rv_book

    old = build_rv_book(tmp_path / "old.xlsx")
    new = build_rv_book(tmp_path / "new.xlsx")
    desk = _desk(tmp_path / "root")
    desk.configure(_options(old))
    original = rv_book.read_rv_book

    def switching(path: Any, *, read_at: datetime) -> Any:
        desk.configure(_options(new))
        return original(path, read_at=read_at)

    monkeypatch.setattr(rv_book, "read_rv_book", switching)
    caplog.set_level("INFO", logger="react_frontend.market")
    desk.refresh_due()
    assert "superseded" in caplog.text
    assert str(tmp_path) not in caplog.text


def test_the_in_flight_marker_is_cleared_when_the_commit_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = Clock()
    desk = _desk(tmp_path / "root", clock)
    desk.configure(_options(build_rv_book(tmp_path / "book.xlsx")))

    def broken(*args: object) -> None:
        raise sqlite3.OperationalError("disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(desk, "_commit_read", broken)
        with pytest.raises(sqlite3.OperationalError):
            desk.refresh_due()
    assert desk.admin_status()["in_flight_since"] is None
    clock.now += timedelta(minutes=60)
    desk.refresh_due()
    assert len(desk.admin_status()["history"]) == 1


def test_a_reader_error_is_logged_with_its_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from deploy_workflow import rv_book

    desk = _desk(tmp_path / "root")
    desk.configure(_options(build_rv_book(tmp_path / "book.xlsx")))

    def raising(path: Any, *, read_at: datetime) -> Any:
        raise TypeError("boom")

    monkeypatch.setattr(rv_book, "read_rv_book", raising)
    desk.refresh_due()
    assert desk.admin_status()["last_error"] == "RV book could not be read: TypeError."
    assert any(record.exc_info for record in caplog.records)


def test_values_with_a_token_and_a_date_survive_the_stored_form() -> None:
    from datetime import date

    from deploy_workflow.rv_book import RvValue
    from react_frontend.market import _decode_value, _encode_value

    for item in (
        RvValue("text"),
        RvValue(Decimal(0)),
        RvValue(Decimal("100.250")),
        RvValue(date(2027, 11, 7)),
        RvValue(None),
        RvValue(None, "#N/A N/A"),
        RvValue("kept", "token"),
    ):
        again = _decode_value(json.loads(json.dumps(_encode_value(item))))
        assert again == item
        assert type(again.value) is type(item.value)


def test_tab_stale_without_a_book_is_the_file_mark() -> None:
    from react_frontend.market import Snapshot, tab_stale

    assert tab_stale(Snapshot(None, False), "software") is False
    assert tab_stale(Snapshot(None, True), "software") is True


def test_tab_sector_is_public_and_gives_a_tabs_mapped_sector() -> None:
    from react_frontend.market import Snapshot, tab_sector

    snapshot = Snapshot(None, False, mapping={"telecoms": ("Communications", "Media")})
    assert tab_sector(snapshot, "telecoms") == {"l1": "Communications", "l2": "Media"}
    assert tab_sector(snapshot, "software") is None


# --- Corners of the store and the read protocol ------------------------------------------------

JUNK = b"these bytes are no workbook"


def _sql(root: Path, statement: str, *args: object) -> None:
    with sqlite3.connect(_store(root)) as db:
        db.execute(statement, args)


def _stored_state(root: Path) -> dict[str, Any]:
    with sqlite3.connect(_store(root)) as db:
        db.row_factory = sqlite3.Row
        return dict(db.execute("SELECT * FROM state").fetchone())


def _wait(seconds: float, until: Any) -> bool:
    gone = threading.Event()
    for _ in range(int(seconds / 0.02)):
        if until():
            return True
        gone.wait(0.02)
    return bool(until())


# 1. Anything stored that cannot be decoded is a DatabaseError (section 3.1)


def _bad_options(root: Path) -> None:
    _sql(root, "UPDATE options SET value = '{bad'")


def _no_state(root: Path) -> None:
    _sql(root, "DELETE FROM state")


def _huge_interval(root: Path) -> None:
    with sqlite3.connect(_store(root)) as db:
        value = json.loads(db.execute("SELECT value FROM options").fetchone()[0])
        value["interval_minutes"] = 10**15
        db.execute("UPDATE options SET value = ?", (json.dumps(value),))


def _deep_rows(root: Path) -> None:
    _sql(root, "UPDATE tabs SET rows_json = ?", "[" * 200_000 + "]" * 200_000)


def _stamp_garbage(root: Path) -> None:
    _sql(root, "UPDATE reads SET read_at = 'yesterday'")


@pytest.mark.parametrize(
    ("damage", "calls"),
    [
        (_bad_options, ("snapshot", "admin_status", "bands", "refresh_due")),
        (_no_state, ("snapshot", "admin_status", "refresh_due")),
        (_huge_interval, ("snapshot", "admin_status", "refresh_due")),
        (_deep_rows, ("snapshot", "admin_status")),
        (_stamp_garbage, ("refresh_due",)),
    ],
)
def test_a_stored_value_that_cannot_be_decoded_is_a_database_error(
    tmp_path: Path, damage: Any, calls: tuple[str, ...]
) -> None:
    root = tmp_path / "root"
    _read_once(root, build_rv_book(tmp_path / "book.xlsx"))
    damage(root)
    fresh = _desk(root)
    for name in calls:
        with pytest.raises(sqlite3.DatabaseError):
            getattr(fresh, name)()


def test_malformed_stored_options_are_a_database_error_chained_to_the_corrupt_store(
    tmp_path: Path,
) -> None:
    from react_frontend.market import MarketStoreCorrupt

    root = tmp_path / "root"
    _read_once(root, build_rv_book(tmp_path / "book.xlsx"))
    _bad_options(root)
    with pytest.raises(sqlite3.DatabaseError) as raised:
        _desk(root).snapshot()
    assert isinstance(raised.value.__cause__, MarketStoreCorrupt)


def test_the_worker_survives_a_store_it_cannot_decode(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = tmp_path / "root"
    _read_once(root, build_rv_book(tmp_path / "book.xlsx"))
    _bad_options(root)
    desk = _desk(root)
    desk.start()
    try:
        assert _wait(5, lambda: "could not update" in caplog.text)
        assert desk._worker.is_alive()
    finally:
        desk.close()


def test_a_stored_book_nested_too_deep_is_not_carried_forward_and_the_read_commits(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    clock = Clock()
    desk = _read_once(root, build_rv_book(tmp_path / "book.xlsx"))
    desk = _desk(root, clock)
    _deep_rows(root)
    clock.now += timedelta(minutes=60)
    desk.refresh_due()
    assert desk.admin_status()["last_error"] is None
    assert len(desk.snapshot().book.tab("software").rows) == 80


# 2. The decoded book is cached by its key; the lock is not held to decode or encode


def test_the_decoded_book_is_cached_until_a_commit_changes_it_and_never_across_desks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow.rv_book import read_rv_book
    from react_frontend import market

    root = tmp_path / "root"
    first = build_rv_book(tmp_path / "first.xlsx")
    second = build_rv_book(tmp_path / "second.xlsx", edits={"telecoms": {(0, "Bid"): 91.5}})
    desk = _read_once(root, first)
    other = _desk(root)
    tabs = len(read_rv_book(first, read_at=START).tabs)
    decoded: list[str] = []
    original = market._decode_tab

    def counting(row: Any) -> Any:
        decoded.append(row["tab"])
        return original(row)

    monkeypatch.setattr(market, "_decode_tab", counting)
    other.snapshot()
    count = len(decoded)
    assert count == tabs
    other.snapshot()
    other.admin_status()
    assert len(decoded) == count
    desk.configure(_options(second))
    desk.refresh_due()  # the same clock reading: only the store's own counter tells it apart
    again = other.snapshot()
    assert len(decoded) > count
    assert again.book.tab("telecoms").rows[0].values["Bid"].value == Decimal("91.5")


def test_the_lock_is_not_held_while_a_book_is_decoded_or_encoded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import market

    clock = Clock()
    book = build_rv_book(tmp_path / "book.xlsx")
    desk = _desk(tmp_path / "root", clock)
    desk.configure(_options(book))
    held: list[tuple[str, bool]] = []
    decode, encode = market._decode_tab, market._tab_values

    def decoding(row: Any) -> Any:
        held.append(("decode", desk._lock.locked()))
        return decode(row)

    def encoding(*args: Any) -> Any:
        held.append(("encode", desk._lock.locked()))
        return encode(*args)

    monkeypatch.setattr(market, "_decode_tab", decoding)
    monkeypatch.setattr(market, "_tab_values", encoding)
    desk.refresh_due()
    clock.now += timedelta(minutes=60)
    other = _desk(tmp_path / "root", clock)  # no cache: its previous book is decoded
    other.refresh_due()
    desk.snapshot()
    kinds = {kind for kind, _ in held}
    assert kinds == {"decode", "encode"}
    assert [kind for kind, locked in held if locked] == []


def test_status_and_snapshot_return_quickly_over_a_large_stored_book(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    from deploy_workflow import rv_book
    from deploy_workflow.rv_book import RvBookRead, RvRow, read_rv_book
    from react_frontend.market import _tab_values

    root = tmp_path / "root"
    book = build_rv_book(tmp_path / "book.xlsx")
    read = read_rv_book(book, read_at=START)
    software = read.tab("software")
    rows = tuple(
        RvRow("software", 2 + number, software.rows[number % 80].values) for number in range(3_200)
    )
    big = RvBookRead(
        START, tuple(replace(t, rows=rows) if t.tab == "software" else t for t in read.tabs)
    )
    desk = _desk(root)
    desk.configure(_options(book))
    with sqlite3.connect(_store(root)) as db:
        db.executemany(
            "INSERT INTO tabs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [_tab_values(place, tab) for place, tab in enumerate(big.tabs)],
        )
        db.execute(
            "UPDATE state SET book_path = ?, book_read_at = ?, book_version = 1",
            (str(book), START.isoformat()),
        )
    release = threading.Event()
    entered = threading.Event()
    original = rv_book.read_rv_book

    def blocked(path: Any, *, read_at: datetime) -> Any:
        entered.set()
        assert release.wait(5)
        return original(path, read_at=read_at)

    monkeypatch.setattr(rv_book, "read_rv_book", blocked)
    thread = threading.Thread(target=desk.refresh_due, daemon=True)
    thread.start()
    try:
        assert entered.wait(5)
        result: dict[str, Any] = {}
        asker = threading.Thread(
            target=lambda: result.update(status=desk.admin_status(), snapshot=desk.snapshot()),
            daemon=True,
        )
        asker.start()
        asker.join(2)
        assert not asker.is_alive()
        assert result["status"]["row_count"] == 3_200 + 187
        assert len(result["snapshot"].book.rows()) == 3_200 + 187
    finally:
        release.set()
        thread.join(5)


# 3. The status holds what is stored and no stand-in for what is not computed yet


def test_the_status_draws_the_stored_mapping_and_aliases_and_the_computed_sections(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    desk = _read_once(root, build_rv_book(tmp_path / "book.xlsx"))
    status = desk.admin_status()
    for computed in ("unmatched", "unmatched_borrowers", "sector_notes", "openfigi"):
        assert computed in status  # T5a2: computed from the store, never a stand-in
    assert status["mapping"] == []
    assert status["aliases"] == []
    _sql(
        root,
        "INSERT INTO mapping VALUES (1, 'telecoms', 'telecoms', 'Communications',"
        " 'Telecommunications')",
    )
    _sql(root, "INSERT INTO aliases VALUES (1, 'Northbridge', 'Kestrel', 'northbridge', 'kestrel')")
    status = desk.admin_status()
    assert status["mapping"] == [
        {"tab": "telecoms", "l1": "Communications", "l2": "Telecommunications"}
    ]
    assert status["aliases"] == [{"name": "Northbridge", "borrower_name": "Kestrel"}]
    telecoms = next(tab for tab in status["tabs"] if tab["tab"] == "telecoms")
    assert telecoms["sector"] == {"l1": "Communications", "l2": "Telecommunications"}


# 4. Two desks: an older read never replaces a newer stored book


def test_a_read_older_than_the_stored_book_is_recorded_and_changes_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from deploy_workflow import rv_book

    root = tmp_path / "root"
    book = build_rv_book(tmp_path / "book.xlsx")
    newer = build_rv_book(tmp_path / "newer.xlsx", edits={"telecoms": {(0, "Mid 3Y DM"): 999}})
    one, two = Clock(START + timedelta(minutes=61)), Clock(START + timedelta(minutes=62))
    first = _desk(root)
    first.configure(_options(book))
    first.refresh_due()
    slow, quick = _desk(root, one), _desk(root, two)
    started, release = threading.Event(), threading.Event()
    real = rv_book.read_rv_book

    def reader(path: Any, *, read_at: datetime) -> Any:
        found = real(path, read_at=read_at)
        if read_at == one.now:
            started.set()
            assert release.wait(5)
        return found

    monkeypatch.setattr(rv_book, "read_rv_book", reader)
    caplog.set_level("INFO", logger="react_frontend.market")
    thread = threading.Thread(target=slow.refresh_due, daemon=True)
    thread.start()
    try:
        assert started.wait(5)
        shutil.copy(newer, book)
        quick.refresh_due()
    finally:
        release.set()
        thread.join(5)
    snapshot = quick.snapshot()
    assert snapshot.read_at == two.now.isoformat()
    assert snapshot.book.tab("telecoms").rows[0].values["Mid 3Y DM"].value == Decimal(999)
    status = quick.admin_status()
    assert len(status["history"]) == 3
    assert status["last_error"] is None
    assert "older than the stored book" in caplog.text
    assert str(tmp_path) not in caplog.text


# 5. A clock set back: the book is both due and stale


def test_a_stored_time_later_than_the_clock_makes_the_book_due_and_stale(tmp_path: Path) -> None:
    clock = Clock()
    desk = _read_once(tmp_path / "root", build_rv_book(tmp_path / "book.xlsx"))
    desk = _desk(tmp_path / "root", clock)
    assert desk.snapshot().stale is False
    clock.now = START - timedelta(minutes=10)
    assert desk.snapshot().stale is True
    assert desk.admin_status()["stale"] is True
    desk.refresh_due()
    assert len(desk.admin_status()["history"]) == 2


# 6. A path that cannot be written as UTF-8


def test_a_path_with_a_lone_surrogate_is_refused_without_naming_it(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketFileError, validate_rv_book_path

    odd = tmp_path / "b\udc80ook.xlsx"  # a file name that is not UTF-8 (a surrogate escape)
    try:
        shutil.copyfile(build_rv_book(tmp_path / "plain.xlsx"), odd)
    except OSError as refused_name:
        if refused_name.errno != errno.EILSEQ:
            raise
        pytest.skip(
            "this filesystem refuses file names that are not UTF-8 (APFS); "
            "the refusal is checked on Linux CI"
        )
    assert odd.is_file()
    with pytest.raises(MarketFileError) as refused:
        validate_rv_book_path(odd)
    assert "ook" not in str(refused.value)
    desk = _desk(tmp_path / "root")
    with pytest.raises(MarketFileError):
        desk.configure(_options(odd))
    assert desk.admin_status()["options"]["path"] == ""


# 7. A commit that keeps failing waits for the interval


def test_a_failing_commit_is_logged_with_its_class_and_the_next_read_waits_an_interval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from deploy_workflow import rv_book

    clock = Clock()
    desk = _desk(tmp_path / "root", clock)
    desk.configure(_options(build_rv_book(tmp_path / "book.xlsx")))
    calls: list[int] = []
    original = rv_book.read_rv_book

    def counting(path: Any, *, read_at: datetime) -> Any:
        calls.append(1)
        return original(path, read_at=read_at)

    def broken(*args: object) -> None:
        raise sqlite3.OperationalError("disk is full")

    monkeypatch.setattr(rv_book, "read_rv_book", counting)
    monkeypatch.setattr(desk, "_commit_read", broken)
    with pytest.raises(sqlite3.OperationalError):
        desk.refresh_due()
    assert any(
        "OperationalError" in record.getMessage() and record.exc_info for record in caplog.records
    )
    clock.now += timedelta(minutes=59)
    desk.refresh_due()
    assert len(calls) == 1
    clock.now += timedelta(minutes=1)
    with pytest.raises(sqlite3.OperationalError):
        desk.refresh_due()
    assert len(calls) == 2
    monkeypatch.undo()
    clock.now += timedelta(minutes=60)
    desk.refresh_due()
    assert len(desk.admin_status()["history"]) == 1


# 8. A read in progress is shown


def test_the_status_shows_when_a_read_in_flight_began(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow import rv_book

    desk = _desk(tmp_path / "root")
    desk.configure(_options(build_rv_book(tmp_path / "book.xlsx")))
    assert desk.admin_status()["in_flight_since"] is None
    release, entered = threading.Event(), threading.Event()
    original = rv_book.read_rv_book

    def blocked(path: Any, *, read_at: datetime) -> Any:
        entered.set()
        assert release.wait(5)
        return original(path, read_at=read_at)

    monkeypatch.setattr(rv_book, "read_rv_book", blocked)
    thread = threading.Thread(target=desk.refresh_due, daemon=True)
    thread.start()
    try:
        assert entered.wait(5)
        assert desk.admin_status()["in_flight_since"] == START.isoformat()
    finally:
        release.set()
        thread.join(5)
    assert desk.admin_status()["in_flight_since"] is None


# 9. Migration refuses a table of another shape; the store may not be a link


def test_a_table_already_there_with_other_columns_stops_the_migration(tmp_path: Path) -> None:
    root = tmp_path / "root"
    _store(root).parent.mkdir(parents=True)
    with sqlite3.connect(_store(root)) as db:
        db.execute("CREATE TABLE tabs (position INTEGER, name TEXT)")
    with pytest.raises(sqlite3.DatabaseError):
        _desk(root).snapshot()
    with sqlite3.connect(_store(root)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (0,)
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name = 'state'").fetchone() is None


def test_a_linked_store_file_or_engine_directory_is_refused(tmp_path: Path) -> None:
    real = tmp_path / "elsewhere"
    real.mkdir()
    (tmp_path / "linked").mkdir()
    (tmp_path / "linked" / "_engine").symlink_to(real, target_is_directory=True)
    with pytest.raises(sqlite3.DatabaseError):
        _desk(tmp_path / "linked").configure(_options(build_rv_book(tmp_path / "a.xlsx")))
    assert list(real.iterdir()) == []
    (tmp_path / "second" / "_engine").mkdir(parents=True)
    target = tmp_path / "target.sqlite"
    target.write_bytes(b"")
    (tmp_path / "second" / "_engine" / "market.sqlite").symlink_to(target)
    with pytest.raises(sqlite3.DatabaseError):
        _desk(tmp_path / "second").snapshot()
    assert target.read_bytes() == b""


# 10. Strict decoding


@pytest.mark.parametrize(
    "item",
    [
        ["n", "sNaN"],
        ["n", "NaN"],
        ["n", "-Infinity"],
        ["n", "1E+999999999999999999"],
        ["n", "1" * 41],
        ["n", [0, [1], 999999999]],
        ["n", 1.1],
        ["s", {"a": 1}],
        ["s", 7],
        ["s", "a", 5],
        ["s", "a", "b", "c"],
        ["d", "2026-W48-1"],
        ["d", "20261201"],
        ["x", 5],
        ["x", "a", "b"],
        ["q", "a"],
        [],
        "n",
    ],
)
def test_a_stored_value_that_is_not_what_the_encoder_writes_is_refused(item: Any) -> None:
    from decimal import InvalidOperation

    from react_frontend.market import _decode_value

    with pytest.raises((ValueError, InvalidOperation)):
        _decode_value(item)


# 11. Mutants of the invariants


def test_reads_switched_off_during_a_read_discard_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow import rv_book

    book = build_rv_book(tmp_path / "book.xlsx")
    desk = _desk(tmp_path / "root")
    desk.configure(_options(book))
    original = rv_book.read_rv_book

    def switching_off(path: Any, *, read_at: datetime) -> Any:
        desk.configure(_options(book, enabled=False))
        return original(path, read_at=read_at)

    monkeypatch.setattr(rv_book, "read_rv_book", switching_off)
    desk.refresh_due()
    assert desk.admin_status()["history"] == []
    assert desk.snapshot().book is None


def _controls(statements: list[str]) -> list[str]:
    return [s for s in statements if s.startswith(("BEGIN", "COMMIT", "ROLLBACK"))]


def _traced(desk: Any, statements: list[str]) -> None:
    real = desk._connect

    def connect() -> sqlite3.Connection:
        db = real()
        db.set_trace_callback(statements.append)
        return db

    desk._connect = connect


def test_a_snapshot_reads_every_table_in_one_transaction(tmp_path: Path) -> None:
    desk = _read_once(tmp_path / "root", build_rv_book(tmp_path / "book.xlsx"))
    statements: list[str] = []
    _traced(desk, statements)
    desk.snapshot()
    assert _controls(statements) == ["BEGIN", "COMMIT"]
    statements.clear()
    desk.admin_status()
    assert _controls(statements) == ["BEGIN", "COMMIT"]


def test_a_read_writes_everything_in_one_immediate_transaction(tmp_path: Path) -> None:
    desk = _desk(tmp_path / "root")
    desk.configure(_options(build_rv_book(tmp_path / "book.xlsx")))
    statements: list[str] = []
    _traced(desk, statements)
    desk.refresh_due()
    # The attempt's start takes its sequence number under BEGIN IMMEDIATE (T5a2, L1), then the
    # previous book is read, then everything the read writes goes in one more IMMEDIATE one.
    assert _controls(statements) == [
        "BEGIN IMMEDIATE",
        "COMMIT",
        "BEGIN",
        "COMMIT",
        "BEGIN IMMEDIATE",
        "COMMIT",
    ]
    begin = len(statements) - 1 - statements[::-1].index("BEGIN IMMEDIATE")
    writes = [
        place
        for place, text in enumerate(statements)
        if text.startswith(("INSERT", "UPDATE", "DELETE"))
        and "attempt_seq" not in text
        and "store_compaction" not in text
    ]
    assert len(writes) >= 4
    assert all(begin < place for place in writes)


def test_a_failed_latest_attempt_marks_the_book_stale_before_its_interval_ends(
    tmp_path: Path,
) -> None:
    clock = Clock()
    root = tmp_path / "root"
    book = build_rv_book(tmp_path / "book.xlsx")
    desk = _read_once(root, book)
    desk = _desk(root, clock)
    book.write_bytes(JUNK)
    desk.configure(_options(book, enabled=False))
    desk.configure(_options(book))
    clock.now += timedelta(minutes=10)
    assert desk.snapshot().stale is False
    desk.refresh_due()
    assert desk.admin_status()["last_error"] == "RV book could not be parsed."
    assert desk.snapshot().stale is True


def test_a_read_superseded_by_settings_that_keep_the_path_is_asked_for_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow import rv_book

    book = build_rv_book(tmp_path / "book.xlsx")
    desk = _read_once(tmp_path / "root", book)
    desk.configure(_options(book, enabled=False))
    desk.configure(_options(book))  # enabling again asks for a read now
    original = rv_book.read_rv_book

    def toggling(path: Any, *, read_at: datetime) -> Any:
        desk.configure(_options(book, enabled=False))
        desk.configure(_options(book))
        return original(path, read_at=read_at)

    with monkeypatch.context() as patch:
        patch.setattr(rv_book, "read_rv_book", toggling)
        desk.refresh_due()
    assert len(desk.admin_status()["history"]) == 1
    desk.refresh_due()  # inside the interval: only the kept request makes it due
    assert len(desk.admin_status()["history"]) == 2


# --- Round 2: clock set back, commit order, the cache, strict structure ------------------------


def test_after_the_clock_is_set_back_a_book_is_stale_and_read_once_per_interval(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    book = build_rv_book(tmp_path / "book.xlsx")
    _read_once(root, book)
    clock = Clock(START - timedelta(minutes=10))
    desk = _desk(root, clock)
    assert desk.snapshot().stale is True
    desk.refresh_due()
    desk.refresh_due()
    # Fix round 1, item 4: the read that started last stores its book, whatever its stamp, so
    # the book stamped before the old one replaces it and is not stale.
    assert desk.snapshot().stale is False
    clock.now += timedelta(minutes=30)
    desk.refresh_due()
    assert len(desk.admin_status()["history"]) == 2
    clock.now += timedelta(minutes=40)  # an hour after the first stored attempt, now in the past
    desk.refresh_due()
    assert len(desk.admin_status()["history"]) == 3


def _two_desks(tmp_path: Path) -> tuple[Path, Any, Any, Clock, Clock, Path]:
    root = tmp_path / "root"
    book = build_rv_book(tmp_path / "book.xlsx")
    _read_once(root, book)
    slow_clock = Clock(START + timedelta(minutes=61))
    quick_clock = Clock(START + timedelta(minutes=65))
    return root, _desk(root, slow_clock), _desk(root, quick_clock), slow_clock, quick_clock, book


def _run_slow_then_quick(
    monkeypatch: pytest.MonkeyPatch, slow: Any, quick: Any, clocks: tuple[Clock, Clock], fail: str
) -> None:
    """`slow` reads first and commits last. `fail` names which of the two reads raises."""
    from deploy_workflow import rv_book

    held, go = threading.Event(), threading.Event()
    original = rv_book.read_rv_book

    def reader(path: Any, *, read_at: datetime) -> Any:
        if read_at != clocks[0].now:
            if fail == "quick":
                raise OSError("share gone")
            return original(path, read_at=read_at)
        found = original(path, read_at=read_at)
        held.set()
        assert go.wait(5)
        if fail == "slow":
            raise OSError("share gone")
        return found

    monkeypatch.setattr(rv_book, "read_rv_book", reader)
    thread = threading.Thread(target=slow.refresh_due, daemon=True)
    thread.start()
    try:
        assert held.wait(5)
        quick.refresh_due()
    finally:
        go.set()
        thread.join(5)


def test_an_older_failed_attempt_committed_last_is_not_the_latest_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, slow, quick, c_slow, c_quick, _ = _two_desks(tmp_path)
    _run_slow_then_quick(monkeypatch, slow, quick, (c_slow, c_quick), "slow")
    snapshot = quick.snapshot()
    status = quick.admin_status()
    assert snapshot.read_at == c_quick.now.isoformat()
    assert snapshot.stale is False
    assert status["last_error"] is None
    assert [entry["read_at"] for entry in status["history"]][:2] == [
        c_quick.now.isoformat(),
        c_slow.now.isoformat(),
    ]


def test_a_newer_failed_attempt_stays_the_latest_when_an_older_read_commits_after_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, slow, quick, c_slow, c_quick, _ = _two_desks(tmp_path)
    _run_slow_then_quick(monkeypatch, slow, quick, (c_slow, c_quick), "quick")
    snapshot = quick.snapshot()
    status = quick.admin_status()
    assert snapshot.stale is True
    assert status["last_error"] == "RV book could not be read: OSError."
    assert status["history"][0]["read_at"] == c_quick.now.isoformat()


# The commit's re-check of the stored book, and the retry loop


def _bump_book_version(root: Path, desk: Any, times: int) -> list[int]:
    """Make the stored book change under `desk` just before each of its first `times` commits."""
    calls: list[int] = []
    real = desk._commit_read

    def competing(*args: Any) -> bool:
        if len(calls) < times:
            _sql(root, "UPDATE state SET book_version = book_version + 1")
        calls.append(1)
        return real(*args)

    desk._commit_read = competing
    return calls


@pytest.mark.parametrize("competing", [1, 2])
def test_a_commit_that_finds_the_stored_book_changed_prepares_again_and_lands(
    tmp_path: Path, competing: int
) -> None:
    root = tmp_path / "root"
    clock = Clock()
    _read_once(root, build_rv_book(tmp_path / "book.xlsx"))
    desk = _desk(root, clock)
    calls = _bump_book_version(root, desk, competing)
    clock.now += timedelta(minutes=60)
    desk.refresh_due()
    assert len(calls) == competing + 1
    assert desk.snapshot().read_at == clock.now.isoformat()
    assert len(desk.admin_status()["history"]) == 2


def test_a_commit_that_keeps_finding_the_stored_book_changed_gives_up_and_says_so(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = tmp_path / "root"
    clock = Clock()
    _read_once(root, build_rv_book(tmp_path / "book.xlsx"))
    desk = _desk(root, clock)
    calls = _bump_book_version(root, desk, 99)
    clock.now += timedelta(minutes=60)
    caplog.set_level("WARNING", logger="react_frontend.market")
    desk.refresh_due()
    assert len(calls) == 3
    assert "kept changing" in caplog.text
    assert len(desk.admin_status()["history"]) == 1
    assert desk.snapshot().read_at == START.isoformat()
    assert desk.admin_status()["in_flight_since"] is None


def test_a_stale_merge_never_overwrites_rows_another_desk_stored_meanwhile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow import rv_book

    root = tmp_path / "root"
    book = build_rv_book(tmp_path / "book.xlsx")
    renamed = build_rv_book(tmp_path / "renamed.xlsx", rename={"software": {"Mid 3Y DM": "3Y DM"}})
    edited = build_rv_book(tmp_path / "edited.xlsx", edits={"software": {(0, "Bid"): 77}})
    _read_once(root, book)
    c_x, c_y = Clock(START + timedelta(minutes=62)), Clock(START + timedelta(minutes=61))
    desk_x, desk_y = _desk(root, c_x), _desk(root, c_y)
    original = rv_book.read_rv_book
    monkeypatch.setattr(
        rv_book,
        "read_rv_book",
        lambda path, *, read_at: original(
            edited if read_at == c_y.now else renamed, read_at=read_at
        ),
    )
    real = desk_x._commit_read
    ran: list[int] = []

    def after_y(*args: Any) -> bool:
        if not ran:
            ran.append(1)
            desk_y.refresh_due()  # commits between x's merge and x's commit
        return real(*args)

    desk_x._commit_read = after_y
    desk_x.refresh_due()
    software = desk_x.snapshot().book.tab("software")
    # Fix round 1, item 4: y started after x, so x's book (renamed header, rows kept) is not
    # stored at all; y's rows stand, as y read them.
    assert software.kept is False
    assert software.rows[0].values["Bid"].value == Decimal(77)


def test_every_rewrite_of_the_book_raises_book_version_and_that_alone_tells_desks_apart(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    book = build_rv_book(tmp_path / "book.xlsx")
    second = build_rv_book(tmp_path / "second.xlsx", edits={"telecoms": {(0, "Bid"): 91.5}})
    desk = _read_once(root, book)
    other = _desk(root)
    assert other.snapshot().book.tab("telecoms").rows[0].values["Bid"].value != Decimal("91.5")
    before = _stored_state(root)
    shutil.copyfile(second, book)  # same path, and the clock reading will be the same
    desk.configure(_options(book, enabled=False))
    desk.configure(_options(book))
    desk.refresh_due()
    after = _stored_state(root)
    assert (after["book_path"], after["book_read_at"]) == (
        before["book_path"],
        before["book_read_at"],
    )
    assert after["book_version"] == before["book_version"] + 1
    assert other.snapshot().book.tab("telecoms").rows[0].values["Bid"].value == Decimal("91.5")


def test_the_previous_book_is_never_taken_from_the_cache_of_another_file(tmp_path: Path) -> None:
    root = tmp_path / "root"
    clock = Clock()
    first = build_rv_book(tmp_path / "first.xlsx")
    renamed = build_rv_book(tmp_path / "renamed.xlsx", rename={"software": {"Mid 3Y DM": "3Y DM"}})
    desk = _desk(root, clock)
    desk.configure(_options(first))
    desk.refresh_due()
    assert len(desk.snapshot().book.tab("software").rows) == 80  # the cache holds the first file
    desk.configure(_options(renamed))
    clock.now += timedelta(minutes=1)
    desk.refresh_due()
    software = desk.snapshot().book.tab("software")
    assert (software.rows, software.kept) == ((), False)
    clock.now += timedelta(minutes=60)
    desk.refresh_due()  # a read of the same file again: its own book is the previous one
    assert desk.snapshot().book.tab("software").rows == ()


def test_a_failed_commit_is_forgotten_when_the_settings_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _desk(tmp_path / "root")
    desk.configure(_options(build_rv_book(tmp_path / "book.xlsx")))
    other = build_rv_book(tmp_path / "other.xlsx")

    def broken(*args: object) -> None:
        raise sqlite3.OperationalError("disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(desk, "_commit_read", broken)
        with pytest.raises(sqlite3.OperationalError):
            desk.refresh_due()
    desk.configure(_options(other))
    desk.refresh_due()  # no clock move: the new path is read at once
    assert len(desk.admin_status()["history"]) == 1


# Strict structure of stored fields


@pytest.mark.parametrize(
    "damage",
    [
        "UPDATE tabs SET tab = CAST(tab AS BLOB) WHERE position = 0",
        "UPDATE tabs SET result = CAST(result AS BLOB) WHERE position = 0",
        "UPDATE tabs SET rows_read_at = '2026-12-01T10:00:00' WHERE position = 0",
        (
            "UPDATE tabs SET rows_json = json_replace(rows_json, '$[0].line', 'x')"
            " WHERE tab = 'software'"
        ),
        "UPDATE tabs SET headers_json = json_set(headers_json, '$.\"Bid\"', json('[1, 2]'))",
        "UPDATE tabs SET notes_json = '[{\"a\": 1}]' WHERE position = 0",
        "UPDATE tabs SET kept = 'nope' WHERE position = 0",
        "UPDATE tabs SET kept = 2 WHERE position = 0",
        "UPDATE tabs SET rows_json = '{}' WHERE tab = 'software'",
        "UPDATE tabs SET averages_json = '[{\"line\": \"x\"}]' WHERE tab = 'software'",
    ],
)
def test_a_stored_structural_field_of_the_wrong_type_is_a_database_error_and_nothing_else(
    tmp_path: Path, damage: str
) -> None:
    root = tmp_path / "root"
    _read_once(root, build_rv_book(tmp_path / "book.xlsx"))
    _sql(root, damage)
    _sql(root, "UPDATE state SET book_version = book_version + 1")
    fresh = _desk(root)
    for name in ("snapshot", "admin_status"):
        with pytest.raises(sqlite3.DatabaseError):
            getattr(fresh, name)()


def test_an_absurd_interval_cannot_kill_the_worker_through_the_back_off_check(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    desk = _read_once(root, build_rv_book(tmp_path / "book.xlsx"))
    desk._failed = (_stored_state(root)["revision"], START)
    with sqlite3.connect(_store(root)) as db:
        value = json.loads(db.execute("SELECT value FROM options").fetchone()[0])
        value["interval_minutes"] = 10**12
        db.execute("UPDATE options SET value = ?", (json.dumps(value),))
        db.execute("UPDATE state SET read_requested = 1")
    with pytest.raises(sqlite3.DatabaseError):
        desk.refresh_due()


def test_concurrent_snapshots_of_one_book_decode_it_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow.rv_book import read_rv_book
    from react_frontend import market

    root = tmp_path / "root"
    book = build_rv_book(tmp_path / "book.xlsx")
    tabs = len(read_rv_book(book, read_at=START).tabs)
    _read_once(root, book)
    desk = _desk(root)
    loaded = threading.Semaphore(0)
    release = threading.Event()
    decoded: list[str] = []
    load, decode = market._load, market._decode_tab

    def loading(*args: Any, **kwargs: Any) -> Any:
        found = load(*args, **kwargs)
        loaded.release()
        return found

    def decoding(row: Any) -> Any:
        assert release.wait(5)
        decoded.append(row["tab"])
        return decode(row)

    monkeypatch.setattr(market, "_load", loading)
    monkeypatch.setattr(market, "_decode_tab", decoding)
    results: list[Any] = []
    threads = [
        threading.Thread(target=lambda: results.append(desk.snapshot()), daemon=True)
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for _ in range(4):
        assert loaded.acquire(timeout=5)
    release.set()
    for thread in threads:
        thread.join(5)
    assert len(results) == 4
    assert len(decoded) == tabs
    assert all(result.book == results[0].book for result in results)


# --- T5a2: the T5a1 round-2 re-reviews' test gaps (L4, M40, M57, M38/M39) -----------------------


def test_the_stored_list_check_rejects_a_string_and_a_list_with_a_non_text_item() -> None:
    from react_frontend.market import _texts

    assert _texts(["a", "b"]) == ("a", "b")
    for bad in ("ab", ("a", "b"), ["a", 1], {"a": "b"}, None):
        with pytest.raises(ValueError):
            _texts(bad)


@pytest.mark.parametrize("column", ["notes_json", "headers_json", "rows_json", "averages_json"])
def test_a_tab_column_of_the_wrong_json_type_is_a_database_error(
    tmp_path: Path, column: str
) -> None:
    root = tmp_path / "root"
    _read_once(root, build_rv_book(tmp_path / "book.xlsx"))
    wrong = {"notes_json": '"abc"', "headers_json": "[]", "rows_json": '"abc"'}
    _sql(root, f"UPDATE tabs SET {column} = ?", wrong.get(column, '"abc"'))
    for name in ("snapshot", "admin_status"):
        with pytest.raises(sqlite3.DatabaseError):
            getattr(_desk(root), name)()


@pytest.mark.parametrize("item", ["sx", ("s", "a"), {"s": "a"}, 5, None])
def test_a_stored_value_must_be_a_list(item: Any) -> None:
    from react_frontend.market import _decode_value

    with pytest.raises(ValueError):
        _decode_value(item)


def test_the_commit_reads_the_stored_state_through_the_decode_guard(tmp_path: Path) -> None:
    root = tmp_path / "root"
    desk = _read_once(root, build_rv_book(tmp_path / "book.xlsx"))
    _sql(root, "UPDATE state SET book_seq = 'x', read_requested = 1")
    with pytest.raises(sqlite3.DatabaseError):  # not a bare ValueError from fromisoformat
        desk.refresh_due()


def test_the_worker_loop_logs_the_error_class_and_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    desk = _desk(tmp_path / "root")
    seen = threading.Event()

    def failing() -> None:
        seen.set()
        raise sqlite3.OperationalError("disk is full")

    monkeypatch.setattr(desk, "refresh_due", failing)
    desk.start()
    try:
        assert seen.wait(5)
        assert _wait(5, lambda: "could not update" in caplog.text)
        assert "OperationalError" in caplog.text
        assert desk._worker.is_alive()
    finally:
        desk.close()


def _store_key(root: Path) -> tuple[object, ...]:
    state = _stored_state(root)
    return state["book_path"], state["book_read_at"], state["book_version"]


def test_a_previous_book_that_another_caller_cached_while_it_waited_is_not_decoded_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import market

    root = tmp_path / "root"
    book = build_rv_book(tmp_path / "book.xlsx")
    _read_once(root, book)
    desk = _desk(root)  # no cache of its own
    key = _store_key(root)
    sentinel = object()
    decoded: list[int] = []
    real = market._decode_book

    def counting(*args: Any) -> Any:
        decoded.append(1)
        return real(*args)

    monkeypatch.setattr(market, "_decode_book", counting)
    found: list[Any] = []
    desk._fill.acquire()  # another caller is filling the cache
    thread = threading.Thread(target=lambda: found.append(desk._previous(str(book))), daemon=True)
    thread.start()
    threading.Event().wait(0.3)  # the thread has fetched the rows and waits on `_fill`
    desk._cache = (key, sentinel)  # the other caller's fill lands
    desk._fill.release()
    thread.join(5)
    assert found == [(key, sentinel)]
    assert decoded == []


def test_a_snapshot_that_fills_the_cache_while_a_previous_book_waits_costs_one_decode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import market

    root = tmp_path / "root"
    book = build_rv_book(tmp_path / "book.xlsx")
    _read_once(root, book)
    desk = _desk(root)
    tabs = len(_desk(root).snapshot().book.tabs)
    decoded: list[str] = []
    real = market._decode_tab
    entered, release = threading.Event(), threading.Event()

    def decoding(row: Any) -> Any:
        decoded.append(row["tab"])
        entered.set()
        assert release.wait(5)
        return real(row)

    monkeypatch.setattr(market, "_decode_tab", decoding)
    snapshots: list[Any] = []
    previous: list[Any] = []
    first = threading.Thread(target=lambda: snapshots.append(desk.snapshot()), daemon=True)
    first.start()
    assert entered.wait(5)  # the snapshot holds `_fill` and is decoding
    second = threading.Thread(
        target=lambda: previous.append(desk._previous(str(book))), daemon=True
    )
    second.start()
    threading.Event().wait(0.3)  # `_previous` has fetched the rows and waits on `_fill`
    release.set()
    first.join(5)
    second.join(5)
    assert len(decoded) == tabs  # the book was decoded once, not twice
    assert previous[0][1] == snapshots[0].book


def test_the_lock_of_a_second_desk_is_free_while_it_decodes_the_previous_book(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import market

    clock = Clock()
    book = build_rv_book(tmp_path / "book.xlsx")
    desk = _desk(tmp_path / "root", clock)
    desk.configure(_options(book))
    desk.refresh_due()
    clock.now += timedelta(minutes=60)
    other = _desk(tmp_path / "root", clock)  # no cache: it decodes the stored book
    held: list[bool] = []
    real = market._decode_tab

    def decoding(row: Any) -> Any:
        held.append(other._lock.locked() or desk._lock.locked())
        return real(row)

    monkeypatch.setattr(market, "_decode_tab", decoding)
    other.refresh_due()
    assert held
    assert not any(held)


# --- Fix round 3 ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE options (id INTEGER, value TEXT NOT NULL)",
        (
            "CREATE TABLE state (id INTEGER PRIMARY KEY CHECK (id = 1), revision INTEGER NOT NULL,"
            " read_requested INTEGER NOT NULL, openfigi INTEGER NOT NULL DEFAULT 1)"
        ),
    ],
)
def test_a_table_with_the_right_columns_but_another_key_or_default_is_refused(
    tmp_path: Path, statement: str
) -> None:
    root = tmp_path / "root"
    _store(root).parent.mkdir(parents=True)
    with sqlite3.connect(_store(root)) as db:
        db.execute(statement)
    with pytest.raises(sqlite3.DatabaseError, match="another shape"):
        _desk(root).snapshot()


def test_legacy_peer_rows_are_excluded_from_admin_matching_openfigi_and_cutover_bindings(
    tmp_path: Path,
) -> None:
    from datetime import date

    from openpyxl import Workbook

    from deploy_workflow.market_file import MarketIssuer
    from react_frontend import coverage_market as cm
    from react_frontend.market import DEFAULT_BANDS

    def write_sheets(path: Path, sheets: list[tuple[str, list[list[Any]]]]) -> Path:
        wb = Workbook()
        wb.remove(wb.active)
        for title, rows in sheets:
            ws = wb.create_sheet(title)
            for row in rows:
                ws.append(row)
        wb.save(str(path))
        return path

    # 1. Built legacy workbook: Marlow Ridge is only in legacy_peer `chemicals`.
    clock = Clock()
    book1 = build_rv_book(tmp_path / "legacy.xlsx")
    desk1 = _desk(tmp_path / "desk1", clock)
    desk1.configure(_options(book1))
    desk1.refresh_due()
    peer_issuer = (MarketIssuer("m", "Marlow Ridge"),)
    status1 = desk1.admin_status(peer_issuer)
    assert status1["row_count"] == 267
    tabs_by_name = {t["tab"]: t for t in status1["tabs"]}
    assert tabs_by_name["chemicals"]["tab_kind"] == "legacy_peer"
    assert tabs_by_name["chemicals"]["rows"] == 24
    assert status1["unmatched"] == [
        {"issuer": "m", "name": "Marlow Ridge", "reason": "no RV book row"}
    ]
    assert status1["bindings"] == []
    with sqlite3.connect(_store(tmp_path / "desk1")) as db:
        assert db.execute("SELECT issuer, tab, line FROM identifiers").fetchall() == []

    # 2. Legacy_peer tab with optional FIGI + BICS columns and blank Borrower Name:
    #    must not bind FIGI, appear in openfigi skipped/entries, produce sector_notes,
    #    or poison a subsequent Universe cutover match.
    book2 = write_sheets(
        tmp_path / "peer_with_figi.xlsx",
        [
            (
                "peers",
                [
                    [
                        "Group",
                        "Company",
                        "Bloomberg",
                        "FIGI",
                        "Ranking",
                        "Rating",
                        "Maturity",
                        "Bid",
                        "BICS_LEVEL_1_SECTOR_NAME",
                        "BICS_LEVEL_2_INDUSTRY_GROUP_NAME",
                    ],
                    [
                        "Software",
                        "Alpha",
                        "SYNALPHA1",
                        "BBG000SHARED",
                        "1L",
                        "B2 / B",
                        date(2030, 6, 15),
                        99.0,
                        "Invalid L1",
                        "Invalid L2",
                    ],
                ],
            )
        ],
    )
    desk2 = _desk(tmp_path / "desk2", clock)
    desk2.configure(_options(book2))
    desk2.refresh_due()
    issuers = (MarketIssuer("alpha", "Alpha"), MarketIssuer("beta", "Beta"))
    status2 = desk2.admin_status(issuers)
    assert status2["bindings"] == []
    assert status2["sector_notes"] == []
    assert status2["openfigi"]["skipped"] == []
    matched2 = desk2._matched(issuers, history=False, rematch=False)
    assert desk2._figi_entries(matched2) == []

    # Cut over to Universe where Beta owns BBG000SHARED.
    write_sheets(
        book2,
        [
            (
                "Universe",
                [
                    [
                        "Company",
                        "Borrower Name",
                        "FIGI",
                        "Bloomberg",
                        "Ranking",
                        "Rating",
                        "Maturity",
                        "Bid",
                    ],
                    [
                        "Beta",
                        "Beta Holdco LLC",
                        "BBG000SHARED",
                        "SYNBETA1",
                        "1L",
                        "B2 / B",
                        date(2030, 6, 15),
                        99.5,
                    ],
                ],
            )
        ],
    )
    clock.now += timedelta(hours=1)
    desk2.refresh_due()
    reply = cm.market_reply(desk2.snapshot(), DEFAULT_BANDS, issuers, {})
    assert reply["matched"] == ["beta"]
    assert reply["sectors"]["beta"]["tab"] == "Universe"
