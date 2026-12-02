"""Answer key K-CB for the RV desk's "clear this issuer's binding" admin action (landing L-S4b2).

Contract (coordinator decisions): `RvDesk.clear_binding(issuer: object) -> None`.
- The argument goes through the admin-text validation: a non-string, a blank key or a key that
  will not encode as UTF-8 raises `MarketFileError` (message wording and the store are not
  asserted beyond: no path in the message, nothing changed).
- One `BEGIN IMMEDIATE` transaction deletes that issuer's `identifiers` rows and its `name_inputs`
  row, touches no other issuer's rows, and raises `state.catalog_version` by exactly 1, so a match
  computed before the clear cannot write the old binding back (P-4: an overtaken write retries).
- Clearing an issuer with no stored binding succeeds and changes only `catalog_version`.
- The next `admin_status(issuers)` matches the issuer again from its current names, with no
  stored FIGI. Stored book, `tabs`, aliases, mapping, `figi_checks`, `check_runs` and the read
  history are not touched.

Every expected value is written out literally from the fixture book (`rv_book_workbook`), not
read from production output. No network: no test starts an OpenFIGI check. Threads wait on
events with timeouts of at most 5 seconds. The implementer does not edit this file.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import build_rv_book

START = datetime(2026, 12, 1, 10, tzinfo=UTC)
HOUR = timedelta(minutes=60)
KESTREL = "Kestrel Ridge Finco Inc"
KESTREL_KEY = "id:kestrel"
NORTHBRIDGE = "Northbridge Synthetic Group"
NORTHBRIDGE_KEY = "id:northbridge"
AMBER = "Amber Field Lux Sarl"
NO_ROW = "no RV book row"
RENAMED = {"telecoms": {(15, "Borrower Name"): "Renamed Inc", (16, "Borrower Name"): "Renamed Inc"}}
KESTREL_ROWS = [
    (KESTREL_KEY, "telecoms", 17, "SYN8256223", "SYN01884PBNZ"),
    (KESTREL_KEY, "telecoms", 18, "SYN6321352", "SYN01XC2X70H"),
]
NORTHBRIDGE_ROWS = [(NORTHBRIDGE_KEY, "telecoms", 2, "SYN4829582", "SYN01SXS88NT")]
KESTREL_INPUT = (KESTREL_KEY, '["kestrel ridge finco inc"]')
NORTHBRIDGE_INPUT = (NORTHBRIDGE_KEY, '["amber field lux sarl", "northbridge synthetic group"]')
IDENTIFIERS = (
    "SELECT issuer, tab, line, bloomberg, figi FROM identifiers ORDER BY issuer, tab, line"
)
UNTOUCHED = {
    "tabs": "SELECT * FROM tabs ORDER BY position",
    "aliases": "SELECT * FROM aliases ORDER BY position",
    "mapping": "SELECT * FROM mapping ORDER BY position",
    "figi_checks": "SELECT * FROM figi_checks ORDER BY figi",
    "check_runs": "SELECT * FROM check_runs",
    "reads": "SELECT * FROM reads ORDER BY id",
    "options": "SELECT * FROM options",
    "state": (
        "SELECT revision, read_requested, openfigi, book_path, book_read_at, book_version,"
        " attempt_seq, book_seq FROM state"
    ),
}


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


def _issuers(*, northbridge: bool = True) -> tuple[Any, ...]:
    from deploy_workflow.market_file import MarketIssuer

    kestrel = MarketIssuer(KESTREL_KEY, KESTREL)
    return (kestrel, MarketIssuer(NORTHBRIDGE_KEY, NORTHBRIDGE)) if northbridge else (kestrel,)


def _aliases() -> list[dict[str, str]]:
    return [{"name": NORTHBRIDGE, "borrower_name": AMBER}]


def _query(tmp_path: Path, sql: str) -> list[tuple[Any, ...]]:
    conn = sqlite3.connect(tmp_path / "root" / "_engine" / "market.sqlite")
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def _exec(tmp_path: Path, sql: str, *args: object) -> None:
    conn = sqlite3.connect(tmp_path / "root" / "_engine" / "market.sqlite")
    try:
        with conn:
            conn.execute(sql, args)
    finally:
        conn.close()


def _version(tmp_path: Path) -> int:
    return int(_query(tmp_path, "SELECT catalog_version FROM state")[0][0])


def _inputs(tmp_path: Path) -> list[tuple[Any, ...]]:
    return _query(tmp_path, "SELECT issuer, inputs_json FROM name_inputs ORDER BY issuer")


def _untouched(tmp_path: Path) -> dict[str, list[tuple[Any, ...]]]:
    return {name: _query(tmp_path, sql) for name, sql in UNTOUCHED.items()}


def _bound(tmp_path: Path) -> tuple[Any, Path, Clock]:
    """A desk that has read the plain book; Kestrel is bound by its name (two rows), Northbridge
    by an alias to Amber (one row). Both bindings are stored."""
    from react_frontend.market import Options, RvDesk

    clock = Clock()
    folder = tmp_path / "books"
    folder.mkdir()
    book = build_rv_book(folder / "book.xlsx")
    desk = RvDesk(tmp_path / "root", clock)
    desk.configure(Options(str(book), 60, True))
    desk.refresh_due()
    desk.set_aliases(_aliases())
    status = desk.admin_status(_issuers())
    assert status["unmatched"] == []
    assert _query(tmp_path, IDENTIFIERS) == [*KESTREL_ROWS, *NORTHBRIDGE_ROWS]
    return desk, book, clock


def _reread(desk: Any, book: Path, clock: Clock, edits: dict[str, Any] | None) -> None:
    build_rv_book(book.with_name("next.xlsx"), edits=edits).replace(book)
    clock.now += HOUR
    desk.refresh_due()


def _planted(tmp_path: Path) -> tuple[Any, Path, Clock]:
    """Limit (a): the book renames Kestrel's two rows and is read once; the stored FIGIs keep the
    binding alive after the names no longer match."""
    desk, book, clock = _bound(tmp_path)
    _reread(desk, book, clock, RENAMED)
    status = desk.admin_status(_issuers())
    assert status["unmatched"] == []  # FIGI-first: the planted binding
    assert _query(tmp_path, IDENTIFIERS) == [*KESTREL_ROWS, *NORTHBRIDGE_ROWS]
    return desk, book, clock


# --- 1. Cleared, then bound again by name --------------------------------------------------------


def test_a_planted_binding_is_cleared_and_the_issuer_binds_by_name_once_the_book_is_back(
    tmp_path: Path,
) -> None:
    desk, book, clock = _planted(tmp_path)
    assert _inputs(tmp_path) == [KESTREL_INPUT, NORTHBRIDGE_INPUT]

    desk.clear_binding(KESTREL_KEY)

    assert _query(tmp_path, IDENTIFIERS) == NORTHBRIDGE_ROWS
    assert _inputs(tmp_path) == [NORTHBRIDGE_INPUT]

    status = desk.admin_status(_issuers())
    assert status["unmatched"] == [{"issuer": KESTREL_KEY, "name": KESTREL, "reason": NO_ROW}]
    assert _query(tmp_path, IDENTIFIERS) == NORTHBRIDGE_ROWS

    _reread(desk, book, clock, None)
    status = desk.admin_status(_issuers())
    assert status["unmatched"] == []
    assert _query(tmp_path, IDENTIFIERS) == [*KESTREL_ROWS, *NORTHBRIDGE_ROWS]
    assert _inputs(tmp_path) == [KESTREL_INPUT, NORTHBRIDGE_INPUT]


def test_clearing_one_issuer_leaves_the_other_issuers_rows_as_they_were(tmp_path: Path) -> None:
    desk, _, _ = _bound(tmp_path)
    stamps = _query(tmp_path, "SELECT * FROM identifiers WHERE issuer = 'id:northbridge'")
    desk.clear_binding(KESTREL_KEY)
    assert _query(tmp_path, "SELECT * FROM identifiers") == stamps  # stored_at included
    assert _inputs(tmp_path) == [NORTHBRIDGE_INPUT]


# --- 2 and 3. The version, and idempotence -------------------------------------------------------


def test_a_clear_raises_the_catalogue_version_by_exactly_one(tmp_path: Path) -> None:
    desk, _, _ = _bound(tmp_path)
    before = _version(tmp_path)
    desk.clear_binding(KESTREL_KEY)
    assert _version(tmp_path) == before + 1


def test_clearing_an_issuer_with_no_binding_changes_only_the_version_each_time(
    tmp_path: Path,
) -> None:
    desk, _, _ = _bound(tmp_path)
    held = _query(tmp_path, "SELECT * FROM identifiers")
    inputs = _query(tmp_path, "SELECT * FROM name_inputs")
    others = _untouched(tmp_path)
    before = _version(tmp_path)

    desk.clear_binding("id:nobody")  # never bound
    assert _version(tmp_path) == before + 1
    desk.clear_binding(KESTREL_KEY)
    assert _version(tmp_path) == before + 2
    desk.clear_binding(KESTREL_KEY)  # cleared twice
    assert _version(tmp_path) == before + 3

    assert _query(tmp_path, IDENTIFIERS) == NORTHBRIDGE_ROWS
    assert _query(tmp_path, "SELECT * FROM identifiers") == [
        row for row in held if row[0] == NORTHBRIDGE_KEY
    ]
    assert _query(tmp_path, "SELECT * FROM name_inputs") == [
        row for row in inputs if row[0] == NORTHBRIDGE_KEY
    ]
    assert _untouched(tmp_path) == others


def test_a_clear_on_a_store_with_nothing_bound_is_not_an_error(tmp_path: Path) -> None:
    desk, _, _ = _bound(tmp_path)
    desk.clear_binding(KESTREL_KEY)
    desk.clear_binding(NORTHBRIDGE_KEY)
    assert _query(tmp_path, "SELECT * FROM identifiers") == []
    assert _query(tmp_path, "SELECT * FROM name_inputs") == []
    desk.clear_binding(KESTREL_KEY)
    assert _query(tmp_path, "SELECT * FROM identifiers") == []


# --- 4. Invalid input ----------------------------------------------------------------------------


@pytest.mark.parametrize("bad", [None, "", "  ", "id:\udc80", 5], ids=repr)
def test_a_key_that_is_not_usable_text_is_refused_and_nothing_changes(
    tmp_path: Path, bad: object
) -> None:
    from deploy_workflow.market_file import MarketFileError

    desk, _, _ = _bound(tmp_path)
    held = _query(tmp_path, "SELECT * FROM identifiers")
    inputs = _query(tmp_path, "SELECT * FROM name_inputs")
    others = _untouched(tmp_path)
    before = _version(tmp_path)

    with pytest.raises(MarketFileError) as refused:
        desk.clear_binding(bad)  # type: ignore[arg-type]

    message = str(refused.value)
    assert str(tmp_path) not in message
    assert "market.sqlite" not in message
    assert _version(tmp_path) == before
    assert _query(tmp_path, "SELECT * FROM identifiers") == held
    assert _query(tmp_path, "SELECT * FROM name_inputs") == inputs
    assert _untouched(tmp_path) == others


# --- 5. Interleaved with a matching pass ---------------------------------------------------------


def test_a_clear_during_a_matching_pass_is_not_written_back_by_that_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hook: `desk._snapshot_of`, which `_matched` calls after reading the store and before
    `_write_identifiers`, with no lock held. The first call is held at a gate. The held pass was
    computed while Kestrel's planted binding was stored and while Northbridge was new, so its
    write would put Kestrel's FIGI rows back."""
    desk, book, clock = _bound(tmp_path)
    _reread(desk, book, clock, RENAMED)
    # the stored state: Kestrel (planted), and Northbridge not yet an issuer of this page
    _exec(tmp_path, "DELETE FROM identifiers WHERE issuer = ?", NORTHBRIDGE_KEY)
    _exec(tmp_path, "DELETE FROM name_inputs WHERE issuer = ?", NORTHBRIDGE_KEY)
    assert desk.admin_status(_issuers(northbridge=False))["unmatched"] == []
    assert _query(tmp_path, IDENTIFIERS) == KESTREL_ROWS

    real = desk._snapshot_of
    entered, release = threading.Event(), threading.Event()
    calls: list[int] = []

    def snapshot_of(stored: Any) -> Any:
        found = real(stored)
        calls.append(1)
        if len(calls) == 1:
            entered.set()
            assert release.wait(5), "the test never released the matching pass"
        return found

    monkeypatch.setattr(desk, "_snapshot_of", snapshot_of)
    box: dict[str, Any] = {}

    def page() -> None:
        try:
            box["status"] = desk.admin_status(_issuers())
        except BaseException as error:  # noqa: BLE001 (handed to the test thread, not hidden)
            box["error"] = error

    thread = threading.Thread(target=page, daemon=True)
    thread.start()
    try:
        assert entered.wait(5), "the matching pass never reached the hook"
        before = _version(tmp_path)
        desk.clear_binding(KESTREL_KEY)
        assert _version(tmp_path) == before + 1
    finally:
        release.set()
    thread.join(5)
    assert not thread.is_alive(), "the matching pass did not finish within 5 seconds"
    assert "error" not in box, box.get("error")

    assert len(calls) == 2  # the first write was overtaken, so the match ran again
    assert box["status"]["unmatched"] == [
        {"issuer": KESTREL_KEY, "name": KESTREL, "reason": NO_ROW}
    ]
    assert _query(tmp_path, IDENTIFIERS) == NORTHBRIDGE_ROWS  # Kestrel's old FIGIs not written back
    assert dict(_inputs(tmp_path)).get(KESTREL_KEY) in (None, KESTREL_INPUT[1])
    assert dict(_inputs(tmp_path))[NORTHBRIDGE_KEY] == NORTHBRIDGE_INPUT[1]


