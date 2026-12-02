"""S6-C5c K-S2: the saved-screen sector levels (`filters.sectorL1`, `filters.sectorL2`), the key
written before C9s (phase-c-plan.md section 3.9, section 6.2 K-S2, the C3-Q1 (a) ruling).

Every expected value is written by hand from the plan's rules and the cited lines, never read from
production output. Red today for the stated reason, until C9s lands; the tests marked PIN pass
today and must keep passing. Both cut-over files stay unedited:
`tests/test_screens_cutover_answer_key.py` and `tests/test_screens_rv_cutover.py`.

Plan item -> tests: 1 validator; 2 no read, no evaluation (H2 trap 1); 3 membership through a
read; 4 unknown is not out; 5 C3-Q1 (a), the sector input is known for every issuer with an entry
and a sector-only screen takes no silent first read; 6 an old record (H2 trap 2); 7 HTTP; 8 PIN,
screens skip spread (C-S4-T5b-L3); 9 a spread screen keeps its members, no leave (C-S4-T5b-L3).
"""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from signal_app import Live

from deploy_workflow.accounts import screens as store_mod
from deploy_workflow.accounts.screens import MarketMarks, ScreenError, Store
from react_frontend import screens
from tests.test_react_frontend_signal import call

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
READ_AT = "2026-12-01T08:00:00+00:00"
FEED = "rv-book"  # react_frontend/screens.py:91
COMMS = "Communications"


# ---- builders (hand-written shapes: the landed seven-key `market.sectors` entry, cm:373-390)


def _entry(l1: str, l2: str | None, reason: str | None = None, source: str = "tab mapping") -> Any:
    return {
        "l1": l1, "l2": l2, "l3": None, "subGroup": None, "source": source,
        "reason": reason, "tab": None if reason else "telecoms",
    }  # fmt: skip


def _unclassified(reason: str | None) -> dict[str, Any]:
    return _entry("Unclassified", None, reason, "none")


def _reply(
    names: list[str],
    sectors: dict[str, Any],
    matched: list[str],
    *,
    read: str | None = READ_AT,
    market: bool = True,
    **more: Any,
) -> dict[str, Any]:
    issuers = [
        {"key": k, "name": k.upper(), "sector": "Industrials", "runs": [{"pathway": "full"}]}
        for k in names
    ]
    reply: dict[str, Any] = {
        "issuers": issuers,
        "fields": [],
        "facts": [],
        "periodGroups": {"groups": [], "opens": None},
        **more,
    }
    reply["market"] = (
        {
            "readAt": read, "stale": False, "lastError": None, "instruments": [], "issuers": {},
            "sectors": sectors, "matched": matched,
        }
        if market
        else None
    )  # fmt: skip
    return reply


_FILTERS: dict[str, Any] = {
    "rating": None, "sector": [], "tenor": [], "ranges": {}, "trend": None,
    "pathway": [], "state": [], "news7d": False, "sectorL1": [], "sectorL2": [],
}  # fmt: skip


def _screen(**filters: Any) -> dict[str, Any]:
    return {
        "id": "s1",
        "name": "S",
        "periodGroup": None,
        "filters": {**_FILTERS, **filters},
        "notify": {"membership": True, "levels": [], "news": False},
    }


def _baseline(*members: str) -> dict[str, Any]:
    return {
        "at": "2026-12-01T07:00:00+00:00", "group": None, "members": sorted(members),
        "names": {k: k.upper() for k in sorted(members)}, "values": {}, "stories": {},
        "feed": FEED,
    }  # fmt: skip


def _record(**filters: Any) -> dict[str, Any]:
    return {
        "name": "S", "view": "grid", "columns": ["a"], "sort": None, "shared": False,
        "filters": filters, "notify": {"membership": True, "levels": [], "news": False},
    }  # fmt: skip


# ---- 1. the validator (accounts/screens.py `_filters`)


def test_a_record_with_both_keys_is_accepted_and_returned_with_them() -> None:
    clean = store_mod.validate(_record(sectorL1=[COMMS, "Energy"], sectorL2=["Telecommunications"]))
    assert clean["filters"]["sectorL1"] == [COMMS, "Energy"]
    assert clean["filters"]["sectorL2"] == ["Telecommunications"]


def test_a_record_with_neither_key_is_returned_with_both_empty() -> None:
    filters = store_mod.validate(_record(sector=["Aerospace"]))["filters"]
    assert filters["sectorL1"] == [] and filters["sectorL2"] == []
    assert store_mod.validate({**_record(), "filters": None})["filters"]["sectorL1"] == []


