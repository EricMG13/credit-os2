"""Task 6 acceptance cases against the trigger-protected SQLite schema."""

import ast
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from threading import Barrier

import pytest

from deploy_workflow.iq import monitors, values
from deploy_workflow.iq.alerts_schema import create_tables
from deploy_workflow.iq.feeds import (
    Feed,
    Observation,
    Obligation,
    ReadFailed,
    ReadOk,
    SeriesId,
    Unmonitorable,
)
from deploy_workflow.iq.monitors import MonitorState, NewAlert

LIVE = frozenset({"recorded_feed"})
SERIES = SeriesId("recorded_feed", "Example P", "leverage", "x", None)
OTHER_SERIES = SeriesId("recorded_feed", "Example Q", "coverage", "x", None)


def at(day, hour=0, minute=0, second=0):
    return datetime(2026, 12, day, hour, minute, second, tzinfo=UTC)


T0 = at(14, 8)
D1, D2, D3, D4, D5 = (at(day).date() for day in range(14, 19))


class recorded_daily:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """

    def next_obligation(self, last_data_date, set_at, last_success_at):
        if last_data_date is None:
            due = datetime.combine(set_at.date(), time(18), UTC)
            if due <= set_at:
                due += timedelta(days=1)
            return Obligation(due.date(), due)
        following = last_data_date + timedelta(days=1)
        return Obligation(following, datetime.combine(following, time(18), UTC))


class recorded_stale:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """

    def is_stale(self, view):
        return view.freshness in {"overdue", "read_failed"}


def recorded_feed(*, dated=True):
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    if dated:
        return Feed("recorded_feed", "Recorded", "dated", recorded_daily(), recorded_stale())
    return Feed("recorded_feed", "Recorded", "run_figures", None, recorded_stale())


def recorded_reading(read_at, *points):
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    return ReadOk(tuple(Observation(SERIES, day, value) for day, value in points), read_at)


@pytest.fixture
def alerts():
    from deploy_workflow.iq import alerts

    return alerts


def connect(path):
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    return db


@contextmanager
def write(db):
    db.execute("BEGIN IMMEDIATE")
    with db:
        yield


@pytest.fixture
def recorded_db(tmp_path, alerts):
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    path = tmp_path / "alerts.sqlite"
    with closing(connect(path)) as db:
        with write(db):
            create_tables(db)
        yield db, path


def new_monitor(alerts, *, owner=1, threshold="5.0", series=SERIES):
    return alerts.NewMonitor(owner, 12, 23, 3, "id:p", "s1", series, "above", threshold)


def add(alerts, db, reading, *, feed=None, new=None, now=T0):
    with write(db):
        return alerts.add_monitor(
            db, new or new_monitor(alerts), feed or recorded_feed(), reading, now=now, live=LIVE
        )


def evaluated(alerts, db, monitor, reading, *, feed=None, now):
    """Read both selectors and evaluate, inside the write transaction that records (D1414)."""
    assert db.in_transaction
    return monitors.evaluate(
        monitor,
        alerts.state_of(db, monitor.id),
        alerts.known_values(db, monitor.id),
        reading,
        feed or recorded_feed(),
        now,
        live=LIVE,
    )


def evaluated_apart(alerts, db, monitor, reading, *, feed=None, now):
    """Evaluate in a transaction of its own, for tests whose record is stale or refused."""
    with write(db):
        return evaluated(alerts, db, monitor, reading, feed=feed, now=now)


def tick(alerts, db, monitor, reading, *, now, feed=None):
    with write(db):
        evaluation = evaluated(alerts, db, monitor, reading, feed=feed, now=now)
        return alerts.record_evaluation(db, monitor.id, evaluation.state.rev, evaluation)


def snapshot(db):
    return (
        db.execute("SELECT * FROM monitors ORDER BY id").fetchall(),
        db.execute("SELECT * FROM monitor_state ORDER BY monitor_id").fetchall(),
        db.execute("SELECT * FROM observations ORDER BY id").fetchall(),
        db.execute("SELECT * FROM alerts ORDER BY id").fetchall(),
        db.execute("SELECT * FROM receipts ORDER BY id").fetchall(),
    )


def cover_row(db, *, recipient=2, starts=at(14), ends=at(21), scope='["id:p"]'):
    return db.execute(
        """
        INSERT INTO covers (owner_id, cover_id, topic_ids, issuer_keys, starts, ends,
                            set_by, set_at, state, rev)
        VALUES (1, ?, '[1]', ?, ?, ?, 1, ?, 'active', 1)
        """,
        (recipient, scope, starts.isoformat(), ends.isoformat(), at(12).isoformat()),
    ).lastrowid


def owner_receipt(alerts, db):
    return alerts.inbox(db, 1)[0][1]


