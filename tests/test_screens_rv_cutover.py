"""S4 T5b (P-7, amended C-S4-P7a/b): screens at the RV book cut-over. A market screen's old
baseline keeps its level crossings and stories; its membership is reset per issuer (the first known
read of an issuer is silent), with one log line written after the new baseline is stored; the 3Y
instrument is picked in book order when two tabs hold the same line. The full per-issuer rule is
in `test_screens_cutover_answer_key.py`; this file covers the unit level. Expected values are
written by hand."""

from __future__ import annotations

import itertools
import json
import logging
import random
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from test_screens_membership import _fact, _reply, _screen

from deploy_workflow.accounts.screens import MarketMarks, Store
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
        "matched": ["a", "b", "c"],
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
    """Rewrite the store as the flat-file build left it: baselines without the `feed` mark and no
    store-wide market marks (C-S4-P7e)."""
    with closing(sqlite3.connect(tmp_path / "screens.db")) as db, db:
        for screen_id, state in db.execute("SELECT screen_id, state FROM baselines").fetchall():
            old = {k: v for k, v in json.loads(state).items() if k != "feed"}
            db.execute(
                "UPDATE baselines SET state = ? WHERE screen_id = ?", (json.dumps(old), screen_id)
            )
        db.execute("DELETE FROM market_cut_over")
        db.execute("DELETE FROM market_matched")


def _marks(store: Store) -> MarketMarks:
    return store.evaluation_inputs()[1]


def _feeds(store: Store) -> list[object]:
    return [(item["baseline"] or {}).get("feed") for item in store.to_evaluate()]


def _reset_lines(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if RESET_LINE in r.getMessage()]


