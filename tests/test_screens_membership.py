"""R17a: screen membership and notifications on hand-built coverage replies. The expected values
are the R17 brief's answer keys, written by hand; nothing is derived from the code under test."""

from __future__ import annotations

import logging
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.accounts.screens import Store
from react_frontend import screens

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
LEV = "cp-1/coverage-data/net-leverage"
COVER = "cp-1/coverage-data/interest-cover"


def _screen(**filters: Any) -> dict[str, Any]:
    base = {
        "rating": None, "sector": [], "tenor": [], "ranges": {}, "trend": None,
        "pathway": [], "state": [], "news7d": False,
    }  # fmt: skip
    return {
        "name": "S",
        "periodGroup": "FY/2024-Q3",
        "filters": {**base, **filters},
        "notify": {"membership": True, "levels": [], "news": False},
    }


def _fact(field: str, issuer: str, text: str | None, group: str = "FY/2024-Q3") -> dict[str, Any]:
    gap = text is None
    return {
        "field": field, "issuer": issuer, "period": "FY2024", "row": None,
        "text": "Not supplied: none" if gap else text, "gap": gap, "group": group,
    }  # fmt: skip


def _reply(facts: list[dict[str, Any]], **more: Any) -> dict[str, Any]:
    keys = sorted({f["issuer"] for f in facts} | set(more.pop("also", [])))
    return {
        "issuers": [
            {"key": k, "name": k.upper(), "sector": "Technology", "runs": [{"pathway": "full"}]}
            for k in keys
        ],
        "fields": [
            {"id": LEV, "label": "net leverage", "typed": True},
            {"id": COVER, "label": "interest cover", "typed": True},
        ],
        "facts": facts,
        "periodGroups": {"groups": [], "opens": "FY/2024-Q3"},
        **more,
    }


# ---- the brief's notification answer keys