def gap_alert(due, raised_at, *, day, value, checked_at, overdue):
    return NewAlert(
        kind="no_data",
        observation_as_of=None,
        value=None,
        previous_value=None,
        breached=None,
        gap_expected_at=due,
        last_data_date=day,
        last_value=value,
        last_success_at=checked_at,
        read_failure=None,
        freshness="overdue" if overdue else "on_time",
        stale=overdue,
        raised_at=raised_at,
    )


def test_k11_add_monitor_refuses_a_feed_that_is_not_live(alerts, recorded_db):
    db, _ = recorded_db
    with pytest.raises(Unmonitorable) as refused, write(db):
        alerts.add_monitor(db, new_monitor(alerts), recorded_feed(), recorded_reading(T0), now=T0)
    assert refused.value.code == "not_live"
    assert snapshot(db) == ([], [], [], [], [])


def test_add_monitor_evaluates_the_first_reading(alerts, recorded_db):
    db, _ = recorded_db
    monitor, (breach,) = add(alerts, db, recorded_reading(T0, (D1, "6.0")))
    assert breach.monitor_id == monitor.id
    assert breach.raised == NewAlert(
        "breach_at_set", D1, "6.0", None, True, None, None, None, None, None, "on_time", False, T0
    )
    receipt = owner_receipt(alerts, db)
    assert receipt == alerts.Receipt(1, breach.id, 1, "owner", None, "new", 1, None, None, None)
    assert tick(alerts, db, monitor, recorded_reading(at(15, 9), (D2, "4.0")), now=at(15, 9)) == ()
    assert alerts.state_of(db, monitor.id).last_condition is False
    failed, raised = add(alerts, db, ReadFailed("source_error", T0))
    assert raised == ()
    assert alerts.state_of(db, failed.id) == MonitorState(
        0, T0, "source_error", None, None, None, None, D1, at(14, 18), None
    )
    (later,) = tick(alerts, db, failed, recorded_reading(at(14, 9), (D1, "6.0")), now=at(14, 9))
    assert later.raised == replace(breach.raised, raised_at=at(14, 9))


def test_add_monitor_writes_its_state_at_rev_0_with_the_first_obligation(alerts, recorded_db):
    db, _ = recorded_db
    monitor, raised = add(alerts, db, recorded_reading(T0))
    assert raised == ()
    assert monitor == monitors.Monitor(
        1, 1, 12, 23, 3, "id:p", "s1", SERIES, "above", "5.0", T0, "active", 1
    )
    assert alerts.active_monitors(db) == (monitor,)
    assert alerts.state_of(db, monitor.id) == MonitorState(
        0, T0, None, T0, None, None, None, D1, at(14, 18), None
    )
    assert alerts.known_values(db, monitor.id) == {}


def test_k1_through_the_trigger_protected_store(alerts, recorded_db):
    db, _ = recorded_db
    due = at(15, 18)
    late = at(15, 18, 0, 1)
    second_due = at(18, 18)
    second_late = at(18, 18, 0, 1)
    monitor, raised = add(alerts, db, recorded_reading(T0, (D1, "4.0")))
    assert raised == ()
    assert alerts.state_of(db, monitor.id) == MonitorState(
        0, T0, None, T0, D1, "4.0", False, D2, due, None
    )
    assert tick(alerts, db, monitor, recorded_reading(due, (D1, "4.0")), now=due) == ()
    assert alerts.state_of(db, monitor.id) == MonitorState(
        1, due, None, due, D1, "4.0", False, D2, due, None
    )
    (first,) = tick(alerts, db, monitor, recorded_reading(late, (D1, "4.0")), now=late)
    assert alerts.state_of(db, monitor.id) == MonitorState(
        2, late, None, late, D1, "4.0", False, D2, due, due
    )
    assert first.raised == gap_alert(due, late, day=D1, value="4.0", checked_at=late, overdue=True)
    failed_at = at(17, 9)
    assert tick(alerts, db, monitor, ReadFailed("source_error", failed_at), now=failed_at) == ()
    assert alerts.state_of(db, monitor.id) == MonitorState(
        3, failed_at, "source_error", late, D1, "4.0", False, D2, due, due
    )
    returned_at = at(18, 9)
    returned = recorded_reading(returned_at, (D1, "4.0"), (D4, "4.1"))
    assert tick(alerts, db, monitor, returned, now=returned_at) == ()
    assert alerts.state_of(db, monitor.id) == MonitorState(
        4, returned_at, None, returned_at, D4, "4.1", False, D5, second_due, None
    )
    same_points = recorded_reading(second_late, (D1, "4.0"), (D4, "4.1"))
    (second,) = tick(alerts, db, monitor, same_points, now=second_late)
    assert alerts.state_of(db, monitor.id) == MonitorState(
        5, second_late, None, second_late, D4, "4.1", False, D5, second_due, second_due
    )
    assert second.raised == gap_alert(
        second_due, second_late, day=D4, value="4.1", checked_at=second_late, overdue=True
    )
    assert [alert for alert, _ in alerts.inbox(db, 1)] == [second, first]
    assert alerts.known_values(db, monitor.id) == {D1: "4.0", D4: "4.1"}


