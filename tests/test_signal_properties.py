"""Deterministic hypothesis property tests for Signal schedule and ranking arithmetic."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from deploy_workflow.signal.schedule import Schedule, next_run, previous_run
from deploy_workflow.signal.threadrank import Standing, top_order

INST = st.datetimes(datetime(2020, 1, 1), datetime(2035, 12, 31), timezones=st.just(UTC))
MINS = st.integers(0, 1439)
SCHEDS = st.one_of(
    st.builds(lambda m: Schedule("daily", m), MINS),
    st.builds(lambda m, w: Schedule("weekly", m, weekday=w), MINS, st.integers(0, 6)),
    st.builds(lambda m, d: Schedule("monthly", m, day=d), MINS, st.integers(1, 31)),
)
SHORT = st.builds(lambda m, d: Schedule("monthly", m, day=d), MINS, st.sampled_from([29, 30, 31]))
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
_F = st.floats(0.0, 8760.0, allow_nan=False, allow_infinity=False)
ROW = st.tuples(_F, st.integers(0, 20), st.integers(0, 100), st.sampled_from([None, 1, 2, 3]))
ROWS = st.lists(ROW, min_size=1, max_size=20).map(
    lambda rs: [
        Standing(i + 1, NOW - timedelta(hours=h), s, c, g) for i, (h, s, c, g) in enumerate(rs)
    ]
)


@settings(max_examples=50, derandomize=True)
@given(SCHEDS, SHORT, INST)
def test_schedule(sched: Schedule, short: Schedule, at: datetime) -> None:
    nxt, prv = next_run(sched, at), previous_run(sched, at)
    assert nxt > at > prv and previous_run(sched, nxt) <= at
    s1 = next_run(short, at)
    assert next_run(short, s1) > s1 and previous_run(short, next_run(short, s1)) == s1


@settings(max_examples=50, derandomize=True)
@given(ROWS, st.data())
def test_top_order_deterministic_and_monotone(items: list[Standing], data: st.DataObject) -> None:
    order = top_order(items, NOW)
    assert top_order(list(reversed(items)), NOW) == order
    p = items[idx := data.draw(st.integers(0, len(items) - 1))]
    up = Standing(p.story_id, p.published_at, p.shares + 1, p.comments + 1, max(p.strength or 1, 2))
    got = top_order([*items[:idx], up, *items[idx + 1 :]], NOW)
    assert got.index(p.story_id) <= order.index(p.story_id)