def test_a_market_screens_old_membership_is_reset_once_with_no_notification_and_one_log_line(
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
    # Two tabs hold an instrument of the same size, seniority and bucket. Book order and line
    # order differ: telecoms line 9 comes first in the book, software line 5 has the lower line.
    # A tie-break on `line` would pick the software one; the reply sends book order and wins.
    first = _instrument("telecoms", 9, screens.TENOR_3Y, "1000")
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


def _levels_screen() -> dict[str, Any]:
    return {
        **_screen(rating={"basis": "composite", "values": ["BB"]}),
        "notify": {
            "membership": True,
            "levels": [{"field": LEV, "op": "below", "level": "4.0"}],
            "news": False,
        },
    }


def _figures_reply(
    figure: str, *in_screen: str, matched: list[str] | None = None
) -> dict[str, Any]:
    facts = [_fact(LEV, key, figure) for key in ("a", "b", "c")]
    market = _market(*in_screen)
    if matched is not None:
        market["matched"] = matched
    return _reply(facts, market=market)


def test_the_cut_over_keeps_the_old_levels_so_a_crossing_still_tells(tmp_path: Path) -> None:
    # P7a: the old baseline's figure was 4.5; the first read after the cut-over has 3.5.
    store = _new_store(tmp_path, _levels_screen())
    assert screens.evaluate_all(store, _figures_reply("4.5", "a"), {}, NOW) == 0
    _as_written_before_the_cut_over(store, tmp_path)
    assert screens.evaluate_all(store, _figures_reply("3.5", "a"), {}, NOW) == 1
    assert [(n["kind"], n["message"]) for n in store.notifications(1)] == [
        ("level", "net leverage 3.5, crossed below 4.0")
    ]  # issuer a only (the member); no "entered" or "left"


def test_the_store_records_the_issuers_matched_and_an_unmatched_one_is_held(
    tmp_path: Path,
) -> None:
    store = _new_store(tmp_path, _screen(rating={"basis": "composite", "values": ["BB"]}))
    assert screens.evaluate_all(store, _market_reply_matched(["a"], "a", "b"), {}, NOW) == 0
    (item,) = store.to_evaluate()
    assert _marks(store).matched == {"a"}
    assert "known" not in item["baseline"]
    assert item["baseline"]["members"] == ["a"]  # b is rated BB but unmatched: held out
    assert screens.evaluate_all(store, _market_reply_matched(["a", "b"], "a", "b"), {}, NOW) == 0
    (item,) = store.to_evaluate()
    assert _marks(store).matched == {"a", "b"}  # b's first matched read: silent
    assert item["baseline"]["members"] == ["a", "b"]
    assert screens.evaluate_all(store, _market_reply_matched(["a", "b"], "a"), {}, NOW) == 1
    assert [n["message"] for n in store.notifications(1)] == ["B left S"]


def _market_reply_matched(matched: list[str], *in_screen: str) -> dict[str, Any]:
    return _figures_reply("3.0", *in_screen, matched=matched)


def test_the_reset_line_is_logged_after_the_write_commits_and_only_then(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _new_store(tmp_path, _screen(rating={"basis": "composite", "values": ["BB"]}))
    screens.evaluate_all(store, _market_reply("a"), {}, NOW)
    _as_written_before_the_cut_over(store, tmp_path)
    caplog.set_level(logging.INFO)
    real = store.record_evaluation

    monkeypatch.setattr(store, "record_evaluation", lambda *args, **kwargs: False)  # a lost write
    screens.evaluate_all(store, _market_reply("a", "b"), {}, NOW)
    assert _reset_lines(caplog) == []
    assert _feeds(store) == [None]

    def failing(*args: Any, **kwargs: Any) -> bool:
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(store, "record_evaluation", failing)  # a failed write
    screens.evaluate_all(store, _market_reply("a", "b"), {}, NOW)
    assert _reset_lines(caplog) == []

    monkeypatch.setattr(store, "record_evaluation", real)
    screens.evaluate_all(store, _market_reply("a", "b"), {}, NOW)
    assert len(_reset_lines(caplog)) == 1
    assert _feeds(store) == [screens.FEED]


@pytest.mark.parametrize("market", ["no matched key", "no market"])
def test_a_reply_with_no_matched_list_knows_nobody_so_membership_is_kept(
    tmp_path: Path, market: str
) -> None:
    # C-S4-P7b: no `market.matched` (no read, an outage, an older reply) means every issuer's
    # market inputs are unknown: each keeps its last known membership, none enters or leaves.
    store = _new_store(tmp_path, _screen(rating={"basis": "composite", "values": ["BB"]}))
    assert screens.evaluate_all(store, _market_reply_matched(["a", "b"], "a", "b"), {}, NOW) == 0
    facts = [_fact(LEV, key, "3.0") for key in ("a", "b", "c")]
    unread = _market("c")  # would drop a and b, and bring c in, were it believed
    del unread["matched"]
    reply = _reply(facts, market=unread if market == "no matched key" else None)
    assert "matched" not in (reply["market"] or {})
    assert screens.evaluate_all(store, reply, {}, NOW) == 0
    assert store.notifications(1) == []
    (item,) = store.to_evaluate()
    assert item["baseline"]["members"] == ["a", "b"]
    assert _marks(store).matched == {"a", "b"}


# ---- fix round 2: C-S4-P7c (who gets a silent first read), M3 (known keeps), C-S4-P7d (per input)


def _read(
    keys: list[str],
    matched: list[str],
    rated: dict[str, str],
    *,
    source: dict[str, str | None] | None = None,
    instruments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """A reply listing `keys` whose market read has matched `matched`; `rated` is each issuer's
    bucket (composite too), `source` an issuer's rating source (default: the market's)."""
    market = {
        "readAt": "2026-12-01T08:00:00+00:00",
        "stale": False,
        "instruments": instruments or [],
        "matched": matched,
        "issuers": {
            k: {"composite": b, "bucket": b, "source": (source or {}).get(k, "market")}
            for k, b in rated.items()
        },
    }
    return _reply([_fact(LEV, k, "3.0") for k in keys], market=market)


def _told(store: Store) -> list[str]:
    return sorted(n["message"] for n in store.notifications(1))


def _baseline(store: Store) -> dict[str, Any]:
    (item,) = store.to_evaluate()
    return item["baseline"]  # type: ignore[no-any-return]


BB_SCREEN = {"basis": "composite", "values": ["BB"]}
B_SCREEN = {"basis": "composite", "values": ["B"]}
RUN_START = "entered at run start"


def test_an_issuer_that_leaves_the_publication_and_returns_is_told_entered_then_left_once(
    tmp_path: Path,
) -> None:
    # M3: the store-wide matched record (C-S4-P7e) keeps an issuer absent from the publication, so
    # its return is no first read.
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    both = {"a": "BB", "b": "BB"}
    assert screens.evaluate_all(store, _read(["a", "b"], ["a", "b"], both), {}, NOW) == 0
    assert screens.evaluate_all(store, _read(["a"], ["a"], both), {}, NOW) == 1  # b left
    assert _marks(store).matched == {"a", "b"}
    assert screens.evaluate_all(store, _read(["a", "b"], ["a", "b"], both), {}, NOW) == 1
    worse = {"a": "BB", "b": "B"}
    assert screens.evaluate_all(store, _read(["a", "b"], ["a", "b"], worse), {}, NOW) == 1
    assert _told(store) == ["B entered S", "B left S", "B left S"]


def test_a_key_change_after_the_cut_over_tells_left_for_the_old_key_and_entered_for_the_new(
    tmp_path: Path,
) -> None:
    # C-S4-P7c: only issuers in the publication at the cut-over get a silent first read.
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    both = {"a": "BB", "b": "BB", "b2": "BB"}
    screens.evaluate_all(store, _read(["a", "b"], ["a", "b"], both), {}, NOW)
    _as_written_before_the_cut_over(store, tmp_path)
    assert screens.evaluate_all(store, _read(["a", "b"], ["a", "b"], both), {}, NOW) == 0
    assert _marks(store) == MarketMarks(frozenset({"a", "b"}), frozenset({"a", "b"}))
    assert screens.evaluate_all(store, _read(["a", "b2"], ["a", "b2"], both), {}, NOW) == 2
    assert _told(store) == ["B left S", "B2 entered S"]


def test_a_brand_new_issuer_added_later_is_told_entered(tmp_path: Path) -> None:
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    rated = {"a": "BB", "c": "BB"}
    screens.evaluate_all(store, _read(["a"], ["a"], rated), {}, NOW)
    assert screens.evaluate_all(store, _read(["a", "c"], ["a", "c"], rated), {}, NOW) == 1
    assert _told(store) == ["C entered S"]


def test_pending_is_the_publications_issuers_at_the_cut_over_and_a_first_read_consumes_it(
    tmp_path: Path,
) -> None:
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    rated = {"a": "BB", "b": "BB"}
    screens.evaluate_all(store, _read(["a"], ["a"], rated), {}, NOW)
    _as_written_before_the_cut_over(store, tmp_path)
    assert screens.evaluate_all(store, _read(["a", "b"], ["a"], rated), {}, NOW) == 0
    assert _marks(store) == MarketMarks(frozenset({"a", "b"}), frozenset({"a"}))  # b: still due
    assert screens.evaluate_all(store, _read(["a", "b"], ["a", "b"], rated), {}, NOW) == 0
    assert _marks(store).matched == {"a", "b"}  # its first matched read, silent, consumed it
    assert _baseline(store)["members"] == ["a", "b"]
    rated["b"] = "B"
    assert screens.evaluate_all(store, _read(["a", "b"], ["a", "b"], rated), {}, NOW) == 1
    assert _told(store) == ["B left S"]


@pytest.mark.parametrize("shape", ["fix round 1", "fix round 2"])
def test_a_baseline_from_fix_rounds_1_or_2_takes_the_stores_cut_over_at_its_first_market_read(
    tmp_path: Path, shape: str
) -> None:
    # Migration (C-S4-P7e): the per-screen `known` and `pending` lists are not read; a store with
    # no market marks takes its cut-over at its first pass with a market read.
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    rated = {"a": "BB", "b": "BB"}
    screens.evaluate_all(store, _read(["a", "b"], ["a"], rated), {}, NOW)
    with closing(sqlite3.connect(tmp_path / "screens.db")) as db, db:
        for screen_id, state in db.execute("SELECT screen_id, state FROM baselines").fetchall():
            old = {**json.loads(state), "known": ["a"]}
            if shape == "fix round 2":
                old["pending"] = ["b"]
            db.execute(
                "UPDATE baselines SET state = ? WHERE screen_id = ?", (json.dumps(old), screen_id)
            )
        db.execute("DELETE FROM market_cut_over")
        db.execute("DELETE FROM market_matched")
    assert screens.evaluate_all(store, _read(["a", "b"], ["a", "b"], rated), {}, NOW) == 0
    assert _told(store) == []
    assert _baseline(store)["members"] == ["a", "b"]
    assert "known" not in _baseline(store) and "pending" not in _baseline(store)
    rated["b"] = "B"
    assert screens.evaluate_all(store, _read(["a", "b"], ["a", "b"], rated), {}, NOW) == 1
    assert _told(store) == ["B left S"]


def test_an_unmatched_issuer_with_a_run_start_rating_is_known_on_a_rating_screen(
    tmp_path: Path,
) -> None:
    # C-S4-P7d: a rating whose source is not the market is known whether or not matched.
    screen = _screen(rating=B_SCREEN)
    store = _new_store(tmp_path, screen)
    start = {"c": RUN_START}
    first = _read(["c"], [], {"c": "B"}, source=start)
    assert screens.evaluate_all(store, first, {}, NOW) == 0
    assert _baseline(store)["members"] == ["c"]
    assert screens.members(screen, first, {}) == {"c"}  # the page's member list agrees
    assert "c" not in _marks(store).matched  # known through its run-start rating, not matched
    assert screens.evaluate_all(store, _read(["c"], [], {"c": "BB"}, source=start), {}, NOW) == 1
    assert _told(store) == ["C left S"]


def test_a_screen_with_a_rating_and_a_tenor_filter_needs_every_input_to_be_known(
    tmp_path: Path,
) -> None:
    # An issuer's membership is known only when every filter has a known input: a run-start
    # rating does not make the tenor known, so an unmatched issuer holds its membership.
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN, tenor=["under 3 years"]))
    held = [{"issuer": "c", "tenor": "under 3 years"}]
    matched = _read(["c"], ["c"], {"c": "BB"}, instruments=held)
    assert screens.evaluate_all(store, matched, {}, NOW) == 0
    assert _baseline(store)["members"] == ["c"]
    start = _read(["c"], [], {"c": "BB"}, source={"c": RUN_START})  # unmatched, no instruments
    assert screens.evaluate_all(store, start, {}, NOW) == 0
    assert _told(store) == []
    assert _baseline(store)["members"] == ["c"]  # held, not out: the known rating still passes
    other = _screen(rating=B_SCREEN, tenor=["under 3 years"])
    fresh = _new_store(tmp_path / "f", other)
    start_b = _read(["c"], [], {"c": "B"}, source={"c": RUN_START})
    assert screens.evaluate_all(fresh, start_b, {}, NOW) == 0
    assert _baseline(fresh)["members"] == []  # a run-start rating alone does not make it known
    # C-S4-P7f: the same issuer rated B at run start now fails the known BB rating and leaves.
    assert screens.evaluate_all(store, start_b, {}, NOW) == 1
    assert _told(store) == ["C left S"]


# ---- fix round 3: C-S4-P7e (two store-wide records; A1 for a feed-less baseline)
def _marks(store: Store) -> Any:
    return store.evaluation_inputs()[1]


def _forget_marks(folder: Path) -> None:
    with closing(sqlite3.connect(folder / "screens.db")) as db, db:
        db.execute("DELETE FROM market_cut_over")
        db.execute("DELETE FROM market_matched")


def _strip(folder: Path, keep: tuple[str, ...] = ()) -> None:
    with closing(sqlite3.connect(folder / "screens.db")) as db, db:
        for sid, state in db.execute("SELECT screen_id, state FROM baselines").fetchall():
            old = {k: v for k, v in json.loads(state).items() if k != "feed" or k in keep}
            db.execute("UPDATE baselines SET state = ? WHERE screen_id = ?", (json.dumps(old), sid))


def _add(store: Store, screen: dict[str, Any], name: str) -> str:
    record = {
        **screen,
        "name": name,
        "view": "grid",
        "columns": ["a"],
        "sort": None,
        "shared": False,
    }
    return str(store.create(1, admin=False, record=record, now=NOW)["id"])


def _rename(store: Store, name: str) -> None:
    (item,) = store.to_evaluate()
    keep = ("periodGroup", "filters", "notify")
    record = {k: item["screen"][k] for k in keep}
    record |= {"name": name, "view": "grid", "columns": ["a"], "sort": None, "shared": False}
    store.update(1, admin=False, screen_id=item["screen"]["id"], record=record, now=NOW)


def _pass(store: Store, reply: dict[str, Any]) -> int:
    return screens.evaluate_all(store, reply, {}, NOW)


def test_a_rename_does_not_rearm_an_issuers_silent_first_read(tmp_path: Path) -> None:
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    b_out = {"a": "BB", "b": "B"}
    assert _pass(store, _read(["a", "b"], ["a", "b"], b_out)) == 0
    assert _pass(store, _read(["a", "b"], ["a"], b_out)) == 0
    _rename(store, "S renamed")
    assert _pass(store, _read(["a", "b"], ["a"], b_out)) == 0
    assert _pass(store, _read(["a", "b"], ["a", "b"], {"a": "BB", "b": "BB"})) == 1
    assert _told(store) == ["B entered S renamed"]


def test_an_issuer_first_published_after_the_cut_over_enters_a_screen_created_later(
    tmp_path: Path,
) -> None:
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    rated = {"a": "BB", "p": "BB"}
    assert _pass(store, _read(["a"], ["a"], rated)) == 0
    _add(store, _screen(rating=BB_SCREEN), "T")
    assert _pass(store, _read(["a", "p"], ["a"], rated)) == 0
    assert _pass(store, _read(["a", "p"], ["a", "p"], rated)) == 2
    assert _told(store) == ["P entered S", "P entered T"]


def test_a_screen_created_after_the_cut_over_gives_a_cut_over_issuer_its_silent_first_read(
    tmp_path: Path,
) -> None:
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    rated = {"a": "BB", "p": "BB"}
    assert _pass(store, _read(["a", "p"], ["a"], rated)) == 0
    _add(store, _screen(rating=BB_SCREEN), "T")
    assert _pass(store, _read(["a", "p"], ["a"], rated)) == 0
    assert _pass(store, _read(["a", "p"], ["a", "p"], rated)) == 0
    assert _told(store) == []
    assert [i["baseline"]["members"] for i in store.to_evaluate()] == [["a", "p"], ["a", "p"]]


@pytest.mark.parametrize("round_", range(8))
def test_two_screens_in_one_pass_both_take_an_issuers_first_matched_read_silently(
    tmp_path: Path, round_: int
) -> None:
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    _add(store, _screen(rating=BB_SCREEN), "T")
    both = {"a": "BB", "b": "BB"}
    assert _pass(store, _read(["a", "b"], ["a"], both)) == 0
    assert _pass(store, _read(["a", "b"], ["a", "b"], both)) == 0
    assert _told(store) == []
    assert _marks(store).matched == {"a", "b"}
    assert _pass(store, _read(["a", "b"], ["a", "b"], {"a": "BB", "b": "B"})) == 2
    assert _told(store) == ["B left S", "B left T"]


@pytest.mark.parametrize("shape", ["flat file", "fix round 1", "fix round 2"])
def test_an_upgraded_store_takes_its_cut_over_at_its_first_market_read(
    tmp_path: Path, shape: str
) -> None:
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    rated = {"a": "BB", "b": "BB", "c": "BB"}
    _pass(store, _read(["a", "b", "c"], ["a"], rated))
    with closing(sqlite3.connect(tmp_path / "screens.db")) as db, db:
        for sid, state in db.execute("SELECT screen_id, state FROM baselines").fetchall():
            old = json.loads(state)
            if shape == "flat file":
                old = {k: v for k, v in old.items() if k != "feed"}
            else:
                old["known"] = ["a"]
                if shape == "fix round 2":
                    old["pending"] = ["c"]
            db.execute("UPDATE baselines SET state = ? WHERE screen_id = ?", (json.dumps(old), sid))
    _forget_marks(tmp_path)
    assert _pass(store, _read(["a", "b", "c"], ["a", "b"], rated)) == 0
    assert _marks(store).pending == {"a", "b", "c"}
    assert _marks(store).matched == {"a", "b"}
    assert _baseline(store)["members"] == ["a", "b"]
    assert "known" not in _baseline(store) and "pending" not in _baseline(store)
    assert _pass(store, _read(["a", "b", "c"], ["a", "b", "c"], rated)) == 0  # c: silent
    assert _pass(store, _read(["a", "b", "c"], ["a", "b", "c"], {**rated, "b": "B"})) == 1
    assert _told(store) == ["B left S"]


def test_a_store_written_before_the_market_marks_keeps_its_rows(tmp_path: Path) -> None:
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    _pass(store, _read(["a"], ["a"], {"a": "BB"}))
    with closing(sqlite3.connect(tmp_path / "screens.db")) as db, db:
        db.execute("DROP TABLE market_cut_over")
        db.execute("DROP TABLE market_matched")
    before = store.to_evaluate()
    items, marks = Store(tmp_path).evaluation_inputs()
    assert items == before
    assert marks.pending is None and marks.matched == frozenset()


def test_a_failed_write_records_no_mark_and_the_next_pass_decides_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    assert _pass(store, _read(["a", "b"], ["a"], {"a": "BB", "b": "B"})) == 0

    def full(*_: Any) -> None:
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(Store, "_trim", staticmethod(full))  # raises inside the write
    b_first = _read(["a", "b"], ["a", "b"], {"a": "BB", "b": "B"})
    stored, failed = screens._evaluate_pass(store, b_first, {}, NOW, False, {})
    assert (stored, failed) == (0, True)
    assert _marks(store).matched == {"a"}
    monkeypatch.undo()
    assert _pass(store, b_first) == 0  # b's first matched read, decided again: silent
    assert _marks(store).matched == {"a", "b"}
    assert _pass(store, _read(["a", "b"], ["a", "b"], {"a": "BB", "b": "BB"})) == 1
    assert _told(store) == ["B entered S"]


def test_a_screen_whose_cut_over_write_failed_still_takes_its_reset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    t = _add(store, _screen(rating=BB_SCREEN), "T")
    out = {"a": "B", "b": "B"}
    _pass(store, _read(["a", "b"], ["a", "b"], out))
    _strip(tmp_path)
    _forget_marks(tmp_path)
    real = store.record_evaluation

    def record(screen_id: str, *args: Any, **kwargs: Any) -> bool:
        if screen_id == t:
            raise sqlite3.OperationalError("disk full")
        return real(screen_id, *args, **kwargs)

    monkeypatch.setattr(store, "record_evaluation", record)
    both = _read(["a", "b"], ["a", "b"], {"a": "BB", "b": "BB"})
    assert _pass(store, both) == 0
    monkeypatch.undo()
    assert _marks(store).matched == {"a", "b"}
    assert _pass(store, both) == 0  # T's baseline is still the flat file's: its reset
    assert _told(store) == []
    assert [i["baseline"]["members"] for i in store.to_evaluate()] == [["a", "b"], ["a", "b"]]


@pytest.mark.parametrize("round_", range(10))
def test_two_evaluators_write_the_cut_over_once_and_the_screen_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, round_: int
) -> None:
    one = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    _pass(one, _read(["a", "b"], ["a"], {"a": "BB", "b": "BB"}))
    _strip(tmp_path)
    _forget_marks(tmp_path)
    two = Store(tmp_path)
    gate = threading.Barrier(2, timeout=5)
    real = screens.evaluate

    def gated(*args: Any) -> Any:
        found = real(*args)
        gate.wait()
        return found

    monkeypatch.setattr(screens, "evaluate", gated)
    reply = _read(["a", "b"], ["a", "b"], {"a": "BB", "b": "B"})  # b's first read: out
    out: dict[str, int] = {}
    threads = [
        threading.Thread(target=lambda n=n, s=s: out.__setitem__(n, _pass(s, reply)))
        for n, s in (("one", one), ("two", two))
    ]
    for th in threads:
        th.start()
    for th in threads:
        th.join(10)
    monkeypatch.undo()
    assert out == {"one": 0, "two": 0}
    with closing(sqlite3.connect(tmp_path / "screens.db")) as db:
        assert db.execute("SELECT COUNT(*) FROM market_cut_over").fetchone()[0] == 1
    assert _marks(one).pending == {"a", "b"}
    assert _marks(one).matched == {"a", "b"}
    assert _told(one) == []
    assert _baseline(one)["members"] == ["a"]
    assert _pass(two, reply) == 0 and _pass(one, reply) == 0  # nothing new: no second note
    assert _pass(one, _read(["a", "b"], ["a", "b"], {"a": "BB", "b": "BB"})) == 1
    assert _told(one) == ["B entered S"]


