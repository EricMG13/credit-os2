"""Answer key K5a2 for the RV desk's admin methods (S4 Phase B plan `phase-b-plan.md` section 5.1
items 10, 11 and 12, as amended by section 8: P-2, P-4, P-8, P-10). Item 13 (HTTP) is K5b.

Every expected value comes from the plan, the brief, `schema.json` or the fixture CSVs read here;
none is read from production output. The desk is `react_frontend.market.RvDesk(root, clock)`,
driven through `set_mapping`, `set_aliases`, `set_openfigi`, `start_check` and `admin_status`.

The OpenFIGI replies below are fixtures written from the documented v3 mapping shape (a list with
one `{"data": [{"figi", "name", "marketSector", "securityType", ...}]}` per request item); none was
recorded from the live API. No test calls the network: the transport is the module function
`deploy_workflow.openfigi_check._post`, replaced in each test, and the switch-off case replaces it
with a function that raises. Production modules are imported inside the tests. Threads wait on
events with timeouts of at most 5 seconds. The implementer does not edit this file.
"""

from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import threading
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import build_rv_book, csv_table

START = datetime(2026, 12, 1, 10, tzinfo=UTC)
START_TEXT = "2026-12-01T10:00:00+00:00"
HOUR = timedelta(minutes=60)
KEY = "test-key-0000"
KEY_VARIABLE = "OPENFIGI_API_KEY"
ISSUER_SHEETS = ("entertainment", "it-services", "software", "telecoms")
KESTREL = "Kestrel Ridge Finco Inc"
NORTHBRIDGE = "Northbridge Synthetic Group"
NORTHBRIDGE_KEY = "id:northbridge"
NO_ROW = "no RV book row"
STOPPED = "check failed: not sent (stopped)"
RENAMED_FIGI = "SYN01884PBNZ"
RETURNED_NAME = "Kestrel Ridge Holdings"
STATUS_KEYS = {
    "options",
    "last_read",
    "last_error",
    "stale",
    "history",
    "row_count",
    "reader",
    "tabs",
    "header_changes",
    "mapping",
    "bics",
    "aliases",
    "unmatched",
    "unmatched_borrowers",
    "sector_notes",
    "openfigi",
}
OPENFIGI_KEYS = {
    "enabled",
    "state",
    "last_run",
    "checked_read_at",
    "failures",
    "skipped",
    "flags",
}
TABLES = {
    "tabs": "SELECT * FROM tabs ORDER BY position",
    "identifiers": "SELECT * FROM identifiers ORDER BY issuer, tab, line",
}


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


def _issuers() -> tuple[Any, ...]:
    from deploy_workflow.market_file import MarketIssuer

    return (MarketIssuer(NORTHBRIDGE_KEY, NORTHBRIDGE),)


def _alias_rows() -> list[dict[str, str]]:
    return [{"name": NORTHBRIDGE, "borrower_name": KESTREL}]


def _ready(tmp_path: Path, clock: Clock) -> tuple[Any, Path]:
    """A desk that has read the plain book once."""
    from react_frontend.market import Options, RvDesk

    folder = tmp_path / "books"
    folder.mkdir()
    book = build_rv_book(folder / "book.xlsx")
    desk = RvDesk(tmp_path / "root", clock)
    desk.configure(Options(str(book), 60, True))
    desk.refresh_due()
    return desk, book


def _store(tmp_path: Path) -> Path:
    return tmp_path / "root" / "_engine" / "market.sqlite"


def _query(tmp_path: Path, sql: str) -> list[tuple[Any, ...]]:
    conn = sqlite3.connect(_store(tmp_path))
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def _dump(tmp_path: Path) -> dict[str, list[tuple[Any, ...]]]:
    return {name: _query(tmp_path, sql) for name, sql in TABLES.items()}


def _kestrel_pairs() -> list[tuple[int, str, str]]:
    table = csv_table("telecoms")
    head = table[0]
    return [
        (number, row[head.index("Bloomberg ID")], row[head.index("FIGI")])
        for number, row in enumerate(table[1:], 2)
        if row[head.index("Borrower Name")] == KESTREL
    ]