def test_k4b_skipped_tick_through_the_store(alerts, recorded_db):
    db, _ = recorded_db
    monitor, (first,) = add(alerts, db, recorded_reading(T0, (D1, "6.0")))
    assert first.raised.kind == "breach_at_set"
    returned_at = at(16, 9)
    points = ((D1, "6.0"), (D3, "7.0"))
    gap, breach = tick(alerts, db, monitor, recorded_reading(returned_at, *points), now=returned_at)
    assert (first.id, gap.id, breach.id) == (1, 2, 3)
    assert gap.raised == gap_alert(
        at(15, 18), returned_at, day=D3, value="7.0", checked_at=returned_at, overdue=False
    )
    expected_breach = NewAlert(
        "breach_on_return",
        D3,
        "7.0",
        None,
        True,
        None,
        None,
        None,
        None,
        None,
        "on_time",
        False,
        returned_at,
    )
    assert breach.raised == expected_breach
    assert alerts.state_of(db, monitor.id) == MonitorState(
        1, returned_at, None, returned_at, D3, "7.0", True, D4, at(17, 18), None
    )
    assert tick(alerts, db, monitor, recorded_reading(at(16, 10), *points), now=at(16, 10)) == ()
    assert [alert for alert, _ in alerts.inbox(db, 1)] == [breach, gap, first]


def test_s1_601_alerts_are_all_read_back_newest_first(alerts, recorded_db):
    db, _ = recorded_db
    feed = recorded_feed(dated=False)
    monitor, (first,) = add(alerts, db, recorded_reading(T0, (D1, "6.0")), feed=feed)
    points = tuple((D1 + timedelta(days=d), "4.0" if d % 2 else "6.0") for d in range(1, 1201))
    now = T0 + timedelta(days=1200)
    tick(alerts, db, monitor, recorded_reading(now, *points), now=now, feed=feed)
    rows = alerts.inbox(db, 1)
    assert [alert.id for alert, _ in rows] == list(range(601, 0, -1))
    assert [alert.raised.observation_as_of for alert, _ in rows] == [
        D1 + timedelta(days=offset) for offset in range(1200, -1, -2)
    ]
    assert rows[-1][0] == first
    assert all(
        receipt.alert_id == alert.id and receipt.rev == 1 and receipt.state == "new"
        for alert, receipt in rows
    )


def test_s5_second_evaluator_gets_a_revision_conflict(alerts, recorded_db):
    db, path = recorded_db
    monitor, _ = add(alerts, db, recorded_reading(T0, (D1, "4.0")))
    for hour in (9, 10, 11):
        now = at(14, hour)
        assert tick(alerts, db, monitor, recorded_reading(now, (D1, "4.0")), now=now) == ()
    now = at(15, 9)
    with closing(connect(path)) as second:
        other = evaluated_apart(
            alerts, second, monitor, recorded_reading(now, (D2, "7.0")), now=now
        )
        with write(db):
            first = evaluated(alerts, db, monitor, recorded_reading(now, (D2, "6.0")), now=now)
            assert first.state.rev == other.state.rev == 3
            (winner,) = alerts.record_evaluation(db, monitor.id, 3, first)
        assert winner.raised.value == "6.0"
        assert alerts.state_of(db, monitor.id) == MonitorState(
            4, now, None, now, D2, "6.0", True, D3, at(16, 18), None
        )
        assert alerts.known_values(db, monitor.id) == {D1: "4.0", D2: "6.0"}
        before = snapshot(db)
        with pytest.raises(alerts.RevisionConflict) as conflict, write(second):
            alerts.record_evaluation(second, monitor.id, 3, other)
        assert vars(conflict.value) == {"id": monitor.id, "rev": 4, "state": "active"}
        assert snapshot(second) == before


def test_an_evaluation_computed_at_an_older_rev_is_refused(alerts, recorded_db):
    db, _ = recorded_db
    monitor, _ = add(alerts, db, recorded_reading(T0, (D1, "4.0")))
    stale = evaluated_apart(
        alerts, db, monitor, recorded_reading(at(15, 9), (D1, "4.0")), now=at(15, 9)
    )
    assert stale.state.rev == 0
    now = at(15, 10)
    assert tick(alerts, db, monitor, recorded_reading(now, (D1, "4.0")), now=now) == ()
    assert alerts.state_of(db, monitor.id).rev == 1
    before = snapshot(db)
    with pytest.raises(alerts.RevisionConflict) as conflict, write(db):
        alerts.record_evaluation(db, monitor.id, 1, stale)
    assert vars(conflict.value) == {"id": monitor.id, "rev": 1, "state": "active"}
    assert snapshot(db) == before


