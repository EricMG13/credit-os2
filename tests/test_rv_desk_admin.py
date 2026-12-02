"""Own tests for the RV desk's admin actions and the OpenFIGI check (S4 Phase B, T5a2).

What `test_rv_desk_admin_answer_key.py` (K5a2) does not cover: validation limits, versioned
matching (P-4), FIGI-first matching through the stored identifiers (O-14), the attempt sequence,
strict decoding of the admin tables, `CheckOptions.stop` and the check thread's failure paths.
Expected values are written here from the plan's rules, not read from production output. The
OpenFIGI replies are labelled fixtures; no test calls the network. Threads wait on events with
timeouts of at most 5 seconds.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import build_rv_book

START = datetime(2026, 12, 1, 10, tzinfo=UTC)
KESTREL = "Kestrel Ridge Finco Inc"
NORTHBRIDGE = "Northbridge Synthetic Group"
KEY = "id:northbridge"
STOPPED = "check failed: not sent (stopped)"


class Clock:
    def __init__(self, now: datetime = START) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def _issuers() -> tuple[Any, ...]:
    from deploy_workflow.market_file import MarketIssuer

    return (MarketIssuer(KEY, NORTHBRIDGE),)


def _alias(borrower: str = KESTREL) -> list[dict[str, str]]:
    return [{"name": NORTHBRIDGE, "borrower_name": borrower}]


def _ready(tmp_path: Path, clock: Clock | None = None, **edits: Any) -> tuple[Any, Path]:
    from react_frontend.market import Options, RvDesk

    folder = tmp_path / "books"
    folder.mkdir(exist_ok=True)
    book = build_rv_book(folder / "book.xlsx", **edits)
    desk = RvDesk(tmp_path / "root", clock or Clock())
    desk.configure(Options(str(book), 60, True))
    desk.refresh_due()
    return desk, book


def _query(tmp_path: Path, sql: str) -> list[tuple[Any, ...]]:
    conn = sqlite3.connect(tmp_path / "root" / "_engine" / "market.sqlite")
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def _exec(tmp_path: Path, sql: str, *args: object) -> None:
    with sqlite3.connect(tmp_path / "root" / "_engine" / "market.sqlite") as db:
        db.execute(sql, args)


def _identifiers(tmp_path: Path) -> list[tuple[Any, ...]]:
    return _query(tmp_path, "SELECT issuer, tab, line, bloomberg, figi FROM identifiers")


def _wait_idle(desk: Any) -> dict[str, Any]:
    pause = threading.Event()
    for _ in range(500):
        status: dict[str, Any] = desk.admin_status(_issuers())
        if status["openfigi"]["state"] == "idle":
            return status
        pause.wait(0.01)
    raise AssertionError("the check did not finish within 5 seconds")


# --- CheckOptions.stop ---------------------------------------------------------------------------


def _figis(count: int) -> list[Any]:
    from deploy_workflow.openfigi_check import FigiEntry

    return [
        FigiEntry(f"BBG{number:09d}", f"Borrower {number}", f"issuer {number}")
        for number in range(count)
    ]


def _reply(body: bytes) -> Any:
    from deploy_workflow.openfigi_check import Reply

    items = [
        {"data": [{"name": f"Borrower {json.loads(body)[0]['idValue'][3:].lstrip('0') or 0}"}]}
    ]
    return Reply(200, {}, json.dumps(items * len(json.loads(body))).encode())


def test_stop_is_never_by_default_and_a_stopped_run_sends_nothing_further(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deploy_workflow.openfigi_check import CheckOptions, run_check

    monkeypatch.delenv("OPENFIGI_API_KEY", raising=False)
    assert CheckOptions().stop() is False
    sent: list[list[str]] = []

    def transport(body: bytes, headers: Mapping[str, str]) -> Any:
        sent.append([job["idValue"] for job in json.loads(body)])
        return _reply(body)

    state = {"stop": False}

    def stop() -> bool:
        return state["stop"]

    def transport_then_stop(body: bytes, headers: Mapping[str, str]) -> Any:
        state["stop"] = True  # the switch goes off while the first batch is in flight
        return transport(body, headers)

    entries = _figis(25)  # no key: batches of 10
    options = CheckOptions(transport=transport_then_stop, sleep=lambda _: None, stop=stop)
    result = run_check(entries, enabled=True, options=options)
    assert len(sent) == 1
    assert result.sent == tuple(sent[0])
    unsent = [entry.figi for entry in entries[10:]]
    assert [result.results[figi].failure for figi in unsent] == [STOPPED] * 15
    assert all(result.results[figi].failure is None for figi in sent[0])
    assert result.failures == ("check failed: 15 FIGIs not sent (stopped)",)


def test_a_stop_during_the_wait_after_a_429_sends_no_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    from deploy_workflow.openfigi_check import CheckOptions, Reply, run_check

    monkeypatch.delenv("OPENFIGI_API_KEY", raising=False)
    calls: list[int] = []
    state = {"stop": False}

    def transport(body: bytes, headers: Mapping[str, str]) -> Any:
        calls.append(1)
        return Reply(429, {"retry-after": "30"}, b"[]")

    def sleep(seconds: float) -> None:
        state["stop"] = True  # the pause is cut short by the stop

    options = CheckOptions(transport=transport, sleep=sleep, stop=lambda: state["stop"])
    entries = _figis(15)
    result = run_check(entries, enabled=True, options=options)
    assert len(calls) == 1  # the retry was not sent
    assert {r.failure for r in result.results.values()} == {STOPPED}
    assert result.sent == tuple(entry.figi for entry in entries[:10])


def test_a_stop_during_the_pace_pause_before_the_second_request_is_not_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deploy_workflow.openfigi_check import CheckOptions, run_check

    monkeypatch.delenv("OPENFIGI_API_KEY", raising=False)
    calls: list[int] = []
    state = {"stop": False}

    def transport(body: bytes, headers: Mapping[str, str]) -> Any:
        calls.append(1)
        return _reply(body)

    def sleep(seconds: float) -> None:
        state["stop"] = True  # the spacing pause between two batches

    clock = iter(range(0, 1000, 1))
    options = CheckOptions(
        transport=transport,
        sleep=sleep,
        stop=lambda: state["stop"],
        clock=lambda: next(clock) * 0.001,
    )
    entries = _figis(15)
    result = run_check(entries, enabled=True, options=options)
    assert len(calls) == 1
    assert result.sent == tuple(entry.figi for entry in entries[:10])
    assert {result.results[entry.figi].failure for entry in entries[10:]} == {STOPPED}


# --- Validation ----------------------------------------------------------------------------------


def test_a_mapping_is_validated_whole_and_a_refusal_changes_nothing(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketFileError

    desk, _ = _ready(tmp_path)
    good = [{"tab": "telecoms", "l1": "Communications", "l2": "Telecommunications"}]
    desk.set_mapping(good)
    before = _query(tmp_path, "SELECT * FROM mapping")
    bad: list[Any] = [
        "not a list",
        [good[0]] * 1 + [{"tab": "x", "l1": "Communications"}],  # a missing key
        [{**good[0], "extra": "x"}],  # an extra key
        [{"tab": "", "l1": "Communications", "l2": "Media"}],  # empty
        [{"tab": " ", "l1": "Communications", "l2": "Media"}],  # empty once trimmed
        [{"tab": "t" * 201, "l1": "Communications", "l2": "Media"}],  # too long
        [{"tab": 5, "l1": "Communications", "l2": "Media"}],  # not text
        [{"tab": f"tab {n}", "l1": "Communications", "l2": "Media"} for n in range(201)],
    ]
    for rows in bad:
        with pytest.raises(MarketFileError):
            desk.set_mapping(rows)
        assert _query(tmp_path, "SELECT * FROM mapping") == before
    assert _query(tmp_path, "SELECT catalog_version FROM state") == [(1,)]
    exact = [{"tab": f"tab {n}", "l1": "Communications", "l2": "Media"} for n in range(200)]
    desk.set_mapping(exact)  # 200 rows is the limit
    assert len(desk.admin_status()["mapping"]) == 200
    assert _query(tmp_path, "SELECT catalog_version FROM state") == [(2,)]
    desk.set_mapping(
        [{"tab": "a" * 200, "l1": " health care ", "l2": "PHARMACEUTICALS & biotechnology"}]
    )
    stored = desk.admin_status()["mapping"]
    assert stored == [
        {"tab": "a" * 200, "l1": "Health Care", "l2": "Pharmaceuticals & Biotechnology"}
    ]


def test_aliases_are_validated_whole_and_a_refusal_changes_nothing(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketFileError

    desk, _ = _ready(tmp_path)
    desk.set_aliases(_alias())
    before = _query(tmp_path, "SELECT * FROM aliases")
    pair = {"name": "Northbridge", "borrower_name": "Kestrel"}
    bad: list[Any] = [
        {"name": "a"},
        [{"name": "a"}],
        [{**pair, "extra": "x"}],
        [{"name": "", "borrower_name": "b"}],
        [{"name": "a", "borrower_name": "b" * 201}],
        [{"name": "a", "borrower_name": None}],
        [pair, {"name": " NORTHBRIDGE ", "borrower_name": "kestrel"}],  # the same pair again
        [{"name": f"n{n}", "borrower_name": "b"} for n in range(501)],
    ]
    for rows in bad:
        with pytest.raises(MarketFileError):
            desk.set_aliases(rows)
        assert _query(tmp_path, "SELECT * FROM aliases") == before
    assert _query(tmp_path, "SELECT catalog_version FROM state") == [(1,)]
    # one name for two borrowers, and two names for one borrower, are not duplicates
    desk.set_aliases(
        [
            pair,
            {"name": "Northbridge", "borrower_name": "Other"},
            {"name": "N2", "borrower_name": "Kestrel"},
        ]
    )
    assert len(desk.admin_status()["aliases"]) == 3
    desk.set_aliases([{"name": f"n{n}", "borrower_name": "b"} for n in range(500)])
    assert len(desk.admin_status()["aliases"]) == 500
    assert _query(tmp_path, "SELECT catalog_version FROM state") == [(3,)]
    desk.set_aliases([])
    assert desk.admin_status()["aliases"] == []


def test_the_switch_takes_a_real_boolean_only(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketFileError

    desk, _ = _ready(tmp_path)
    for value in (1, 0, "true", None, [True]):
        with pytest.raises(MarketFileError):
            desk.set_openfigi(value)
    assert desk.admin_status()["openfigi"]["enabled"] is False
    desk.set_openfigi(True)
    assert _query(tmp_path, "SELECT openfigi FROM state") == [(1,)]
    desk.set_openfigi(False)
    assert _query(tmp_path, "SELECT openfigi FROM state") == [(0,)]


# --- Versioned matching, FIGI-first (P-4, O-14) ------------------------------------------------


def test_given_no_issuers_the_identifiers_are_left_alone(tmp_path: Path) -> None:
    desk, _ = _ready(tmp_path)
    desk.set_aliases(_alias())
    desk.admin_status(_issuers())
    held = _identifiers(tmp_path)
    assert len(held) == 2
    status = desk.admin_status()
    assert _identifiers(tmp_path) == held
    assert status["unmatched"] == []  # nobody was asked about


def test_a_catalogue_edit_during_matching_makes_the_match_run_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk, _ = _ready(tmp_path)
    desk.set_aliases(_alias("Amber Field Lux Sarl"))
    real = desk._snapshot_of
    edits: list[int] = []

    def snapshot_of(stored: Any) -> Any:
        found = real(stored)
        if not edits:
            edits.append(1)
            desk.set_aliases(_alias(KESTREL))  # another admin saves between read and write
        return found

    monkeypatch.setattr(desk, "_snapshot_of", snapshot_of)
    status = desk.admin_status(_issuers())
    assert status["unmatched"] == []
    assert {row[1] for row in _identifiers(tmp_path)} == {"telecoms"}
    assert [row[4] for row in _identifiers(tmp_path)] == ["SYN01884PBNZ", "SYN01XC2X70H"]


def test_matching_that_keeps_being_overtaken_gives_up_and_leaves_the_identifiers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    desk, _ = _ready(tmp_path)
    desk.set_aliases(_alias("Amber Field Lux Sarl"))
    real = desk._snapshot_of
    tries: list[int] = []

    def snapshot_of(stored: Any) -> Any:
        found = real(stored)
        tries.append(1)  # every try is overtaken by another save
        desk.set_aliases(_alias(KESTREL if len(tries) % 2 else "Amber Field Lux Sarl"))
        return found

    monkeypatch.setattr(desk, "_snapshot_of", snapshot_of)
    with caplog.at_level(logging.WARNING):
        status = desk.admin_status(_issuers())
    assert len(tries) == 3
    assert _identifiers(tmp_path) == []  # as they were
    assert "not rewritten" in caplog.text
    assert status["unmatched"] == []  # the status still shows the last match
    monkeypatch.undo()
    desk.admin_status(_issuers())  # and the next one, undisturbed, writes
    assert len(_identifiers(tmp_path)) == 2


def test_a_row_without_figi_or_bloomberg_is_stored_with_nulls_for_the_missing_ones(
    tmp_path: Path,
) -> None:
    desk, _ = _ready(tmp_path, edits={"telecoms": {(0, "Bloomberg ID"): None}})
    desk.set_aliases(_alias("Amber Field Lux Sarl"))
    desk.admin_status(_issuers())
    held = _query(tmp_path, "SELECT bloomberg, figi FROM identifiers")
    assert held == [(None, "SYN01SXS88NT")]


# --- The attempt sequence (L1) -------------------------------------------------------------------


def test_every_started_attempt_takes_the_next_sequence_number_and_stores_it(tmp_path: Path) -> None:
    clock = Clock()
    desk, book = _ready(tmp_path, clock)
    book.unlink()
    clock.now += timedelta(minutes=60)
    desk.refresh_due()  # fails: the file is gone
    clock.now += timedelta(minutes=60)
    desk.refresh_due()
    assert _query(tmp_path, "SELECT seq FROM reads ORDER BY id") == [(1,), (2,), (3,)]
    assert _query(tmp_path, "SELECT attempt_seq FROM state") == [(3,)]
    clock.now += timedelta(minutes=10)
    desk.refresh_due()  # not due: no number is taken
    assert _query(tmp_path, "SELECT attempt_seq FROM state") == [(3,)]


def test_the_latest_attempt_is_the_one_that_started_last_not_the_one_stamped_last(
    tmp_path: Path,
) -> None:
    clock = Clock()
    desk, _ = _ready(tmp_path, clock)
    clock.now = START - timedelta(minutes=30)  # the clock is set back and a read becomes due
    _exec(tmp_path, "UPDATE state SET read_requested = 1")
    desk.refresh_due()
    status = desk.admin_status()
    assert [row["read_at"] for row in status["history"]] == [
        (START - timedelta(minutes=30)).isoformat(),
        START.isoformat(),
    ]
    assert status["last_error"] is None


def test_an_old_store_keeps_the_order_of_its_attempts_and_continues_after_them(
    tmp_path: Path,
) -> None:
    from react_frontend.market import RvDesk

    root = tmp_path / "root"
    store = root / "_engine" / "market.sqlite"
    store.parent.mkdir(parents=True)
    from react_frontend.market import DEFAULT_BANDS

    options = {
        "path": "",
        "interval_minutes": 60,
        "enabled": False,
        "bands": {key: list(band) for key, band in DEFAULT_BANDS.items()},
    }
    with sqlite3.connect(store) as db:
        db.executescript(
            "CREATE TABLE options (id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL);"
            "CREATE TABLE reads (id INTEGER PRIMARY KEY, read_at TEXT NOT NULL, path TEXT NOT NULL,"
            " row_count INTEGER, error TEXT);"
        )
        db.execute("INSERT INTO options VALUES (1, ?)", (json.dumps(options),))
        db.execute("INSERT INTO reads VALUES (4, '2026-11-30T09:00:00+00:00', 'a.csv', 3, NULL)")
        db.execute("INSERT INTO reads VALUES (7, '2026-11-29T09:00:00+00:00', 'a.csv', NULL, 'x')")
    desk = RvDesk(root, Clock())
    history = desk.admin_status()["history"]
    assert [row["read_at"] for row in history] == [
        "2026-11-29T09:00:00+00:00",
        "2026-11-30T09:00:00+00:00",
    ]  # by sequence (the old ids), not by stamp
    assert _query(tmp_path, "SELECT seq FROM reads ORDER BY id") == [(4,), (7,)]
    assert _query(tmp_path, "SELECT attempt_seq FROM state") == [(7,)]


# --- Strict decoding of the admin tables (L2) ----------------------------------------------------


@pytest.mark.parametrize(
    "statement",
    [
        # SQLite's TEXT affinity turns a number into text, so a blob is what can be non-text
        "INSERT INTO mapping VALUES (1, 'telecoms', 'telecoms', X'00', 'Media')",
        "INSERT INTO mapping VALUES (1, 'telecoms', 'telecoms', 'Communications', X'00')",
        "INSERT INTO mapping VALUES (1, X'00', 'telecoms', 'Communications', 'Media')",
        "INSERT INTO aliases VALUES (1, X'6e', 'b', 'a', 'b')",
        "INSERT INTO aliases VALUES (1, 'a', X'62', 'a', 'b')",
    ],
)
def test_a_stored_mapping_or_alias_that_is_not_text_is_a_database_error(
    tmp_path: Path, statement: str
) -> None:
    desk, _ = _ready(tmp_path)
    _exec(tmp_path, statement)
    for call in (desk.snapshot, desk.admin_status):
        with pytest.raises(sqlite3.DatabaseError):
            call()


@pytest.mark.parametrize("column", ["issuer", "figi"])
@pytest.mark.parametrize("value", ["X'00'", "CAST(7 AS BLOB)"])
def test_a_stored_identifier_that_is_not_text_is_a_database_error(
    tmp_path: Path, column: str, value: str
) -> None:
    desk, _ = _ready(tmp_path)
    desk.set_aliases(_alias())
    desk.admin_status(_issuers())
    assert len(_identifiers(tmp_path)) > 0
    _exec(tmp_path, f"UPDATE identifiers SET {column} = {value} WHERE rowid = 1")
    with pytest.raises(sqlite3.DatabaseError):
        desk.snapshot()


def test_a_stored_name_input_that_is_not_json_is_a_database_error(tmp_path: Path) -> None:
    desk, _ = _ready(tmp_path)
    desk.set_aliases(_alias())
    desk.admin_status(_issuers())
    assert _query(tmp_path, "SELECT count(*) FROM name_inputs") != [(0,)]
    _exec(tmp_path, "UPDATE name_inputs SET inputs_json = '{not json'")
    with pytest.raises(sqlite3.DatabaseError):
        desk.snapshot()


def test_a_stored_check_result_of_the_wrong_shape_is_a_database_error(tmp_path: Path) -> None:
    desk, _ = _ready(tmp_path)
    rest = '"market_sector": null, "security_type": null, "failure": null}'
    bad = [
        "[]",
        '{"figi": 5, "checked_names": [], "flags": [], "returned_name": null, ' + rest,
        '{"figi": "A", "checked_names": "ab", "flags": [], "returned_name": null, ' + rest,
        '{"figi": "A", "checked_names": [], "flags": [], "returned_name": 3, ' + rest,
    ]
    for text in bad:
        _exec(tmp_path, "DELETE FROM figi_checks")
        _exec(tmp_path, "INSERT INTO figi_checks VALUES ('A', ?)", text)
        with pytest.raises(sqlite3.DatabaseError):
            desk.snapshot()


# --- figi_current, and the flags drawn only for the names that were checked ----------------------


def test_figi_current_compares_the_distinct_sorted_names() -> None:
    from deploy_workflow.openfigi_check import FigiResult
    from react_frontend.market import figi_current

    result = FigiResult("F", ("A", "B"), (), None, None, None, None)
    assert figi_current(result, ["B", "A", "B"]) is True
    assert figi_current(result, ["A"]) is False
    assert figi_current(result, ["A", "B", "C"]) is False
    assert figi_current(result, []) is False
    assert figi_current(FigiResult("F", (), (), None, None, None, None), []) is True


def test_a_flag_is_not_drawn_once_the_rows_borrower_name_has_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = Clock()
    desk, book = _ready(tmp_path, clock)
    desk.set_aliases(_alias())
    desk.set_openfigi(True)
    _flagging_check(monkeypatch, desk)
    assert [f["figi"] for f in desk.admin_status(_issuers())["openfigi"]["flags"]] == [
        "SYN01884PBNZ"
    ]
    renamed = build_rv_book(
        book.with_name("renamed.xlsx"), edits={"telecoms": {(15, "Borrower Name"): "Renamed Inc"}}
    )
    renamed.replace(book)  # line 17 now names another borrower
    clock.now += timedelta(minutes=60)
    desk.refresh_due()
    assert (
        desk.snapshot().book.tab("telecoms").rows[15].values["Borrower Name"].value == "Renamed Inc"
    )
    assert desk.admin_status(_issuers())["openfigi"]["flags"] == []
    stored = _query(tmp_path, "SELECT figi FROM figi_checks WHERE figi = 'SYN01884PBNZ'")
    assert stored  # the read did not touch the stored results (I9); they are only not drawn


def _flagging_check(monkeypatch: pytest.MonkeyPatch, desk: Any) -> None:
    """Run a check whose transport returns another name for SYN01884PBNZ and the written name
    for every other FIGI (a labelled fixture)."""
    from deploy_workflow import openfigi_check

    names = {}
    for stem in ("entertainment", "it-services", "software", "telecoms"):
        from rv_book_workbook import csv_table

        table = csv_table(stem)
        for row in table[1:]:
            names[row[table[0].index("FIGI")]] = row[table[0].index("Borrower Name")]

    def post(body: bytes, headers: Mapping[str, str], **_: Any) -> Any:
        figis = [job["idValue"] for job in json.loads(body)]
        data = [
            {
                "data": [
                    {
                        "figi": f,
                        "name": "Other Name" if f == "SYN01884PBNZ" else names[f],
                        "marketSector": "Corp",
                        "securityType": "Common Stock",
                    }
                ]
            }
            for f in figis
        ]
        return openfigi_check.Reply(200, {}, json.dumps(data).encode())

    monkeypatch.setattr(openfigi_check, "_post", post)
    monkeypatch.delenv("OPENFIGI_API_KEY", raising=False)
    monkeypatch.setattr("deploy_workflow.openfigi_check.UNKEYED_SPACING", 0.0)
    desk.start_check(_issuers())
    _wait_idle(desk)


# --- start_check ---------------------------------------------------------------------------------


def test_a_check_with_no_book_is_refused_and_a_stored_book_without_a_borrower_is_listed_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow.market_file import MarketFileError
    from react_frontend.market import RvDesk

    empty = RvDesk(tmp_path / "empty", Clock())
    with pytest.raises(MarketFileError, match="Turn the OpenFIGI check on first."):
        empty.start_check(())
    empty.set_openfigi(True)
    with pytest.raises(MarketFileError, match="Read an RV book"):
        empty.start_check(())

    desk, _ = _ready(tmp_path, edits={"telecoms": {(1, "Borrower Name"): None}})
    skipped = desk.admin_status()["openfigi"]["skipped"]
    assert skipped == [{"tab": "telecoms", "line": 3, "reason": "no Borrower Name"}]


def test_a_second_start_while_running_raises_check_running_and_a_stop_ends_the_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow import openfigi_check
    from deploy_workflow.market_file import MarketFileError
    from react_frontend.market import CheckRunning

    assert issubclass(CheckRunning, MarketFileError)
    entered, release = threading.Event(), threading.Event()
    calls: list[int] = []

    def post(body: bytes, headers: Mapping[str, str], **_: Any) -> Any:
        calls.append(1)
        entered.set()
        assert release.wait(5)
        return openfigi_check.Reply(500, {}, b"")

    monkeypatch.setattr(openfigi_check, "_post", post)
    monkeypatch.delenv("OPENFIGI_API_KEY", raising=False)
    desk, _ = _ready(tmp_path)
    desk.set_openfigi(True)
    desk.start_check(_issuers())
    try:
        assert entered.wait(5)
        with pytest.raises(CheckRunning):
            desk.start_check(_issuers())
        assert [t.name for t in threading.enumerate()].count("openfigi-check") == 1
    finally:
        desk.close()  # sets the run's stop event
        release.set()
    assert desk._check_thread is not None
    desk._check_thread.join(5)
    assert not desk._check_thread.is_alive()
    assert len(calls) == 1


def test_a_check_that_dies_is_logged_with_its_traceback_shown_and_can_be_run_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from deploy_workflow import openfigi_check

    raised: list[BaseException] = []
    monkeypatch.setattr(threading, "excepthook", lambda args: raised.append(args.exc_value))

    def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("the check broke")

    monkeypatch.setattr(openfigi_check, "run_check", broken)
    desk, _ = _ready(tmp_path)
    desk.set_openfigi(True)
    with caplog.at_level(logging.ERROR):
        desk.start_check(_issuers())
        status = _wait_idle(desk)
    desk._check_thread.join(5)  # the hook runs when the thread ends, after the desk is idle
    assert "did not finish" in caplog.text
    assert "RuntimeError" in caplog.text
    assert status["openfigi"]["failures"] == ["check did not finish"]
    assert status["openfigi"]["last_run"] is None
    assert [type(e) for e in raised] == [RuntimeError]  # re-raised, not swallowed
    monkeypatch.undo()
    monkeypatch.setattr(threading, "excepthook", lambda args: raised.append(args.exc_value))
    monkeypatch.setattr(
        openfigi_check, "run_check", lambda *a, **k: openfigi_check.CheckResult(True, {}, (), ())
    )
    desk.start_check(_issuers())  # the failure does not block the next run
    again = _wait_idle(desk)
    assert again["openfigi"]["failures"] == []
    assert again["openfigi"]["last_run"] == START.isoformat()


def test_a_check_replaces_the_stored_results_and_names_the_read_it_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = Clock()
    desk, _ = _ready(tmp_path, clock)
    desk.set_aliases(_alias())
    desk.set_openfigi(True)
    _exec(
        tmp_path,
        "INSERT INTO figi_checks VALUES ('OLDFIGI00000', ?)",
        json.dumps(
            {
                "figi": "OLDFIGI00000",
                "checked_names": [],
                "flags": [],
                "returned_name": None,
                "market_sector": None,
                "security_type": None,
                "failure": None,
            }
        ),
    )
    _flagging_check(monkeypatch, desk)
    from rv_book_workbook import csv_table

    expected = set()
    for stem in ("entertainment", "it-services", "software", "telecoms"):
        table = csv_table(stem)
        expected |= {row[table[0].index("FIGI")] for row in table[1:]}
    figis = {row[0] for row in _query(tmp_path, "SELECT figi FROM figi_checks")}
    assert figis == expected  # the old row is gone: the results are replaced whole
    runs = _query(tmp_path, "SELECT id, ran_at, book_read_at FROM check_runs")
    assert runs == [(1, START.isoformat(), START.isoformat())]


def test_the_sector_notes_list_a_pair_outside_the_bics_list(tmp_path: Path) -> None:
    desk, _ = _ready(
        tmp_path,
        extra_columns={
            "telecoms": {
                "BICS_LEVEL_1_SECTOR_NAME": {0: "Communications"},
                "BICS_LEVEL_2_INDUSTRY_GROUP_NAME": {0: "Banking"},
            }
        },
    )
    notes = desk.admin_status()["sector_notes"]
    assert notes == [
        {
            "tab": "telecoms",
            "line": notes[0]["line"],
            "l1": "Communications",
            "l2": "Banking",
            "reason": "outside the BICS list",
        }
    ]


# --- Fix round 1 (mx-precise, mx-adversary, mx-invariants on 0af4a910) ---------------------------


class _Fake:
    """Stands in for `openfigi_check._post` (a labelled fixture): answers each FIGI with its
    Borrower Name. The first call can wait on an event; `status` other than 200 answers that."""

    def __init__(self, *, block_first: bool = False, status: int = 200) -> None:
        from rv_book_workbook import csv_table

        self.names: dict[str, str] = {}
        for stem in ("entertainment", "it-services", "software", "telecoms"):
            table = csv_table(stem)
            for row in table[1:]:
                self.names[row[table[0].index("FIGI")]] = row[table[0].index("Borrower Name")]
        self.block_first = block_first
        self.status = status
        self.entered = threading.Event()
        self.release = threading.Event()
        self.calls: list[list[str]] = []
        self._lock = threading.Lock()

    def __call__(self, body: bytes, headers: Mapping[str, str], **_: Any) -> Any:
        from deploy_workflow.openfigi_check import Reply

        figis = [job["idValue"] for job in json.loads(body)]
        with self._lock:
            self.calls.append(figis)
            first = len(self.calls) == 1
        self.entered.set()
        if self.block_first and first:
            assert self.release.wait(5), "the test never released the transport"
        if self.status != 200:
            return Reply(self.status, {"retry-after": "60"}, b"[]")
        items = [
            {"data": [{"figi": f, "name": self.names.get(f, "x"), "marketSector": "Corp"}]}
            for f in figis
        ]
        return Reply(200, {}, json.dumps(items).encode())


def _transport(monkeypatch: pytest.MonkeyPatch, fake: Any) -> None:
    from deploy_workflow import openfigi_check

    monkeypatch.setattr(openfigi_check, "_post", fake)
    monkeypatch.setattr(openfigi_check, "UNKEYED_SPACING", 0.0)
    monkeypatch.delenv("OPENFIGI_API_KEY", raising=False)  # no key: batches of 10


def _second_desk(tmp_path: Path, clock: Any = None) -> Any:
    from react_frontend.market import RvDesk

    return RvDesk(tmp_path / "root", clock or Clock())


# 1. Another desk's switch and another desk's check (I10, I5 across desks)


def test_a_switch_turned_off_through_another_desk_stops_the_running_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _Fake(block_first=True)
    _transport(monkeypatch, fake)
    first, _ = _ready(tmp_path)
    first.set_openfigi(True)
    other = _second_desk(tmp_path)
    first.start_check(_issuers())
    try:
        assert fake.entered.wait(5)
        other.set_openfigi(False)  # this desk's own stop event is not set
    finally:
        fake.release.set()
    status = _wait_idle(first)
    assert len(fake.calls) == 1
    assert any("not sent (stopped)" in line for line in status["openfigi"]["failures"])


def test_a_second_desk_on_the_same_store_cannot_start_a_second_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend.market import CheckRunning

    fake = _Fake(block_first=True)
    _transport(monkeypatch, fake)
    first, _ = _ready(tmp_path)
    first.set_openfigi(True)
    other = _second_desk(tmp_path)
    first.start_check(_issuers())
    try:
        assert fake.entered.wait(5)
        assert other.admin_status(_issuers())["openfigi"]["state"] == "running"
        with pytest.raises(CheckRunning):
            other.start_check(_issuers())
    finally:
        fake.release.set()
    _wait_idle(first)
    assert _query(tmp_path, "SELECT check_started FROM state") == [(None,)]
    assert other.admin_status(_issuers())["openfigi"]["state"] == "idle"
    other.start_check(_issuers())  # the marker is gone: a new check may start
    _wait_idle(other)


def test_two_racing_starts_give_one_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from react_frontend.market import CheckRunning

    fake = _Fake(block_first=True)
    _transport(monkeypatch, fake)
    desk, _ = _ready(tmp_path)
    desk.set_openfigi(True)
    barrier = threading.Barrier(2)
    real = desk._matched

    def matched(issuers: Any, *, history: bool) -> Any:
        found = real(issuers, history=history)
        barrier.wait(5)  # both callers are past the unlocked pre-check
        return found

    monkeypatch.setattr(desk, "_matched", matched)
    outcomes: list[str] = []

    def start() -> None:
        try:
            desk.start_check(_issuers())
            outcomes.append("started")
        except CheckRunning:
            outcomes.append("running")

    threads = [threading.Thread(target=start, daemon=True) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    fake.release.set()
    assert sorted(outcomes) == ["running", "started"]
    monkeypatch.setattr(desk, "_matched", real)
    _wait_idle(desk)


# 5. A closed desk starts no check


def test_start_check_after_close_is_refused_and_close_during_the_start_stops_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow.market_file import MarketFileError

    fake = _Fake()
    _transport(monkeypatch, fake)
    desk, _ = _ready(tmp_path)
    desk.set_openfigi(True)
    desk.close()
    with pytest.raises(MarketFileError):
        desk.start_check(_issuers())
    assert fake.calls == []
    (tmp_path / "second").mkdir()
    racer, _ = _ready(tmp_path / "second")
    racer.set_openfigi(True)
    real = racer._begin_check

    def begin(matched: Any) -> Any:
        racer.close()  # close() runs just before the check is marked running
        return real(matched)

    monkeypatch.setattr(racer, "_begin_check", begin)
    with pytest.raises(MarketFileError):
        racer.start_check(_issuers())
    assert fake.calls == []


# 7. A failure while the check is being set up leaves nothing marked running


def test_a_failure_before_the_thread_starts_leaves_no_check_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend import market

    _transport(monkeypatch, _Fake())
    desk, _ = _ready(tmp_path)
    desk.set_openfigi(True)
    real = market._owners
    calls: list[int] = []

    def owners(match: Any) -> Any:
        calls.append(1)
        if len(calls) == 1:
            raise MemoryError
        return real(match)

    monkeypatch.setattr(market, "_owners", owners)
    with pytest.raises(MemoryError):
        desk.start_check(_issuers())
    assert desk.admin_status(_issuers())["openfigi"]["state"] == "idle"
    desk.start_check(_issuers())  # not refused as running
    _wait_idle(desk)
    real_thread = threading.Thread.start

    def broken(self: threading.Thread) -> None:
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(threading.Thread, "start", broken)
    with pytest.raises(RuntimeError):
        desk.start_check(_issuers())
    monkeypatch.setattr(threading.Thread, "start", real_thread)
    assert desk.admin_status(_issuers())["openfigi"]["state"] == "idle"
    assert _query(tmp_path, "SELECT check_started FROM state") == [(None,)]


# 2. A binding made through a wrong alias can be undone; a FIGI-only binding survives


def test_removing_a_wrong_alias_undoes_the_binding_it_made_ruling_m2(tmp_path: Path) -> None:
    # Controller ruling (fix round 1, item 2): an edit that changes an issuer's name/alias inputs
    # clears its stored identifiers, so FIGI-first cannot keep a wrong alias alive.
    desk, _ = _ready(tmp_path)
    wrong = "Amber Field Lux Sarl"
    desk.set_aliases(_alias(wrong))
    assert desk.admin_status(_issuers())["unmatched"] == []
    assert {row[1] for row in _identifiers(tmp_path)} == {"telecoms"}
    desk.set_aliases([])
    for _ in range(3):
        status = desk.admin_status(_issuers())
    assert [row["issuer"] for row in status["unmatched"]] == [KEY]
    assert _identifiers(tmp_path) == []
    assert wrong in status["unmatched_borrowers"]
    desk.set_aliases(_alias())
    for _ in range(3):
        status = desk.admin_status(_issuers())
    assert status["unmatched"] == []
    assert KESTREL not in status["unmatched_borrowers"]
    assert [row[4] for row in _identifiers(tmp_path)] == ["SYN01884PBNZ", "SYN01XC2X70H"]


def _bind_by_figi_only(tmp_path: Path, clock: Clock) -> tuple[Any, Path]:
    """Northbridge bound through the alias, then the book renames both Kestrel rows: only the
    stored FIGIs still find them (O-14)."""
    desk, book = _ready(tmp_path, clock)
    desk.set_aliases(_alias())
    assert desk.admin_status(_issuers())["unmatched"] == []
    renamed = build_rv_book(
        book.with_name("renamed.xlsx"),
        edits={
            "telecoms": {(15, "Borrower Name"): "Renamed Inc", (16, "Borrower Name"): "Renamed Inc"}
        },
    )
    renamed.replace(book)
    clock.now += timedelta(minutes=60)
    desk.refresh_due()
    return desk, book


def test_a_binding_held_only_by_figi_survives_an_unrelated_mapping_edit(tmp_path: Path) -> None:
    desk, _ = _bind_by_figi_only(tmp_path, Clock())
    assert desk.admin_status(_issuers())["unmatched"] == []  # FIGI-first, no edit yet
    desk.set_mapping([{"tab": "software", "l1": "Technology", "l2": "Software & Tech Services"}])
    status = desk.admin_status(_issuers())
    assert status["unmatched"] == []
    assert len(_identifiers(tmp_path)) == 2


def test_a_binding_held_only_by_figi_survives_an_alias_for_another_issuer(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketIssuer

    desk, _ = _bind_by_figi_only(tmp_path, Clock())
    both = (*_issuers(), MarketIssuer("id:other", "Other Co"))
    desk.set_aliases([*_alias(), {"name": "Other Co", "borrower_name": "Amber Field Lux Sarl"}])
    status = desk.admin_status(both)
    assert status["unmatched"] == []
    assert {row[0] for row in _identifiers(tmp_path)} == {KEY, "id:other"}
    assert [row[4] for row in _identifiers(tmp_path) if row[0] == KEY] == [
        "SYN01884PBNZ",
        "SYN01XC2X70H",
    ]


# 3. Two app issuers reaching the same rows (stable, both unmatched)


def test_two_issuers_reaching_the_same_rows_are_both_unmatched_on_every_get(
    tmp_path: Path,
) -> None:
    from deploy_workflow.market_file import MarketIssuer

    desk, _ = _ready(tmp_path)
    people = (MarketIssuer("id:kestrel", KESTREL), MarketIssuer(KEY, NORTHBRIDGE))
    desk.set_aliases(_alias())
    seen = []
    for _ in range(4):
        status = desk.admin_status(people)
        seen.append([(row["issuer"], row["reason"]) for row in status["unmatched"]])
    expected = [("id:kestrel", "matches two issuers"), (KEY, "matches two issuers")]
    assert seen == [expected] * 4
    assert _identifiers(tmp_path) == []


# 6, 8, 9. Input, no store, no names


def test_a_lone_surrogate_in_a_mapping_or_alias_is_refused_not_raised(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketFileError

    desk, _ = _ready(tmp_path)
    with pytest.raises(MarketFileError):
        desk.set_aliases([{"name": "bad\ud800", "borrower_name": "b"}])
    with pytest.raises(MarketFileError):
        desk.set_mapping([{"tab": "bad\ud800", "l1": "Communications", "l2": "Media"}])
    assert desk.admin_status()["aliases"] == []


def test_before_any_store_exists_the_issuers_are_unmatched_and_nothing_is_written(
    tmp_path: Path,
) -> None:
    desk = _second_desk(tmp_path)
    status = desk.admin_status(_issuers())
    assert status["unmatched"] == [{"issuer": KEY, "name": NORTHBRIDGE, "reason": "no RV book row"}]
    assert status["unmatched_borrowers"] == []
    assert not (tmp_path / "root" / "_engine" / "market.sqlite").exists()


def test_an_unmatched_issuer_with_no_names_has_no_name(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketIssuer

    desk, _ = _ready(tmp_path)
    status = desk.admin_status((MarketIssuer("id:nameless", ""),))
    assert status["unmatched"] == [
        {"issuer": "id:nameless", "name": None, "reason": "no RV book row"}
    ]


# 4. The book of the read that started last wins, whatever the stamps say


def test_a_read_that_started_earlier_never_replaces_the_book_of_one_that_started_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow import rv_book

    folder = tmp_path / "books"
    folder.mkdir()
    first = build_rv_book(folder / "book.xlsx")
    renamed = build_rv_book(
        folder / "renamed.xlsx", edits={"telecoms": {(15, "Borrower Name"): "Renamed Inc"}}
    )
    ahead = _second_desk(tmp_path, Clock(START + timedelta(minutes=10)))
    behind = _second_desk(tmp_path, Clock(START))
    from react_frontend.market import Options

    ahead.configure(Options(str(first), 60, True))
    real = rv_book.read_rv_book
    held, go = threading.Event(), threading.Event()

    def read(path: Any, *, read_at: datetime) -> Any:
        found = real(path, read_at=read_at)
        if threading.current_thread().name == "ahead":
            held.set()
            assert go.wait(5)
        return found

    monkeypatch.setattr(rv_book, "read_rv_book", read)
    thread = threading.Thread(target=ahead.refresh_due, name="ahead", daemon=True)
    thread.start()
    assert held.wait(5)
    renamed.replace(first)
    _exec(tmp_path, "UPDATE state SET read_requested = 1")
    behind.refresh_due()  # starts later (seq 2), stamped earlier, reads the renamed book
    go.set()
    thread.join(5)
    name = ahead.snapshot().book.tab("telecoms").rows[15].values["Borrower Name"].value
    assert name == "Renamed Inc"
    assert _query(tmp_path, "SELECT book_seq FROM state") == [(2,)]
    assert len(ahead.admin_status()["history"]) == 2


def test_a_read_after_the_clock_was_set_back_replaces_the_later_stamped_book(
    tmp_path: Path,
) -> None:
    clock = Clock()
    desk, _ = _ready(tmp_path, clock)
    clock.now = START - timedelta(minutes=10)
    _exec(tmp_path, "UPDATE state SET read_requested = 1")
    desk.refresh_due()
    assert desk.snapshot().read_at == (START - timedelta(minutes=10)).isoformat()
    assert desk.snapshot().stale is False
    assert _query(tmp_path, "SELECT book_seq FROM state") == [(2,)]


# 10. The killers of the surviving mutants (mx-invariants probe p7)


def test_a_read_that_commits_between_the_match_and_the_write_is_not_overwritten_by_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # M07 (I13, the book half)
    clock = Clock()
    desk, book = _ready(tmp_path, clock)
    renamed = build_rv_book(
        book.with_name("renamed.xlsx"), edits={"telecoms": {(15, "Borrower Name"): "Renamed Inc"}}
    )
    desk.set_aliases(_alias())
    real, hit = desk._snapshot_of, []

    def snapshot_of(stored: Any) -> Any:
        found = real(stored)
        if not hit:
            hit.append(1)
            renamed.replace(book)
            _exec(tmp_path, "UPDATE state SET read_requested = 1")
            clock.now += timedelta(seconds=1)
            desk.refresh_due()
        return found

    monkeypatch.setattr(desk, "_snapshot_of", snapshot_of)
    desk.admin_status(_issuers())
    assert [row[2] for row in _identifiers(tmp_path)] == [18]


def test_a_switch_turned_off_while_the_check_is_being_set_up_refuses_it_and_sends_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # M15 (I10)
    from deploy_workflow.market_file import MarketFileError

    fake = _Fake()
    _transport(monkeypatch, fake)
    desk, _ = _ready(tmp_path)
    desk.set_openfigi(True)
    real, hit = desk._snapshot_of, []

    def snapshot_of(stored: Any) -> Any:
        found = real(stored)
        if not hit:
            hit.append(1)
            desk.set_openfigi(False)
        return found

    monkeypatch.setattr(desk, "_snapshot_of", snapshot_of)
    with pytest.raises(MarketFileError):
        desk.start_check(_issuers())
    assert fake.calls == []


def test_a_run_after_a_stopped_run_sends_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # M28 (a stop event for each run)
    fake = _Fake(block_first=True)
    _transport(monkeypatch, fake)
    desk, _ = _ready(tmp_path)
    desk.set_openfigi(True)
    desk.start_check(_issuers())
    assert fake.entered.wait(5)
    desk.set_openfigi(False)
    fake.release.set()
    _wait_idle(desk)
    sent = len(fake.calls)
    desk.set_openfigi(True)
    desk.start_check(_issuers())
    _wait_idle(desk)
    assert len(fake.calls) > sent


def test_a_check_over_names_it_already_has_sends_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # M27 (the previous results are carried)
    fake = _Fake()
    _transport(monkeypatch, fake)
    desk, _ = _ready(tmp_path)
    desk.set_openfigi(True)
    desk.start_check(_issuers())
    _wait_idle(desk)
    sent = len(fake.calls)
    assert sent
    desk.start_check(_issuers())
    _wait_idle(desk)
    assert len(fake.calls) == sent


def test_a_stop_ends_a_sixty_second_retry_wait_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # M11 (liveness)
    fake = _Fake(status=429)
    _transport(monkeypatch, fake)
    desk, _ = _ready(tmp_path)
    desk.set_openfigi(True)
    desk.start_check(_issuers())
    assert fake.entered.wait(5)
    desk.set_openfigi(False)
    assert desk._check_thread is not None
    desk._check_thread.join(2)
    assert not desk._check_thread.is_alive()


def test_a_failed_attempt_that_started_last_makes_the_book_stale_whatever_its_clock(
    tmp_path: Path,
) -> None:  # M32 (I6 with the attempt sequence)
    from react_frontend.market import Options

    folder = tmp_path / "books"
    folder.mkdir()
    book = build_rv_book(folder / "book.xlsx")
    ahead = _second_desk(tmp_path, Clock(START + timedelta(minutes=30)))
    behind = _second_desk(tmp_path, Clock(START))
    ahead.configure(Options(str(book), 60, True))
    ahead.refresh_due()
    book.unlink()
    behind.refresh_due()  # its clock is before the other's attempt: it reads, and fails
    assert ahead.snapshot().stale is True
    assert ahead.admin_status()["last_error"] is not None


def test_a_read_is_due_one_interval_after_the_attempt_that_started_last(tmp_path: Path) -> None:
    clock = Clock()  # M34 (L1 due)
    desk, _ = _ready(tmp_path, clock)
    clock.now = START + timedelta(minutes=60)
    desk.refresh_due()
    clock.now = START - timedelta(minutes=30)
    desk.refresh_due()  # every attempt is later than the clock, so this one reads
    clock.now = START + timedelta(minutes=31)  # 61 minutes after it
    before = len(_query(tmp_path, "SELECT id FROM reads"))
    desk.refresh_due()
    assert len(_query(tmp_path, "SELECT id FROM reads")) == before + 1


# --- Fix round 2 ------------------------------------------------------------------------------


def _gated(calls: list[int], gates: dict[int, threading.Event], reached: dict[int, Any]) -> Any:
    from deploy_workflow.openfigi_check import Reply

    def post(body: bytes, headers: Mapping[str, str], **_: Any) -> Any:
        figis = json.loads(body)
        calls.append(1)
        number = len(calls)
        if number in reached:
            reached[number].set()
        if number in gates:
            assert gates[number].wait(5)
        items = [
            {"data": [{"figi": j["idValue"], "name": "x", "marketSector": "Corp"}]} for j in figis
        ]
        return Reply(200, {}, json.dumps(items).encode())

    return post


def _gate_transport(monkeypatch: pytest.MonkeyPatch, numbers: tuple[int, ...]) -> Any:
    from deploy_workflow import openfigi_check

    gates = {n: threading.Event() for n in numbers}
    reached = {n: threading.Event() for n in numbers}
    monkeypatch.setattr(openfigi_check, "_post", _gated([], gates, reached))
    monkeypatch.setattr(openfigi_check, "UNKEYED_SPACING", 0.0)
    monkeypatch.delenv("OPENFIGI_API_KEY", raising=False)
    return gates, reached


# 1. The marker has a heartbeat: a dead check's marker expires after five minutes


def test_a_marker_not_seen_for_five_minutes_is_a_dead_checks_and_a_new_check_may_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from react_frontend.market import CheckRunning

    _transport(monkeypatch, _Fake())
    desk, _ = _ready(tmp_path)
    desk.set_openfigi(True)
    seen = (START - timedelta(minutes=4)).isoformat()
    _exec(tmp_path, "UPDATE state SET check_started = ?, check_seen = ?", seen, seen)
    assert desk.admin_status(_issuers())["openfigi"]["state"] == "running"
    with pytest.raises(CheckRunning):
        desk.start_check(_issuers())
    seen = (START - timedelta(minutes=6)).isoformat()
    _exec(tmp_path, "UPDATE state SET check_seen = ?", seen)
    assert desk.admin_status(_issuers())["openfigi"]["state"] == "idle"
    with caplog.at_level(logging.WARNING):
        desk.start_check(_issuers())
    assert "expired" in caplog.text
    _wait_idle(desk)


def test_a_live_checks_heartbeat_keeps_a_second_desk_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend.market import CheckRunning, RvDesk

    gates, reached = _gate_transport(monkeypatch, (2,))
    clock = Clock()
    desk, _ = _ready(tmp_path, clock)
    desk.set_openfigi(True)
    desk.start_check(_issuers())
    try:
        assert reached[2].wait(5)  # the second batch's heartbeat has run, at 10:00
        clock.now = START + timedelta(minutes=10)
        gates[2].set()
        for _ in range(500):  # the third batch's heartbeat stamps 10:10
            if _query(tmp_path, "SELECT check_seen FROM state")[0][0] != START.isoformat():
                break
            threading.Event().wait(0.01)
    finally:
        gates[2].set()
    _wait_idle(desk)
    other = RvDesk(tmp_path / "root", Clock(START + timedelta(minutes=11)))
    seen = (START + timedelta(minutes=10)).isoformat()
    _exec(tmp_path, "UPDATE state SET check_started = ?, check_seen = ?", START.isoformat(), seen)
    with pytest.raises(CheckRunning):  # started 11 minutes ago, but seen one minute ago
        other.start_check(_issuers())


def test_a_marker_stamped_at_the_start_is_stamped_again_by_each_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gates, reached = _gate_transport(monkeypatch, (2, 3))
    clock = Clock()
    desk, _ = _ready(tmp_path, clock)
    desk.set_openfigi(True)
    desk.start_check(_issuers())
    try:
        assert reached[2].wait(5)
        started, seen = _query(tmp_path, "SELECT check_started, check_seen FROM state")[0]
        assert started == START.isoformat()
        assert seen == START.isoformat()
        clock.now = START + timedelta(minutes=2)
        gates[2].set()
        assert reached[3].wait(5)  # the third batch's heartbeat has run, at 10:02
        marks = _query(tmp_path, "SELECT check_started, check_seen FROM state")[0]
        assert marks == (START.isoformat(), clock.now.isoformat())
    finally:
        gates[2].set()
        gates[3].set()
    _wait_idle(desk)


# 6. N04, N10, N20


def test_a_marker_retaken_after_expiry_is_not_cleared_by_the_old_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend.market import RvDesk

    gates, reached = _gate_transport(monkeypatch, (1, 2))
    old, _ = _ready(tmp_path)
    old.set_openfigi(True)
    old.start_check(_issuers())
    try:
        assert reached[1].wait(5)
        later = RvDesk(tmp_path / "root", Clock(START + timedelta(minutes=10)))
        later.start_check(_issuers())  # the old marker is ten minutes unseen: taken over
        assert reached[2].wait(5)
        taken = _query(tmp_path, "SELECT check_started FROM state")[0][0]
        assert taken == (START + timedelta(minutes=10)).isoformat()
        old._end_check()  # the old owner finishes late
        assert _query(tmp_path, "SELECT check_started FROM state")[0][0] == taken
    finally:
        for gate in gates.values():
            gate.set()
    _wait_idle(old)
    later._check_thread.join(5)  # no thread outlives the patched transport


def test_two_desks_reaching_the_marking_together_give_a_check_and_a_refusal_never_a_lock_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from react_frontend.market import CheckRunning

    fake = _Fake(block_first=True)
    _transport(monkeypatch, fake)
    first, _ = _ready(tmp_path)
    first.set_openfigi(True)
    other = _second_desk(tmp_path)
    barrier = threading.Barrier(2)
    for desk in (first, other):
        real = desk._begin_check

        def begin(matched: Any, real: Any = real) -> Any:
            barrier.wait(5)
            return real(matched)

        monkeypatch.setattr(desk, "_begin_check", begin)
    outcomes: list[str] = []

    def start(desk: Any) -> None:
        try:
            desk.start_check(_issuers())
            outcomes.append("started")
        except CheckRunning:
            outcomes.append("running")
        except Exception as error:  # noqa: BLE001 (recorded for the assertion)
            outcomes.append(f"{type(error).__name__}: {error}")

    threads = [threading.Thread(target=start, args=(d,), daemon=True) for d in (first, other)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(8)
    fake.release.set()
    assert sorted(outcomes) == ["running", "started"]
    _wait_idle(first)


def test_a_naming_edit_that_leaves_the_rows_alone_still_records_its_inputs(
    tmp_path: Path,
) -> None:
    clock = Clock()
    desk, book = _ready(tmp_path, clock)
    desk.set_aliases(_alias())
    assert desk.admin_status(_issuers())["unmatched"] == []
    desk.set_aliases([*_alias(), {"name": NORTHBRIDGE, "borrower_name": "Ghost Holdings Ltd"}])
    desk.admin_status(_issuers())
    both = {(15, "Borrower Name"): "Renamed Inc", (16, "Borrower Name"): "Renamed Inc"}
    renamed = build_rv_book(book.with_name("renamed.xlsx"), edits={"telecoms": both})
    renamed.replace(book)
    clock.now += timedelta(minutes=60)
    desk.refresh_due()
    assert desk.admin_status(_issuers())["unmatched"] == []  # still bound by the stored FIGIs


# 2. A binding held by FIGI is not dropped while another issuer reaches the same rows


def test_a_figi_binding_survives_a_second_issuer_reaching_its_rows_and_returns_when_it_leaves(
    tmp_path: Path,
) -> None:
    from deploy_workflow.market_file import MarketIssuer

    clock = Clock()
    desk, book = _ready(tmp_path, clock)
    desk.set_aliases(_alias())
    desk.admin_status(_issuers())
    both_rows = {
        (15, "Borrower Name"): "Kestrel Ridge Holdco",
        (16, "Borrower Name"): "Kestrel Ridge Holdco",
    }
    renamed = build_rv_book(book.with_name("renamed.xlsx"), edits={"telecoms": both_rows})
    renamed.replace(book)
    clock.now += timedelta(minutes=60)
    desk.refresh_due()
    both = (*_issuers(), MarketIssuer("id:holdco", "Kestrel Ridge Holdco"))
    for _ in range(4):
        status = desk.admin_status(both)
        assert {(u["issuer"], u["reason"]) for u in status["unmatched"]} == {
            (KEY, "matches two issuers"),
            ("id:holdco", "matches two issuers"),
        }
        assert {row[0] for row in _identifiers(tmp_path)} == {KEY}
    status = desk.admin_status(_issuers())  # the conflict is gone
    assert status["unmatched"] == []
    assert {row[0] for row in _identifiers(tmp_path)} == {KEY}
    assert len(_identifiers(tmp_path)) == 2


# 3. One FIGI written on two issuers' rows; 4. a key that is not valid text


def test_one_figi_written_on_two_issuers_rows_leaves_both_unmatched_on_every_get(
    tmp_path: Path,
) -> None:
    from deploy_workflow.market_file import MarketIssuer

    desk, _ = _ready(tmp_path, edits={"telecoms": {(14, "FIGI"): "SYN01884PBNZ"}})
    people = (
        MarketIssuer("id:ridge", KESTREL),
        MarketIssuer("id:point", "Kestrel Point Holdco LLC"),
    )
    seen = [
        sorted((u["issuer"], u["reason"]) for u in desk.admin_status(people)["unmatched"])
        for _ in range(4)
    ]
    assert seen[0] == [("id:point", "matches two issuers"), ("id:ridge", "matches two issuers")]
    assert seen == [seen[0]] * 4
    assert _identifiers(tmp_path) == []


def test_an_issuer_key_that_will_not_encode_is_skipped_and_logged_not_raised(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from deploy_workflow.market_file import MarketIssuer

    desk, _ = _ready(tmp_path)
    desk.set_aliases(_alias())
    with caplog.at_level(logging.WARNING):
        status = desk.admin_status((MarketIssuer("id:\udc80", "Nobody"), *_issuers()))
    assert status["unmatched"] == []
    assert len(_identifiers(tmp_path)) == 2
    assert "not valid text" in caplog.text
    json.dumps(status)


# 8. No SQL is built by formatting


def test_the_catalog_writers_build_no_sql_by_formatting() -> None:
    import inspect

    from react_frontend import market

    source = inspect.getsource(market.RvDesk._write_catalog)
    assert 'f"' not in source
    assert ".format(" not in source


# 9. The snapshot carries the latest attempt's error


def test_the_snapshot_carries_the_latest_attempts_error_beside_the_last_good_stamp(
    tmp_path: Path,
) -> None:
    clock = Clock()
    desk, book = _ready(tmp_path, clock)
    assert desk.snapshot().last_error is None
    good = desk.snapshot().read_at
    held = book.read_bytes()
    book.write_bytes(b"not a workbook")
    clock.now += timedelta(minutes=60)
    desk.refresh_due()
    snapshot = desk.snapshot()
    assert snapshot.read_at == good
    assert snapshot.stale is True
    assert snapshot.last_error == "RV book could not be parsed."
    book.write_bytes(held)
    clock.now += timedelta(minutes=60)
    desk.refresh_due()
    assert desk.snapshot().last_error is None
    assert desk.snapshot().stale is False


# --- Fix round 3 -------------------------------------------------------------------------------

POINT = ("id:point", "Kestrel Point Holdco LLC")
RIDGE = ("id:ridge", KESTREL)
TYPO = {"telecoms": {(14, "FIGI"): "SYN01884PBNZ"}}
POINT_ROW = ("id:point", "telecoms", 16, "SYN8403014", "SYN01VSK7VW7")
RIDGE_ROWS = {
    ("id:ridge", "telecoms", 17, "SYN8256223", "SYN01884PBNZ"),
    ("id:ridge", "telecoms", 18, "SYN6321352", "SYN01XC2X70H"),
}
TWO = "matches two issuers"


def _given(*pairs: tuple[str, str]) -> tuple[Any, ...]:
    from deploy_workflow.market_file import MarketIssuer

    return tuple(MarketIssuer(key, name) for key, name in pairs)


def _reread(desk: Any, clock: Clock, book: Path, **edits: Any) -> None:
    """Rebuild the workbook with these edits and read it again an hour later."""
    renamed = build_rv_book(book.with_name("next.xlsx"), **edits)
    renamed.replace(book)
    clock.now += timedelta(minutes=60)
    desk.refresh_due()


def _unmatched(desk: Any, given: tuple[Any, ...]) -> list[tuple[str, str]]:
    return sorted((u["issuer"], u["reason"]) for u in desk.admin_status(given)["unmatched"])


def test_a_figi_typed_onto_another_issuers_row_leaves_both_unmatched_until_corrected(
    tmp_path: Path,
) -> None:
    clock = Clock()
    desk, book = _ready(tmp_path, clock)
    both = _given(RIDGE, POINT)
    assert _unmatched(desk, both) == []
    assert set(_identifiers(tmp_path)) == {POINT_ROW, *RIDGE_ROWS}
    _reread(desk, clock, book, edits=TYPO)
    for _ in range(3):
        assert _unmatched(desk, both) == [("id:point", TWO), ("id:ridge", TWO)]
        assert set(_identifiers(tmp_path)) == {POINT_ROW, *RIDGE_ROWS}
    _reread(desk, clock, book)
    assert _unmatched(desk, both) == []
    assert set(_identifiers(tmp_path)) == {POINT_ROW, *RIDGE_ROWS}


def test_an_issuer_unmatched_by_its_own_stored_figi_still_claims_it_against_a_name_match(
    tmp_path: Path,
) -> None:
    clock = Clock()
    desk, book = _ready(tmp_path, clock)
    assert _unmatched(desk, _given(RIDGE)) == []
    both = _given(RIDGE, POINT)
    _reread(desk, clock, book, edits={"telecoms": {(15, "Borrower Name"): POINT[1]}})
    for _ in range(3):
        assert _unmatched(desk, both) == [("id:point", TWO), ("id:ridge", TWO)]
        assert set(_identifiers(tmp_path)) == RIDGE_ROWS
    _reread(desk, clock, book)
    assert _unmatched(desk, both) == []
    assert set(_identifiers(tmp_path)) == {POINT_ROW, *RIDGE_ROWS}


def test_a_figi_typed_onto_a_lone_issuers_row_does_not_bind_it_to_the_other_borrowers_row(
    tmp_path: Path,
) -> None:
    clock = Clock()
    desk, book = _ready(tmp_path, clock)
    only = _given(POINT)
    assert _unmatched(desk, only) == []
    _reread(desk, clock, book, edits=TYPO)
    for _ in range(3):
        assert _unmatched(desk, only) == [("id:point", TWO)]
        assert _identifiers(tmp_path) == [POINT_ROW]
    _reread(desk, clock, book)
    assert _unmatched(desk, only) == []
    assert _identifiers(tmp_path) == [POINT_ROW]


class _Takeover:
    """Two desks on one store; each check thread is named `old` or `new`, and each name's first
    request can wait on its own gate."""

    def __init__(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gated: tuple[str, ...]
    ) -> None:
        from deploy_workflow import openfigi_check
        from react_frontend.market import RvDesk

        self.by: list[str] = []
        self.gates = {name: threading.Event() for name in gated}
        self.reached = {name: threading.Event() for name in ("old", "new")}
        self._seen: set[str] = set()
        self._lock = threading.Lock()
        fake = _Fake()

        def post(body: bytes, headers: Mapping[str, str], **kw: Any) -> Any:
            name = threading.current_thread().name
            with self._lock:
                self.by.append(name)
                first = name not in self._seen
                self._seen.add(name)
            if first and name in self.reached:
                self.reached[name].set()
            if first and name in self.gates:
                assert self.gates[name].wait(5), "the test never released the transport"
            return fake(body, headers, **kw)

        monkeypatch.setattr(openfigi_check, "_post", post)
        monkeypatch.setattr(openfigi_check, "UNKEYED_SPACING", 0.0)
        monkeypatch.delenv("OPENFIGI_API_KEY", raising=False)
        self.old, _ = _ready(tmp_path)
        self.old.set_openfigi(True)
        self.new = RvDesk(tmp_path / "root", Clock(START + timedelta(minutes=10)))
        for desk, name in ((self.old, "old"), (self.new, "new")):
            self._name(desk, name)

    @staticmethod
    def _name(desk: Any, name: str) -> None:
        original = desk._run_check

        def run(*args: Any, **kwargs: Any) -> None:
            threading.current_thread().name = name
            original(*args, **kwargs)

        desk._run_check = run

    def start_both(self) -> None:
        self.old.start_check(_issuers())
        assert self.reached["old"].wait(5)
        self.new.start_check(_issuers())  # the old mark is ten minutes unseen: taken over
        assert self.reached["new"].wait(5)

    def finish(self) -> None:
        for gate in self.gates.values():
            gate.set()
        for desk in (self.old, self.new):
            if desk._check_thread is not None:
                desk._check_thread.join(5)


def _ran_at(tmp_path: Path) -> str | None:
    rows = _query(tmp_path, "SELECT ran_at FROM check_runs")
    return str(rows[0][0]) if rows else None


def test_a_check_whose_mark_was_taken_over_sends_no_further_request_and_stores_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    run = _Takeover(tmp_path, monkeypatch, ("old", "new"))
    taken = (START + timedelta(minutes=10)).isoformat()
    try:
        run.start_both()
        with caplog.at_level(logging.WARNING):
            run.gates["old"].set()
            run.old._check_thread.join(5)
        assert not run.old._check_thread.is_alive()
        assert run.by.count("old") == 1
        assert _query(tmp_path, "SELECT count(*) FROM check_runs") == [(0,)]
        assert _query(tmp_path, "SELECT count(*) FROM figi_checks") == [(0,)]
        assert _query(tmp_path, "SELECT check_started FROM state") == [(taken,)]
        assert "lost its running mark" in caplog.text
    finally:
        run.finish()
    assert _ran_at(tmp_path) == taken


def test_a_check_whose_mark_was_cleared_by_a_later_check_stores_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _Takeover(tmp_path, monkeypatch, ("old",))
    taken = (START + timedelta(minutes=10)).isoformat()
    try:
        run.start_both()
        run.new._check_thread.join(5)  # the later check runs to its end and clears the mark
        assert not run.new._check_thread.is_alive()
        assert _query(tmp_path, "SELECT check_started FROM state") == [(None,)]
        assert _ran_at(tmp_path) == taken
    finally:
        run.finish()
    assert run.by.count("old") == 1
    assert _ran_at(tmp_path) == taken


def test_a_lone_surrogate_in_an_issuer_name_or_alias_is_left_out_and_the_reply_encodes(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from deploy_workflow.market_file import MarketIssuer

    desk, _ = _ready(tmp_path)
    given = (
        MarketIssuer("id:bad", "Bad \udc80 Name"),
        MarketIssuer("id:alias", " ", ("Alias \ud800",)),
    )
    with caplog.at_level(logging.WARNING):
        status = desk.admin_status(given)
    assert status["unmatched"] == [
        {"issuer": "id:bad", "name": None, "reason": "no RV book row"},
        {"issuer": "id:alias", "name": None, "reason": "no RV book row"},
    ]
    json.dumps(status, ensure_ascii=False).encode("utf-8")
    assert "name that is not valid text" in caplog.text


# --- clear_binding: what the answer key K-CB leaves open (L-S4b2) --------------------------------


def test_a_clear_and_an_alias_edit_racing_both_commit_and_each_raises_the_version(
    tmp_path: Path,
) -> None:
    """Key gap: the key checks one clear against one matching pass, not a clear against another
    admin write. Two threads release together; both transactions must commit (no lost update)."""
    desk, _ = _ready(tmp_path)
    other = _second_desk(tmp_path)  # no shared in-process lock: the database lock orders them
    before = int(_query(tmp_path, "SELECT catalog_version FROM state")[0][0])
    go, errors = threading.Event(), []

    def run(action: Any) -> None:
        try:
            assert go.wait(5)
            action()
        except BaseException as error:  # noqa: BLE001 (handed to the test thread, not hidden)
            errors.append(error)

    threads = [
        threading.Thread(target=run, args=(action,), daemon=True)
        for action in (lambda: desk.set_aliases(_alias()), lambda: other.clear_binding(KEY))
    ]
    for thread in threads:
        thread.start()
    go.set()
    for thread in threads:
        thread.join(5)
    assert not any(thread.is_alive() for thread in threads)
    assert errors == []
    assert _query(tmp_path, "SELECT catalog_version FROM state") == [(before + 2,)]
    assert _query(tmp_path, "SELECT name, borrower_name FROM aliases") == [(NORTHBRIDGE, KESTREL)]


def _bind_northbridge(tmp_path: Path) -> tuple[Any, Path]:
    desk, book = _ready(tmp_path)
    desk.set_aliases(_alias())
    desk.admin_status(_issuers())
    assert len(_identifiers(tmp_path)) > 0
    assert _query(tmp_path, "SELECT issuer FROM name_inputs") == [(KEY,)]
    return desk, book


@pytest.mark.parametrize(
    "padded",
    [
        f" {KEY}",
        f"{KEY} ",
        f"  {KEY}  ",
        f"\u00a0{KEY}\u00a0",
        f"{KEY}\n",
        f"\t{KEY}",
        f"{KEY}\u3000",
    ],
    ids=repr,
)
def test_a_clear_key_that_differs_from_its_trimmed_form_is_refused_with_no_change(
    tmp_path: Path, padded: str
) -> None:
    """The clear matches the stored key exactly; a padded key could name another issuer."""
    from deploy_workflow.market_file import MarketFileError

    desk, _ = _bind_northbridge(tmp_path)
    held = _query(tmp_path, "SELECT * FROM identifiers")
    inputs = _query(tmp_path, "SELECT * FROM name_inputs")
    version = _query(tmp_path, "SELECT catalog_version FROM state")
    with pytest.raises(MarketFileError) as refused:
        desk.clear_binding(padded)
    assert KEY not in str(refused.value)
    assert str(tmp_path) not in str(refused.value)
    assert _query(tmp_path, "SELECT * FROM identifiers") == held
    assert _query(tmp_path, "SELECT * FROM name_inputs") == inputs
    assert _query(tmp_path, "SELECT catalog_version FROM state") == version


def test_a_stored_key_longer_than_the_admin_text_limit_can_be_cleared(tmp_path: Path) -> None:
    desk, _ = _bind_northbridge(tmp_path)
    long_key = "k" * 205
    _exec(
        tmp_path,
        "INSERT INTO identifiers VALUES (?, 'telecoms', 1, NULL, 'SYN000000001', 'x')",
        long_key,
    )
    _exec(tmp_path, "INSERT INTO name_inputs VALUES (?, '[]')", long_key)
    kept = _query(tmp_path, f"SELECT * FROM identifiers WHERE issuer = '{KEY}'")
    desk.clear_binding(long_key)
    assert _query(tmp_path, f"SELECT * FROM identifiers WHERE issuer = '{long_key}'") == []
    assert _query(tmp_path, f"SELECT * FROM name_inputs WHERE issuer = '{long_key}'") == []
    assert _query(tmp_path, f"SELECT * FROM identifiers WHERE issuer = '{KEY}'") == kept
    assert _query(tmp_path, "SELECT issuer FROM name_inputs") == [(KEY,)]
    desk.clear_binding(KEY)  # an exact key clears, in both tables
    assert _identifiers(tmp_path) == []
    assert _query(tmp_path, "SELECT * FROM name_inputs") == []


# --- clear_binding and the catalogue writers: the version row is checked (mx-adversary F2) -------


@pytest.mark.parametrize("writer", ["clear", "aliases", "mapping"])
def test_a_store_with_no_state_row_refuses_a_write_that_cannot_raise_the_version(
    tmp_path: Path, writer: str
) -> None:
    desk, _ = _bind_northbridge(tmp_path)
    held = _query(tmp_path, "SELECT * FROM identifiers")
    inputs = _query(tmp_path, "SELECT * FROM name_inputs")
    aliases = _query(tmp_path, "SELECT * FROM aliases")
    mapping = _query(tmp_path, "SELECT * FROM mapping")
    _exec(tmp_path, "DELETE FROM state")
    action = {
        "clear": lambda: desk.clear_binding(KEY),
        "aliases": lambda: desk.set_aliases([]),
        "mapping": lambda: desk.set_mapping([]),
    }[writer]
    with pytest.raises(sqlite3.DatabaseError):
        action()
    assert _query(tmp_path, "SELECT * FROM identifiers") == held
    assert _query(tmp_path, "SELECT * FROM name_inputs") == inputs
    assert _query(tmp_path, "SELECT * FROM aliases") == aliases
    assert _query(tmp_path, "SELECT * FROM mapping") == mapping


# --- clear_binding: atomic across two desks, and the version alone overtakes a pass --------------


def test_a_reader_on_a_second_desk_paused_inside_the_clear_sees_a_consistent_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The clear's second delete starts (its first has run, uncommitted if it is one transaction);
    a reader on another desk then reads the store. It must see the pair as it was, never the
    identifiers gone with the name inputs still held."""
    desk, _ = _bind_northbridge(tmp_path)
    other = _second_desk(tmp_path)
    seen: list[tuple[bool, bool]] = []
    real = desk._connect

    def trace(statement: str) -> None:
        if statement.startswith("DELETE FROM name_inputs") and not seen:
            stored = other._stored(history=False)
            assert stored is not None
            seen.append(
                (
                    any(row["issuer"] == KEY for row in stored.identifiers),
                    any(row["issuer"] == KEY for row in stored.inputs),
                )
            )

    def connect() -> sqlite3.Connection:
        db = real()
        db.set_trace_callback(trace)
        return db

    monkeypatch.setattr(desk, "_connect", connect)
    desk.clear_binding(KEY)
    monkeypatch.undo()
    assert seen == [(True, True)]
    after = other._stored(history=False)
    assert after is not None
    assert [row for row in after.identifiers if row["issuer"] == KEY] == []
    assert [row for row in after.inputs if row["issuer"] == KEY] == []


