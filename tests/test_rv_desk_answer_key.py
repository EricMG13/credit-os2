"""Answer key K5a1 for the RV desk's store, read protocol and `configure` (S4 Phase B plan
`phase-b-plan.md` section 5.1 items 1 to 9 and 14, as amended by section 8: P-1, P-3, P-5, P-9,
P-10).

Every expected value comes from the plan, the brief, `schema.json` or the fixture CSVs read here;
none is read from production output. The workbook is built at test time by
`rv_book_workbook.build_rv_book`. The desk is `react_frontend.market.RvDesk(root, clock)`; the
clock is fixed at 2026-12-01 10:00 UTC and moved by the test. The reader is patched through the
module attribute `deploy_workflow.rv_book.read_rv_book`. Production modules are imported inside
the tests. Threads wait on events with timeouts of at most 5 seconds. The implementer does not
edit this file.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import FIXTURES, Num, build_rv_book, csv_table

START = datetime(2026, 12, 1, 10, tzinfo=UTC)
START_TEXT = "2026-12-01T10:00:00+00:00"
HOUR = timedelta(minutes=60)
SCHEMA = json.loads((FIXTURES / "schema.json").read_text(encoding="utf-8"))
ISSUER_SHEETS = {
    tab: found["rows"] for tab, found in SCHEMA["sectors"].items() if found["layout"] == "issuers"
}
PEER_SHEETS = {
    tab: found["rows"] for tab, found in SCHEMA["sectors"].items() if found["layout"] == "peers"
}
CSV_REFUSED = "Use an XLSX workbook as the RV book."
LINKS_REFUSED = "Market file paths cannot use links."
HEADER_RENAMED = {"software": {"Mid 3Y DM": "3Y DM"}}
HEADER_TEXT = "header changed: software, missing Mid 3Y DM"
BANDS = {
    "leverage": [5.5, 7.0],
    "cover": [2.5, 2.0],
    "fcf_debt": [5.0, 0.0],
    "liquidity": [1.5, 1.0],
    "covenant_headroom": [15.0, 5.0],
}


class Clock:
    def __init__(self, now: datetime = START) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now += delta


def _desk(tmp_path: Path, clock: Clock) -> Any:
    from react_frontend.market import RvDesk

    return RvDesk(tmp_path / "root", clock)


def _options(path: Path, interval: int = 60, enabled: bool = True) -> Any:
    from react_frontend.market import Options

    return Options(str(path), interval, enabled)


def _books(tmp_path: Path) -> Path:
    folder = tmp_path / "books"
    folder.mkdir(exist_ok=True)
    return folder


def _store(tmp_path: Path) -> Path:
    return tmp_path / "root" / "_engine" / "market.sqlite"


def _tab(status: dict[str, Any], name: str) -> dict[str, Any]:
    found = [tab for tab in status["tabs"] if tab["tab"] == name]
    assert len(found) == 1, name
    return found[0]  # type: ignore[no-any-return]


def _rows(book: Any) -> dict[str, Any]:
    return {tab.tab: tab.rows for tab in book.tabs}


def _spawn(work: Callable[[], Any]) -> tuple[threading.Thread, dict[str, Any]]:
    box: dict[str, Any] = {}

    def run() -> None:
        try:
            box["value"] = work()
        except BaseException as error:  # noqa: BLE001 (handed to the test thread, not hidden)
            box["error"] = error

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, box


def _within(seconds: float, work: Callable[[], Any]) -> Any:
    thread, box = _spawn(work)
    thread.join(seconds)
    assert not thread.is_alive(), f"did not return within {seconds} seconds"
    if "error" in box:
        raise box["error"]
    return box["value"]


class BlockedReader:
    """Stands in for `rv_book.read_rv_book`: waits on an event, then reads for real."""

    def __init__(self) -> None:
        from deploy_workflow import rv_book

        self.original = rv_book.read_rv_book
        self.entered = threading.Event()
        self.release = threading.Event()
        self.calls = 0

    def __call__(self, path: Any, *, read_at: datetime) -> Any:
        self.calls += 1
        self.entered.set()
        assert self.release.wait(5), "the test never released the reader"
        return self.original(path, read_at=read_at)


def _first_read(tmp_path: Path, clock: Clock) -> tuple[Any, Path]:
    """A desk that has read the plain book once, at the clock's start."""
    book = build_rv_book(_books(tmp_path) / "book.xlsx")
    desk = _desk(tmp_path, clock)
    desk.configure(_options(book))
    desk.refresh_due()
    return desk, book


def _replace(book: Path, with_bytes_of: Path) -> None:
    shutil.copyfile(with_bytes_of, book)


