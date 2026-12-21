"""Evaluate monitor observations without reading a clock or writing to a store."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Literal

from deploy_workflow.iq import values
from deploy_workflow.iq.feeds import (
    LIVE_FEEDS,
    Feed,
    FeedView,
    Freshness,
    Observation,
    ReadFailed,
    ReadOk,
    SeriesId,
    freshness_view,
)

AlertKind = Literal["breach_at_set", "breach_on_return", "crossed", "correction", "no_data"]


@dataclass(frozen=True)
class Monitor:
    id: int
    owner_id: int
    sheet_id: int
    idea_id: int
    version_n: int
    issuer_key: str
    claim_id: str
    series: SeriesId
    op: Literal["above", "below"]
    threshold: str
    set_at: datetime
    state: Literal["active", "ended"]
    rev: int


def _positive_id(value: object, field_name: str = "monitor_id") -> int:
    number = values.revision(value, field_name)
    if number == 0 or number >= 2**63:
        raise values.InvalidValue(field_name)
    return number


def _validate_monitor_binding(monitor: Monitor, state: MonitorState) -> None:
    _positive_id(monitor.id, "monitor_id")
    if state.monitor_id is not None:
        if _positive_id(state.monitor_id, "monitor_id") != monitor.id:
            raise values.InvalidValue("monitor")


@dataclass(frozen=True)
class MonitorState:
    rev: int
    last_attempt_at: datetime | None
    last_attempt_failed: str | None
    last_success_at: datetime | None
    last_data_date: date | None
    last_value: str | None
    last_condition: bool | None
    next_data_from: date | None
    next_expected_at: datetime | None
    open_gap: datetime | None
    monitor_id: int | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        values.revision(self.rev)
        if self.monitor_id is not None:
            _positive_id(self.monitor_id, "monitor_id")
        for field in ("last_attempt_at", "last_success_at", "next_expected_at", "open_gap"):
            value = getattr(self, field)
            if value is not None:
                object.__setattr__(self, field, values.aware_utc(value, field))
        for field in ("last_data_date", "next_data_from"):
            value = getattr(self, field)
            if value is not None:
                values.plain_date(value, field)
        if self.last_value is not None:
            values.decimal_text(self.last_value, "last_value")
        if self.last_condition is not None and type(self.last_condition) is not bool:
            raise values.InvalidValue("last_condition")


@dataclass(frozen=True)
class NewAlert:
    kind: AlertKind
    observation_as_of: date | None
    value: str | None
    previous_value: str | None
    breached: bool | None
    gap_expected_at: datetime | None
    last_data_date: date | None
    last_value: str | None
    last_success_at: datetime | None
    read_failure: str | None
    freshness: Freshness
    stale: bool
    raised_at: datetime


@dataclass(frozen=True)
class Evaluation:
    alerts: tuple[NewAlert, ...]
    state: MonitorState
    recorded: tuple[Observation, ...]
    monitor_id: int | None = None


@dataclass(frozen=True)
class _Event:
    kind: AlertKind
    observation: Observation | None = None
    previous_value: str | None = None
    breached: bool | None = None
    gap: datetime | None = None


def initial_state(monitor: Monitor, feed: Feed) -> MonitorState:
    _positive_id(monitor.id, "monitor_id")
    set_at = values.aware_utc(monitor.set_at, "set_at")
    values.decimal_text(monitor.threshold, "threshold")
    values.revision(monitor.rev)
    due = None if feed.schedule is None else feed.schedule.next_obligation(None, set_at, None)
    data_from = None if due is None else due.data_from
    due_at = None if due is None else due.due_at
    return MonitorState(
        0, None, None, None, None, None, None, data_from, due_at, None, monitor_id=monitor.id
    )


def _history(
    state: MonitorState,
    known: Mapping[date, str],
    points: tuple[Observation, ...],
    series: SeriesId,
    condition: Callable[[str], bool],
) -> tuple[MonitorState, list[_Event], tuple[Observation, ...]]:
    events: list[_Event] = []
    recorded: list[Observation] = []
    previous_date = None
    for point in points:
        current = values.plain_date(point.as_of, "as_of")
        values.decimal_text(point.value, "value")
        if point.series != series or (previous_date is not None and current <= previous_date):
            raise values.InvalidValue("observations")
        previous_date = current
        if point.as_of in known:
            previous = known[point.as_of]
            if values.as_decimal(previous) == values.as_decimal(point.value):
                continue
            breached = None
            if point.as_of == state.last_data_date:
                breached = condition(point.value)
                state = replace(state, last_value=point.value, last_condition=breached)
            events.append(_Event("correction", point, previous, breached))
        recorded.append(point)
    return state, events, tuple(recorded)


def _advance(
    set_at: datetime,
    state: MonitorState,
    points: tuple[Observation, ...],
    feed: Feed,
    condition: Callable[[str], bool],
) -> tuple[MonitorState, datetime | None, list[_Event]]:
    events: list[_Event] = []
    newest = points[-1]
    missed = None
    closes = False
    schedule, data_from = feed.schedule, state.next_data_from
    if schedule is not None and data_from is not None and newest.as_of >= data_from:
        due, checked = state.next_expected_at, state.last_success_at
        if due is None or checked is None:
            raise values.InvalidValue("state")
        missed = due if checked > due and state.open_gap is None else None
        closes = missed is not None or state.open_gap is not None
        following = schedule.next_obligation(newest.as_of, set_at, checked)
        if following.data_from <= newest.as_of or following.due_at <= due:
            raise values.InvalidValue("schedule")
        state = replace(
            state,
            next_data_from=following.data_from,
            next_expected_at=following.due_at,
            open_gap=None,
        )
    breached = state.last_condition
    if closes or state.last_value is None:
        breached = condition(newest.value)
        if breached:
            kind: AlertKind = "breach_on_return" if closes else "breach_at_set"
            events.append(_Event(kind, newest, breached=True))
    else:
        for point in points:
            previous = breached
            breached = condition(point.value)
            if breached and previous is False:
                events.append(_Event("crossed", point, breached=True))
    state = replace(
        state, last_data_date=newest.as_of, last_value=newest.value, last_condition=breached
    )
    return state, missed, events


def _render(
    events: list[_Event], state: MonitorState, feed: Feed, now: datetime
) -> tuple[NewAlert, ...]:
    if not events:
        return ()
    due, gap = state.next_expected_at, state.open_gap
    last_check, failure = state.last_success_at, state.last_attempt_failed
    freshness = freshness_view(feed.kind, due, gap, failure is not None, now)
    data_date = state.last_data_date
    stale = feed.stale.is_stale(FeedView(freshness, due, gap, last_check, failure, data_date, now))
    alerts = []
    for event in events:
        point = event.observation
        is_gap = event.gap is not None
        alerts.append(
            NewAlert(
                kind=event.kind,
                observation_as_of=point.as_of if point is not None else None,
                value=point.value if point is not None else None,
                previous_value=event.previous_value,
                breached=event.breached,
                gap_expected_at=event.gap,
                last_data_date=data_date if is_gap else None,
                last_value=state.last_value if is_gap else None,
                last_success_at=last_check if is_gap else None,
                read_failure=failure if is_gap else None,
                freshness=freshness,
                stale=stale,
                raised_at=now,
            )
        )
    return tuple(alerts)


def evaluate(  # noqa: PLR0913 - plan Task 3 signature (seven arguments)
    monitor: Monitor,
    state: MonitorState,
    known: Mapping[date, str],
    reading: ReadOk | ReadFailed,
    feed: Feed,
    now: datetime,
    *,
    live: frozenset[str] = LIVE_FEEDS,
) -> Evaluation:
    """Apply EV0–EV5, then render every alert with the final feed status."""
    _validate_monitor_binding(monitor, state)
    for day, value in known.items():
        values.plain_date(day, "known")
        values.decimal_text(value, "known")
    if monitor.state != "active" or monitor.op not in ("above", "below"):
        raise values.InvalidValue("monitor")
    if monitor.series.feed_id != feed.id or feed.id not in live:
        raise values.InvalidValue("feed")
    if feed.kind == "dated" and state.next_data_from is None and state.next_expected_at is None:
        raise values.InvalidValue("state")
    threshold = values.as_decimal(values.decimal_text(monitor.threshold, "threshold"))
    set_at = values.aware_utc(monitor.set_at, "set_at")
    values.revision(monitor.rev)
    now = values.aware_utc(now, "now")
    at = values.aware_utc(reading.read_at if isinstance(reading, ReadOk) else reading.at, "reading")
    if at > now or (state.last_attempt_at is not None and at < state.last_attempt_at):
        raise values.InvalidValue("reading")

    def condition(text: str) -> bool:
        value = values.as_decimal(text)
        return value > threshold if monitor.op == "above" else value < threshold

    events: list[_Event] = []
    recorded: tuple[Observation, ...] = ()
    if isinstance(reading, ReadOk):
        state = replace(state, last_attempt_at=at, last_attempt_failed=None, last_success_at=at)
        latest = state.last_data_date
        points = tuple(reading.observations)
        state, events, recorded = _history(state, known, points, monitor.series, condition)
        new = tuple(point for point in points if latest is None or point.as_of > latest)
        if new:
            state, missed, value_alerts = _advance(set_at, state, new, feed, condition)
            if missed is not None:
                events.insert(0, _Event("no_data", gap=missed))
            events.extend(value_alerts)
    else:
        state = replace(state, last_attempt_at=at, last_attempt_failed=reading.code)
    due = state.next_expected_at
    if feed.kind == "dated" and state.open_gap is None and due is not None and now > due:
        state = replace(state, open_gap=due)
        events.append(_Event("no_data", gap=due))
    state = replace(state, monitor_id=monitor.id)
    return Evaluation(_render(events, state, feed, now), state, recorded, monitor_id=monitor.id)
