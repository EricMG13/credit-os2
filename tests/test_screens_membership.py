"""R17a: screen membership and notifications on hand-built coverage replies. The expected values
are the R17 brief's answer keys, written by hand; nothing is derived from the code under test."""

from __future__ import annotations

import decimal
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


def _failed(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if "could not be evaluated" in r.getMessage()]


def _wait(until: Any, seconds: float = 5) -> None:
    deadline = time.monotonic() + seconds
    while not until() and time.monotonic() < deadline:
        time.sleep(0.01)


@pytest.mark.parametrize(
    "error", [AttributeError("a"), IndexError("i"), decimal.InvalidOperation("d")]
)
def test_any_other_error_is_logged_once_and_the_evaluator_thread_survives(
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
        _wait(lambda: calls["n"] >= 2)
        assert run._worker is not None and run._worker.is_alive()
    finally:
        run.close()
    assert calls["n"] >= 2  # a later tick ran
    failed = [r for r in _failed(caplog) if r.levelno == logging.ERROR]
    assert len(failed) == 1
    assert failed[0].exc_info is not None and failed[0].exc_info[1] is error
    assert type(error).__name__ in failed[0].getMessage()


@pytest.mark.parametrize("error", [KeyboardInterrupt(), SystemExit(3)])
def test_keyboard_interrupt_and_system_exit_are_not_swallowed(
    tmp_path: Path, error: BaseException
) -> None:
    def build() -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        raise error

    store = Store(tmp_path)
    store.create(1, admin=False, record=_grid_record(), now=NOW)
    run = screens.Evaluator(store, lambda: "p1", build, lambda: NOW)
    with pytest.raises(type(error)):
        run._run(0)  # on this thread: no worker is left running


def _sequence(errors: list[Exception]) -> Any:
    calls = {"n": 0}

    def build() -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        calls["n"] += 1
        if calls["n"] <= len(errors):
            raise errors[calls["n"] - 1]
        return _reply([_fact(LEV, "a", "3.9")]), {}

    return build, calls


def test_a_repeating_failure_logs_one_error_then_debug_and_recovery_one_info(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    store = Store(tmp_path)
    store.create(1, admin=False, record=_grid_record(), now=NOW)
    build, _calls = _sequence([AttributeError("x")] * 3)
    run = screens.Evaluator(store, lambda: "p1", build, lambda: NOW)
    run.start(period=0.01)
    try:
        _wait(lambda: any(r.levelno == logging.INFO for r in caplog.records))
    finally:
        run.close()
    failed = _failed(caplog)
    assert [r.levelno for r in failed] == [logging.ERROR, logging.DEBUG, logging.DEBUG]
    info = [r for r in caplog.records if r.levelno == logging.INFO and "again" in r.getMessage()]
    assert len(info) == 1 and "after 3 failed" in info[0].getMessage()


def test_a_different_error_type_in_a_streak_logs_error_again(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    store = Store(tmp_path)
    store.create(1, admin=False, record=_grid_record(), now=NOW)
    build, calls = _sequence([AttributeError("x"), AttributeError("x"), IndexError("y")])
    run = screens.Evaluator(store, lambda: "p1", build, lambda: NOW)
    run.start(period=0.01)
    try:
        _wait(lambda: calls["n"] >= 4)
    finally:
        run.close()
    assert [r.levelno for r in _failed(caplog)] == [logging.ERROR, logging.DEBUG, logging.ERROR]


def test_two_evaluators_have_independent_streaks(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    runs: list[screens.Evaluator] = []

    def build() -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        for run in runs:
            run._stop.set()  # one failing pass, then the loop ends
        raise AttributeError("x")

    for name in ("a", "b"):
        (tmp_path / name).mkdir()
        store = Store(tmp_path / name)
        store.create(1, admin=False, record=_grid_record(), now=NOW)
        runs.append(screens.Evaluator(store, lambda: "p1", build, lambda: NOW))
    for run in runs:
        runs[0]._stop.clear()
        runs[1]._stop.clear()
        run._run(0)  # on this thread, as the worker would
    assert [r.levelno for r in _failed(caplog)] == [logging.ERROR, logging.ERROR]


def test_a_screen_that_always_fails_does_not_stop_the_next_one(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.DEBUG)
    store = Store(tmp_path)
    store.create(1, admin=False, record={**_grid_record(), "name": "bad"}, now=NOW)
    store.create(1, admin=False, record={**_grid_record(), "name": "good"}, now=NOW)
    ids = {i["screen"]["name"]: i["screen"]["id"] for i in store.to_evaluate()}
    real = screens.evaluate

    def evaluate(screen: Any, *args: Any) -> Any:
        if screen["name"] == "bad":
            raise decimal.InvalidOperation("bad figure")  # the call is patched to raise
        return real(screen, *args)

    monkeypatch.setattr(screens, "evaluate", evaluate)
    state = {"print": "p1", "reply": _reply([_fact(LEV, "a", "3.9")])}
    run = screens.Evaluator(
        store, lambda: state["print"], lambda: (state["reply"], {}), lambda: NOW
    )
    run.tick()
    by_name = {i["screen"]["name"]: i for i in store.to_evaluate()}
    assert by_name["good"]["baseline"] is not None  # screen 2 still got its baseline
    assert by_name["bad"]["baseline"] is None
    state["print"], state["reply"] = "p2", _reply([_fact(LEV, "a", "4.1")])
    run.tick()
    assert [n["message"] for n in store.notifications(1)] == ["A left good"]
    errors = [r for r in _failed(caplog) if r.levelno == logging.ERROR]
    assert len(errors) == 1 and str(ids["bad"]) in errors[0].getMessage()


def test_a_transient_store_error_on_one_screen_is_retried_and_logged_at_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = Store(tmp_path)
    store.create(1, admin=False, record=_grid_record(), now=NOW)
    state = {"print": "p1", "reply": _reply([_fact(LEV, "a", "3.9")])}
    run = screens.Evaluator(
        store, lambda: state["print"], lambda: (state["reply"], {}), lambda: NOW
    )
    run.tick()  # baselined
    state["print"], state["reply"] = "p2", _reply([_fact(LEV, "a", "4.1")])
    real = store.record_evaluation
    calls = {"n": 0}

    def record(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise sqlite3.OperationalError("database is locked")  # the call is patched, once
        return real(*args, **kwargs)

    monkeypatch.setattr(store, "record_evaluation", record)
    run.tick()  # the write fails: the change is not lost
    assert store.notifications(1) == []
    run.tick()  # same inputs again: the change is retried
    assert [n["message"] for n in store.notifications(1)] == ["A left S"]
    failed = _failed(caplog)
    assert [r.levelno for r in failed] == [logging.WARNING]


def test_two_screens_failing_with_the_same_type_are_each_logged_with_their_id(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.DEBUG)
    store = Store(tmp_path)
    for name in ("one", "two"):
        store.create(1, admin=False, record={**_grid_record(), "name": name}, now=NOW)
    ids = [i["screen"]["id"] for i in store.to_evaluate()]

    def evaluate(*_: Any) -> Any:
        raise decimal.InvalidOperation("bad")  # the call is patched to raise

    monkeypatch.setattr(screens, "evaluate", evaluate)
    run = screens.Evaluator(store, lambda: "p1", lambda: (_reply([]), {}), lambda: NOW)
    run.tick()
    errors = [r for r in _failed(caplog) if r.levelno == logging.ERROR]
    assert len(errors) == 2
    for one in ids:
        assert sum(str(one) in r.getMessage() for r in errors) == 1


def test_two_poison_screens_of_different_types_log_one_traceback_each_over_many_ticks(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.DEBUG)
    store = Store(tmp_path)
    for name in ("x", "y"):
        store.create(1, admin=False, record={**_grid_record(), "name": name}, now=NOW)

    def evaluate(screen: Any, *_: Any) -> Any:
        raise (AttributeError if screen["name"] == "x" else IndexError)("bad")

    monkeypatch.setattr(screens, "evaluate", evaluate)
    run = screens.Evaluator(store, lambda: "p1", lambda: (_reply([]), {}), lambda: NOW)
    for _ in range(30):
        run.tick()
    failed = _failed(caplog)
    assert sum(r.levelno == logging.ERROR for r in failed) == 2
    assert sum(r.levelno == logging.DEBUG for r in failed) == 58


def test_a_failing_screen_is_retried_on_the_full_pass_and_never_reported_as_recovered(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.DEBUG)
    store = Store(tmp_path)
    store.create(1, admin=False, record={**_grid_record(), "name": "P"}, now=NOW)
    state = {"print": "p1", "poison": False}
    real = screens.evaluate

    def evaluate(screen: Any, *args: Any) -> Any:
        if state["poison"] and screen["name"] == "P":
            raise decimal.InvalidOperation("bad")  # the call is patched to raise
        return real(screen, *args)

    monkeypatch.setattr(screens, "evaluate", evaluate)
    run = screens.Evaluator(
        store, lambda: state["print"], lambda: (_reply([_fact(LEV, "a", "3.9")]), {}), lambda: NOW
    )
    run.tick()  # P baselined
    state.update(print="p2", poison=True)
    run.tick()  # P fails
    store.create(1, admin=False, record={**_grid_record(), "name": "N"}, now=NOW)
    run.tick()  # N is baselined; P is left alone and still fails
    infos = [r for r in caplog.records if r.levelno == logging.INFO and "again" in r.getMessage()]
    assert infos == []


def _poisoned_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, names: tuple[str, ...], bad: set[str]
) -> tuple[Store, screens.Evaluator, dict[str, Any]]:
    """An Evaluator over screens `names`; those in `bad` (a set the test edits) raise on
    evaluation, the call being patched to raise."""
    store = Store(tmp_path)
    for name in names:
        store.create(1, admin=False, record={**_grid_record(), "name": name}, now=NOW)
    real = screens.evaluate

    def evaluate(screen: Any, *args: Any) -> Any:
        if screen["name"] in bad:
            raise decimal.InvalidOperation("bad")  # the call is patched to raise
        return real(screen, *args)

    monkeypatch.setattr(screens, "evaluate", evaluate)
    state: dict[str, Any] = {"print": "A", "reply": _reply([_fact(LEV, "a", "3.9")])}
    run = screens.Evaluator(
        store, lambda: state["print"], lambda: (state["reply"], {}), lambda: NOW
    )
    return store, run, state


def test_inputs_that_revert_after_a_failed_pass_are_evaluated_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad: set[str] = set()
    store, run, state = _poisoned_run(tmp_path, monkeypatch, ("G", "P"), bad)
    run.tick()  # inputs A: both screens baselined
    bad.add("P")
    state.update(print="B", reply=_reply([_fact(LEV, "a", "4.1")]))
    run.tick()  # inputs B: P fails, G records B and is told "A left G"
    bad.clear()
    state.update(print="A", reply=_reply([_fact(LEV, "a", "3.9")]))
    run.tick()  # inputs revert to A exactly: the pass must run again
    assert sorted(n["message"] for n in store.notifications(1) if n["message"].endswith(" G")) == [
        "A entered G",
        "A left G",
    ]


def test_a_deleted_screens_streak_is_dropped_and_a_returning_screen_starts_afresh(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.DEBUG)
    bad = {"P", "Q"}
    store, run, _ = _poisoned_run(tmp_path, monkeypatch, ("P", "Q"), bad)
    ids = {i["screen"]["name"]: i["screen"]["id"] for i in store.to_evaluate()}
    run.tick()
    store.delete(1, ids["P"])
    run.tick()
    assert ids["P"] not in run._screen_failures and ids["Q"] in run._screen_failures
    off = {
        **_grid_record(),
        "name": "Q",
        "notify": {"membership": False, "levels": [], "news": False},
    }
    store.update(1, admin=False, screen_id=ids["Q"], record=off, now=NOW)
    run.tick()  # Q is not evaluated: its streak is dropped
    assert ids["Q"] not in run._screen_failures
    store.update(
        1, admin=False, screen_id=ids["Q"], record={**_grid_record(), "name": "Q"}, now=NOW
    )
    before = len(caplog.records)
    run.tick()
    again = [r for r in caplog.records[before:] if ids["Q"] in r.getMessage()]
    assert [r.levelno for r in again if r.name == screens._LOGGER.name] == [logging.ERROR]
    assert not [
        r for r in caplog.records if r.levelno == logging.INFO and ids["Q"] in r.getMessage()
    ]


def test_a_screen_skipped_by_an_only_new_pass_is_neither_failed_nor_recovered(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    store = Store(tmp_path)
    store.create(1, admin=False, record={**_grid_record(), "name": "S"}, now=NOW)
    reply = _reply([_fact(LEV, "a", "3.9")])
    streaks: dict[str, Any] = {}
    screens._evaluate_pass(store, reply, {}, NOW, False, streaks)  # baselined
    (screen_id,) = streaks
    streaks[screen_id].failed(decimal.InvalidOperation("x"), "seed")  # a failure on record
    before = len(caplog.records)
    screens._evaluate_pass(store, reply, {}, NOW, True, streaks)  # S has a baseline: skipped
    assert caplog.records[before:] == []
    assert streaks[screen_id]._count == 1


def test_a_pass_that_evaluates_nothing_is_not_a_recovery(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = Store(tmp_path)
    store.create(1, admin=False, record=_grid_record(), now=NOW)
    mode = {"raise": True}

    def evaluate(*_: Any) -> None:
        if mode["raise"]:
            raise AttributeError("patched")

    monkeypatch.setattr(screens, "evaluate", evaluate)
    caplog.set_level(logging.DEBUG)
    reply = _reply([_fact(LEV, "a", "3.9")])
    streaks: dict[str, Any] = {}
    screens._evaluate_pass(store, reply, {}, NOW, False, streaks)  # fails
    mode["raise"] = False
    screens._evaluate_pass(store, reply, {}, NOW, False, streaks)  # evaluate() gives None
    mode["raise"] = True
    screens._evaluate_pass(store, reply, {}, NOW, False, streaks)  # fails again
    assert not [r for r in caplog.records if "evaluated again" in r.getMessage()]
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == 1


# ---- OI-14: screens keep running through a market-store outage


class _Hour(datetime):
    """`datetime` with the clock pinned, as `probe` reads the hour from it."""

    @classmethod
    def now(cls, tz: Any = None) -> Any:
        return NOW


class _Outage:
    """The real `screens.Sources`/`Evaluator` wiring; the market read time raises while `down`
    (the call is patched to raise), coverage then sends `market: None` with `marketError` as
    `coverage._market` does, and the News is whatever the test sets."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.store = Store(tmp_path)
        self.down = False
        self.members = ["a", "b"]
        self.news: dict[str, Any] = {}
        monkeypatch.setattr(screens, "signal_news", lambda *_: self.news)
        monkeypatch.setattr(screens, "datetime", _Hour)  # an hour boundary cannot change the print

        def read_at() -> str | None:
            if self.down:
                raise sqlite3.OperationalError("unable to open database file")
            return "2026-12-01T08:00:00+00:00"

        def coverage(*_: Any, **__: Any) -> dict[str, Any]:
            facts = [_fact(LEV, k, "3.0") for k in ("a", "b")]
            market = {
                "readAt": "2026-12-01T08:00:00+00:00",
                "matched": ["a", "b"],
                "issuers": {
                    k: {
                        "composite": "BB" if k in self.members else "B",
                        "bucket": "BB" if k in self.members else "B",
                        "agencies": [],
                    }
                    for k in ("a", "b")
                },
                "instruments": [],
            }
            if self.down:
                return _reply(facts, market=None, marketError="market data unavailable")
            return _reply(facts, market=market)

        self.sources = screens.Sources(
            scope=lambda: None,
            library=list,
            coverage=coverage,
            desk=None,
            read_at=read_at,
            signal_root=None,
            publication=tmp_path / "data.js",
        )
        self.evaluator = screens.Evaluator(
            self.store,
            lambda: screens.probe(self.sources),
            lambda: screens.inputs(self.sources),
            lambda: NOW,
        )

    def add(self, name: str, screen: dict[str, Any]) -> str:
        record = {**screen, "name": name, "view": "grid", "columns": ["a"], "sort": None}
        return str(
            self.store.create(1, admin=False, record={**record, "shared": False}, now=NOW)["id"]
        )

    def baseline_rows(self) -> dict[str, Any]:
        with sqlite3.connect(self.store._path) as db:
            return {r[0]: r for r in db.execute("SELECT * FROM baselines")}

    def messages(self) -> list[str]:
        return [n["message"] for n in self.store.notifications(1)]


def _news_screen() -> dict[str, Any]:
    screen = _screen()
    screen["notify"] = {"membership": False, "levels": [], "news": True}
    return screen


def _market_screen() -> dict[str, Any]:
    return _screen(rating={"basis": "composite", "values": ["BB"]})


def _story(n: int) -> dict[str, Any]:
    story = {"headline": "New thing", "date": "2026-12-01T08:00:00+00:00", "kind": "news"}
    return {k: {"count7d": 1, "stories": [{**story, "id": n}]} for k in ("a", "b")}


def test_a_market_outage_still_evaluates_news_only_screens_and_leaves_market_baselines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _Outage(tmp_path, monkeypatch)
    world.add("N", _news_screen())
    world.add("M", _market_screen())
    world.news = _story(1)
    world.evaluator.tick()  # baselines for both
    before = world.baseline_rows()
    assert len(before) == 2
    world.down, world.news = True, _story(2)
    assert world.evaluator.tick() == 2  # both members have a new story; the outage raises nothing
    assert sorted(world.messages()) == ["A has a new Signal story: New thing"] + [
        "B has a new Signal story: New thing"
    ]
    market_id = next(
        i["screen"]["id"] for i in world.store.to_evaluate() if i["screen"]["name"] == "M"
    )
    assert world.baseline_rows()[market_id] == before[market_id]  # byte-identical row


def test_the_market_skip_is_logged_once_per_pass_with_its_reason_and_no_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    world = _Outage(tmp_path, monkeypatch)
    world.add("N", _news_screen())
    market_id = world.add("M", _market_screen())
    world.news = _story(1)
    world.evaluator.tick()
    caplog.set_level(logging.DEBUG)
    caplog.clear()
    world.down = True
    world.evaluator.tick()
    skips = [r for r in caplog.records if market_id in r.getMessage()]
    assert len(skips) == 1
    assert "the market store could not be read" in skips[0].getMessage()
    assert skips[0].levelno == logging.WARNING
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR or r.exc_info]
    world.evaluator.tick()  # same fingerprint: no new pass, no new line
    assert len([r for r in caplog.records if market_id in r.getMessage()]) == 1


def test_a_market_screen_changed_across_an_outage_is_notified_once_after_recovery_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _Outage(tmp_path, monkeypatch)
    world.add("M", _market_screen())
    world.evaluator.tick()  # baseline: a and b are in
    world.down = True
    world.members = ["a"]  # b leaves while the store cannot be read
    assert world.evaluator.tick() == 0 and world.messages() == []  # no "everyone left"
    assert world.evaluator.tick() == 0 and world.messages() == []
    world.down = False
    assert world.evaluator.tick() == 1
    assert world.messages() == ["B left M"]
    assert world.evaluator.tick() == 0 and world.messages() == ["B left M"]


def test_an_outage_that_starts_notifies_nothing_for_a_market_screen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _Outage(tmp_path, monkeypatch)
    world.add("M", _market_screen())
    world.evaluator.tick()
    world.down = True
    assert world.evaluator.tick() == 0
    assert world.messages() == []


def _levels_of(caplog: pytest.LogCaptureFixture, screen_id: str) -> list[int]:
    return [r.levelno for r in caplog.records if screen_id in r.getMessage()]


def test_a_skip_is_a_warning_only_when_the_market_store_could_not_be_read(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    market, news = _market_screen(), _news_screen()
    both = {**_news_screen(), "filters": _market_screen()["filters"]}
    cases: list[tuple[str, dict[str, Any], dict[str, Any], dict[str, Any] | None]] = [
        ("m1", market, {"market": None, "marketError": "market data unavailable"}, {}),
        ("m2", market, {"market": None}, {}),
        ("m3", market, {"market": {"readAt": None}}, {}),
        ("n1", news, {"market": None}, None),
        ("b1", both, {"market": None, "marketError": "market data unavailable"}, None),
    ]
    for screen_id, screen, reply, found in cases:
        screens._log_skip(screen_id, screen, reply, found)
    want = {
        "m1": logging.WARNING, "m2": logging.INFO, "m3": logging.INFO,
        "n1": logging.INFO, "b1": logging.WARNING,
    }  # fmt: skip
    assert {k: _levels_of(caplog, k) for k in want} == {k: [v] for k, v in want.items()}


def test_a_skip_reason_is_logged_once_while_another_screen_keeps_failing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    world = _Outage(tmp_path, monkeypatch)
    market_id = world.add("M", _market_screen())
    failing = world.add("F", _screen())
    world.evaluator.tick()
    real = world.store.record_evaluation

    def record(screen_id: str, *args: Any, **kwargs: Any) -> Any:
        if screen_id == failing:
            raise sqlite3.OperationalError("disk I/O error")  # the call is patched to raise
        return real(screen_id, *args, **kwargs)

    monkeypatch.setattr(world.store, "record_evaluation", record)
    world.down = True
    caplog.set_level(logging.DEBUG)
    caplog.clear()
    for _ in range(5):  # F fails, so every tick is a full pass
        world.evaluator.tick()
    assert len(_levels_of(caplog, market_id)) == 1


def test_a_market_screen_created_during_an_outage_has_its_skip_logged_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    world = _Outage(tmp_path, monkeypatch)
    world.add("N", _news_screen())
    world.news = _story(1)
    world.evaluator.tick()
    world.down = True
    world.evaluator.tick()
    new_id = world.add("M2", _market_screen())
    caplog.set_level(logging.DEBUG)
    caplog.clear()
    for _ in range(5):  # only_new passes: the new screen has no baseline
        world.evaluator.tick()
    assert _levels_of(caplog, new_id) == [logging.WARNING]
    world.down = False
    world.evaluator.tick()
    assert world.messages() == []  # baselined on recovery, nothing invented


def _skip_lines(caplog: pytest.LogCaptureFixture, screen_id: str) -> list[int]:
    return [
        r.levelno
        for r in caplog.records
        if screen_id in r.getMessage() and "was not evaluated" in r.getMessage()
    ]


def test_a_skip_is_logged_again_after_the_screen_was_evaluated_on_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    world = _Outage(tmp_path, monkeypatch)
    market_id = world.add("M", _market_screen())
    world.evaluator.tick()
    caplog.set_level(logging.DEBUG)
    world.down = True
    world.evaluator.tick()
    world.evaluator.tick()
    assert _skip_lines(caplog, market_id) == [logging.WARNING]
    world.down = False
    world.evaluator.tick()  # evaluated on recovery: the reason is forgotten
    world.down = True
    world.evaluator.tick()
    world.evaluator.tick()
    assert _skip_lines(caplog, market_id) == [logging.WARNING] * 2


def test_a_skip_is_logged_again_when_the_screen_left_the_list_during_the_outage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    world = _Outage(tmp_path, monkeypatch)
    market_id = world.add("M", _market_screen())
    world.evaluator.tick()
    caplog.set_level(logging.DEBUG)
    world.down = True
    world.evaluator.tick()
    assert _skip_lines(caplog, market_id) == [logging.WARNING]
    market = {**_market_screen(), "name": "M", "view": "grid", "columns": ["a"], "sort": None}
    off = {**market, "notify": {"membership": False, "levels": [], "news": False}}
    world.store.update(1, admin=False, screen_id=market_id, record=off, now=NOW)
    world.add("N", _news_screen())  # a screen with no baseline makes the next tick a pass
    world.evaluator.tick()  # M is not listed: its reason is dropped
    world.store.update(1, admin=False, screen_id=market_id, record=market, now=NOW)
    world.evaluator.tick()
    assert _skip_lines(caplog, market_id) == [logging.WARNING] * 2