# --- 1. First read ------------------------------------------------------------------------------


def test_first_read_holds_267_rows_with_the_tab_results(tmp_path: Path) -> None:
    # Ruling 2026-12-05 §3.1 amended O-13: 171 issuer rows + 96 legacy_peer rows = 267.
    desk, _ = _first_read(tmp_path, Clock())
    status = desk.admin_status()
    assert status["last_read"] == START_TEXT
    assert status["last_error"] is None
    assert status["stale"] is False
    assert status["row_count"] == 267 == sum(ISSUER_SHEETS.values()) + sum(PEER_SHEETS.values())
    assert ISSUER_SHEETS == {"entertainment": 16, "telecoms": 40, "it-services": 35, "software": 80}
    for tab, count in ISSUER_SHEETS.items():
        assert (_tab(status, tab)["result"], _tab(status, tab)["rows"]) == ("rows", count)
    assert PEER_SHEETS == {"chemicals": 24, "healthcare": 45, "power": 27}
    for tab, count in PEER_SHEETS.items():
        assert (_tab(status, tab)["result"], _tab(status, tab)["rows"]) == ("rows", count)
    assert status["history"] == [{"read_at": START_TEXT, "row_count": 267, "error": None}]
    snapshot = desk.snapshot()
    assert (snapshot.read_at, snapshot.stale) == (START_TEXT, False)
    assert len(snapshot.book.rows()) == 267


def test_snapshot_never_holds_the_path(tmp_path: Path) -> None:
    desk, book = _first_read(tmp_path, Clock())
    assert str(book) not in repr(desk.snapshot())


# --- 2. A failed read keeps every row ------------------------------------------------------------


def test_a_failed_file_read_keeps_every_row_and_marks_the_book_stale(tmp_path: Path) -> None:
    clock = Clock()
    desk, book = _first_read(tmp_path, clock)
    first = desk.snapshot()
    book.write_bytes(b"these bytes are no workbook")
    clock.advance(timedelta(minutes=59))
    desk.refresh_due()
    assert len(desk.admin_status()["history"]) == 1
    assert desk.snapshot().stale is False
    clock.advance(timedelta(minutes=1))
    assert desk.snapshot().stale is True
    desk.refresh_due()
    status = desk.admin_status()
    assert len(status["history"]) == 2
    assert status["last_error"] == "RV book could not be parsed."
    assert status["history"][0]["error"] == "RV book could not be parsed."
    assert status["history"][0]["row_count"] is None
    assert status["stale"] is True
    assert status["last_read"] == START_TEXT
    stale = desk.snapshot()
    assert stale.stale is True
    assert stale.read_at == first.read_at
    assert _rows(stale.book) == _rows(first.book)
    assert stale.book == first.book
    assert status["row_count"] == 267
    again = _desk(tmp_path, clock).snapshot()
    assert again.stale is True
    assert again.book == first.book
    assert again.read_at == START_TEXT


# --- 3. A header change keeps that tab's rows ----------------------------------------------------


def test_a_header_change_keeps_the_tab_and_a_later_clean_read_clears_it(tmp_path: Path) -> None:
    from deploy_workflow.rv_book import RvValue

    clock = Clock()
    desk, book = _first_read(tmp_path, clock)
    first = desk.snapshot()
    one = book.with_name("one.xlsx")
    shutil.copyfile(book, one)
    two = build_rv_book(
        _books(tmp_path) / "two.xlsx",
        rename=HEADER_RENAMED,
        edits={"telecoms": {(0, "Bid"): 91.5}},
    )
    _replace(book, two)
    clock.advance(HOUR)
    desk.refresh_due()
    status = desk.admin_status()
    assert status["header_changes"] == [HEADER_TEXT]
    assert status["last_error"] is None
    assert status["stale"] is False
    assert status["row_count"] == 267
    assert status["history"][0]["row_count"] == 267 - ISSUER_SHEETS["software"]
    software = _tab(status, "software")
    assert (software["kept"], software["rows"]) == (True, 80)
    assert software["rows_read_at"] == START_TEXT
    assert _tab(status, "telecoms")["kept"] is False
    snapshot = desk.snapshot()
    assert snapshot.book.tab("software").kept is True
    assert snapshot.book.tab("software").rows == first.book.tab("software").rows
    assert snapshot.book.tab("software").rows_read_at == START
    assert snapshot.book.tab("telecoms").rows_read_at == clock.now
    assert snapshot.book.tab("telecoms").rows[0].values["Bid"] == RvValue(Decimal("91.5"))
    assert snapshot.book.header_changes() == (HEADER_TEXT,)
    assert snapshot.stale is False
    clock.advance(HOUR)
    _replace(book, one)
    desk.refresh_due()
    cleared = desk.admin_status()
    assert cleared["header_changes"] == []
    assert (_tab(cleared, "software")["kept"], _tab(cleared, "software")["rows"]) == (False, 80)
    assert _tab(cleared, "software")["rows_read_at"] == "2026-12-01T12:00:00+00:00"