def test_reading_inside_the_write_transaction_closes_the_race(alerts, recorded_db):
    db, path = recorded_db
    monitor, _ = add(alerts, db, recorded_reading(T0, (D1, "4.0")))
    now = at(15, 9)
    with closing(sqlite3.connect(path, timeout=0, isolation_level=None)) as second:
        second.execute("PRAGMA foreign_keys = ON")
        with write(db):
            with pytest.raises(sqlite3.OperationalError, match="database is locked"):
                second.execute("BEGIN IMMEDIATE")
            assert not second.in_transaction
            first = evaluated(alerts, db, monitor, recorded_reading(now, (D2, "6.0")), now=now)
            (crossed,) = alerts.record_evaluation(db, monitor.id, first.state.rev, first)
        assert crossed.raised.kind == "crossed"
        with write(second):
            fresh = evaluated(alerts, second, monitor, recorded_reading(now, (D2, "7.0")), now=now)
            assert fresh.state.rev == 1
            (correction,) = alerts.record_evaluation(second, monitor.id, fresh.state.rev, fresh)
        assert (correction.raised.kind, correction.raised.previous_value) == ("correction", "6.0")
    assert alerts.state_of(db, monitor.id).rev == 2
    assert alerts.known_values(db, monitor.id) == {D1: "4.0", D2: "7.0"}


def test_an_evaluation_of_another_series_is_refused(alerts, recorded_db):
    db, _ = recorded_db
    monitor, _ = add(alerts, db, recorded_reading(T0))
    other, _ = add(alerts, db, ReadOk((), T0), new=new_monitor(alerts, series=OTHER_SERIES))
    now = at(14, 9)
    foreign = evaluated_apart(alerts, db, monitor, recorded_reading(now, (D1, "6.0")), now=now)
    assert foreign.recorded
    assert foreign.state.rev == alerts.state_of(db, other.id).rev
    before = snapshot(db)
    with pytest.raises(values.InvalidValue) as refused, write(db):
        alerts.record_evaluation(db, other.id, 0, foreign)
    assert refused.value.field == "observations"
    assert str(refused.value) == "Invalid value for observations"
    assert snapshot(db) == before


@pytest.mark.parametrize(
    ("scope", "starts"),
    [
        ("id:p", at(14)),
        ('"id:p"', at(14)),
        ("[1]", at(14)),
        ('["id:p"', at(14)),
        ('["id:p"]', at(14).replace(tzinfo=None)),
    ],
)
def test_a_malformed_cover_is_refused_without_quoting_it(alerts, recorded_db, scope, starts):
    db, _ = recorded_db
    monitor, _ = add(alerts, db, recorded_reading(T0))
    with write(db):
        cover_row(db, scope=scope, starts=starts)
    late = at(14, 18, 0, 1)
    before = snapshot(db)
    with pytest.raises(values.InvalidValue) as refused, write(db):
        evaluation = evaluated(alerts, db, monitor, recorded_reading(late), now=late)
        assert [alert.kind for alert in evaluation.alerts] == ["no_data"]
        alerts.record_evaluation(db, monitor.id, 0, evaluation)
    assert refused.value.field == "covers"
    assert str(refused.value) == "Invalid value for covers"
    assert refused.value.__cause__ is None
    assert refused.value.__suppress_context__
    assert snapshot(db) == before


def test_two_threads_record_once(alerts, tmp_path):
    path = tmp_path / "race.sqlite"
    with closing(connect(path)) as db:
        with write(db):
            create_tables(db)
        monitor, _ = add(alerts, db, recorded_reading(T0, (D1, "4.0")))
    barrier = Barrier(2, timeout=10)
    now = at(15, 9)
    rounds = 8

    def run(value):
        outcomes = []
        with closing(connect(path)) as connection:
            for rev in range(rounds):
                reading = recorded_reading(now, (D2, value))
                result = evaluated_apart(alerts, connection, monitor, reading, now=now)
                assert result.state.rev == rev
                barrier.wait()
                try:
                    with write(connection):
                        alerts.record_evaluation(connection, monitor.id, rev, result)
                except alerts.RevisionConflict as conflict:
                    assert vars(conflict) == {"id": monitor.id, "rev": rev + 1, "state": "active"}
                    outcomes.append("conflict")
                else:
                    outcomes.append("recorded")
                barrier.wait()
        return outcomes

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(run, "6.0")
        second = executor.submit(run, "7.0")
        for outcomes in zip(first.result(), second.result(), strict=True):
            assert sorted(outcomes) == ["conflict", "recorded"]

    with closing(connect(path)) as db:
        assert alerts.state_of(db, monitor.id).rev == rounds
        latest = db.execute("SELECT value FROM observations ORDER BY id DESC LIMIT 1").fetchone()
        (value,) = latest
        assert value in {"6.0", "7.0"}
        assert alerts.known_values(db, monitor.id) == {D1: "4.0", D2: value}
        first_alert = alerts.inbox(db, 1)[-1][0]
        assert (first_alert.raised.kind, first_alert.raised.observation_as_of) == ("crossed", D2)


