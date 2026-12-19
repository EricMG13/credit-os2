"""Feed definitions, observations and clock-based freshness for IQ monitors."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, Protocol

from deploy_workflow.iq.values import InvalidValue, aware_utc, decimal_text, plain_date

Freshness = Literal["on_time", "overdue", "read_failed", "on_publication"]


def _optional_utc(at: datetime | None, field: str) -> datetime | None:
    return None if at is None else aware_utc(at, field)


@dataclass(frozen=True)
class Obligation:
    """Data dated on or after data_from is expected by due_at."""

    data_from: date
    due_at: datetime

    def __post_init__(self) -> None:
        plain_date(self.data_from, "data_from")
        object.__setattr__(self, "due_at", aware_utc(self.due_at, "due_at"))


class Schedule(Protocol):
    """Supply the initial obligation and its replacement when met."""

    def next_obligation(
        self, last_data_date: date | None, set_at: datetime, last_success_at: datetime | None
    ) -> Obligation: ...


@dataclass(frozen=True)
class FeedView:
    freshness: Freshness
    next_expected_at: datetime | None
    open_gap: datetime | None
    last_success_at: datetime | None
    last_attempt_failed: str | None
    last_data_date: date | None
    now: datetime

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "next_expected_at", _optional_utc(self.next_expected_at, "next_expected_at")
        )
        object.__setattr__(self, "open_gap", _optional_utc(self.open_gap, "open_gap"))
        object.__setattr__(
            self, "last_success_at", _optional_utc(self.last_success_at, "last_success_at")
        )
        if self.last_data_date is not None:
            plain_date(self.last_data_date, "last_data_date")
        object.__setattr__(self, "now", aware_utc(self.now, "now"))


class StalePolicy(Protocol):
    def is_stale(self, view: FeedView) -> bool: ...


@dataclass(frozen=True)
class SeriesId:
    feed_id: str
    instrument: str
    measure: str
    unit: str
    currency: str | None

    def __post_init__(self) -> None:
        for field, value in (
            ("feed_id", self.feed_id),
            ("instrument", self.instrument),
            ("measure", self.measure),
            ("unit", self.unit),
        ):
            if not isinstance(value, str) or not value:
                raise InvalidValue(field)
        if self.currency is not None and not isinstance(self.currency, str):
            raise InvalidValue("currency")


@dataclass(frozen=True)
class Feed:
    id: str
    label: str
    kind: Literal["dated", "run_figures"]
    schedule: Schedule | None
    stale: StalePolicy

    def __post_init__(self) -> None:
        if self.kind not in ("dated", "run_figures"):
            raise InvalidValue("kind")
        if (self.kind == "dated") != (self.schedule is not None):
            raise InvalidValue("schedule")


@dataclass(frozen=True)
class Observation:
    series: SeriesId
    as_of: date
    value: str

    def __post_init__(self) -> None:
        plain_date(self.as_of, "as_of")
        decimal_text(self.value, "value")


@dataclass(frozen=True)
class ReadOk:
    """A series snapshot with one observation per date, in ascending order."""

    observations: tuple[Observation, ...]
    read_at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "read_at", aware_utc(self.read_at, "read_at"))


@dataclass(frozen=True)
class ReadFailed:
    code: str
    at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "at", aware_utc(self.at, "at"))


class Unmonitorable(ValueError):
    def __init__(
        self, code: Literal["not_live", "not_signer", "not_signed", "unknown_claim", "not_offered"]
    ) -> None:
        self.code = code
        super().__init__(code)


LIVE_FEEDS: frozenset[str] = frozenset()
FEEDS: Mapping[str, Feed] = {}
WITNESS: Mapping[str, str] = {}


def is_live(feed_id: str, live: frozenset[str] = LIVE_FEEDS) -> bool:
    return feed_id in live


def freshness_view(
    kind: str,
    next_expected_at: datetime | None,
    open_gap: datetime | None,
    last_attempt_failed: bool,
    now: datetime,
) -> Freshness:
    now = aware_utc(now, "now")
    next_expected_at = _optional_utc(next_expected_at, "next_expected_at")
    open_gap = _optional_utc(open_gap, "open_gap")
    if kind == "run_figures":
        return "on_publication"
    if open_gap is not None or (next_expected_at is not None and now > next_expected_at):
        return "overdue"
    if last_attempt_failed:
        return "read_failed"
    return "on_time"