def _borrower_names() -> dict[str, str]:
    """FIGI -> Borrower Name over the four issuer sheets, as the CSVs hold them."""
    found: dict[str, str] = {}
    for stem in ISSUER_SHEETS:
        table = csv_table(stem)
        head = table[0]
        for row in table[1:]:
            found[row[head.index("FIGI")]] = row[head.index("Borrower Name")]
    return found


def _within(seconds: float, work: Callable[[], Any]) -> Any:
    box: dict[str, Any] = {}

    def run() -> None:
        try:
            box["value"] = work()
        except BaseException as error:  # noqa: BLE001 (handed to the test thread, not hidden)
            box["error"] = error

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(seconds)
    assert not thread.is_alive(), f"did not return within {seconds} seconds"
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _wait_idle(desk: Any) -> dict[str, Any]:
    pause = threading.Event()
    for _ in range(500):
        status: dict[str, Any] = desk.admin_status(_issuers())
        if status["openfigi"]["state"] == "idle":
            return status
        pause.wait(0.01)
    raise AssertionError("the check did not finish within 5 seconds")


class FakeOpenFigi:
    """Stands in for `openfigi_check._post`: answers every FIGI with its Borrower Name, except
    `RENAMED_FIGI`, which comes back under another name. The first call can wait on an event."""

    def __init__(self, *, block_first: bool = False) -> None:
        self.names = _borrower_names()
        self.block_first = block_first
        self.entered = threading.Event()
        self.release = threading.Event()
        self.calls: list[list[str]] = []
        self.headers: list[dict[str, str]] = []

    def __call__(self, body: bytes, headers: Mapping[str, str], **_: Any) -> Any:
        from deploy_workflow.openfigi_check import Reply

        figis = [job["idValue"] for job in json.loads(body)]
        self.calls.append(figis)
        self.headers.append(dict(headers))
        first = len(self.calls) == 1
        self.entered.set()
        if self.block_first and first:
            assert self.release.wait(5), "the test never released the transport"
        items = [{"data": [self._element(figi)]} for figi in figis]
        return Reply(200, {}, json.dumps(items).encode())

    def _element(self, figi: str) -> dict[str, Any]:
        name = RETURNED_NAME if figi == RENAMED_FIGI else self.names[figi]
        return {
            "figi": figi,
            "name": name,
            "marketSector": "Corp",
            "securityType": "Common Stock",
            "exchCode": "US",
            "ticker": "SYN",
        }


def _use(monkeypatch: pytest.MonkeyPatch, fake: Any, *, key: str | None = KEY) -> None:
    monkeypatch.setattr("deploy_workflow.openfigi_check._post", fake)
    if key is None:
        monkeypatch.delenv(KEY_VARIABLE, raising=False)
    else:
        monkeypatch.setenv(KEY_VARIABLE, key)


def _prepared(tmp_path: Path, clock: Clock) -> tuple[Any, Path]:
    """A read desk with the Northbridge alias, its identifiers stored and the switch on."""
    desk, book = _ready(tmp_path, clock)
    desk.set_aliases(_alias_rows())
    desk.admin_status(_issuers())
    desk.set_openfigi(True)
    return desk, book


# --- 10. The tab mapping -------------------------------------------------------------------------


def test_the_admin_status_has_the_documented_shape_before_any_edit(tmp_path: Path) -> None:
    desk, _ = _ready(tmp_path, Clock())
    status = desk.admin_status()
    assert STATUS_KEYS <= set(status)
    assert status["reader"] == "not started"
    assert status["mapping"] == []
    assert status["aliases"] == []
    assert set(status["openfigi"]) == OPENFIGI_KEYS
    assert status["openfigi"]["enabled"] is False
    assert status["openfigi"]["state"] == "idle"