@pytest.mark.parametrize("key", ["sectorL1", "sectorL2"])
def test_the_limits_of_a_sector_level_list_are_the_sector_lists(key: str) -> None:
    longest = "x" * store_mod.MAX_NAME
    full = [str(n) for n in range(store_mod.MAX_VALUES)]
    assert store_mod.validate(_record(**{key: [longest]}))["filters"][key] == [longest]
    assert store_mod.validate(_record(**{key: full}))["filters"][key] == full


@pytest.mark.parametrize("key", ["sectorL1", "sectorL2"])
@pytest.mark.parametrize(
    "bad",
    [
        pytest.param("Communications", id="a text, not a list"),
        pytest.param(None, id="null, not a list"),
        pytest.param({"a": 1}, id="an object, not a list"),
        pytest.param([""], id="an empty text"),
        pytest.param(["Comm\x07unications"], id="a control character"),
        pytest.param(["x" * (store_mod.MAX_NAME + 1)], id="a text over MAX_NAME"),
        pytest.param([str(n) for n in range(store_mod.MAX_VALUES + 1)], id="over MAX_VALUES"),
        pytest.param([COMMS, 7], id="a non-text entry"),
    ],
)
def test_a_malformed_sector_level_list_is_refused_as_a_value_not_as_an_unknown_key(
    key: str, bad: Any
) -> None:
    with pytest.raises(ScreenError) as refused:
        store_mod.validate(_record(**{key: bad}))
    # Today both keys are refused as unknown keys; the refusal must be about the value.
    assert "unknown key" not in str(refused.value)


def test_sector_l3_is_still_an_unknown_key() -> None:  # PIN: passes today
    with pytest.raises(ScreenError, match="unknown key: 'sectorL3'"):
        store_mod.validate(_record(sectorL3=["Cable"]))


# ---- 2. H2 trap 1: no read, no evaluation


@pytest.mark.parametrize(
    "reply",
    [
        pytest.param(_reply(["a", "b"], {}, [], market=False), id="market is null"),
        pytest.param(
            _reply(
                ["a", "b"],
                {k: _unclassified("no RV book read") for k in "ab"},
                [],
                read=None,
            ),
            id="readAt is null",
        ),
    ],
)
def test_a_sector_screen_with_a_baseline_is_not_evaluated_without_a_market_read(
    reply: dict[str, Any],
) -> None:
    marks = MarketMarks(pending=frozenset(), matched=frozenset({"a", "b"}))
    screen = _screen(sectorL1=[COMMS])
    assert screens.evaluate(screen, reply, None, _baseline("a", "b"), NOW, marks) is None


def test_the_skip_is_logged_as_a_missing_read_at_info(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="react_frontend.screens")
    screens._log_skip("s1", _screen(sectorL1=[COMMS]), _reply(["a"], {}, [], market=False), None)
    assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
        (
            logging.INFO,
            "Screen s1 was not evaluated: it needs market data; no market read is available.",
        )
    ]


def test_the_skip_is_logged_as_an_unreadable_store_at_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger="react_frontend.screens")
    reply = _reply(["a"], {}, [], market=False, marketError="market data unavailable")
    screens._log_skip("s1", _screen(sectorL2=["Media"]), reply, None)
    assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
        (
            logging.WARNING,
            (
                "Screen s1 was not evaluated: it needs market data; "
                "the market store could not be read."
            ),
        )
    ]


# ---- 3. membership through a read


def test_an_issuer_whose_l1_left_the_list_is_told_as_leaving() -> None:
    sectors = {"a": _entry(COMMS, "Telecommunications"), "b": _entry("Energy", "Utilities")}
    reply = _reply(["a", "b"], sectors, ["a", "b"])
    marks = MarketMarks(pending=frozenset(), matched=frozenset({"a", "b"}))
    found = screens.evaluate(
        _screen(sectorL1=[COMMS]), reply, None, _baseline("a", "b"), NOW, marks
    )
    assert found is not None
    state, notes = found
    assert notes == [
        {"kind": "left", "issuer": "b", "issuerName": "B", "message": "B left S"}
    ]  # message from sc:453-462
    assert state["members"] == ["a"]
    assert state["names"] == {"a": "A"}
    assert state["feed"] == FEED


# ---- 4. unknown is not out


def test_an_issuer_with_no_sectors_entry_keeps_its_last_known_membership() -> None:
    # a stays; b (matched, Energy) is not in the baseline and does not pass; d was a member and
    # the reply has no `sectors` entry for it. (b is there so that a screen that ignores the
    # list, which would tell "b entered", cannot pass.)
    sectors = {"a": _entry(COMMS, "Telecommunications"), "b": _entry("Energy", "Utilities")}
    reply = _reply(["a", "b", "d"], sectors, ["a", "b"])
    marks = MarketMarks(pending=frozenset(), matched=frozenset({"a", "b"}))
    screen = _screen(sectorL1=[COMMS])
    found = screens.evaluate(screen, reply, None, _baseline("a", "d"), NOW, marks)
    assert found is not None
    state, notes = found
    assert notes == []  # no notification names d, nor b
    assert state["members"] == ["a", "d"]  # sc:511-523
    assert screens.members(screen, reply, None) == {"a"}  # 3.9 rule 5: alone, d is not held