# ---- T5b review: three guards no test pinned


def _cut_over_rows(folder: Path) -> list[tuple[int, str]]:
    with closing(sqlite3.connect(folder / "screens.db")) as db:
        return [(r[0], r[1]) for r in db.execute("SELECT id, pending FROM market_cut_over")]


def test_a_rejected_write_adds_no_marks_so_the_issuers_first_matched_read_stays_silent(
    tmp_path: Path,
) -> None:
    s1 = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    unmatched = _read(["a", "b"], ["a"], {"a": "BB", "b": "BB"})
    _pass(s1, unmatched)
    _pass(s1, unmatched)
    s2 = Store(tmp_path)
    (i1,), m1 = s1.evaluation_inputs()
    (i2,), m2 = s2.evaluation_inputs()
    matched = _read(["a", "b"], ["a", "b"], {"a": "BB", "b": "BB"})

    def adds(reply: dict[str, Any], marks: MarketMarks) -> MarketMarks:
        names = {i["key"] for i in reply["issuers"]}
        return MarketMarks(
            frozenset(names) if marks.pending is None else None,
            frozenset(screens._matched(reply, names)),
        )

    later = NOW.replace(minute=1)
    state2, notes2 = screens.evaluate(i2["screen"], unmatched, {}, i2["baseline"], later, m2)
    args2 = (i2["screen"]["id"], i2["revision"], state2, notes2, NOW, adds(unmatched, m2))
    assert s2.record_evaluation(*args2)  # E2 wins: b stays unmatched
    state1, notes1 = screens.evaluate(i1["screen"], matched, {}, i1["baseline"], NOW, m1)
    args1 = (i1["screen"]["id"], i1["revision"], state1, notes1, NOW, adds(matched, m1))
    assert not s1.record_evaluation(*args1)  # E1 is stale: rejected
    assert _marks(s1).matched == {"a"}  # the rejected write added no mark for b
    assert _pass(s1, matched) == 0  # b's first matched pass: silent
    assert _told(s1) == []