def test_a_clear_that_changes_no_content_still_overtakes_a_pass_by_the_version_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An A -> B -> A the public API can build: the store holds no identifiers (A); a pass reads it
    and matches; a clear of an unbound key (B) raises only `catalog_version`; the store's rows are
    then the ones the pass read. The content comparison alone would let the pass write; the
    version check refuses it, and the pass runs again."""
    desk, _ = _ready(tmp_path)
    desk.set_aliases(_alias())
    assert _identifiers(tmp_path) == []
    real = desk._snapshot_of
    passes: list[int] = []

    def snapshot_of(stored: Any) -> Any:
        found = real(stored)
        passes.append(1)
        if len(passes) == 1:
            desk.clear_binding("id:nobody")
            assert _identifiers(tmp_path) == []  # the content is as the pass read it
        return found

    monkeypatch.setattr(desk, "_snapshot_of", snapshot_of)
    desk.admin_status(_issuers())
    assert len(passes) == 2  # the first pass was refused by the version, the second wrote
    assert len(_identifiers(tmp_path)) == 2


@pytest.mark.parametrize(
    "column, value", [("tab", "X'00'"), ("line", "'seventeen'"), ("figi", "CAST(7 AS BLOB)")]
)
def test_a_corrupt_identifier_row_makes_the_status_with_bindings_a_database_error(
    tmp_path: Path, column: str, value: str
) -> None:
    desk, _ = _ready(tmp_path)
    desk.set_aliases(_alias())
    desk.admin_status(_issuers())
    _exec(tmp_path, f"UPDATE identifiers SET {column} = {value} WHERE rowid = 1")
    with pytest.raises(sqlite3.DatabaseError):
        desk.admin_status(_issuers(), rematch=False)


def test_a_status_without_rematch_shows_the_cleared_binding_and_writes_nothing(
    tmp_path: Path,
) -> None:
    desk, _ = _ready(tmp_path)
    desk.set_aliases(_alias())
    assert [b["issuer"] for b in desk.admin_status(_issuers())["bindings"]] == [KEY]
    desk.clear_binding(KEY)
    for _ in range(2):  # repeated replies still do not rebind
        assert desk.admin_status(_issuers(), rematch=False)["bindings"] == []
        assert _identifiers(tmp_path) == []
    assert [b["issuer"] for b in desk.admin_status(_issuers())["bindings"]] == [KEY]
    assert len(_identifiers(tmp_path)) == 2


# --- bindings: stored FIGIs only, book order, the path where nothing was written (L-S4b2 Lows) --


def _rows_of(status: dict[str, Any]) -> list[tuple[str, int]]:
    (binding,) = status["bindings"]
    return [(row["tab"], row["line"]) for row in binding["rows"]]


def test_an_issuer_matched_by_name_on_rows_with_blank_figis_is_not_a_binding(
    tmp_path: Path,
) -> None:
    blank = {(15, "FIGI"): None, (16, "FIGI"): None}
    desk, _ = _ready(tmp_path, edits={"telecoms": blank})
    desk.set_aliases(_alias())
    status = desk.admin_status(_issuers())
    assert status["unmatched"] == []  # matched by name
    assert [row[0] for row in _identifiers(tmp_path)] == [KEY, KEY]  # rows stored, no FIGI
    assert status["bindings"] == []


def test_the_rows_of_a_binding_follow_the_books_tab_order_across_tabs(tmp_path: Path) -> None:
    both = {"software": {(0, "Borrower Name"): KESTREL}}
    desk, _ = _ready(tmp_path, edits=both)
    desk.set_aliases(_alias())
    status = desk.admin_status(_issuers())
    assert _rows_of(status) == [("software", 2), ("telecoms", 17), ("telecoms", 18)]


def test_the_bindings_are_the_same_when_the_status_wrote_nothing(tmp_path: Path) -> None:
    desk, _ = _ready(tmp_path)
    desk.set_aliases(_alias())
    written = desk.admin_status(_issuers())  # this one writes the match
    before = _identifiers(tmp_path)
    for again in (desk.admin_status(_issuers()), desk.admin_status(_issuers(), rematch=False)):
        assert _identifiers(tmp_path) == before
        assert again["bindings"] == written["bindings"]
    assert written["bindings"][0]["figis"] != []
