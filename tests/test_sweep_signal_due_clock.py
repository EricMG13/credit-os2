"""SIGNAL-Q-004: a check dated in the future (the clock was briefly wrong) must not stall."""

from datetime import UTC, datetime
from pathlib import Path

from test_signal_feeds import RSS

from deploy_workflow.signal import ingest, market
from deploy_workflow.signal.fetch import Fetched
from deploy_workflow.signal.ingest import run_due
from deploy_workflow.signal.store import (
    Check,
    open_db,
    propose_source,
    record_check,
    set_source_state,
)


def test_a_source_checked_under_a_clock_that_ran_ahead_is_due_again(tmp_path: Path) -> None:
    db = open_db(tmp_path)
    sid = propose_source(db, "A", "news", "https://a.example/f", "x")
    set_source_state(db, sid, "approved")
    calls: list[str] = []

    def fetch(url: str, _etag: str | None, _modified: str | None, /, **_: object) -> Fetched:
        calls.append(url)
        return Fetched(RSS, None, None)

    run_due(db, datetime(2027, 6, 1, tzinfo=UTC), fetch)  # the clock ran ahead
    run_due(db, datetime(2026, 12, 19, tzinfo=UTC), fetch)  # and was corrected a day later
    run_due(db, datetime(2026, 12, 19, 0, 1, tzinfo=UTC), fetch)
    assert len(calls) == 2  # MIN_INTERVAL honoured; candidate gives 3


def test_health_ignores_future_checks_after_clock_rollback(tmp_path: Path) -> None:
    db = open_db(tmp_path)
    sid = propose_source(db, "A", "news", "https://a.example/f", "x")
    set_source_state(db, sid, "approved")
    past = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    future = datetime(2027, 6, 1, 12, 0, tzinfo=UTC)
    now = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)

    record_check(db, sid, Check(future, False, "future failure", None, None, 0))
    assert ingest.health(db, sid, now).state == "never checked"

    record_check(db, sid, Check(past, True, "0 new", None, None, 0))
    summary = ingest.health(db, sid, now)
    assert summary.state == "quiet"
    assert summary.last_check == past


def test_market_due_ignores_future_checks_after_clock_rollback(tmp_path: Path) -> None:
    db = open_db(tmp_path)
    sid = market.propose(db, "x")
    set_source_state(db, sid, "approved")
    future = datetime(2027, 6, 1, 8, 0, tzinfo=UTC)
    now = datetime(2026, 12, 19, 8, 0, tzinfo=UTC)

    record_check(db, sid, Check(future, True, "ok", None, None, 0))
    assert market.due(db, now) is True