@pytest.mark.parametrize("market", [None, {"readAt": None, "matched": [], "issuers": {}}])
def test_a_pass_with_no_market_read_makes_no_cut_over_and_a_later_read_makes_it(
    tmp_path: Path, market: dict[str, Any] | None
) -> None:
    store = _new_store(tmp_path, _screen(ranges={LEV: {"min": None, "max": "4.0"}}))
    _add(store, _screen(rating=BB_SCREEN), "M")
    facts = [_fact(LEV, "a", "3.0"), _fact(LEV, "b", "3.0")]
    assert _pass(store, _reply(facts, market=market)) == 0
    # the non-market screen was written, the market one skipped for want of a read
    written = sorted(i["baseline"] is not None for i in store.to_evaluate())
    assert written == [False, True]
    assert _cut_over_rows(tmp_path) == []
    assert _marks(store).pending is None
    read = _read(["a", "b", "c"], ["a"], {"a": "BB", "b": "BB", "c": "BB"})
    _pass(store, read)  # the range screen tells c (a non-market change); the cut-over is the point
    assert _marks(store).pending == {"a", "b", "c"}


@pytest.mark.parametrize("round_", range(5))
def test_the_cut_over_row_is_write_once_when_two_evaluators_publish_different_issuers(
    tmp_path: Path, round_: int
) -> None:
    one = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    two_id = _add(one, _screen(rating=BB_SCREEN), "T")
    (first,) = (i for i in one.to_evaluate() if i["screen"]["id"] != two_id)
    one_id = first["screen"]["id"]
    _pass(one, _read(["a", "b"], ["a"], {"a": "BB", "b": "BB"}))
    _strip(tmp_path)
    _forget_marks(tmp_path)
    two = Store(tmp_path)
    replies = {
        "one": _read(["a", "b"], ["a"], {"a": "BB", "b": "BB"}),
        "two": _read(["a", "c"], ["a"], {"a": "BB", "c": "BB"}),
    }
    # Each evaluator reads the store, then commits a different screen after the barrier, so
    # both pass their baseline check and both carry the cut-over; the first to commit wins.
    work = {"one": (one, one_id), "two": (two, two_id)}
    gate = threading.Barrier(2, timeout=5)
    order: list[str] = []
    lock = threading.Lock()

    def run(name: str) -> None:
        store, screen_id = work[name]
        listed, marks = store.evaluation_inputs()
        item = next(i for i in listed if i["screen"]["id"] == screen_id)
        reply = replies[name]
        state, notes = screens.evaluate(item["screen"], reply, {}, item["baseline"], NOW, marks)
        names = {i["key"] for i in reply["issuers"]}
        adds = MarketMarks(frozenset(names), frozenset(screens._matched(reply, names)))
        gate.wait()
        with lock:
            assert store.record_evaluation(screen_id, item["revision"], state, notes, NOW, adds)
            order.append(name)

    threads = [threading.Thread(target=run, args=(n,)) for n in work]
    for th in threads:
        th.start()
    for th in threads:
        th.join(10)
    assert len(order) == 2
    (row,) = _cut_over_rows(tmp_path)
    winner = {"one": {"a", "b"}, "two": {"a", "c"}}[order[0]]
    assert set(json.loads(row[1])) == winner  # the second committer did not replace it