def test_a_mapping_is_stored_in_the_bics_spelling_and_a_bad_edit_leaves_the_table(
    tmp_path: Path,
) -> None:
    desk, _ = _ready(tmp_path, Clock())
    desk.set_mapping([{"tab": "telecoms", "l1": "communications", "l2": "telecommunications"}])
    stored = [{"tab": "telecoms", "l1": "Communications", "l2": "Telecommunications"}]
    status = desk.admin_status()
    assert status["mapping"] == stored
    assert dict(desk.snapshot().mapping) == {"telecoms": ("Communications", "Telecommunications")}
    telecoms = [tab for tab in status["tabs"] if tab["tab"] == "telecoms"]
    software = [tab for tab in status["tabs"] if tab["tab"] == "software"]
    assert telecoms[0]["sector"] == {"l1": "Communications", "l2": "Telecommunications"}
    assert software[0]["sector"] is None

    with pytest.raises(ValueError):  # Banking is not an L2 of Communications
        desk.set_mapping([{"tab": "telecoms", "l1": "Communications", "l2": "Banking"}])
    assert desk.admin_status()["mapping"] == stored

    both = [
        {"tab": "Telecoms", "l1": "Communications", "l2": "Telecommunications"},
        {"tab": "telecoms ", "l1": "Communications", "l2": "Media"},
    ]
    with pytest.raises(ValueError):  # two titles equal once folded
        desk.set_mapping(both)
    assert desk.admin_status()["mapping"] == stored
    assert dict(desk.snapshot().mapping) == {"telecoms": ("Communications", "Telecommunications")}


# --- 11. Aliases, unmatched lists and identifiers ------------------------------------------------


def test_an_alias_matches_northbridge_and_stores_both_identifier_pairs(tmp_path: Path) -> None:
    from deploy_workflow.rv_matching import Alias

    desk, _ = _ready(tmp_path, Clock())
    before = desk.admin_status(_issuers())
    expected = {"issuer": NORTHBRIDGE_KEY, "name": NORTHBRIDGE, "reason": NO_ROW}
    assert expected in before["unmatched"]
    assert _query(tmp_path, "SELECT * FROM identifiers") == []

    desk.set_aliases(_alias_rows())
    assert desk.admin_status()["aliases"] == _alias_rows()
    assert desk.snapshot().aliases == (Alias(NORTHBRIDGE, KESTREL),)
    after = desk.admin_status(_issuers())
    assert after["unmatched"] == []

    pairs = _kestrel_pairs()
    assert pairs == [(17, "SYN8256223", RENAMED_FIGI), (18, "SYN6321352", "SYN01XC2X70H")]
    held = _query(
        tmp_path,
        "SELECT issuer, tab, line, bloomberg, figi FROM identifiers ORDER BY tab, line",
    )
    assert held == [(NORTHBRIDGE_KEY, "telecoms", line, bbg, figi) for line, bbg, figi in pairs]


def test_unmatched_borrowers_count_the_distinct_names_less_the_one_matched(
    tmp_path: Path,
) -> None:
    from deploy_workflow.market_file import _name

    distinct = set()
    for stem in ISSUER_SHEETS:
        table = csv_table(stem)
        column = table[0].index("Borrower Name")
        distinct |= {_name(row[column]) for row in table[1:] if row[column].strip()}
    desk, _ = _ready(tmp_path, Clock())
    assert len(desk.admin_status(_issuers())["unmatched_borrowers"]) == len(distinct)
    desk.set_aliases(_alias_rows())
    after = desk.admin_status(_issuers())["unmatched_borrowers"]
    assert len(after) == len(distinct) - 1
    assert KESTREL not in after


# --- 12. OpenFIGI --------------------------------------------------------------------------------


