"""Frozen examples for monitor evaluation."""

from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from unittest.mock import Mock, call

import pytest

from deploy_workflow.iq.feeds import (
    Feed,
    Obligation,
    Observation,
    ReadFailed,
    ReadOk,
    SeriesId,
    freshness_view,
)
from deploy_workflow.iq.values import InvalidValue

LIVE = frozenset({"recorded_feed"})
SERIES = SeriesId("recorded_feed", "Example P", "leverage", "x", None)


def day(number):
    return date(2026, 12, number)


def at(number, hour=9, second=0):
    return datetime(2026, 12, number, hour, second=second, tzinfo=UTC)


T0 = at(14, 8)


class recorded_daily:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """

    def next_obligation(self, last_data_date, set_at, last_success_at):
        if last_data_date is not None:
            due = last_data_date + timedelta(days=1)
            return Obligation(due, datetime.combine(due, time(18, tzinfo=UTC)))
        first = datetime.combine(set_at.date(), time(18, tzinfo=UTC))
        if first <= set_at:
            first += timedelta(days=1)
        return Obligation(first.date(), first)


class recorded_two_day(recorded_daily):
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """

    def next_obligation(self, last_data_date, set_at, last_success_at):
        if last_data_date is None:
            return super().next_obligation(last_data_date, set_at, last_success_at)
        due = last_data_date + timedelta(days=4)
        return Obligation(
            last_data_date + timedelta(days=2), datetime.combine(due, time(18, tzinfo=UTC))
        )