# ---- C-S4-P7f: an unknown issuer keeps its membership only while it passes every known filter
LEV_MAX_5 = {LEV: {"min": None, "max": "5"}}


def _lev_read(
    lev: dict[str, str],
    matched: list[str],
    rated: dict[str, str],
    *,
    instruments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """A reply whose net leverage is `lev` per issuer, whose market read has matched `matched`,
    and in which `rated` gives each issuer's market rating (composite and bucket)."""
    market = {
        "readAt": "2026-12-01T08:00:00+00:00",
        "stale": False,
        "instruments": instruments or [],
        "matched": matched,
        "issuers": {k: {"composite": b, "bucket": b, "source": "market"} for k, b in rated.items()},
    }
    return _reply([_fact(LEV, k, v) for k, v in lev.items()], market=market)


def _cut_over_store(tmp_path: Path, screen: dict[str, Any]) -> Store:
    """A store as the flat-file build left it, with its baseline taken on a read that matched
    both issuers (so the next pass is past each issuer's silent first read)."""
    store = _new_store(tmp_path, screen)
    both = _lev_read({"a": "3.0", "b": "3.0"}, ["a", "b"], {"a": "BB", "b": "BB"})
    assert screens.evaluate_all(store, both, {}, NOW) == 0
    _as_written_before_the_cut_over(store, tmp_path)
    assert screens.evaluate_all(store, both, {}, NOW) == 0  # the silent first matched read
    assert _baseline(store)["members"] == ["a", "b"]
    return store


def test_an_unknown_member_failing_a_known_filter_leaves(tmp_path: Path) -> None:
    # The architect's probe: b is never matched by the RV book; its net leverage (a publication
    # figure, known) goes to 6.0x against a 5x ceiling. It leaves with the normal note.
    screen = _screen(rating=BB_SCREEN, ranges=LEV_MAX_5)
    store = _new_store(tmp_path, screen)
    flat = _lev_read({"a": "3.0", "b": "3.0"}, ["a", "b"], {"a": "BB", "b": "BB"})
    assert screens.evaluate_all(store, flat, {}, NOW) == 0
    _as_written_before_the_cut_over(store, tmp_path)
    rated = {"a": "BB", "b": "BB"}
    held = _lev_read({"a": "3.0", "b": "3.0"}, ["a"], rated)
    assert screens.evaluate_all(store, held, {}, NOW) == 0  # b unknown, passes: held, silent
    assert _baseline(store)["members"] == ["a", "b"]
    crossed = _lev_read({"a": "3.0", "b": "6.0"}, ["a"], rated)
    assert screens.evaluate_all(store, crossed, {}, NOW) == 1
    assert _told(store) == ["B left S"]
    assert _baseline(store)["members"] == ["a"]
    assert screens.evaluate_all(store, crossed, {}, NOW) == 0  # told once


def test_an_unknown_member_passing_every_known_filter_keeps_its_membership(
    tmp_path: Path,
) -> None:
    screen = _screen(rating=BB_SCREEN, ranges=LEV_MAX_5)
    store = _cut_over_store(tmp_path, screen)
    for lev in ("3.0", "4.9", "5"):
        read = _lev_read({"a": "3.0", "b": lev}, ["a"], {"a": "BB", "b": "B"})  # b's rating unknown
        assert screens.evaluate_all(store, read, {}, NOW) == 0
        assert _baseline(store)["members"] == ["a", "b"]
    assert _told(store) == []


def test_an_unknown_non_member_stays_out_with_no_entered(tmp_path: Path) -> None:
    screen = _screen(rating=BB_SCREEN, ranges=LEV_MAX_5)
    store = _new_store(tmp_path, screen)
    start = _lev_read({"a": "3.0", "b": "6.0"}, ["a"], {"a": "BB", "b": "BB"})
    assert screens.evaluate_all(store, start, {}, NOW) == 0
    assert _baseline(store)["members"] == ["a"]
    for _ in range(2):  # b's known filters now all pass, but its rating is still unknown
        read = _lev_read({"a": "3.0", "b": "3.0"}, ["a"], {"a": "BB", "b": "BB"})
        assert screens.evaluate_all(store, read, {}, NOW) == 0
        assert _baseline(store)["members"] == ["a"]
    assert _told(store) == []


def test_an_issuer_that_left_on_a_known_filter_is_told_entered_when_matched_and_passing(
    tmp_path: Path,
) -> None:
    screen = _screen(rating=BB_SCREEN, ranges=LEV_MAX_5)
    store = _cut_over_store(tmp_path, screen)
    out = _lev_read({"a": "3.0", "b": "6.0"}, ["a"], {"a": "BB", "b": "BB"})
    assert screens.evaluate_all(store, out, {}, NOW) == 1
    assert _told(store) == ["B left S"]
    back = _lev_read({"a": "3.0", "b": "3.0"}, ["a", "b"], {"a": "BB", "b": "BB"})
    assert screens.evaluate_all(store, back, {}, NOW) == 1
    assert _told(store) == ["B entered S", "B left S"]
    assert _baseline(store)["members"] == ["a", "b"]


def test_on_a_mixed_screen_an_unknown_issuer_failing_the_known_filter_leaves(
    tmp_path: Path,
) -> None:
    # Tenor is market-only (unknown for unmatched b); net leverage is known and fails.
    screen = _screen(tenor=["under 3 years"], ranges=LEV_MAX_5)
    store = _new_store(tmp_path, screen)
    held = [{"issuer": k, "tenor": "under 3 years"} for k in ("a", "b")]
    both = _lev_read({"a": "3.0", "b": "3.0"}, ["a", "b"], {}, instruments=held)
    assert screens.evaluate_all(store, both, {}, NOW) == 0
    _as_written_before_the_cut_over(store, tmp_path)
    assert screens.evaluate_all(store, both, {}, NOW) == 0
    assert _baseline(store)["members"] == ["a", "b"]
    only_a = [{"issuer": "a", "tenor": "under 3 years"}]
    ok = _lev_read({"a": "3.0", "b": "3.0"}, ["a"], {}, instruments=only_a)
    assert screens.evaluate_all(store, ok, {}, NOW) == 0  # unknown and passing: held
    assert _baseline(store)["members"] == ["a", "b"]
    bad = _lev_read({"a": "3.0", "b": "6.0"}, ["a"], {}, instruments=only_a)
    assert screens.evaluate_all(store, bad, {}, NOW) == 1
    assert _told(store) == ["B left S"]
    assert _baseline(store)["members"] == ["a"]


# ---- C-S4-P7f-M1: a "left" told for an issuer still pending is undone by a normal diff of its
# first matched read on that screen (it is told "entered" when it passes), once


def _pending_store(tmp_path: Path, screen: dict[str, Any]) -> Store:
    """A store as the flat-file build left it; no pass has run since, so every issuer is pending."""
    store = _new_store(tmp_path, screen)
    flat = _lev_read({"a": "3.0", "b": "3.0"}, ["a", "b"], {"a": "BB", "b": "BB"})
    assert screens.evaluate_all(store, flat, {}, NOW) == 0
    _as_written_before_the_cut_over(store, tmp_path)
    return store


def _s3_walk(store: Store) -> None:
    """Probe S3: b is told "left" while pending, goes back, is first matched while passing, then
    fails again."""
    rated = {"a": "BB", "b": "BB"}
    for lev, matched in (
        ("3.0", ["a"]),  # the cut-over pass: b unmatched and passing, held
        ("6.0", ["a"]),  # a known filter fails for b: "left"
        ("6.0", ["a"]),
        ("3.0", ["a"]),
        ("3.0", ["a", "b"]),  # b's first matched read, passing: "entered"
        ("6.0", ["a", "b"]),  # fails again: "left"
    ):
        screens.evaluate_all(store, _lev_read({"a": "3.0", "b": lev}, matched, rated), {}, NOW)


def test_an_issuer_told_left_while_pending_is_told_entered_on_its_first_matched_read(
    tmp_path: Path,
) -> None:
    store = _pending_store(tmp_path, _screen(rating=BB_SCREEN, ranges=LEV_MAX_5))
    _s3_walk(store)
    assert [n["message"] for n in reversed(store.notifications(1))] == [
        "B left S",
        "B entered S",
        "B left S",
    ]
    assert _baseline(store)["members"] == ["a"]


def test_the_left_list_is_dropped_once_diffed_and_other_screens_stay_silent(
    tmp_path: Path,
) -> None:
    store = _pending_store(tmp_path, _screen(rating=BB_SCREEN, ranges=LEV_MAX_5))
    other = _add(store, _screen(rating=BB_SCREEN), "T")  # b is never told "left" on T

    def walk(lev: str, matched: list[str], b_rating: str) -> None:
        read = _lev_read({"a": "3.0", "b": lev}, matched, {"a": "BB", "b": b_rating})
        screens.evaluate_all(store, read, {}, NOW)

    def lists() -> dict[str, list[str]]:
        return {
            # C-S4-P7f-M1b rename
            i["screen"]["id"]: list((i["baseline"] or {}).get("left_pending", []))
            for i in store.to_evaluate()
        }

    walk("3.0", ["a"], "B")  # T's first baseline: b is not a member there
    walk("6.0", ["a"], "B")
    assert _told(store) == ["B left S"]
    assert sorted(lists().values()) == [[], ["b"]]  # only S holds b
    walk("3.0", ["a", "b"], "BB")  # b's first matched read: S diffs it, T takes it silently
    assert _told(store) == ["B entered S", "B left S"]
    assert sorted(lists().values()) == [[], []]
    assert {i["screen"]["id"]: i["baseline"]["members"] for i in store.to_evaluate()}[other] == [
        "a",
        "b",
    ]


def _inst(key: str, **more: Any) -> dict[str, Any]:
    return {"issuer": key, "tenor": "3 to 5 years", "seniorityGroup": "1L", **more}


def test_the_dm_range_of_a_held_issuer_is_not_rechecked_without_a_market_read(
    tmp_path: Path,
) -> None:
    # L1: the re-check of a held (unmatched) issuer drops the market ranges: its dm is unknown.
    def inst(key: str) -> dict[str, Any]:
        return _inst(key, dm={"text": "300"}, size={"text": "100"})

    store = _new_store(tmp_path, _screen(ranges={"dm": {"min": "0", "max": "500"}}))
    lev = {"a": "3.0", "b": "3.0"}
    both = _lev_read(lev, ["a", "b"], {}, instruments=[inst("a"), inst("b")])
    assert screens.evaluate_all(store, both, {}, NOW) == 0
    _as_written_before_the_cut_over(store, tmp_path)
    assert screens.evaluate_all(store, both, {}, NOW) == 0
    only_a = _lev_read(lev, ["a"], {}, instruments=[inst("a")])
    assert screens.evaluate_all(store, only_a, {}, NOW) == 0
    assert _baseline(store)["members"] == ["a", "b"]
    assert _told(store) == []


def test_the_news_filter_of_a_held_issuer_is_rechecked_with_the_news(tmp_path: Path) -> None:
    # L1: news is a known input, so the re-check keeps it: b still has news and stays a member.
    store = _new_store(tmp_path, _screen(tenor=["3 to 5 years"], news7d=True))
    news = {k: {"count7d": 1, "recent": []} for k in ("a", "b")}
    lev = {"a": "3.0", "b": "3.0"}
    both = _lev_read(lev, ["a", "b"], {}, instruments=[_inst("a"), _inst("b")])
    assert screens.evaluate_all(store, both, news, NOW) == 0
    _as_written_before_the_cut_over(store, tmp_path)
    assert screens.evaluate_all(store, both, news, NOW) == 0
    only_a = _lev_read(lev, ["a"], {}, instruments=[_inst("a")])
    assert screens.evaluate_all(store, only_a, news, NOW) == 0
    assert _baseline(store)["members"] == ["a", "b"]
    assert _told(store) == []


@pytest.mark.parametrize("raises", [False, True])
def test_a_rejected_or_failed_write_stores_no_left_list_and_the_next_pass_decides_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raises: bool
) -> None:
    store = _pending_store(tmp_path, _screen(rating=BB_SCREEN, ranges=LEV_MAX_5))
    rated = {"a": "BB", "b": "BB"}
    held = _lev_read({"a": "3.0", "b": "3.0"}, ["a"], rated)
    assert screens.evaluate_all(store, held, {}, NOW) == 0
    before = _baseline(store)
    crossed = _lev_read({"a": "3.0", "b": "6.0"}, ["a"], rated)

    def refuse(*_args: Any, **_kwargs: Any) -> bool:
        if raises:
            raise sqlite3.OperationalError("database is locked")
        return False

    with monkeypatch.context() as patch:
        patch.setattr(store, "record_evaluation", refuse)
        assert screens.evaluate_all(store, crossed, {}, NOW) == 0
    assert _baseline(store) == before
    assert _told(store) == []
    assert screens.evaluate_all(store, crossed, {}, NOW) == 1  # decided again, the same way
    assert _told(store) == ["B left S"]
    assert _baseline(store)["left_pending"] == ["b"]  # C-S4-P7f-M1b rename