def test_tab_stale_is_the_file_stale_mark_or_the_tabs_kept_mark(tmp_path: Path) -> None:
    from react_frontend.market import tab_stale

    clock = Clock()
    desk, book = _first_read(tmp_path, clock)
    assert tab_stale(desk.snapshot(), "software") is False
    two = build_rv_book(_books(tmp_path) / "two.xlsx", rename=HEADER_RENAMED)
    _replace(book, two)
    clock.advance(HOUR)
    desk.refresh_due()
    snapshot = desk.snapshot()
    assert snapshot.stale is False
    assert tab_stale(snapshot, "software") is True
    assert tab_stale(snapshot, "telecoms") is False
    book.write_bytes(b"these bytes are no workbook")
    clock.advance(HOUR)
    desk.refresh_due()
    snapshot = desk.snapshot()
    assert snapshot.stale is True
    assert tab_stale(snapshot, "telecoms") is True


# --- 4. Path change and switching reads off ------------------------------------------------------


def test_a_path_change_never_carries_rows_across_files_and_off_stops_reads(tmp_path: Path) -> None:
    clock = Clock()
    desk, _ = _first_read(tmp_path, clock)
    other = build_rv_book(_books(tmp_path) / "other.xlsx", rename=HEADER_RENAMED)
    desk.configure(_options(other))
    before = desk.snapshot()
    assert before.stale is True
    assert before.read_at == START_TEXT
    assert len(before.book.tab("software").rows) == 80
    desk.refresh_due()
    snapshot = desk.snapshot()
    assert snapshot.stale is False
    software = snapshot.book.tab("software")
    assert software.rows == ()
    assert software.kept is False
    assert software.result == "header changed: missing Mid 3Y DM"
    assert len(snapshot.book.tab("telecoms").rows) == 40
    assert len(desk.admin_status()["history"]) == 2
    desk.configure(_options(other, 15, enabled=False))
    clock.advance(timedelta(minutes=16))
    desk.refresh_due()
    assert len(desk.admin_status()["history"]) == 2


# --- 5. Paths ------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["rv.csv", "RV.CSV", "rv.CsV"])
def test_a_csv_path_in_any_case_is_refused_and_stores_nothing(tmp_path: Path, name: str) -> None:
    from deploy_workflow.market_file import MarketFileError
    from react_frontend.market import Options

    flat = _books(tmp_path) / name
    flat.write_text("Instrument\r\n", encoding="utf-8")
    desk = _desk(tmp_path, Clock())
    with pytest.raises(MarketFileError) as refused:
        desk.configure(_options(flat))
    assert str(refused.value) == CSV_REFUSED
    status = desk.admin_status()
    assert status["options"]["path"] == Options().path == ""
    assert status["history"] == []
    kept = build_rv_book(_books(tmp_path) / "kept.xlsx")
    desk.configure(_options(kept, enabled=False))
    with pytest.raises(MarketFileError) as again:
        desk.configure(_options(flat))
    assert str(again.value) == CSV_REFUSED
    assert desk.admin_status()["options"]["path"] == str(kept)


def test_a_file_with_a_second_hard_link_is_refused_by_configure_and_by_the_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow import market_file
    from deploy_workflow.market_file import MarketFileError

    book = build_rv_book(_books(tmp_path) / "book.xlsx")
    os.link(book, _books(tmp_path) / "second-name.xlsx")
    clock = Clock()
    desk = _desk(tmp_path, clock)
    with pytest.raises(MarketFileError) as refused:
        desk.configure(_options(book))
    assert str(refused.value) == LINKS_REFUSED
    assert desk.admin_status()["options"]["path"] == ""
    monkeypatch.setattr(market_file, "validate_rv_book_path", Path, raising=True)
    monkeypatch.setattr("react_frontend.market.validate_rv_book_path", Path, raising=False)
    desk.configure(_options(book))
    desk.refresh_due()
    status = desk.admin_status()
    assert status["last_error"] == LINKS_REFUSED
    assert status["history"][0]["error"] == LINKS_REFUSED
    assert status["history"][0]["row_count"] is None
    assert desk.snapshot().book is None