class recorded_stale:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """

    def is_stale(self, view):
        return view.freshness in ("overdue", "read_failed")


def recorded_feed(schedule=recorded_daily, *, run_figures=False):
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    if run_figures:
        return Feed("recorded_feed", "Recorded feed", "run_figures", None, recorded_stale())
    return Feed("recorded_feed", "Recorded feed", "dated", schedule(), recorded_stale())


@pytest.fixture(scope="module")
def monitors():
    from deploy_workflow.iq import monitors

    return monitors


def observations(*points):
    return tuple(Observation(SERIES, day(d), value) for d, value in points)


class Scenario:
    def __init__(self, rules, *, feed=None, op="above"):
        self.rules = rules
        self.monitor = rules.Monitor(
            1, 1, 2, 3, 1, "id:p", "s1", SERIES, op, "5.0", T0, "active", 1
        )
        self.feed = recorded_feed() if feed is None else feed
        self.state = rules.initial_state(self.monitor, self.feed)
        self.known = {}

    def read(self, reading, now):
        result = self.rules.evaluate(
            self.monitor, self.state, self.known, reading, self.feed, now, live=LIVE
        )
        self.state = result.state
        self.known.update((point.as_of, point.value) for point in result.recorded)
        return result

    def tick(self, read_at, *points, now=None):
        return self.read(ReadOk(observations(*points), read_at), now or read_at)

    def fail(self, when):
        return self.read(ReadFailed("source_error", when), when)


def last(state):
    return state.last_data_date, state.last_value, state.last_condition


def deadline(state):
    return state.next_data_from, state.next_expected_at, state.open_gap


def kinds(result):
    return tuple(alert.kind for alert in result.alerts)


def gap_fields(alert):
    return (
        (alert.kind, alert.gap_expected_at),
        (alert.last_data_date, alert.last_value, alert.last_success_at, alert.read_failure),
        (alert.freshness, alert.stale, alert.raised_at),
    )


def value_fields(alert):
    return alert.kind, alert.observation_as_of, alert.value, alert.breached


def test_k1_a_feed_that_stops_raises_no_data_once_per_gap(monitors):
    scenario = Scenario(monitors)
    first, second = at(15, 18), at(18, 18)
    late_first, late_second = at(15, 18, 1), at(18, 18, 1)
    rows = [
        (T0, None, T0, 14, "4.0", first, None, ()),
        (first, None, first, 14, "4.0", first, None, ()),
        (late_first, None, late_first, 14, "4.0", first, first, ("no_data",)),
        (at(17), "source_error", late_first, 14, "4.0", first, first, ()),
        (at(18), None, at(18), 17, "4.1", second, None, ()),
        (late_second, None, late_second, 17, "4.1", second, second, ("no_data",)),
    ]
    for when, failure, checked, data, value, due, gap, expected in rows:
        points = ((14, "4.0"), (17, "4.1")) if data == 17 else ((14, "4.0"),)
        result = scenario.fail(when) if failure else scenario.tick(when, *points)
        assert result.state == monitors.MonitorState(
            0, when, failure, checked, day(data), value, False, due.date(), due, gap
        )
        assert result.state.last_condition is False
        assert kinds(result) == expected
        for alert in result.alerts:
            assert gap_fields(alert) == (
                ("no_data", gap),
                (day(data), value, checked, None),
                ("overdue", True, when),
            )
            assert alert.stale is True
            assert value_fields(alert) == ("no_data", None, None, None)
            assert alert.previous_value is None


def test_k2_a_feed_that_never_delivered(monitors):
    scenario = Scenario(monitors)
    assert deadline(scenario.state) == (day(14), at(14, 18), None)
    assert scenario.tick(T0).alerts == ()
    (gap,) = scenario.tick(at(14, 18, 1)).alerts
    assert (gap.kind, gap.gap_expected_at) == ("no_data", at(14, 18))
    assert (gap.last_data_date, gap.last_value) == (None, None)
    assert scenario.tick(at(15)).alerts == ()
    result = scenario.tick(at(15, 10), (15, "6.0"))
    assert tuple(map(value_fields, result.alerts)) == (("breach_on_return", day(15), "6.0", True),)
    assert deadline(result.state) == (day(16), at(16, 18), None)


def test_k3_set_tests_the_current_value_only(monitors):
    points = ((12, "6.0"), (13, "4.0"), (14, "4.0"))
    result = Scenario(monitors).tick(T0, *points)
    assert result.alerts == ()
    assert result.recorded == observations(*points)
    (alert,) = Scenario(monitors).tick(T0, (14, "6.0")).alerts
    assert value_fields(alert) == ("breach_at_set", day(14), "6.0", True)
    assert alert.breached is True
    assert alert.freshness == "on_time"


def test_k4_return_is_tested_whatever_came_before(monitors):
    scenario = Scenario(monitors)
    assert kinds(scenario.tick(T0, (14, "6.0"))) == ("breach_at_set",)
    (gap,) = scenario.tick(at(15, 18, 1), (14, "6.0")).alerts
    assert (gap.kind, gap.gap_expected_at) == ("no_data", at(15, 18))
    points = ((14, "6.0"), (16, "7.0"))
    result = scenario.tick(at(16), *points)
    (alert,) = result.alerts
    assert value_fields(alert) == ("breach_on_return", day(16), "7.0", True)
    assert alert.freshness == "on_time"
    assert deadline(result.state) == (day(17), at(17, 18), None)
    assert scenario.tick(at(16, 10), *points).alerts == ()
    assert scenario.tick(at(17), *points, (17, "7.5")).alerts == ()


@pytest.mark.parametrize(
    ("points", "expected"),
    [
        (((15, "6.0"), (16, "7.0"), (17, "4.0")), ()),
        (
            ((15, "6.0"), (16, "4.0"), (17, "7.0")),
            (("breach_on_return", day(17), "7.0", True),),
        ),
    ],
)
def test_return_tests_only_the_latest_observation_in_a_batch(monitors, points, expected):
    scenario = Scenario(monitors)
    scenario.tick(T0, (14, "4.0"))
    assert kinds(scenario.tick(at(15, 19))) == ("no_data",)
    result = scenario.tick(at(17), (14, "4.0"), *points)
    assert tuple(map(value_fields, result.alerts)) == expected
    assert deadline(result.state) == (day(18), at(18, 18), None)


def test_k4b_skipped_tick_raises_no_data_then_the_return(monitors):
    scenario = Scenario(monitors)
    assert kinds(scenario.tick(T0, (14, "6.0"))) == ("breach_at_set",)
    points = ((14, "6.0"), (16, "7.0"))
    result = scenario.tick(at(16), *points)
    gap, breach = result.alerts
    assert gap_fields(gap) == (
        ("no_data", at(15, 18)),
        (day(16), "7.0", at(16), None),
        ("on_time", False, at(16)),
    )
    assert value_fields(breach) == ("breach_on_return", day(16), "7.0", True)
    assert breach.freshness == "on_time"
    assert deadline(result.state) == (day(17), at(17, 18), None)
    assert scenario.tick(at(16, 10), *points).alerts == ()
    timely = Scenario(monitors)
    timely.tick(T0, (14, "6.0"))
    assert timely.tick(at(15, 18), (15, "7.0"), now=at(16)).alerts == ()


@pytest.mark.parametrize(
    ("op", "values", "expected"),
    [
        ("above", ("4.9", "5.0", "5.1", "5.2", "4.0", "6.0"), ("5.1", "6.0")),
        ("below", ("5.1", "5.0", "4.9", "4.8", "6.0", "4.0"), ("4.9", "4.0")),
    ],
)
def test_k5_crossings_while_uninterrupted(monitors, op, values, expected):
    scenario = Scenario(monitors, op=op)
    assert not scenario.tick(T0, (14, values[0])).alerts
    alerts = [
        alert
        for d, value in enumerate(values[1:], 15)
        for alert in scenario.tick(at(d), (d, value)).alerts
    ]
    assert list(map(value_fields, alerts)) == [
        ("crossed", day(16), expected[0], True),
        ("crossed", day(19), expected[1], True),
    ]


def test_k6_corrections(monitors):
    scenario = Scenario(monitors)
    scenario.tick(T0, (14, "5.1"))
    result = scenario.tick(at(14), (14, "5.3"))
    (alert,) = result.alerts
    assert value_fields(alert) == ("correction", day(14), "5.3", True)
    assert alert.previous_value == "5.1"
    assert last(result.state) == (day(14), "5.3", True)
    result = scenario.tick(at(14, 10), (14, "5.30"))
    assert result.alerts == result.recorded == ()
    assert result.state.last_value == scenario.known[day(14)] == "5.3"

    older = Scenario(monitors)
    older.tick(T0, (14, "4.0"))
    older.tick(at(15), (14, "4.0"), (15, "4.2"))
    result = older.tick(at(15, 10), (14, "4.5"), (15, "4.2"))
    (alert,) = result.alerts
    assert value_fields(alert) == ("correction", day(14), "4.5", None)
    assert alert.previous_value == "4.0"
    assert result.recorded == observations((14, "4.5"))
    assert last(result.state) == (day(15), "4.2", False)
    assert result.state.last_attempt_at == result.state.last_success_at == at(15, 10)

    crossing = Scenario(monitors)
    crossing.tick(T0, (14, "4.9"))
    result = crossing.tick(at(14), (14, "5.2"))
    (alert,) = result.alerts
    assert value_fields(alert) == ("correction", day(14), "5.2", True)
    assert alert.previous_value == "4.9"
    assert result.state.last_value == "5.2"
    assert crossing.tick(at(15), (14, "5.2"), (15, "5.4")).alerts == ()


def test_k7_failed_and_empty_reads_keep_the_last_value(monitors):
    scenario = Scenario(monitors)
    scenario.tick(T0, (14, "4.0"))
    failed = scenario.fail(at(15))
    assert failed.alerts == failed.recorded == ()
    assert failed.state.last_attempt_failed == "source_error"
    assert failed.state.last_success_at == T0
    assert failed.state.last_value == "4.0"
    freshness = freshness_view(
        scenario.feed.kind,
        failed.state.next_expected_at,
        failed.state.open_gap,
        failed.state.last_attempt_failed is not None,
        at(15),
    )
    assert freshness == "read_failed"
    empty = scenario.tick(at(15, 12))
    assert empty.alerts == empty.recorded == ()
    assert empty.state.last_attempt_failed is None
    assert empty.state.last_success_at == at(15, 12)
    assert empty.state.last_value == "4.0"
    assert deadline(empty.state) == (day(15), at(15, 18), None)
    (alert,) = scenario.fail(at(15, 18, 1)).alerts
    assert gap_fields(alert) == (
        ("no_data", at(15, 18)),
        (day(14), "4.0", at(15, 12), "source_error"),
        ("overdue", True, at(15, 18, 1)),
    )


def test_no_data_uses_evaluation_time_after_an_earlier_read(monitors):
    scenario = Scenario(monitors)
    scenario.tick(T0, (14, "6.0"))
    now = at(15, 19)
    result = scenario.tick(at(15), (14, "6.0"), now=now)
    (alert,) = result.alerts
    assert (alert.kind, alert.gap_expected_at) == ("no_data", at(15, 18))
    assert (alert.raised_at, alert.freshness) == (now, "overdue")


def test_replacement_schedule_receives_read_time(monitors):
    feed = recorded_feed()
    schedule = Mock(spec=recorded_daily, wraps=recorded_daily())
    scenario = Scenario(monitors, feed=replace(feed, schedule=schedule))
    scenario.tick(T0, (14, "4.0"))
    scenario.tick(at(15), (14, "4.0"), (15, "4.1"), now=at(15, 10))
    assert schedule.next_obligation.call_args_list == [
        call(None, T0, None),
        call(day(14), T0, T0),
        call(day(15), T0, at(15)),
    ]


def test_k8_run_figures_feed_has_no_clock(monitors):
    scenario = Scenario(monitors, feed=recorded_feed(run_figures=True))
    for d in range(14, 24):
        result = scenario.tick(at(d))
        assert result.alerts == ()
        assert deadline(result.state) == (None, None, None)
        assert result.state.last_success_at == at(d)
    (alert,) = scenario.tick(at(24), (24, "6.0")).alerts
    assert (alert.kind, alert.freshness, alert.stale) == ("breach_at_set", "on_publication", False)


def test_k10_old_data_on_return_opens_a_new_gap(monitors):
    scenario = Scenario(monitors)
    scenario.tick(T0, (14, "4.0"))
    assert kinds(scenario.tick(at(15, 18, 1))) == ("no_data",)
    result = scenario.tick(at(18), (14, "4.0"), (15, "6.0"))
    assert kinds(result) == ("breach_on_return", "no_data")
    breach, gap = result.alerts
    assert breach.value == "6.0"
    assert gap.gap_expected_at == at(16, 18)
    assert (gap.last_data_date, gap.last_value) == (day(15), "6.0")
    assert all(a.freshness == "overdue" and a.stale is True for a in result.alerts)
    assert deadline(result.state) == (day(16), at(16, 18), at(16, 18))


def test_k12_older_first_value_during_a_gap(monitors):
    scenario = Scenario(monitors)
    assert not scenario.tick(T0).alerts
    (gap,) = scenario.tick(at(14, 18, 1)).alerts
    assert (gap.kind, gap.gap_expected_at) == ("no_data", at(14, 18))
    assert (gap.last_data_date, gap.last_value) == (None, None)
    result = scenario.tick(at(15), (13, "6.0"))
    (alert,) = result.alerts
    assert value_fields(alert) == ("breach_at_set", day(13), "6.0", True)
    assert alert.freshness == "overdue"
    assert deadline(result.state) == (day(14), at(14, 18), at(14, 18))
    result = scenario.tick(at(15, 10), (13, "6.0"), (14, "6.5"))
    (alert,) = result.alerts
    assert value_fields(alert) == ("breach_on_return", day(14), "6.5", True)
    assert alert.freshness == "on_time"
    assert deadline(result.state) == (day(15), at(15, 18), None)


def test_k13_split_changes_the_obligation_under_a_two_day_schedule(monitors):
    scenario = Scenario(monitors, feed=recorded_feed(recorded_two_day))
    assert scenario.tick(T0, (14, "4.0")).alerts == ()
    assert deadline(scenario.state) == (day(16), at(18, 18), None)
    start, known = scenario.state, scenario.known.copy()
    whole = scenario.tick(at(17), (16, "4.1"), (17, "4.2"))
    scenario.state, scenario.known = start, known
    first = scenario.tick(at(17), (16, "4.1"))
    split = scenario.tick(at(17), (17, "4.2"))
    assert whole.alerts == first.alerts == split.alerts == ()
    assert last(whole.state) == last(split.state) == (day(17), "4.2", False)
    assert deadline(whole.state) == (day(19), at(21, 18), None)
    assert deadline(split.state) == (day(18), at(20, 18), None)


def test_alert_order_within_one_call(monitors):
    scenario = Scenario(monitors)
    scenario.tick(T0, (14, "4.0"))
    scenario.tick(at(15), (15, "4.2"))
    result = scenario.tick(at(18), (14, "4.1"), (15, "4.3"), (16, "6.0"))
    assert [(a.kind, a.observation_as_of, a.gap_expected_at) for a in result.alerts] == [
        ("no_data", None, at(16, 18)),
        ("correction", day(14), None),
        ("correction", day(15), None),
        ("breach_on_return", day(16), None),
        ("no_data", None, at(17, 18)),
    ]


def test_r3_refusals(monitors):
    scenario = Scenario(monitors)
    one, two = observations((14, "6.0"), (15, "4.0"))
    other = replace(one, series=replace(SERIES, measure="gross leverage"))
    malformed = replace(one)
    object.__setattr__(malformed, "value", "NaN")
    inputs = {
        "monitor": scenario.monitor,
        "state": scenario.state,
        "known": scenario.known,
        "reading": ReadOk((one,), T0),
        "feed": scenario.feed,
        "now": T0,
        "live": LIVE,
    }
    for changes in (
        {"monitor": replace(scenario.monitor, state="ended")},
        {"live": frozenset()},
        {"monitor": replace(scenario.monitor, series=replace(SERIES, feed_id="another"))},
        {"reading": ReadOk((other,), T0)},
        {"reading": ReadOk((one, one), T0)},
        {"reading": ReadOk((two, one), T0)},
        {"reading": ReadOk((one,), at(14))},
        {"now": T0.replace(tzinfo=None)},
        {"reading": ReadOk((malformed,), T0)},
        {"monitor": replace(scenario.monitor, threshold=5.0)},
    ):
        with pytest.raises(InvalidValue):
            monitors.evaluate(**(inputs | changes))

    for known in ({day(13): 5.0}, {"2026-12-14": "6.0"}, {T0: "6.0"}):
        with pytest.raises(InvalidValue) as error:
            monitors.evaluate(**(inputs | {"known": known, "reading": ReadOk((), T0)}))
        assert error.value.field == "known"

    schedule = Mock(spec=recorded_daily)
    feed = replace(scenario.feed, schedule=schedule)
    for obligation in (Obligation(day(14), at(15, 18)), Obligation(day(15), at(14, 18))):
        schedule.next_obligation.return_value = obligation
        with pytest.raises(InvalidValue) as error:
            monitors.evaluate(**(inputs | {"feed": feed}))
        assert error.value.field == "schedule"
    assert scenario.known == {}
    assert monitors.evaluate(**inputs).state.last_value == "6.0"


def test_last_condition_refuses_integer_zero(monitors):
    scenario = Scenario(monitors)
    scenario.tick(T0, (14, "4.0"))
    with pytest.raises(InvalidValue) as error:
        replace(scenario.state, last_condition=0)
    assert error.value.field == "last_condition"


def test_dated_feed_refuses_a_state_without_an_obligation(monitors):
    scenario = Scenario(monitors)
    scenario.state = replace(scenario.state, next_data_from=None, next_expected_at=None)
    with pytest.raises(InvalidValue) as error:
        scenario.tick(at(14, 19))
    assert error.value.field == "state"


def test_back_filled_date_is_recorded_and_silent(monitors):
    scenario = Scenario(monitors)
    scenario.tick(T0, (14, "4.0"))
    result = scenario.tick(at(14), (13, "6.0"), (14, "4.0"))
    assert result.alerts == ()
    assert result.recorded == observations((13, "6.0"))
    assert last(result.state) == (day(14), "4.0", False)


def test_rev_is_left_as_read(monitors):
    scenario = Scenario(monitors)
    assert scenario.state.rev == 0
    scenario.state = replace(scenario.state, rev=7)
    result = scenario.tick(T0, (14, "6.0"))
    assert result.state.rev == 7
    assert type(result.state.rev) is int
    assert result.state.last_value == "6.0"