def test_record_on_an_ended_monitor_is_a_conflict_with_state_ended(alerts, recorded_db):
    db, _ = recorded_db
    monitor, _ = add(alerts, db, recorded_reading(T0))
    now = at(14, 9)
    pending = evaluated_apart(alerts, db, monitor, recorded_reading(now, (D1, "6.0")), now=now)
    with write(db):
        ended = alerts.end_monitor(db, monitor.id, rev=1, actor_id=1, now=now)
    assert ended == replace(monitor, state="ended", rev=2)
    assert alerts.active_monitors(db) == ()
    before = snapshot(db)
    with pytest.raises(alerts.RevisionConflict) as conflict, write(db):
        alerts.record_evaluation(db, monitor.id, 0, pending)
    assert vars(conflict.value) == {"id": monitor.id, "rev": 0, "state": "ended"}
    assert snapshot(db) == before


def test_s8_monitor_and_state_conflicts_report_their_own_revision(alerts, recorded_db):
    db, _ = recorded_db
    monitor, _ = add(alerts, db, recorded_reading(T0))
    for hour in (9, 10, 11, 12):
        now = at(14, hour)
        tick(alerts, db, monitor, recorded_reading(now), now=now)
    now = at(14, 13)
    pending = evaluated_apart(alerts, db, monitor, recorded_reading(now), now=now)
    assert pending.state.rev == 4
    with write(db):
        ended = alerts.end_monitor(db, monitor.id, rev=1, actor_id=1, now=now)
    assert ended.rev == 2
    assert alerts.state_of(db, monitor.id).rev == 4
    before = snapshot(db)
    with pytest.raises(alerts.RevisionConflict) as monitor_conflict, write(db):
        alerts.end_monitor(db, monitor.id, rev=2, actor_id=1, now=now)
    with pytest.raises(alerts.RevisionConflict) as state_conflict, write(db):
        alerts.record_evaluation(db, monitor.id, 4, pending)
    assert vars(monitor_conflict.value) == {"id": monitor.id, "rev": 2, "state": "ended"}
    assert vars(state_conflict.value) == {"id": monitor.id, "rev": 4, "state": "ended"}
    assert snapshot(db) == before


def test_record_is_all_or_nothing(alerts, recorded_db):
    db, _ = recorded_db
    monitor, _ = add(alerts, db, recorded_reading(T0, (D1, "4.0")))
    now = at(16, 9)
    before = snapshot(db)
    with pytest.raises(sqlite3.IntegrityError, match="Alert already exists"), write(db):
        pending = evaluated(alerts, db, monitor, recorded_reading(now, (D3, "6.0")), now=now)
        gap, breach = pending.alerts
        assert (gap.kind, breach.kind) == ("no_data", "breach_on_return")
        alerts.record_evaluation(db, monitor.id, 0, replace(pending, alerts=(gap, breach, gap)))
    assert snapshot(db) == before


def test_alert_ids_follow_the_order_given(alerts, recorded_db):
    db, _ = recorded_db
    monitor, _ = add(alerts, db, recorded_reading(T0, (D1, "4.0")))
    now = at(16, 9)
    reading = recorded_reading(now, (D1, "4.5"), (D3, "6.0"))
    results = tick(alerts, db, monitor, reading, now=now)
    assert [(row.id, row.raised.kind) for row in results] == [
        (1, "no_data"),
        (2, "correction"),
        (3, "breach_on_return"),
    ]
    assert alerts.inbox(db, 1) == tuple(
        (row, alerts.Receipt(row.id, row.id, 1, "owner", None, "new", 1, None, None, None))
        for row in reversed(results)
    )


def test_c6_cover_of_another_owner_gets_no_receipt(alerts, recorded_db):
    db, _ = recorded_db
    feed = recorded_feed(dated=False)
    early = at(10)
    first, _ = add(alerts, db, recorded_reading(early), feed=feed, now=early)
    third, _ = add(
        alerts, db, recorded_reading(early), feed=feed, new=new_monitor(alerts, owner=3), now=early
    )
    with write(db):
        cover = cover_row(db)
        overlap = cover_row(db, starts=at(15), ends=at(23))
        cover_row(db, recipient=4, scope='["id:q"]')
        cover_row(db, recipient=5, starts=at(16, 9, 1))
    now = at(16, 9)
    for monitor in (first, third):
        tick(alerts, db, monitor, recorded_reading(now, (D3, "6.0")), now=now, feed=feed)
    assert db.execute(
        "SELECT alert_id, recipient_id, role, cover_ref, state, rev FROM receipts ORDER BY id"
    ).fetchall() == [
        (1, 1, "owner", None, "new", 1),
        (1, 2, "cover", cover, "new", 1),
        (2, 3, "owner", None, "new", 1),
    ]
    assert alerts.authorising_covers(db, 1, at(16, 10)) == ((cover, 2), (overlap, 2))
    assert alerts.authorising_covers(db, 2, at(16, 10)) == ()
    assert alerts.authorising_covers(db, 1, at(16, 10), viewer_id=3) == ()
    assert alerts.authorising_covers(db, 1, at(21), viewer_id=2) == ((overlap, 2),)
    assert alerts.authorising_covers(db, 1, at(23), viewer_id=2) == ()
    assert alerts.inbox(db, 2) == ()


