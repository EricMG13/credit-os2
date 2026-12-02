"""Own tests for the RV desk's store, migration, decoding and paths (S4 Phase B, T5a1).

What `test_rv_desk_answer_key.py` (K5a1) does not cover. Expected values are written here from the
plan's rules, not read from production output. Threads wait on events with timeouts of at most
5 seconds.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import build_rv_book

START = datetime(2026, 12, 1, 10, tzinfo=UTC)
LINKS_REFUSED = "Market file paths cannot use links."


def _clock() -> datetime:
    return START


def _desk(root: Path) -> Any:
    from react_frontend.market import RvDesk

    return RvDesk(root, _clock)


def _options(path: Path, enabled: bool = True) -> Any:
    from react_frontend.market import Options

    return Options(str(path), 60, enabled)


def _store(root: Path) -> Path:
    return root / "_engine" / "market.sqlite"


# --- The post-open link check, and the path-check order ----------------------------------------


def test_read_market_file_refuses_a_file_with_a_second_hard_link(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketFileError, read_market_file

    flat = tmp_path / "desk.csv"
    flat.write_text("Instrument\r\n", encoding="utf-8")
    os.link(flat, tmp_path / "other-name.csv")
    with pytest.raises(MarketFileError) as refused:
        read_market_file(flat)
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
    options = {
        "path": str(tmp_path / "old.csv"),
        "interval_minutes": 60,
        "enabled": False,
        "bands": {"leverage": [5.5, 7.0]},
    }
    with sqlite3.connect(_store(root)) as db:
        db.execute("CREATE TABLE options (id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT)")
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
    desk = _desk(tmp_path / "root")
    desk.configure(_options(build_rv_book(tmp_path / "book.xlsx")))

    def broken(*args: object) -> None:
        raise sqlite3.OperationalError("disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(desk, "_commit_read", broken)
        with pytest.raises(sqlite3.OperationalError):
            desk.refresh_due()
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