# --- 6. Nothing else is touched ------------------------------------------------------------------


def test_a_clear_leaves_the_book_tabs_catalogue_checks_and_read_history_as_they_were(
    tmp_path: Path,
) -> None:
    desk, _, _ = _bound(tmp_path)
    desk.set_mapping([{"tab": "telecoms", "l1": "Communications", "l2": "Telecommunications"}])
    desk.set_openfigi(True)
    _exec(
        tmp_path,
        "INSERT INTO figi_checks (figi, result_json) VALUES (?, ?)",
        "SYN01884PBNZ",
        '{"figi": "SYN01884PBNZ"}',
    )
    _exec(
        tmp_path,
        "INSERT INTO check_runs (id, ran_at, book_read_at, failures_json) VALUES (1, ?, ?, ?)",
        "2026-12-01T10:30:00+00:00",
        "2026-12-01T10:00:00+00:00",
        "[]",
    )
    others = _untouched(tmp_path)
    assert len(others["tabs"]) > 0
    assert len(others["aliases"]) == 1
    assert len(others["mapping"]) == 1
    assert len(others["figi_checks"]) == 1
    assert len(others["check_runs"]) == 1
    assert len(others["reads"]) >= 1

    desk.clear_binding(KESTREL_KEY)

    assert _untouched(tmp_path) == others