def test_with_the_switch_off_the_check_is_refused_and_the_network_is_never_called(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow.market_file import MarketFileError

    calls: list[bytes] = []

    def forbidden(body: bytes, headers: Mapping[str, str], **_: Any) -> Any:
        calls.append(body)
        raise RuntimeError("the network was called")

    _use(monkeypatch, forbidden)
    desk, _ = _ready(tmp_path, Clock())
    assert desk.admin_status()["openfigi"]["enabled"] is False
    with pytest.raises(MarketFileError, match="Turn the OpenFIGI check on first."):
        desk.start_check(_issuers())
    status = desk.admin_status(_issuers())
    assert status["openfigi"]["state"] == "idle"
    assert status["openfigi"]["last_run"] is None
    assert calls == []
    desk.set_openfigi(True)
    assert desk.admin_status()["openfigi"]["enabled"] is True


def test_a_running_check_refuses_a_second_survives_a_read_and_changes_neither_tabs_nor_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow.market_file import MarketFileError
    from deploy_workflow.rv_book import RvValue

    fake = FakeOpenFigi(block_first=True)
    _use(monkeypatch, fake)
    clock = Clock()
    desk, book = _prepared(tmp_path, clock)
    try:
        assert _within(2, lambda: desk.start_check(_issuers())) is None
        assert fake.entered.wait(5)
        assert desk.admin_status(_issuers())["openfigi"]["state"] == "running"
        with pytest.raises(MarketFileError):
            desk.start_check(_issuers())
        assert len(fake.calls) == 1

        changed = build_rv_book(
            book.with_name("changed.xlsx"), edits={"telecoms": {(0, "Bid"): 91.5}}
        )
        shutil.copyfile(changed, book)
        clock.now += HOUR
        _within(5, desk.refresh_due)
        meanwhile = desk.admin_status(_issuers())
        assert meanwhile["last_read"] == "2026-12-01T11:00:00+00:00"
        assert meanwhile["openfigi"]["state"] == "running"
        assert len(meanwhile["history"]) == 2
        before = _dump(tmp_path)
    finally:
        fake.release.set()
    status = _wait_idle(desk)

    assert _dump(tmp_path) == before
    assert desk.snapshot().read_at == "2026-12-01T11:00:00+00:00"
    bid = desk.snapshot().book.tab("telecoms").rows[0].values["Bid"]
    assert bid == RvValue(Decimal("91.5"))
    figi = status["openfigi"]
    assert figi["checked_read_at"] == START_TEXT
    assert figi["failures"] == []
    assert len(fake.calls) == 2
    assert sorted(f for call in fake.calls for f in call) == sorted(_borrower_names())
    assert figi["flags"] == [
        {
            "figi": RENAMED_FIGI,
            "tab": "telecoms",
            "line": 17,
            "borrower_name": KESTREL,
            "issuer": NORTHBRIDGE_KEY,
            "flags": ["name differs"],
            "failure": None,
            "returned_name": RETURNED_NAME,
            "market_sector": "Corp",
            "security_type": "Common Stock",
        }
    ]


def test_switching_off_mid_run_sends_no_further_batch_and_marks_the_rest_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeOpenFigi(block_first=True)
    _use(monkeypatch, fake, key=None)  # no key: batches of 10, so many batches are queued
    desk, _ = _prepared(tmp_path, Clock())
    try:
        desk.start_check(_issuers())
        assert fake.entered.wait(5)
        assert len(fake.calls) == 1
        desk.set_openfigi(False)
        assert desk.admin_status(_issuers())["openfigi"]["enabled"] is False
    finally:
        fake.release.set()
    status = _wait_idle(desk)
    assert len(fake.calls) == 1
    sent = set(fake.calls[0])
    unsent = set(_borrower_names()) - sent
    assert unsent
    stopped = {row["figi"] for row in status["openfigi"]["flags"] if row["failure"] == STOPPED}
    assert stopped == unsent


def test_the_key_is_in_no_status_no_log_record_and_no_stored_byte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    fake = FakeOpenFigi()
    _use(monkeypatch, fake, key=KEY)
    caplog.set_level(logging.DEBUG)
    desk, _ = _prepared(tmp_path, Clock())
    seen = [desk.admin_status(), desk.admin_status(_issuers())]
    desk.start_check(_issuers())
    seen.append(desk.admin_status(_issuers()))
    seen.append(_wait_idle(desk))
    desk.close()
    assert fake.calls
    assert all(KEY in headers.values() for headers in fake.headers)
    for status in seen:
        assert KEY not in json.dumps(status, default=str)
        assert set(status["openfigi"]) == OPENFIGI_KEYS
    records = [
        " ".join([record.getMessage(), str(record.args), record.exc_text or ""])
        for record in caplog.records
    ]
    assert not [text for text in records if KEY in text]
    stored = [path for path in (tmp_path / "root").rglob("*") if path.is_file()]
    assert _store(tmp_path) in stored
    assert not [path for path in stored if KEY.encode() in path.read_bytes()]