# ---- 5. C3-Q1 (a): known for every issuer with an entry; a sector-only screen has no silent read


def test_unclassified_is_a_member_before_the_book_matches_the_issuer_then_its_move_is_told() -> (
    None
):
    screen = _screen(sectorL1=["Unclassified"])
    # (a) c is Unclassified, "no RV book row", not matched; a is matched, Communications.
    first = _reply(
        ["a", "c"],
        {"a": _entry(COMMS, "Telecommunications"), "c": _unclassified("no RV book row")},
        ["a"],
    )
    made = screens.evaluate(screen, first, None, None, NOW, None)
    assert made is not None
    state, notes = made
    assert notes == []
    assert state["members"] == ["c"]  # rule 8: the entry is the input; c is known
    assert state["names"] == {"c": "C"}
    # (b) the book now matches c, to Communications. Marks: c pending, not yet matched.
    second = _reply(
        ["a", "c"],
        {"a": _entry(COMMS, "Telecommunications"), "c": _entry(COMMS, "Media")},
        ["a", "c"],
    )
    marks = MarketMarks(pending=frozenset({"c"}), matched=frozenset())
    moved = screens.evaluate(screen, second, None, state, NOW, marks)
    assert moved is not None
    state2, notes2 = moved
    assert notes2 == [
        {"kind": "left", "issuer": "c", "issuerName": "C", "message": "C left S"}
    ]  # rule 9: not silent for a sector-only screen
    assert state2["members"] == []


# ---- 6. H2 trap 2: a record stored before this change


def _old_row(store: Store, folder: Path, **filters: Any) -> str:
    """Create a screen, then rewrite its stored JSON as the build before this change wrote it:
    neither sector level key in `filters`."""
    made = store.create(1, admin=False, record=_record(**filters), now=NOW)
    with closing(sqlite3.connect(folder / store_mod.FILE)) as db, db:
        (text,) = db.execute("SELECT record FROM screens WHERE id = ?", (made["id"],)).fetchone()
        body = json.loads(text)
        for key in ("sectorL1", "sectorL2"):
            body["filters"].pop(key, None)
        db.execute("UPDATE screens SET record = ? WHERE id = ?", (json.dumps(body), made["id"]))
    return str(made["id"])


def _stored(folder: Path) -> tuple[int, int]:
    """(revision, number of baseline rows) of the one stored screen."""
    with closing(sqlite3.connect(folder / store_mod.FILE)) as db:
        (revision,) = db.execute("SELECT revision FROM screens").fetchone()
        (rows,) = db.execute("SELECT COUNT(*) FROM baselines").fetchone()
    return int(revision), int(rows)


def test_a_pre_change_screen_is_evaluated_with_the_members_its_other_filters_give(
    tmp_path: Path,
) -> None:  # PIN: passes today; must still pass once the evaluator reads the keys (rule 1)
    store = Store(tmp_path)
    _old_row(store, tmp_path, sector=["Industrials"])
    reply = _reply(["a", "b"], {}, [])
    reply["issuers"][1]["sector"] = "Energy"  # a: Industrials, b: Energy
    assert screens.evaluate_all(store, reply, None, NOW) == 0
    assert store.to_evaluate()[0]["baseline"]["members"] == ["a"]
    # The screen as stored has neither key; evaluating it directly does not raise either.
    stored = store.to_evaluate()[0]["screen"]
    assert screens.members(stored, reply, None) == {"a"}
    assert screens.evaluate(stored, reply, None, None, NOW, None) is not None


def test_saving_a_pre_change_screen_again_unchanged_moves_it_once(tmp_path: Path) -> None:
    store = Store(tmp_path)
    screen_id = _old_row(store, tmp_path, sector=["Industrials"])
    reply = _reply(["a", "b"], {}, [])
    assert screens.evaluate_all(store, reply, None, NOW) == 0
    assert _stored(tmp_path) == (1, 1)
    same = _record(sector=["Industrials"])  # the page's old body: neither key
    store.update(1, admin=False, screen_id=screen_id, record=same, now=NOW)
    # 3.9's known effect: the validated body now carries both keys and differs from the stored one.
    assert _stored(tmp_path) == (2, 0)
    assert screens.evaluate_all(store, reply, None, NOW) == 0  # a fresh baseline, no notification
    assert store.notifications(1) == []
    assert _stored(tmp_path) == (2, 1)
    store.update(1, admin=False, screen_id=screen_id, record=same, now=NOW)
    assert _stored(tmp_path) == (2, 1)  # a second unchanged save changes nothing