def test_repeat_mark_seen_at_current_rev_is_a_conflict(alerts, recorded_db):
    db, _ = recorded_db
    add(alerts, db, recorded_reading(T0, (D1, "6.0")))
    receipt = owner_receipt(alerts, db)
    now = at(14, 9)
    with write(db):
        seen = alerts.mark_seen(db, receipt.id, rev=1, actor_id=1, now=now)
    assert seen == replace(receipt, state="seen", rev=2, seen_at=now)
    for rev in (1, 2):
        with pytest.raises(alerts.RevisionConflict) as conflict, write(db):
            alerts.mark_seen(db, receipt.id, rev=rev, actor_id=1, now=at(14, 10))
        assert vars(conflict.value) == {"id": receipt.id, "rev": 2, "state": "seen"}
    assert owner_receipt(alerts, db) == seen


def test_decision_is_recorded_once(alerts, recorded_db):
    db, _ = recorded_db
    add(alerts, db, recorded_reading(T0, (D1, "6.0")))
    receipt = owner_receipt(alerts, db)
    seen_at = at(14, 9)
    decided_at = at(14, 10)
    with write(db):
        alerts.mark_seen(db, receipt.id, rev=1, actor_id=1, now=seen_at)
        decided = alerts.decide(
            db, receipt.id, rev=2, actor_id=1, decision="revise", now=decided_at
        )
    assert decided == replace(
        receipt, state="seen", rev=3, seen_at=seen_at, decision="revise", decided_at=decided_at
    )
    for decision in ("revise", "watch"):
        with pytest.raises(alerts.RevisionConflict) as conflict, write(db):
            alerts.decide(db, receipt.id, rev=3, actor_id=1, decision=decision, now=at(14, 11))
        assert vars(conflict.value) == {"id": receipt.id, "rev": 3, "state": "seen"}
    assert owner_receipt(alerts, db) == decided


def test_decide_on_a_new_receipt_also_marks_it_seen(alerts, recorded_db):
    db, _ = recorded_db
    add(alerts, db, recorded_reading(T0, (D1, "6.0")))
    receipt = owner_receipt(alerts, db)
    now = at(14, 9)
    with write(db):
        decided = alerts.decide(db, receipt.id, rev=1, actor_id=1, decision="watch", now=now)
    assert decided == replace(
        receipt, state="seen", rev=2, seen_at=now, decision="watch", decided_at=now
    )
    assert owner_receipt(alerts, db) == decided


def test_r1_revision_conflict_holds_id_rev_state_only(alerts, recorded_db):
    db, _ = recorded_db
    monitor, _ = add(alerts, db, recorded_reading(T0, (D1, "6.0")))
    receipt = owner_receipt(alerts, db)
    operations = (
        lambda: alerts.end_monitor(db, monitor.id, rev=0, actor_id=1, now=T0),
        lambda: alerts.mark_seen(db, receipt.id, rev=0, actor_id=1, now=T0),
    )
    before = snapshot(db)
    for operation, row_id, state in zip(
        operations, (monitor.id, receipt.id), ("active", "new"), strict=True
    ):
        with pytest.raises(alerts.RevisionConflict) as conflict, write(db):
            operation()
        assert vars(conflict.value) == {"id": row_id, "rev": 1, "state": state}
        for private in ("5.0", "6.0", "id:p", "Example P", "recorded_feed", "leverage"):
            assert private not in str(conflict.value)
    assert snapshot(db) == before


def test_a_cover_receipt_is_missing_to_mark_seen_and_decide(alerts, recorded_db):
    db, _ = recorded_db
    with write(db):
        cover_row(db)
    add(alerts, db, recorded_reading(T0, (D1, "6.0")))
    (receipt_id,) = db.execute("SELECT id FROM receipts WHERE role = 'cover'").fetchone()
    before = snapshot(db)
    for rev in (0, 1):
        with pytest.raises(alerts.Missing), write(db):
            alerts.mark_seen(db, receipt_id, rev=rev, actor_id=2, now=T0)
        with pytest.raises(alerts.Missing), write(db):
            alerts.decide(db, receipt_id, rev=rev, actor_id=2, decision="no_change", now=T0)
    assert snapshot(db) == before