# ---- C-S4-P7f-M1b: every pending leaver goes on the per-screen `left_pending` list, so notes
# alternate entered/left per screen and issuer


def _rd(
    lev: dict[str, str],
    matched: list[str],
    rated: dict[str, str],
    run_start: tuple[str, ...] = (),
) -> dict[str, Any]:
    """`_lev_read` whose listed issuers may carry a rating entered at run start."""
    read = _lev_read(lev, matched, rated)
    for key in run_start:
        read["market"]["issuers"][key]["source"] = RUN_START
    return read


def _chron(store: Store) -> list[str]:
    return [n["message"] for n in reversed(store.notifications(1))]


BOTH_BB = {"a": "BB", "b": "BB"}


def test_an_issuer_left_through_a_run_start_rating_is_told_entered_then_left_again(
    tmp_path: Path,
) -> None:
    # M-A (probe A): P7d diffs b's run-start rating normally, so b was never on the list.
    store = _pending_store(tmp_path, _screen(rating=BB_SCREEN, ranges=LEV_MAX_5))
    reads = [
        _rd({"a": "3.0", "b": "6.0"}, ["a"], BOTH_BB, ("b",)),  # b known, fails: left
        _rd({"a": "3.0", "b": "3.0"}, ["a", "b"], BOTH_BB),  # first matched read, passing
        _rd({"a": "3.0", "b": "6.0"}, ["a", "b"], BOTH_BB),  # fails again
    ]
    for read in reads:
        screens.evaluate_all(store, read, {}, NOW)
    assert _chron(store) == ["B left S", "B entered S", "B left S"]