# ---- 7. HTTP

SCREEN: dict[str, Any] = {
    "name": "Mine",
    "view": "grid",
    "columns": ["cp-1/coverage-data/net-leverage"],
    "notify": {"membership": True},
}


def _as(app: Live, token: str, path: str, method: str = "GET", body: Any = None) -> tuple[int, Any]:
    status, raw, _ = call(
        app.server,
        path,
        method,
        headers={"Cookie": f"credit_os_session={token}"},
        body=None if body is None else json.dumps(body),
    )
    return status, json.loads(raw) if raw else None


def test_a_screen_with_sector_levels_posts_and_reads_back_with_them(tmp_path: Path) -> None:
    body = {**SCREEN, "filters": {"sectorL1": [COMMS], "sectorL2": ["Media"]}}
    with Live(tmp_path, signed_in=True) as app:
        _, token = app.create_account_session("Mara A", "analyst")
        status, made = _as(app, token, "/connected/screens", "POST", body)
        assert status == 200
        assert made["filters"]["sectorL1"] == [COMMS] and made["filters"]["sectorL2"] == ["Media"]
        listed = _as(app, token, "/connected/screens")[1]["screens"]
        assert [s["filters"]["sectorL1"] for s in listed] == [[COMMS]]
        assert [s["filters"]["sectorL2"] for s in listed] == [["Media"]]


def test_a_sector_level_that_is_not_a_list_is_refused_like_a_bad_sector(tmp_path: Path) -> None:
    with Live(tmp_path, signed_in=True) as app:
        _, token = app.create_account_session("Mara A", "analyst")
        bad_sector = {**SCREEN, "filters": {"sector": "Aerospace"}}
        assert (
            _as(app, token, "/connected/screens", "POST", bad_sector)[0] == 400
        )  # the route today
        status, refused = _as(
            app, token, "/connected/screens", "POST", {**SCREEN, "filters": {"sectorL1": COMMS}}
        )
        assert status == 400
        assert "unknown key" not in json.dumps(refused)  # refused as a value, not as a key
        assert _as(app, token, "/connected/screens")[1] == {"screens": []}


# ---- 8. PIN (C-S4-T5b-L3): screens skip spread; a stored spread screen keeps evaluating


def test_a_spread_range_is_still_accepted_and_still_evaluates() -> None:  # PIN: passes today
    record = _record(ranges={"spread": {"min": "100", "max": None}})
    assert store_mod.validate(record)["filters"]["ranges"] == {
        "spread": {"min": "100", "max": None}
    }
    reply = _reply(["a"], {"a": _entry(COMMS, "Telecommunications")}, ["a"])
    reply["market"]["instruments"] = [
        {
            "issuer": "a", "tab": "telecoms", "line": 2, "tenor": "3 to 5 years",
            "seniorityGroup": "1L", "size": {"text": "500"},
            "dm": {"text": "250", "unit": "bps"}, "spread": {"missing": True, "unit": "bps"},
            "yield": {"missing": True, "unit": "%"},
        }
    ]  # fmt: skip
    found = screens.evaluate(
        _screen(ranges={"spread": {"min": "100", "max": None}}), reply, None, None, NOW, None
    )
    assert found is not None
    state, notes = found
    assert state["members"] == [] and notes == []  # no spread figure is no member


def test_spread_stays_a_market_measure_in_both_files() -> None:  # PIN
    assert "spread" in screens.MARKET_MEASURES  # react_frontend/screens.py:54
    assert "spread" in store_mod.MARKET_MEASURES  # accounts/screens.py:114


# ---- 9. C-S4-T5b-L3 (the lead): spread screens keep evaluating; members keep their last known
# membership, with no leave


def test_a_spread_screen_keeps_a_member_whose_spread_is_missing_and_does_not_tell_it_left() -> None:
    reply = _reply(["m"], {"m": _entry(COMMS, "Telecommunications")}, ["m"])
    reply["market"]["instruments"] = [
        {
            "issuer": "m", "tab": "telecoms", "line": 2, "tenor": "3 to 5 years",
            "seniorityGroup": "1L", "size": {"text": "500"},
            "dm": {"text": "250", "unit": "bps"}, "spread": {"missing": True, "unit": "bps"},
            "yield": {"missing": True, "unit": "%"},
        }
    ]  # fmt: skip
    marks = MarketMarks(pending=frozenset(), matched=frozenset({"m"}))
    screen = _screen(ranges={"spread": {"min": "100", "max": None}})
    found = screens.evaluate(screen, reply, None, _baseline("m"), NOW, marks)
    assert found is not None
    state, notes = found
    assert [n for n in notes if n["kind"] == "left"] == []  # no "m left S"
    assert state["members"] == ["m"]  # spread is not read, so m keeps its last known membership