def test_another_account_is_missing_to_mark_seen_and_decide_on_an_owner_receipt(
    alerts, recorded_db
):
    db, _ = recorded_db
    add(alerts, db, recorded_reading(T0, (D1, "6.0")))
    receipt = owner_receipt(alerts, db)
    before = snapshot(db)
    with pytest.raises(alerts.Missing), write(db):
        alerts.mark_seen(db, receipt.id, rev=receipt.rev, actor_id=2, now=T0)
    with pytest.raises(alerts.Missing), write(db):
        alerts.decide(db, receipt.id, rev=receipt.rev, actor_id=2, decision="watch", now=T0)
    assert snapshot(db) == before
    assert owner_receipt(alerts, db) == receipt


def test_end_monitor_by_another_account_is_missing(alerts, recorded_db):
    db, _ = recorded_db
    monitor, _ = add(alerts, db, recorded_reading(T0))
    before = snapshot(db)
    for monitor_id in (monitor.id, monitor.id + 1):
        with pytest.raises(alerts.Missing) as missing, write(db):
            alerts.end_monitor(db, monitor_id, rev=0, actor_id=2, now=T0)
        assert vars(missing.value) == {}
    assert snapshot(db) == before


def test_admin_has_no_wide_read(alerts, recorded_db):
    db, _ = recorded_db
    add(alerts, db, recorded_reading(T0, (D1, "6.0")))
    assert len(alerts.inbox(db, 1)) == 1
    assert alerts.inbox(db, 99) == ()


def test_writes_outside_a_transaction_are_refused(alerts, recorded_db):
    db, _ = recorded_db
    reading = recorded_reading(T0, (D1, "6.0"))
    monitor, _ = add(alerts, db, reading)
    receipt = owner_receipt(alerts, db)
    pending = evaluated_apart(alerts, db, monitor, reading, now=T0)
    before = snapshot(db)
    operations = (
        lambda: alerts.add_monitor(
            db, new_monitor(alerts), recorded_feed(), reading, now=T0, live=LIVE
        ),
        lambda: alerts.record_evaluation(db, monitor.id, 0, pending),
        lambda: alerts.end_monitor(db, monitor.id, rev=1, actor_id=1, now=T0),
        lambda: alerts.mark_seen(db, receipt.id, rev=1, actor_id=1, now=T0),
        lambda: alerts.decide(db, receipt.id, rev=1, actor_id=1, decision="watch", now=T0),
    )
    for operation in operations:
        with pytest.raises(values.InvalidValue):
            operation()
        assert not db.in_transaction
    assert snapshot(db) == before


@pytest.mark.parametrize(
    "bad",
    [5.0, Decimal(5), True, None, "NaN", "Infinity", "1e3", " 5", "+5", "5.", ".5", ""],
)
def test_naive_times_floats_and_bool_revs_are_refused_at_the_store(alerts, recorded_db, bad):
    db, _ = recorded_db
    reading = recorded_reading(T0, (D1, "6.0"))
    monitor, _ = add(alerts, db, reading)
    receipt = owner_receipt(alerts, db)
    now = at(14, 9)
    pending = evaluated_apart(alerts, db, monitor, recorded_reading(now, (D1, "6.1")), now=now)
    naive = now.replace(tzinfo=None)
    before = snapshot(db)

    with pytest.raises(values.InvalidValue, match="threshold"), write(db):
        alerts.add_monitor(
            db, new_monitor(alerts, threshold=bad), recorded_feed(), reading, now=T0, live=LIVE
        )
    with pytest.raises(values.InvalidValue, match="now"):
        alerts.add_monitor(db, new_monitor(alerts), recorded_feed(), reading, now=naive, live=LIVE)
    with pytest.raises(values.InvalidValue, match="rev"), write(db):
        alerts.record_evaluation(db, monitor.id, True, pending)
    with pytest.raises(values.InvalidValue, match="now"), write(db):
        alerts.mark_seen(db, receipt.id, rev=1, actor_id=1, now=naive)
    with pytest.raises(values.InvalidValue, match="rev"), write(db):
        alerts.mark_seen(db, receipt.id, rev=True, actor_id=1, now=now)
    invalid_alerts = {
        "raised_at": replace(pending.alerts[0], raised_at=naive),
        "observation_as_of": replace(pending.alerts[0], observation_as_of=now),
    }
    if bad is not None:
        invalid_alerts["value"] = replace(pending.alerts[0], value=bad)
    for field, raised in invalid_alerts.items():
        with pytest.raises(values.InvalidValue) as refused, write(db):
            alerts.record_evaluation(db, monitor.id, 0, replace(pending, alerts=(raised,)))
        assert refused.value.field == field
        assert str(refused.value) == f"Invalid value for {field}"
    assert snapshot(db) == before

    offset_time = datetime(2026, 12, 14, 9, tzinfo=timezone(timedelta(hours=1)))
    shifted, _ = add(alerts, db, recorded_reading(offset_time), now=offset_time)
    assert shifted.set_at == T0
    assert shifted.set_at.tzinfo is UTC
    assert db.execute("SELECT set_at FROM monitors WHERE id = ?", (shifted.id,)).fetchone() == (
        "2026-12-14T08:00:00+00:00",
    )