def test_a_pending_member_leaving_the_publication_is_told_entered_on_return_then_left(
    tmp_path: Path,
) -> None:
    # M-B (probe C): the departure is told "left"; the return's first matched read is diffed.
    store = _pending_store(tmp_path, _screen(rating=BB_SCREEN, ranges=LEV_MAX_5))
    screens.evaluate_all(store, _rd({"a": "3.0", "b": "3.0"}, ["a"], BOTH_BB), {}, NOW)
    gone = _lev_read({"a": "3.0"}, ["a"], {"a": "BB"})
    screens.evaluate_all(store, gone, {}, NOW)
    assert _chron(store) == ["B left S"]
    screens.evaluate_all(store, _rd({"a": "3.0", "b": "3.0"}, ["a", "b"], BOTH_BB), {}, NOW)
    screens.evaluate_all(store, _rd({"a": "3.0", "b": "6.0"}, ["a", "b"], BOTH_BB), {}, NOW)
    assert _chron(store) == ["B left S", "B entered S", "B left S"]


def _either_key(store: Store, screen_name: str) -> list[str]:
    """The screen's pending-leaver list under its new or its old key (so a red run shows why)."""
    for item in store.to_evaluate():
        if item["screen"]["name"] == screen_name:
            base = item["baseline"] or {}
            return list(base.get("left_pending", base.get("p7f_left", [])))
    raise AssertionError(screen_name)


def test_a_screen_skipped_on_the_first_matched_pass_keeps_no_stale_list_entry(
    tmp_path: Path,
) -> None:
    # L-1 (probe D): S needs news and has none on b's first matched pass; T takes the mark.
    news_screen = _screen(rating=BB_SCREEN, ranges=LEV_MAX_5)
    news_screen["notify"] = {"membership": True, "levels": [], "news": True}
    news = {k: {"count7d": 0, "recent": []} for k in ("a", "b")}
    store = _new_store(tmp_path, {**news_screen, "name": "S"})
    both = _rd({"a": "3.0", "b": "3.0"}, ["a", "b"], BOTH_BB)
    screens.evaluate_all(store, both, news, NOW)
    _as_written_before_the_cut_over(store, tmp_path)
    screens.evaluate_all(store, _rd({"a": "3.0", "b": "6.0"}, ["a"], BOTH_BB), news, NOW)
    assert _either_key(store, "S") == ["b"]
    _add(store, _screen(rating=BB_SCREEN), "T")
    screens.evaluate_all(store, _rd({"a": "3.0", "b": "3.0"}, ["a"], BOTH_BB), news, NOW)
    screens.evaluate_all(store, both, None, NOW)  # S skipped; T records b as matched
    assert "b" in _marks(store).matched
    screens.evaluate_all(store, both, news, NOW)  # S evaluates again: b is no longer pending
    assert _either_key(store, "S") == []


