"""S4 T5b (P-7): screens at the RV book cut-over. A screen that reads the market has its baseline
reset once, with no notification and one log line; the 3Y instrument is picked in book order when
two tabs hold the same line. Expected values are written by hand."""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from test_screens_membership import _fact, _reply, _screen

from deploy_workflow.accounts.screens import Store
from react_frontend import screens

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
LEV = "cp-1/coverage-data/net-leverage"
RESET_LINE = "before the RV book cut-over"


def _market(*in_screen: str) -> dict[str, Any]:
    """A market read in which the given issuers are rated BB and every other one is B."""
    return {
        "readAt": "2026-12-01T08:00:00+00:00",
        "stale": False,
        "instruments": [],
        "issuers": {
            key: {
                "composite": "BB" if key in in_screen else "B",
                "bucket": "BB" if key in in_screen else "B",
            }
            for key in ("a", "b", "c")
        },
    }


def _market_reply(*in_screen: str) -> dict[str, Any]:
    facts = [_fact(LEV, key, "3.0") for key in ("a", "b", "c")]
    return _reply(facts, market=_market(*in_screen))


def _new_store(tmp_path: Path, screen: dict[str, Any]) -> Store:
    tmp_path.mkdir(parents=True, exist_ok=True)
    store = Store(tmp_path)
    record = {**screen, "view": "grid", "columns": ["a"], "sort": None, "shared": False}
    store.create(1, admin=False, record=record, now=NOW)
    return store


def _as_written_before_the_cut_over(store: Store, tmp_path: Path) -> None:
    """Rewrite the stored baselines without the `feed` mark, as the flat-file build wrote them."""
    with closing(sqlite3.connect(tmp_path / "screens.db")) as db, db:
        for screen_id, state in db.execute("SELECT screen_id, state FROM baselines").fetchall():
            old = {k: v for k, v in json.loads(state).items() if k != "feed"}
            db.execute(
                "UPDATE baselines SET state = ? WHERE screen_id = ?", (json.dumps(old), screen_id)
            )


def _feeds(store: Store) -> list[object]:
    return [(item["baseline"] or {}).get("feed") for item in store.to_evaluate()]


def _reset_lines(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if RESET_LINE in r.getMessage()]


def test_a_market_screens_old_baseline_is_reset_once_with_no_notification_and_one_log_line(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    screen = _screen(rating={"basis": "composite", "values": ["BB"]})
    store = _new_store(tmp_path, screen)
    assert screens.evaluate_all(store, _market_reply("a"), {}, NOW) == 0  # first baseline: a
    _as_written_before_the_cut_over(store, tmp_path)
    assert _feeds(store) == [None]  # the stored baseline carries no feed mark

    caplog.set_level(logging.INFO)
    # b would have entered the screen; the reset measures from this read instead.
    assert screens.evaluate_all(store, _market_reply("a", "b"), {}, NOW) == 0
    assert store.notifications(1) == []
    assert len(_reset_lines(caplog)) == 1
    assert _feeds(store) == [screens.FEED]
    assert [item["baseline"]["members"] for item in store.to_evaluate()] == [["a", "b"]]

    caplog.clear()
    assert (
        screens.evaluate_all(store, _market_reply("a", "b", "c"), {}, NOW) == 1
    )  # not reset again
    assert [n["message"] for n in store.notifications(1)] == ["C entered S"]
    assert _reset_lines(caplog) == []


def test_a_screen_that_does_not_read_the_market_keeps_its_baseline(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    screen = _screen(ranges={LEV: {"min": None, "max": "4.0"}})
    store = _new_store(tmp_path, screen)
    first = _reply([_fact(LEV, "a", "3.9"), _fact(LEV, "b", "4.1")], market=_market())
    assert screens.evaluate_all(store, first, {}, NOW) == 0
    _as_written_before_the_cut_over(store, tmp_path)
    caplog.set_level(logging.INFO)
    second = _reply([_fact(LEV, "a", "3.9"), _fact(LEV, "b", "3.5")], market=_market())
    assert screens.evaluate_all(store, second, {}, NOW) == 1
    assert [n["message"] for n in store.notifications(1)] == ["B entered S"]
    assert _reset_lines(caplog) == []


def _instrument(tab: str, line: int, tenor: str, size: str) -> dict[str, Any]:
    return {
        "issuer": "a",
        "tab": tab,
        "line": line,
        "tenor": tenor,
        "seniorityGroup": "1L",
        "size": {"text": size},
        "dm": {"text": "250", "unit": "bps"},
    }


def test_the_3y_instrument_ties_break_on_book_order_not_on_the_line_alone() -> None:
    # Two tabs hold a line 5 of the same size, seniority and bucket; the reply sends book order,
    # so the first one sent (tab "telecoms") is the earlier row.
    first = _instrument("telecoms", 5, screens.TENOR_3Y, "1000")
    second = _instrument("software", 5, screens.TENOR_3Y, "1000")
    view = screens._Reply(_reply([], market={**_market(), "instruments": [first, second]}), None)
    assert view.three_year("a") == first
    reverse = screens._Reply(_reply([], market={**_market(), "instruments": [second, first]}), None)
    assert reverse.three_year("a") == second


def test_the_3y_instrument_takes_the_most_senior_then_the_larger_size() -> None:
    # A 2L in the bucket never beats a 1L in it; of two 1L the larger size is the one.
    rows = [
        {**_instrument("t", 1, screens.TENOR_3Y, "9000"), "seniorityGroup": "2L"},
        _instrument("t", 2, screens.TENOR_3Y, "100"),
        _instrument("t", 3, screens.TENOR_3Y, "300"),
        _instrument("t", 4, "under 3 years", "5000"),
    ]
    view = screens._Reply(_reply([], market={**_market(), "instruments": rows}), None)
    assert view.three_year("a") == rows[2]
    assert view.three_year("zzz") is None