# --- 6. A read superseded by a path change is discarded ------------------------------------------


def test_a_read_superseded_by_a_path_change_writes_nothing_and_the_next_cycle_reads_the_new_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow import rv_book
    from deploy_workflow.rv_book import RvValue

    old = build_rv_book(_books(tmp_path) / "old.xlsx")
    new = build_rv_book(_books(tmp_path) / "new.xlsx", edits={"telecoms": {(0, "Bid"): 91.5}})
    desk = _desk(tmp_path, Clock())
    desk.configure(_options(old))
    original = rv_book.read_rv_book
    changed: list[bool] = []

    def switching(path: Any, *, read_at: datetime) -> Any:
        if not changed:
            changed.append(True)
            desk.configure(_options(new))
        return original(path, read_at=read_at)

    monkeypatch.setattr(rv_book, "read_rv_book", switching)
    _within(5, desk.refresh_due)
    assert changed == [True]
    status = desk.admin_status()
    assert status["history"] == []
    assert status["last_read"] is None
    assert desk.snapshot().book is None
    desk.refresh_due()
    snapshot = desk.snapshot()
    assert len(desk.admin_status()["history"]) == 1
    assert snapshot.book.tab("telecoms").rows[0].values["Bid"] == RvValue(Decimal("91.5"))


# --- 7. The lock is never held across a read (I1), one read at a time (I5) -----------------------


def test_status_and_snapshot_return_while_a_read_is_in_flight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow import rv_book

    book = build_rv_book(_books(tmp_path) / "book.xlsx")
    desk = _desk(tmp_path, Clock())
    desk.configure(_options(book))
    reader = BlockedReader()
    monkeypatch.setattr(rv_book, "read_rv_book", reader)
    reading, box = _spawn(desk.refresh_due)
    try:
        assert reader.entered.wait(5)
        status = _within(2, desk.admin_status)
        snapshot = _within(2, desk.snapshot)
        assert status["last_read"] is None
        assert snapshot.book is None
        assert _within(2, lambda: desk.refresh_due()) is None
        assert reader.calls == 1
    finally:
        reader.release.set()
        reading.join(5)
    assert "error" not in box
    assert len(desk.admin_status()["history"]) == 1
    assert desk.snapshot().read_at == START_TEXT


# --- 8. A reader that raises ---------------------------------------------------------------------


@pytest.mark.parametrize("error", [MemoryError, RecursionError, TypeError])
def test_a_reader_that_raises_is_recorded_rows_are_kept_and_the_next_read_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: type[BaseException]
) -> None:
    from deploy_workflow import rv_book

    clock = Clock()
    desk, _ = _first_read(tmp_path, clock)
    first = desk.snapshot()
    original = rv_book.read_rv_book

    def raising(path: Any, *, read_at: datetime) -> Any:
        raise error()

    monkeypatch.setattr(rv_book, "read_rv_book", raising)
    clock.advance(HOUR)
    desk.refresh_due()
    status = desk.admin_status()
    text = f"RV book could not be read: {error.__name__}."
    assert status["last_error"] == text
    assert status["history"][0]["error"] == text
    assert status["history"][0]["row_count"] is None
    assert len(status["history"]) == 2
    assert status["stale"] is True
    assert desk.snapshot().book == first.book
    assert desk.snapshot().read_at == START_TEXT
    monkeypatch.setattr(rv_book, "read_rv_book", original)
    clock.advance(HOUR)
    desk.refresh_due()
    recovered = desk.admin_status()
    assert recovered["last_error"] is None
    assert recovered["stale"] is False
    assert recovered["last_read"] == "2026-12-01T12:00:00+00:00"
    assert recovered["history"][0]["row_count"] == 267
    assert len(recovered["history"]) == 3


# --- 9. Migration of a version 0 store (P-5) -----------------------------------------------------


