"""Calendar-month window math and UTC bounds for credit intelligence."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

_MONTHS = {"1M": 1, "3M": 3, "6M": 6, "1Y": 12, "2Y": 24}


@dataclass(frozen=True)
class DateWindow:
    """Closed calendar-date window with an optional fallback disclosure."""

    from_date: date
    to_date: date
    label: str
    disclosure: str | None = None


def subtract_calendar_months(day: date, months: int) -> date:
    """Subtract exact calendar months, clamping to each target month's last day."""
    if months < 0:
        raise ValueError("months must be non-negative")
    year, m0 = divmod(day.year * 12 + (day.month - 1) - months, 12)
    return date(year, m0 + 1, min(day.day, calendar.monthrange(year, m0 + 1)[1]))


def utc_bounds(window: DateWindow) -> tuple[datetime, datetime]:
    """Return [start_utc, next_day_utc) covering the full final UTC day."""
    return (
        datetime.combine(window.from_date, time.min, tzinfo=UTC),
        datetime.combine(window.to_date + timedelta(days=1), time.min, tzinfo=UTC),
    )


def in_window(published_at_utc: datetime, window: DateWindow) -> bool:
    """True when an aware timestamp falls inside [start_utc, next_day_utc)."""
    if published_at_utc.tzinfo is None or published_at_utc.utcoffset() is None:
        raise ValueError("published_at_utc must be timezone-aware")
    s, e = utc_bounds(window)
    return s <= published_at_utc.astimezone(UTC) < e


def resolve_window(
    preset: str,
    as_of: date,
    *,
    from_date: date | None = None,
    to_date: date | None = None,
    prior_as_of: date | None = None,
) -> DateWindow:
    """Resolve a preset, custom, or since-prior-run DateWindow anchored on as_of."""
    if preset in _MONTHS:
        s = subtract_calendar_months(as_of, _MONTHS[preset])
        return DateWindow(s, as_of, f"Trailing {preset}")
    if preset == "1W":
        return DateWindow(as_of - timedelta(days=7), as_of, "Trailing 1W")
    if preset == "YTD":
        return DateWindow(date(as_of.year, 1, 1), as_of, "YTD")
    if preset == "custom" and from_date and to_date and from_date <= to_date <= as_of:
        return DateWindow(from_date, to_date, f"{from_date.isoformat()} to {to_date.isoformat()}")
    if preset == "since_prior_run":
        if prior_as_of is not None and prior_as_of <= as_of:
            same_day = prior_as_of == as_of
            start = prior_as_of if same_day else prior_as_of + timedelta(days=1)
            disclosure = (
                "The prior run has the same as-of date. Includes the full UTC day."
                if same_day
                else None
            )
            return DateWindow(start, as_of, f"Since {prior_as_of}", disclosure)
        disc = "No eligible prior run — defaulted to Trailing 1Y"
        return DateWindow(subtract_calendar_months(as_of, 12), as_of, "Trailing 1Y", disc)
    raise ValueError(f"Invalid window preset/dates: {preset}")


def market_baseline_date(latest: date, horizon: str) -> date:
    """Return target comparison date for a market horizon relative to latest."""
    if horizon == "1W":
        return latest - timedelta(days=7)
    if horizon in _MONTHS and horizon != "2Y":
        return subtract_calendar_months(latest, _MONTHS[horizon])
    if horizon == "YTD":
        return date(latest.year - 1, 12, 31)
    raise ValueError(f"Unsupported market horizon: {horizon}")