def _run(screen: dict, replies: list[dict[str, Any]], tmp_path: Path) -> list[list[str]]:
    """Messages stored by each evaluation of `screen` against successive replies."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    store = Store(tmp_path)
    record = {**screen, "view": "grid", "columns": ["a"], "sort": None, "shared": False}
    made = store.create(1, admin=False, record=record, now=NOW)
    seen: list[list[str]] = []
    for one in replies:
        before = len(store.notifications(1))
        screens.evaluate_all(store, one, {}, NOW)
        seen.append(
            [n["message"] for n in store.notifications(1)][: len(store.notifications(1)) - before]
        )
    assert made["id"]
    return seen


def test_net_leverage_max_4_0_leaving_entering_and_first_evaluation(tmp_path: Path) -> None:
    screen = _screen(ranges={LEV: {"min": None, "max": "4.0"}})
    left = _run(
        screen, [_reply([_fact(LEV, "a", "3.9")]), _reply([_fact(LEV, "a", "4.1")])], tmp_path
    )
    assert left == [[], ["A left S"]]
    entered = _run(
        screen, [_reply([_fact(LEV, "a", "4.1")]), _reply([_fact(LEV, "a", "3.9")])], tmp_path / "e"
    )
    assert entered == [[], ["A entered S"]]


def _levels(*steps: str | None, tmp_path: Path) -> list[list[str]]:
    screen = _screen()
    screen["notify"] = {
        "membership": False,
        "levels": [{"field": COVER, "op": "below", "level": "2.00"}],
        "news": False,
    }
    replies = [_reply([_fact(COVER, "a", s)] if s else [], also=["a"]) for s in steps]
    return _run(screen, replies, tmp_path)


def test_a_figure_crossing_below_a_level_notifies_once(tmp_path: Path) -> None:
    got = _levels("2.10", "1.95", tmp_path=tmp_path)
    assert got == [[], ["interest cover 1.95, crossed below 2.00"]]


def test_previous_on_the_boundary_counts_as_not_below(tmp_path: Path) -> None:
    got = _levels("2.00", "1.95", tmp_path=tmp_path / "b")
    assert got == [[], ["interest cover 1.95, crossed below 2.00"]]


def test_a_missing_figure_is_not_a_side(tmp_path: Path) -> None:
    assert _levels(None, "1.95", tmp_path=tmp_path / "m") == [[], []]
    assert _levels("2.10", None, "1.95", tmp_path=tmp_path / "n") == [[], [], []]


def test_a_second_evaluation_of_the_same_state_notifies_nothing(tmp_path: Path) -> None:
    assert _levels("2.10", "1.95", "1.95", tmp_path=tmp_path)[2] == []


def test_above_a_level_and_exact_decimals(tmp_path: Path) -> None:
    screen = _screen()
    screen["notify"] = {
        "membership": False,
        "levels": [{"field": LEV, "op": "above", "level": "4.0000000000000001"}],
        "news": False,
    }
    got = _run(
        screen,
        [
            _reply([_fact(LEV, "a", "4.0000000000000001")]),
            _reply([_fact(LEV, "a", "4.0000000000000002")]),
        ],
        tmp_path,
    )
    # a float sees no change
    assert got == [[], ["net leverage 4.0000000000000002, crossed above 4.0000000000000001"]]


def test_a_new_signal_story_notifies_for_a_member_only(tmp_path: Path) -> None:
    screen = _screen()
    screen["notify"] = {"membership": False, "levels": [], "news": True}
    store = Store(tmp_path)
    record = {**screen, "view": "grid", "columns": ["a"], "sort": None, "shared": False}
    store.create(1, admin=False, record=record, now=NOW)
    reply = _reply([_fact(LEV, "a", "3.0"), _fact(LEV, "b", "3.0")])
    story = {"headline": "New thing", "date": "2026-12-01T08:00:00+00:00", "kind": "news"}
    first = {k: {"count7d": 1, "stories": [{**story, "id": 1}]} for k in ("a", "b")}
    second = {
        k: {"count7d": 2, "stories": [{**story, "id": 2}, {**story, "id": 1}]} for k in ("a", "b")
    }
    assert screens.evaluate_all(store, reply, first, NOW) == 0
    assert screens.evaluate_all(store, reply, second, NOW) == 2
    assert {n["issuerName"] for n in store.notifications(1)} == {"A", "B"}
    assert store.notifications(1)[0]["message"] == "B has a new Signal story: New thing"
    assert screens.evaluate_all(store, reply, None, NOW) == 0  # no Signal: nothing recorded


def test_a_screen_without_the_notify_flag_is_never_told_about_it(tmp_path: Path) -> None:
    screen = _screen(ranges={LEV: {"min": None, "max": "4.0"}})
    screen["notify"] = {"membership": False, "levels": [], "news": False}
    assert _run(
        screen, [_reply([_fact(LEV, "a", "3.9")]), _reply([_fact(LEV, "a", "4.1")])], tmp_path
    ) == [[], []]


def test_nothing_published_or_a_missing_market_never_reads_as_everyone_leaving(
    tmp_path: Path,
) -> None:
    store = Store(tmp_path)
    record = {
        **_screen(rating={"basis": "composite", "values": ["BB"]}),
        "view": "grid",
        "columns": ["a"],
        "sort": None,
        "shared": False,
    }
    store.create(1, admin=False, record=record, now=NOW)
    market = {
        "readAt": "2026-12-01T08:00:00+00:00",
        "issuers": {"a": {"composite": "BB", "bucket": "BB", "agencies": []}},
        "instruments": [],
    }
    withmarket = _reply([_fact(LEV, "a", "3.0")], market=market)
    assert screens.evaluate_all(store, withmarket, {}, NOW) == 0
    assert screens.evaluate_all(store, None, {}, NOW) == 0
    assert screens.evaluate_all(store, _reply([_fact(LEV, "a", "3.0")], market=None), {}, NOW) == 0
    assert screens.evaluate_all(store, withmarket, {}, NOW) == 0  # still a member: no "left"
    assert store.notifications(1) == []


def test_notifications_go_to_the_screens_owner_only(tmp_path: Path) -> None:
    store = Store(tmp_path)
    record = {
        **_screen(ranges={LEV: {"min": None, "max": "4.0"}}),
        "view": "grid",
        "columns": ["a"],
        "sort": None,
        "shared": True,
    }
    store.create(1, admin=False, record=record, now=NOW)
    screens.evaluate_all(store, _reply([_fact(LEV, "a", "3.9")]), {}, NOW)
    screens.evaluate_all(store, _reply([_fact(LEV, "a", "4.1")]), {}, NOW)
    assert [n["kind"] for n in store.notifications(1)] == ["left"]
    assert store.notifications(2) == []


# ---- membership rules


def _members(screen: dict, reply: dict, news: dict | None = None) -> set[str]:
    return screens.members(screen, reply, news)


def test_range_filter_is_inclusive_exact_and_an_issuer_without_a_figure_is_not_a_member() -> None:
    facts = [
        _fact(LEV, "a", "4.0"),
        _fact(LEV, "b", "4.01"),
        _fact(LEV, "c", None),
        _fact(LEV, "e", "1.0", "FY/2023-Q4"),
    ]
    got = _members(_screen(ranges={LEV: {"min": "3", "max": "4.0"}}), _reply(facts, also=["d"]))
    assert got == {"a"}


def test_the_period_group_selects_the_figure() -> None:
    facts = [_fact(LEV, "a", "9.0", "FY/2023-Q4"), _fact(LEV, "a", "3.0")]
    screen = _screen(ranges={LEV: {"min": None, "max": "4"}})
    assert _members(screen, _reply(facts)) == {"a"}
    assert _members({**screen, "periodGroup": "FY/2023-Q4"}, _reply(facts)) == set()
    assert _members({**screen, "periodGroup": None}, _reply(facts)) == {"a"}  # opens on FY/2024-Q3


def test_two_disagreeing_figures_are_no_figure_not_a_guess() -> None:
    facts = [_fact(LEV, "a", "3.0"), _fact(LEV, "a", "5.0")]
    assert _members(_screen(ranges={LEV: {"min": None, "max": "4"}}), _reply(facts)) == set()


def test_sector_pathway_state_and_news_filters() -> None:
    reply = _reply([_fact(LEV, "a", "1"), _fact(LEV, "b", "1")])
    reply["issuers"][1].update(sector="Energy", runs=[{"pathway": "lite", "state": "preview"}])
    assert _members(_screen(sector=["energy"]), reply) == {"b"}
    assert _members(_screen(pathway=["lite"]), reply) == {"b"}
    assert _members(_screen(state=["preview"]), reply) == {"b"}
    news = {"a": {"count7d": 0}, "b": {"count7d": 2}}
    assert _members(_screen(news7d=True), reply, news) == {"b"}
    assert _members(_screen(news7d=True), reply, {"b": {"count7d": 1}}) == {"b"}  # a: absent
    assert _members(_screen(news7d=True), reply, None) == set()


def _market() -> dict[str, Any]:
    def agency(*pairs: tuple[str, str]) -> list[dict[str, Any]]:
        return [{"agency": a, "rating": r, "date": None} for a, r in pairs]

    return {
        "issuers": {
            "a": {"composite": "BB-", "bucket": "BB", "agencies": agency(("S&P", "BB-"))},
            "b": {"composite": "NR", "bucket": "NR", "agencies": []},
            "c": {"composite": "B", "bucket": "B", "agencies": agency(("Fitch", "B"))},
        },
        "instruments": [
            {"issuer": "a", "tenor": "3 to 5 years", "dm": {"text": "350", "unit": "bps"}},
            {"issuer": "a", "tenor": "over 5 years", "dm": {"text": "500", "unit": "bps"}},
            {"issuer": "c", "tenor": "3 to 5 years", "dm": {"missing": True}},
        ],
    }


def test_rating_filter_by_composite_bucket_agency_and_nr() -> None:
    reply = _reply([], also=["a", "b", "c", "d"], market=_market())
    comp = lambda *v, basis="composite": _screen(rating={"basis": basis, "values": list(v)})
    assert _members(comp("BB"), reply) == {"a"}
    assert _members(comp("BB-"), reply) == {"a"}
    assert _members(comp("NR"), reply) == {"b", "d"}  # d has no ratings entry: NR (R17-26)
    assert _members(comp("BB-", basis="sp"), reply) == {"a"}
    assert _members(comp("NR", basis="sp"), reply) == {"b", "c", "d"}


def test_dm_ranges_read_the_3y_instrument_and_tenor_any_instrument() -> None:
    reply = _reply([], also=["a", "b", "c"], market=_market())
    both = _screen(tenor=["3 to 5 years"], ranges={"dm": {"min": "400", "max": None}})
    assert _members(both, reply) == set()  # a's 3Y instrument is 350 bps
    # R17-22: a range reads the 3Y instrument (350), not a's 500 bps note over 5 years
    assert _members(_screen(ranges={"dm": {"min": "400", "max": None}}), reply) == set()
    assert _members(_screen(tenor=["3 to 5 years"]), reply) == {"a", "c"}
    assert _members(_screen(ranges={"dm": {"min": "0", "max": "1000"}}), reply) == {
        "a"
    }  # c: missing


def _trend_reply(prior: str, now: str, field: str = LEV) -> dict[str, Any]:
    groups = [
        {"id": "FY/2024-Q3", "members": [{"issuer": "a", "period": "FY2024", "end": "2024-09-30"}]},
        {"id": "FY/2023-Q3", "members": [{"issuer": "a", "period": "FY2023", "end": "2023-09-30"}]},
    ]
    facts = [_fact(field, "a", now), _fact(field, "a", prior, "FY/2023-Q3")]
    return {**_reply(facts), "periodGroups": {"groups": groups, "opens": "FY/2024-Q3"}}


@pytest.mark.parametrize(
    ("field", "prior", "now", "word"),
    [
        (LEV, "4.0", "3.5", "better"),  # lower is better
        (LEV, "3.5", "4.0", "worse"),
        (COVER, "2.0", "2.5", "better"),  # higher is better
        (COVER, "2.5", "2.0", "worse"),
        (LEV, "3.0", "3.0", "no change"),
    ],
)
def test_trend_filter_year_on_year_by_the_direction_table(field, prior, now, word) -> None:
    reply = _trend_reply(prior, now, field)
    trend = {"field": field, "span": "YoY", "word": word}
    assert _members(_screen(trend=trend), reply) == {"a"}
    other = "worse" if word != "worse" else "better"
    assert _members(_screen(trend={**trend, "word": other}), reply) == set()
    assert _members(_screen(trend={**trend, "span": "QoQ"}), reply) == set()  # no quarter-earlier


def test_a_field_without_a_ruled_direction_is_neither_better_nor_worse() -> None:
    field = "cp-1/coverage-data/cash"
    reply = _trend_reply("1", "2", field)
    for word in ("better", "worse"):
        assert (
            _members(_screen(trend={"field": field, "span": "YoY", "word": word}), reply) == set()
        )


def test_the_evaluator_evaluates_only_when_the_inputs_change(tmp_path: Path) -> None:
    store = Store(tmp_path)
    record = {
        **_screen(ranges={LEV: {"min": None, "max": "4.0"}}),
        "view": "grid",
        "columns": ["a"],
        "sort": None,
        "shared": False,
    }
    store.create(1, admin=False, record=record, now=NOW)
    state = {"print": "p1", "reply": _reply([_fact(LEV, "a", "3.9")]), "builds": 0}

    def build() -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        state["builds"] += 1
        return state["reply"], {}

    run = screens.Evaluator(store, lambda: state["print"], build, lambda: NOW)
    assert (run.tick(), run.tick()) == (0, 0)
    assert state["builds"] == 1  # the second pass saw the same fingerprint
    state["print"], state["reply"] = "p2", _reply([_fact(LEV, "a", "4.1")])
    assert run.tick() == 1
    assert [n["message"] for n in store.notifications(1)] == ["A left S"]


def _grid_record() -> dict[str, Any]:
    return {
        **_screen(ranges={LEV: {"min": None, "max": "4.0"}}),
        "view": "grid",
        "columns": ["a"],
        "sort": None,
        "shared": False,
    }


def test_a_screen_saved_while_the_inputs_are_unchanged_is_baselined_on_the_next_tick(
    tmp_path: Path,
) -> None:
    store = Store(tmp_path)
    state = {"print": "p1", "reply": _reply([_fact(LEV, "a", "3.9")])}
    run = screens.Evaluator(
        store, lambda: state["print"], lambda: (state["reply"], {}), lambda: NOW
    )
    assert run.tick() == 0  # no screen yet
    store.create(1, admin=False, record=_grid_record(), now=NOW)
    assert run.tick() == 0  # same inputs: the screen gets its baseline, nothing to tell
    assert store.to_evaluate()[0]["baseline"] is not None
    state["print"], state["reply"] = "p2", _reply([_fact(LEV, "a", "4.1")])
    assert run.tick() == 1
    assert [n["message"] for n in store.notifications(1)] == ["A left S"]


def test_the_extra_pass_leaves_a_baselined_screen_untouched(tmp_path: Path) -> None:
    store = Store(tmp_path)
    state = {"reply": _reply([_fact(LEV, "a", "3.9")])}
    run = screens.Evaluator(store, lambda: "p1", lambda: (state["reply"], {}), lambda: NOW)
    store.create(1, admin=False, record=_grid_record(), now=NOW)
    run.tick()
    before = store.to_evaluate()[0]["baseline"]
    later = datetime(2030, 1, 1, tzinfo=UTC)
    other = {**_grid_record(), "name": "T"}
    store.create(1, admin=False, record=other, now=later)
    run._clock = lambda: later
    state["reply"] = _reply([_fact(LEV, "a", "4.1")])  # would notify if re-evaluated
    run.tick()
    by_name = {i["screen"]["name"]: i for i in store.to_evaluate()}
    assert by_name["S"]["baseline"] == before
    assert by_name["T"]["baseline"] is not None
    assert store.notifications(1) == []


@pytest.mark.parametrize(
    ("error", "level"),
    [
        (KeyError("x"), logging.ERROR),
        (TypeError("x"), logging.ERROR),
        (OSError("x"), logging.WARNING),
    ],
)
def test_programming_errors_log_at_error_and_data_errors_at_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, error: Exception, level: int
) -> None:
    store = Store(tmp_path)
    store.create(1, admin=False, record=_grid_record(), now=NOW)

    def build() -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        raise error

    run = screens.Evaluator(store, lambda: "p1", build, lambda: NOW)
    run.start(period=0.01)
    try:
        deadline = time.monotonic() + 5
        while not caplog.records and time.monotonic() < deadline:
            time.sleep(0.01)
    finally:
        run.close()
    failed = [r for r in caplog.records if "could not be evaluated" in r.getMessage()]
    assert failed
    assert {r.levelno for r in failed} == {level}
    assert all(r.exc_info for r in failed)
    assert store.to_evaluate()[0]["baseline"] is None


def _unbaselinable_record(name: str) -> dict[str, Any]:
    """A news-dependent screen: with no Signal news it cannot be baselined."""
    return {
        **_screen(news7d=True),
        "name": name,
        "view": "grid",
        "columns": ["a"],
        "sort": None,
        "shared": False,
    }


def _counting_evaluator(store: Store, state: dict[str, Any]) -> screens.Evaluator:
    def build() -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        state["builds"] += 1
        return _reply([_fact(LEV, "a", "3.9")]), None  # no Signal news

    return screens.Evaluator(store, lambda: state["print"], build, lambda: NOW)


def test_an_unbaselinable_screen_does_not_rebuild_on_every_unchanged_tick(tmp_path: Path) -> None:
    store = Store(tmp_path)
    store.create(1, admin=False, record=_unbaselinable_record("S"), now=NOW)
    state: dict[str, Any] = {"print": "p1", "builds": 0}
    run = _counting_evaluator(store, state)
    for _ in range(5):
        run.tick()
    assert store.to_evaluate()[0]["baseline"] is None
    assert state["builds"] == 2  # the first pass, and one extra pass that baselined nothing


def test_a_changed_unbaselined_set_still_runs_the_extra_pass(tmp_path: Path) -> None:
    store = Store(tmp_path)
    store.create(1, admin=False, record=_unbaselinable_record("S"), now=NOW)
    state: dict[str, Any] = {"print": "p1", "builds": 0}
    run = _counting_evaluator(store, state)
    for _ in range(3):
        run.tick()
    assert state["builds"] == 2
    store.create(1, admin=False, record=_unbaselinable_record("T"), now=NOW)  # a new unbaselined
    run.tick()
    assert state["builds"] == 3
    run.tick()
    assert state["builds"] == 3  # unchanged again: skipped


def test_a_changed_fingerprint_still_builds_with_an_unbaselinable_screen(tmp_path: Path) -> None:
    store = Store(tmp_path)
    store.create(1, admin=False, record=_unbaselinable_record("S"), now=NOW)
    state: dict[str, Any] = {"print": "p1", "builds": 0}
    run = _counting_evaluator(store, state)
    for _ in range(3):
        run.tick()
    assert state["builds"] == 2
    state["print"] = "p2"
    run.tick()
    assert state["builds"] == 3
    run.tick()
    assert state["builds"] == 4  # the extra pass runs once for the new fingerprint
    run.tick()
    assert state["builds"] == 4


@pytest.mark.parametrize("error", [sqlite3.Error("db"), ValueError("bad")])
def test_data_errors_are_logged_at_warning_and_the_evaluator_thread_survives(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, error: Exception
) -> None:
    store = Store(tmp_path)
    store.create(1, admin=False, record=_grid_record(), now=NOW)
    calls = {"n": 0}

    def build() -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise error  # the call is patched to raise, once
        return _reply([_fact(LEV, "a", "3.9")]), {}

    run = screens.Evaluator(store, lambda: "p1", build, lambda: NOW)
    run.start(period=0.01)
    try:
        deadline = time.monotonic() + 5
        while calls["n"] < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert run._worker is not None and run._worker.is_alive()
    finally:
        run.close()
    assert calls["n"] >= 2  # the next tick ran after the failure
    failed = [r for r in caplog.records if "could not be evaluated" in r.getMessage()]
    assert [r.levelno for r in failed] == [logging.WARNING]
    assert failed[0].exc_info is not None and failed[0].exc_info[1] is error