def _write_version_0_store(store: Path, flat: Path) -> None:
    store.parent.mkdir(parents=True)
    old_reads = [
        (1, "2026-11-30T09:00:00+00:00", str(flat), 3, None),
        (2, "2026-11-30T10:00:00+00:00", str(flat), None, "Missing market columns: Instrument"),
    ]
    options = {"path": str(flat), "interval_minutes": 60, "enabled": True, "bands": BANDS}
    with sqlite3.connect(store) as db:
        db.executescript(
            """
            CREATE TABLE options (id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL);
            CREATE TABLE reads (id INTEGER PRIMARY KEY, read_at TEXT NOT NULL, path TEXT NOT NULL,
                row_count INTEGER, error TEXT);
            CREATE TABLE retained (id INTEGER PRIMARY KEY CHECK (id = 1), path TEXT NOT NULL,
                read_at TEXT NOT NULL, rows_json TEXT NOT NULL);
            """
        )
        db.execute("INSERT INTO options VALUES (1, ?)", (json.dumps(options),))
        db.executemany("INSERT INTO reads VALUES (?, ?, ?, ?, ?)", old_reads)
        flat_rows = [{"line": 2, "values": {"issuer": "Example Industrial, Inc."}}]
        db.execute(
            "INSERT INTO retained VALUES (1, ?, ?, ?)",
            (str(flat), "2026-11-30T09:00:00+00:00", json.dumps(flat_rows)),
        )
    conn = sqlite3.connect(store)
    try:
        assert conn.execute("PRAGMA user_version").fetchone() == (0,)
    finally:
        conn.close()


def test_a_version_0_store_migrates_and_its_old_csv_path_fails_its_first_read(
    tmp_path: Path,
) -> None:
    flat = _books(tmp_path) / "desk.csv"
    flat.write_text("Instrument\r\nTerm loan B\r\n", encoding="utf-8")
    assert flat.is_file()
    _write_version_0_store(_store(tmp_path), flat)
    desk = _desk(tmp_path, Clock())
    status = desk.admin_status()
    assert status["options"]["path"] == str(flat)
    assert status["options"]["enabled"] is True
    assert status["options"]["interval_minutes"] == 60
    assert status["last_read"] is None
    assert desk.snapshot().read_at is None
    assert desk.snapshot().book is None
    assert [entry["read_at"] for entry in status["history"]] == [
        "2026-11-30T10:00:00+00:00",
        "2026-11-30T09:00:00+00:00",
    ]
    assert [entry["row_count"] for entry in status["history"]] == [None, 3]
    assert status["history"][0]["error"] == "Missing market columns: Instrument"
    conn = sqlite3.connect(_store(tmp_path))
    try:
        assert conn.execute("PRAGMA user_version").fetchone() == (2,)
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}
    finally:
        conn.close()
    assert "retained" not in tables
    assert {"options", "reads", "state", "tabs", "mapping", "aliases"} <= tables
    desk.refresh_due()
    after = desk.admin_status()
    assert len(after["history"]) == 3
    assert after["last_error"] == CSV_REFUSED
    assert after["history"][0]["error"] == CSV_REFUSED
    assert after["options"]["enabled"] is True


# --- 14. The stored book decodes to the book read ------------------------------------------------


def test_the_stored_book_decodes_equal_to_the_book_read_with_zeros_tokens_and_exponents(
    tmp_path: Path,
) -> None:
    from deploy_workflow.rv_book import RvValue, read_rv_book

    book = build_rv_book(
        _books(tmp_path) / "book.xlsx", edits={"software": {(0, "Bid"): Num("100.250")}}
    )
    desk = _desk(tmp_path, Clock())
    desk.configure(_options(book))
    desk.refresh_due()
    read = read_rv_book(book, read_at=START)
    stored = desk.snapshot().book
    assert stored == read
    assert _desk(tmp_path, Clock()).snapshot().book == read
    bid = stored.tab("software").rows[0].values["Bid"]
    assert bid == RvValue(Decimal("100.250"))
    assert str(bid.value) == "100.250"
    telecoms = csv_table("telecoms")
    head = telecoms[0]
    second = telecoms[2]
    assert second[head.index("Δ 1D")] == "0"
    assert second[head.index("Δ 1M")] == "#N/A N/A"
    values = stored.tab("telecoms").rows[1].values
    assert values["Δ1D"] == RvValue(Decimal(0))
    assert values["Δ1D"].supplied is True
    assert values["Δ1M"] == RvValue(None, "#N/A N/A")


# --- P-9: the shared helper for matching issuers -------------------------------------------------


def test_rv_issuers_groups_identities_by_key_and_keeps_names_not_cik_or_ticker() -> None:
    from deploy_workflow.market_file import MarketIssuer
    from deploy_workflow.rv_matching import RvIssuer
    from react_frontend.market import rv_issuers

    identities = (
        MarketIssuer("id:a", "Alpha Inc", "0000123", "ALP", ("Alpha", "alpha inc")),
        MarketIssuer("id:b", "", "0000456", "BET", ()),
        MarketIssuer("id:a", "ALPHA INC", "", "", ("Alpha Holdings", "")),
    )
    assert rv_issuers(identities) == (
        RvIssuer("id:a", ("Alpha Inc", "Alpha", "Alpha Holdings")),
        RvIssuer("id:b", ()),
    )
