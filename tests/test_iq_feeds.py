from __future__ import annotations

import re
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from deploy_workflow.iq.feeds import FeedView, Schedule, SeriesId, StalePolicy


@pytest.fixture
def recorded_daily() -> Schedule:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    from deploy_workflow.iq.feeds import Obligation

    class DailySchedule:
        def next_obligation(
            self, last_data_date: date | None, set_at: datetime, last_success_at: datetime | None
        ) -> Obligation:
            if last_data_date is None:
                due_at = datetime.combine(set_at.date(), time(18, tzinfo=UTC))
                if due_at <= set_at:
                    due_at += timedelta(days=1)
                return Obligation(due_at.date(), due_at)
            data_from = last_data_date + timedelta(days=1)
            return Obligation(data_from, datetime.combine(data_from, time(18, tzinfo=UTC)))

    return DailySchedule()


@pytest.fixture
def recorded_stale() -> StalePolicy:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """

    class StaleAfterFailure:
        def is_stale(self, view: FeedView) -> bool:
            return view.freshness in {"overdue", "read_failed"}

    return StaleAfterFailure()


@pytest.fixture
def recorded_stale_after_two_days() -> StalePolicy:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """

    class StaleAfterTwoDays:
        def is_stale(self, view: FeedView) -> bool:
            last_success = view.last_success_at
            return last_success is None or view.now - last_success > timedelta(days=2)

    return StaleAfterTwoDays()


@pytest.fixture
def recorded_series() -> SeriesId:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    from deploy_workflow.iq.feeds import SeriesId

    return SeriesId("recorded_feed", "recorded_instrument", "spread", "bp", "USD")


def test_k11_nothing_is_live() -> None:
    from deploy_workflow.iq.feeds import FEEDS, LIVE_FEEDS, WITNESS, is_live

    assert LIVE_FEEDS == frozenset()
    assert FEEDS == {}
    assert WITNESS == {}
    assert is_live("rv_book_history") is False
    assert is_live("recorded_feed", frozenset({"recorded_feed"})) is True
    assert is_live("rv_book_history", frozenset({"recorded_feed"})) is False


def test_every_live_feed_is_registered_and_witnessed() -> None:
    from deploy_workflow.iq.feeds import FEEDS, LIVE_FEEDS, WITNESS

    repo = Path(__file__).resolve().parents[1]
    for feed_id in LIVE_FEEDS:
        assert feed_id in FEEDS
        assert feed_id in WITNESS
        witness = (repo / WITNESS[feed_id]).resolve()
        assert witness.is_relative_to(repo / "docs")
        assert witness.is_file()
        record = witness.read_text(encoding="utf-8")
        assert feed_id in record
        assert re.search(r"\bschedule\b", record)


def test_feed_kind_and_schedule_agree(
    recorded_daily: Schedule, recorded_stale: StalePolicy
) -> None:
    from deploy_workflow.iq.feeds import Feed
    from deploy_workflow.iq.values import InvalidValue

    with pytest.raises(InvalidValue):
        Feed("recorded_feed", "Recorded feed", "dated", None, recorded_stale)
    with pytest.raises(InvalidValue):
        Feed("recorded_feed", "Recorded feed", "run_figures", recorded_daily, recorded_stale)

    dated = Feed("recorded_feed", "Recorded feed", "dated", recorded_daily, recorded_stale)
    on_publication = Feed("recorded_feed", "Recorded feed", "run_figures", None, recorded_stale)
    assert dated.schedule is recorded_daily
    assert on_publication.schedule is None


def test_k9_view_ages_without_an_evaluator() -> None:
    from deploy_workflow.iq.feeds import freshness_view

    before_due = datetime(2026, 12, 15, 12, tzinfo=UTC)
    due_at = datetime(2026, 12, 15, 18, tzinfo=UTC)
    after_due = datetime(2026, 12, 16, 9, tzinfo=UTC)
    assert freshness_view("dated", due_at, None, False, before_due) == "on_time"
    assert freshness_view("dated", due_at, None, False, after_due) == "overdue"
    assert freshness_view("dated", due_at, None, False, due_at) == "on_time"
    assert freshness_view("dated", due_at, None, True, due_at) == "read_failed"
    assert freshness_view("dated", due_at, due_at, True, due_at) == "overdue"
    assert freshness_view("run_figures", None, None, True, after_due) == "on_publication"


def test_stale_comes_from_the_feed_policy(
    recorded_daily: Schedule,
    recorded_stale: StalePolicy,
    recorded_stale_after_two_days: StalePolicy,
) -> None:
    from deploy_workflow.iq.feeds import Feed, FeedView

    view = FeedView(
        "overdue",
        datetime(2026, 12, 15, 18, tzinfo=UTC),
        None,
        datetime(2026, 12, 14, 8, tzinfo=UTC),
        None,
        date(2026, 12, 14),
        datetime(2026, 12, 15, 19, tzinfo=UTC),
    )
    feed = Feed("recorded_feed", "Recorded feed", "dated", recorded_daily, recorded_stale)
    assert feed.stale.is_stale(view) is True
    assert replace(feed, stale=recorded_stale_after_two_days).stale.is_stale(view) is False


def test_series_identity_holds_measure_and_unit(recorded_series: SeriesId) -> None:
    assert replace(recorded_series, measure="yield") != recorded_series
    assert replace(recorded_series, unit="percent") != recorded_series


def test_series_identity_holds_currency(recorded_series: SeriesId) -> None:
    assert replace(recorded_series, currency="EUR") != recorded_series
    no_currency = replace(recorded_series, currency=None)
    assert no_currency != recorded_series
    assert no_currency != replace(recorded_series, currency="")
    assert no_currency == replace(recorded_series, currency=None)
