"""S4 T5b (P-7, amended C-S4-P7a/b): screens at the RV book cut-over. A market screen's old
baseline keeps its level crossings and stories; its membership is reset per issuer (the first known
read of an issuer is silent), with one log line written after the new baseline is stored; the 3Y
instrument is picked in book order when two tabs hold the same line. The full per-issuer rule is
in `test_screens_cutover_answer_key.py`; this file covers the unit level. Expected values are
written by hand."""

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


def test_the_baseline_records_the_issuers_known_and_an_unmatched_one_is_held(
    tmp_path: Path,
) -> None:
    store = _new_store(tmp_path, _screen(rating={"basis": "composite", "values": ["BB"]}))
    assert screens.evaluate_all(store, _market_reply_matched(["a"], "a", "b"), {}, NOW) == 0
    (item,) = store.to_evaluate()
    assert item["baseline"]["known"] == ["a"]
    assert item["baseline"]["members"] == ["a"]  # b is rated BB but unmatched: held out
    assert screens.evaluate_all(store, _market_reply_matched(["a", "b"], "a", "b"), {}, NOW) == 0
    (item,) = store.to_evaluate()
    assert item["baseline"]["known"] == ["a", "b"]  # b's first known read: silent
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
    assert item["baseline"]["known"] == ["a", "b"]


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
    # M3: `known` keeps an issuer absent from the publication, so its return is no first read.
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    both = {"a": "BB", "b": "BB"}
    assert screens.evaluate_all(store, _read(["a", "b"], ["a", "b"], both), {}, NOW) == 0
    assert screens.evaluate_all(store, _read(["a"], ["a"], both), {}, NOW) == 1  # b left
    assert _baseline(store)["known"] == ["a", "b"]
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
    assert _baseline(store)["pending"] == []  # both took their silent read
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
    assert _baseline(store)["pending"] == ["b"]  # b is unmatched: its silent read is still due
    assert screens.evaluate_all(store, _read(["a", "b"], ["a", "b"], rated), {}, NOW) == 0
    assert _baseline(store)["pending"] == []  # its first known read, silent, consumed it
    assert _baseline(store)["members"] == ["a", "b"]
    rated["b"] = "B"
    assert screens.evaluate_all(store, _read(["a", "b"], ["a", "b"], rated), {}, NOW) == 1
    assert _told(store) == ["B left S"]


def test_a_baseline_from_fix_round_1_has_no_pending_and_gives_no_further_silent_reads(
    tmp_path: Path,
) -> None:
    # Migration: the `feed` mark and `known` but no `pending` means the cut-over already ran, so
    # a missing `pending` is the empty set; a first matched read of a new issuer is told.
    store = _new_store(tmp_path, _screen(rating=BB_SCREEN))
    rated = {"a": "BB", "b": "BB"}
    screens.evaluate_all(store, _read(["a", "b"], ["a"], rated), {}, NOW)
    with closing(sqlite3.connect(tmp_path / "screens.db")) as db, db:
        for screen_id, state in db.execute("SELECT screen_id, state FROM baselines").fetchall():
            old = {k: v for k, v in json.loads(state).items() if k != "pending"}
            assert old["feed"] == screens.FEED
            assert old["known"] == ["a"]
            db.execute(
                "UPDATE baselines SET state = ? WHERE screen_id = ?", (json.dumps(old), screen_id)
            )
    assert screens.evaluate_all(store, _read(["a", "b"], ["a", "b"], rated), {}, NOW) == 1
    assert _told(store) == ["B entered S"]
    assert _baseline(store)["pending"] == []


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
    assert _baseline(store)["known"] == ["c"]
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
    start = _read(["c"], [], {"c": "B"}, source={"c": RUN_START})  # unmatched, no instruments
    assert screens.evaluate_all(store, start, {}, NOW) == 0
    assert _told(store) == []
    assert _baseline(store)["members"] == ["c"]  # held, not out
    other = _screen(rating=B_SCREEN, tenor=["under 3 years"])
    fresh = _new_store(tmp_path / "f", other)
    assert screens.evaluate_all(fresh, start, {}, NOW) == 0
    assert _baseline(fresh)["known"] == []  # a run-start rating alone does not make it known