def test_high_precision_value_round_trips_exactly(alerts, recorded_db):
    db, _ = recorded_db
    precise = "1.000000000000000000000000000001"
    monitor, (first,) = add(
        alerts, db, recorded_reading(T0, (D1, precise)), new=new_monitor(alerts, threshold="1.00")
    )
    now = at(15, 9)
    tick(alerts, db, monitor, recorded_reading(now, (D2, precise)), now=now)
    assert first.raised.value == precise
    assert alerts.inbox(db, 1)[0][0].raised.value == precise
    assert alerts.known_values(db, monitor.id) == {D1: precise, D2: precise}
    assert alerts.state_of(db, monitor.id).last_value == precise
    assert alerts.active_monitors(db)[0].threshold == "1.00"


def test_selectors_issue_no_write_statement(alerts, recorded_db):
    db, _ = recorded_db
    with write(db):
        cover = cover_row(db)
    monitor, (alert,) = add(alerts, db, recorded_reading(T0, (D1, "6.0")))
    before = snapshot(db)
    statements = []
    db.set_trace_callback(statements.append)
    try:
        assert alerts.active_monitors(db) == (monitor,)
        assert alerts.state_of(db, monitor.id).last_value == "6.0"
        assert alerts.known_values(db, monitor.id) == {D1: "6.0"}
        assert alerts.inbox(db, 1)[0][0] == alert
        assert alerts.authorising_covers(db, alert.id, T0) == ((cover, 2),)
    finally:
        db.set_trace_callback(None)
    assert statements
    assert all(sql.lstrip().upper().startswith("SELECT") for sql in statements)
    assert snapshot(db) == before


def test_recording_an_evaluation_imports_no_runtime(alerts):
    for module in (monitors, alerts):
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                assert node.level == 0 and node.module is not None
                names = [node.module]
            else:
                continue
            assert all(
                name.split(".")[0] in sys.stdlib_module_names
                or name == "deploy_workflow.accounts.store"
                or name == "deploy_workflow.iq"
                or name.startswith("deploy_workflow.iq.")
                for name in names
            )


def test_crossing_after_reloading_state(alerts, recorded_db):
    db, path = recorded_db
    monitor, raised = add(alerts, db, recorded_reading(T0, (D1, "4.0")))
    assert raised == ()
    with closing(connect(path)) as second:
        restored = alerts.state_of(second, monitor.id)
        assert restored.last_condition is False
        assert type(restored.last_data_date) is date
        assert restored.next_expected_at.tzinfo is UTC
        now = at(15, 9)
        (crossed,) = tick(alerts, second, monitor, recorded_reading(now, (D2, "6.0")), now=now)
        assert crossed.raised == NewAlert(
            "crossed", D2, "6.0", None, True, None, None, None, None, None, "on_time", False, now
        )
    assert alerts.state_of(db, monitor.id).last_condition is True


def test_correction_after_reloading_known_values(alerts, recorded_db):
    db, path = recorded_db
    monitor, _ = add(alerts, db, recorded_reading(T0, (D1, "4.0")))
    with closing(connect(path)) as second:
        assert alerts.known_values(second, monitor.id) == {D1: "4.0"}
        now = at(14, 9)
        (correction,) = tick(alerts, second, monitor, recorded_reading(now, (D1, "5.2")), now=now)
        expected = NewAlert(
            "correction",
            D1,
            "5.2",
            "4.0",
            True,
            None,
            None,
            None,
            None,
            None,
            "on_time",
            False,
            now,
        )
        assert correction.raised == expected
    assert alerts.known_values(db, monitor.id) == {D1: "5.2"}
    assert alerts.state_of(db, monitor.id).last_value == "5.2"
    assert db.execute("SELECT as_of, value FROM observations ORDER BY id").fetchall() == [
        ("2026-12-14", "4.0"),
        ("2026-12-14", "5.2"),
    ]


def test_identical_reading_does_not_duplicate_observations(alerts, recorded_db):
    db, _ = recorded_db
    reading = recorded_reading(T0, (D1, "6.00"))
    monitor, (first,) = add(alerts, db, reading)
    assert tick(alerts, db, monitor, reading, now=T0) == ()
    assert db.execute("SELECT as_of, value FROM observations").fetchall() == [
        ("2026-12-14", "6.00"),
    ]
    assert alerts.known_values(db, monitor.id) == {D1: "6.00"}
    assert alerts.state_of(db, monitor.id).rev == 1
    assert [alert for alert, _ in alerts.inbox(db, 1)] == [first]
