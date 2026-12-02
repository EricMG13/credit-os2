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


def test_a_stored_figi_matches_first_even_after_the_alias_is_removed(tmp_path: Path) -> None:
    desk, _ = _ready(tmp_path)
    desk.set_aliases(_alias())
    desk.admin_status(_issuers())
    desk.set_aliases([])
    status = desk.admin_status(_issuers())
    assert status["unmatched"] == []  # O-14: the stored FIGIs find the rows before any name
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
    options = {
        "path": "",
        "interval_minutes": 60,
        "enabled": False,
        "bands": {"leverage": [5.5, 7.0]},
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