def _rename_key(folder: Path, old: str, new: str) -> None:
    with closing(sqlite3.connect(folder / "screens.db")) as db, db:
        for sid, state in db.execute("SELECT screen_id, state FROM baselines").fetchall():
            body = json.loads(state)
            if old in body:
                body[new] = body.pop(old)
            db.execute(
                "UPDATE baselines SET state = ? WHERE screen_id = ?", (json.dumps(body), sid)
            )


def test_a_baseline_holding_the_old_p7f_left_key_is_read_and_rewritten_as_left_pending(
    tmp_path: Path,
) -> None:
    store = _pending_store(tmp_path, _screen(rating=BB_SCREEN, ranges=LEV_MAX_5))
    unmatched_failing = _rd({"a": "3.0", "b": "6.0"}, ["a"], BOTH_BB)
    screens.evaluate_all(store, unmatched_failing, {}, NOW)
    _rename_key(tmp_path, "left_pending", "p7f_left")  # the baseline as the last round wrote it
    assert "left_pending" not in _baseline(store)
    screens.evaluate_all(store, unmatched_failing, {}, NOW)
    assert _baseline(store)["left_pending"] == ["b"]
    assert "p7f_left" not in _baseline(store)
    _rename_key(tmp_path, "left_pending", "p7f_left")
    screens.evaluate_all(store, _rd({"a": "3.0", "b": "3.0"}, ["a", "b"], BOTH_BB), {}, NOW)
    assert _chron(store) == ["B left S", "B entered S"]  # the old list was read: b was diffed
    assert _baseline(store)["left_pending"] == []
    assert "p7f_left" not in _baseline(store)


# The alternation property: for every screen and issuer, notes alternate entered/left. The one
# exception is the known limit (g) mirror: "entered", then a silent first read that takes the
# issuer out, then "entered" again.

_KEYS = ("a", "b", "c")
_BB = {"basis": "composite", "values": ["BB"]}
_KINDS: dict[str, dict[str, Any]] = {
    "R": {"rating": _BB, "ranges": LEV_MAX_5},
    "T": {"tenor": ["3 to 5 years"], "ranges": LEV_MAX_5},
    "D": {"ranges": {**LEV_MAX_5, "dm": {"min": "0", "max": "500"}}},
    "RO": {"rating": _BB},
    "RT": {"rating": _BB, "tenor": ["3 to 5 years"], "ranges": LEV_MAX_5},
}


def _fuzz_reply(step: dict[str, Any]) -> dict[str, Any]:
    gone = {k for k in _KEYS if not step[k]["listed"]}
    instruments: list[dict[str, Any]] = []
    issuers: dict[str, Any] = {}
    for k in _KEYS:
        s = step[k]
        tenor, dm, rating = "3 to 5 years", "300", "BB"
        if not s["mkt"]:
            if s["mfail"] == "tenor":
                tenor = "over 5 years"
            elif s["mfail"] == "dm":
                dm = "900"
            else:
                rating = "B"
        if k not in gone:
            instruments.append({**_inst(k, dm={"text": dm}, size={"text": "100"}), "tenor": tenor})
        if s["src"] is not None and k not in gone:
            issuers[k] = {"composite": rating, "bucket": rating, "source": s["src"]}
    market = {
        "readAt": "2026-12-01T08:00:00+00:00",
        "stale": False,
        "instruments": instruments,
        "matched": [k for k in _KEYS if step[k]["matched"] and k not in gone],
        "issuers": issuers,
    }
    facts = [_fact(LEV, k, step[k]["lev"]) for k in _KEYS if k not in gone]
    return _reply(facts, market=market)


def _fuzz_step(rng: random.Random) -> dict[str, Any]:
    step: dict[str, Any] = {"new_screen": rng.random() < 0.06 and rng.choice(list(_KINDS))}
    for k in _KEYS:
        step[k] = {
            "matched": rng.random() < 0.35,
            "lev": "3.0" if rng.random() < 0.6 else "6.0",
            "mkt": rng.random() < 0.6,
            "mfail": rng.choice(["tenor", "dm", "rating"]),
            "src": rng.choice(["market", "market", RUN_START, None]),  # run-start ratings mixed in
            "listed": k == "a" or rng.random() >= 0.15,  # publication churn
        }
    return step


def test_notes_alternate_per_screen_and_issuer_over_a_derandomized_walk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[tuple[str, str, str]] = []  # (screen, issuer, entered | left | silent-left)
    current: dict[str, Any] = {}
    real_first, real_eval = screens._first_reads, screens.evaluate

    def first_reads(*args: Any) -> Any:
        found = real_first(*args)
        current["first"] = found[0]
        return found

    def evaluate(screen: Any, reply: Any, news: Any, baseline: Any, *rest: Any) -> Any:
        current["first"] = set()
        found = real_eval(screen, reply, news, baseline, *rest)
        if found is not None and baseline is not None:
            state, notes = found
            events.extend(
                (screen["name"], n["issuer"], n["kind"])
                for n in notes
                if n["kind"] in ("entered", "left")
            )
            events.extend(  # a silent first read that took a member out
                (screen["name"], key, "silent-left")
                for key in sorted(current["first"])
                if key in baseline["members"] and key not in state["members"]
            )
        return found

    monkeypatch.setattr(screens, "_first_reads", first_reads)
    monkeypatch.setattr(screens, "evaluate", evaluate)
    rng = random.Random(20261202)

    flat = {k: {"matched": True, "lev": "3.0", "mkt": True, "mfail": "dm", "src": "market",
                "listed": True} for k in _KEYS}  # fmt: skip
    for t in range(250):
        folder = tmp_path / str(t)
        seq = [_fuzz_step(rng) for _ in range(rng.randint(2, 12))]
        store = _new_store(folder, {**_screen(**_KINDS["R"]), "name": "S-R"})
        for name in ("T", "D", "RO", "RT"):
            _add(store, _screen(**_KINDS[name]), f"S-{name}")
        screens.evaluate_all(store, _fuzz_reply(flat), {}, NOW)
        _as_written_before_the_cut_over(store, folder)
        events.clear()
        for i, step in enumerate(seq):
            if step["new_screen"]:
                _add(store, _screen(**_KINDS[step["new_screen"]]), f"N{i}-{step['new_screen']}")
            screens.evaluate_all(store, _fuzz_reply(step), {}, NOW)
        lines: dict[tuple[str, str], list[str]] = {}
        for screen, issuer, kind in events:
            lines.setdefault((screen, issuer), []).append(kind)
        for key, line in lines.items():
            told = [(i, k) for i, k in enumerate(line) if k != "silent-left"]
            for (i, x), (j, y) in itertools.pairwise(told):
                if x == y:
                    # only the limit (g) mirror: entered, a silent first read out, entered
                    assert x == "entered", (t, key, line)
                    assert line[i + 1 : j] == ["silent-left"], (t, key, line)
