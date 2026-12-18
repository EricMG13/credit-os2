"""Properties of the monitor's pure state transition."""

from itertools import pairwise

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_iq_monitors import (
    T0,
    Scenario,
    at,
    day,
    deadline,
    last,
    recorded_daily,
    recorded_feed,
    recorded_two_day,
    value_fields,
)


@pytest.fixture(scope="module")
def monitors():
    from deploy_workflow.iq import monitors

    return monitors


VALUES = st.sampled_from(("4.9", "5.0", "5.1"))


@settings(max_examples=200, deadline=None)
@given(
    st.sampled_from((9, 18, 19)),
    st.lists(
        st.tuples(
            st.sampled_from((9, 18, 19)),
            st.integers(0, 2),
            st.one_of(st.none(), st.just("failure"), st.lists(VALUES, min_size=1, max_size=3)),
        ),
        max_size=10,
    ),
)
def test_one_no_data_per_gap(monitors, return_hour, actions):
    scenario = Scenario(monitors)
    scenario.tick(T0)
    alerts = list(scenario.tick(at(14, 18, 1)).alerts)
    assert scenario.tick(at(14, 19)).alerts == ()
    points = [(14, "4.0"), (15, "6.0")]
    alerts.extend(scenario.tick(at(17, return_hour), *points).alerts)
    expected = {at(14, 18), at(16, 18)}
    due_day = 16
    for d, (hour, lag, action) in enumerate(actions, 18):
        when = at(d, hour)
        # Each elapsed deadline counts once, even when this read supplies the data.
        if when > at(due_day, 18):
            expected.add(at(due_day, 18))
        if action == "failure":
            result = scenario.fail(when)
        elif action is None:
            result = scenario.tick(when)
        else:
            newest = d - lag
            first = newest - len(action) + 1
            points.extend((n, value) for n, value in enumerate(action, first) if n >= due_day)
            due_day = points[-1][0] + 1
            if when > at(due_day, 18):
                expected.add(at(due_day, 18))
            result = scenario.tick(when, *points)
        alerts.extend(result.alerts)
    gaps = [alert.gap_expected_at for alert in alerts if alert.kind == "no_data"]
    assert set(gaps) == expected
    assert len(gaps) == len(set(gaps))


@settings(max_examples=200, deadline=None)
@given(VALUES, VALUES, st.booleans())
def test_reevaluation_raises_nothing(monitors, first, newest, late):
    scenario = Scenario(monitors)
    scenario.tick(T0, (14, first))
    now = at(16, 19) if late else at(15)
    result = scenario.tick(now, (14, first), (15, newest))
    again = scenario.tick(now, (14, first), (15, newest))
    assert again.alerts == again.recorded == ()
    assert again.state == result.state
    assert last(again.state) == (day(15), newest, newest == "5.1")


@settings(max_examples=200, deadline=None)
@given(st.lists(VALUES, min_size=2, max_size=6), st.booleans(), st.data())
def test_split_equals_whole_from_an_established_state(monitors, values, two_day, data):
    split_at = data.draw(st.integers(1, len(values) - 1), label="split position")
    schedule = recorded_two_day if two_day else recorded_daily
    whole = Scenario(monitors, feed=recorded_feed(schedule))
    split = Scenario(monitors, feed=recorded_feed(schedule))
    for scenario in (whole, split):
        scenario.tick(T0, (14, "5.0"))
    points = tuple(enumerate(values, 15))
    batch = whole.tick(at(15), *points)
    first = split.tick(at(15), *points[:split_at])
    second = split.tick(at(15), *points[split_at:])
    assert tuple(map(value_fields, batch.alerts)) == tuple(
        map(value_fields, first.alerts + second.alerts)
    )
    assert (
        last(batch.state)
        == last(second.state)
        == (
            day(14 + len(values)),
            values[-1],
            values[-1] == "5.1",
        )
    )
    assert batch.state.open_gap is second.state.open_gap is None
    if not two_day:
        due_day = 15 + len(values)
        expected = (day(due_day), at(due_day, 18), None)
        assert deadline(batch.state) == deadline(second.state) == expected


@settings(max_examples=200, deadline=None)
@given(st.lists(st.integers(4, 6), min_size=1, max_size=8), st.booleans())
def test_crossed_values_are_beyond_the_threshold(monitors, values, below):
    scenario = Scenario(monitors, op="below" if below else "above")
    initial = scenario.tick(T0, (14, str(values[0])))
    beyond = 4 if below else 6
    assert tuple(map(value_fields, initial.alerts)) == (
        (("breach_at_set", day(14), str(beyond), True),) if values[0] == beyond else ()
    )
    points = tuple((d, str(value)) for d, value in enumerate(values[1:], 15))
    result = scenario.tick(at(15), *points)
    expected = [
        ("crossed", day(d), str(value), True)
        for d, (previous, value) in enumerate(pairwise(values), 15)
        if previous != beyond and value == beyond
    ]
    assert list(map(value_fields, result.alerts)) == expected


@settings(max_examples=200, deadline=None)
@given(VALUES, st.lists(st.booleans(), min_size=1, max_size=10))
def test_last_value_survives_failed_and_empty_reads(monitors, value, failures):
    scenario = Scenario(monitors)
    scenario.tick(T0, (14, value))
    checked = T0
    for d, failed in enumerate(failures, 15):
        when = at(d)
        result = scenario.fail(when) if failed else scenario.tick(when)
        checked = checked if failed else when
        assert last(result.state) == (day(14), value, value == "5.1")
        assert result.state.last_attempt_at == when
        assert result.state.last_attempt_failed == ("source_error" if failed else None)
        assert result.state.last_success_at == checked
        assert deadline(result.state)[:2] == (day(15), at(15, 18))
        assert result.recorded == ()
