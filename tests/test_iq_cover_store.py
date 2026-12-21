"""Task 7 acceptance cases for the cover store against the trigger-protected schema."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from deploy_workflow.iq.alerts_schema import TABLES, create_tables
from deploy_workflow.iq.feeds import Feed, ReadOk, SeriesId
from deploy_workflow.iq.monitors import Evaluation, MonitorState, NewAlert
from deploy_workflow.iq.values import InvalidValue

LIVE = frozenset({"recorded_feed"})
SERIES = SeriesId("recorded_feed", "Example P", "leverage", "x", None)
ISSUERS = {10: "id:p", 11: "id:q", 12: "id:r"}
OWN_TOPICS = frozenset({10, 11, 30})
D3 = date(2026, 12, 16)
BY_ALERT = "SELECT recipient_id, role FROM receipts WHERE alert_id = ? ORDER BY id"
RECEIPTS = "SELECT alert_id, recipient_id, role, cover_ref, state, rev FROM receipts ORDER BY id"
ACCESS = "SELECT cover_ref, actor_id, action, subject, at FROM cover_access ORDER BY id"
COVER_ROW = "SELECT state, rev, ended_by, ended_at FROM covers WHERE id = ?"


def at(day, hour=0, minute=0, second=0):
    return datetime(2026, 12, day, hour, minute, second, tzinfo=UTC)


COVER_SET_AT = at(12)


class recorded_stale:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """

    def is_stale(self, view):
        return False


def recorded_feed():
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    return Feed("recorded_feed", "Recorded", "run_figures", None, recorded_stale())


@pytest.fixture
def kit():
    from deploy_workflow.iq import alerts, cover_store, covers

    people = {
        1: covers.Person(1, "analyst", False),
        2: covers.Person(2, "analyst", False),
        3: covers.Person(3, "analyst", False),
        4: covers.Person(4, "admin", False),
        5: covers.Person(5, "admin", True),
    }
    return SimpleNamespace(alerts=alerts, store=cover_store, covers=covers, people=people)


def connect(path, timeout=10):
    db = sqlite3.connect(path, timeout=timeout, isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    return db


@contextmanager
def write(db):
    db.execute("BEGIN IMMEDIATE")
    with db:
        yield


@contextmanager
def database(path):
    with closing(connect(path)) as db:
        with write(db):
            create_tables(db)
        yield db


@pytest.fixture
def recorded_db(tmp_path):
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    path = tmp_path / "covers.sqlite"
    with database(path) as db:
        yield db, path


def snapshot(db):
    return [db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall() for table in TABLES]


def owner_receipt(kit, ident, alert, **given):
    seen = given.get("seen_at")
    state, rev = given.get("state", "new"), given.get("rev", 1)
    return kit.alerts.Receipt(ident, alert, 1, "owner", None, state, rev, seen, None, None)


def cover_receipt(kit, ident, alert, cover_ref, **given):
    seen = given.get("seen_at")
    state, rev = given.get("state", "new"), given.get("rev", 1)
    return kit.alerts.Receipt(ident, alert, 2, "cover", cover_ref, state, rev, seen, None, None)


def add_monitor(kit, db, *, owner=1, issuer="id:p"):
    new = kit.alerts.NewMonitor(owner, 12, 23, 3, issuer, "s1", SERIES, "above", "5.0")
    with write(db):
        monitor, raised = kit.alerts.add_monitor(
            db, new, recorded_feed(), ReadOk((), at(10)), now=at(10), live=LIVE
        )
    assert raised == ()
    return monitor


def raise_alert(kit, db, monitor, when):
    none = (None,) * 5
    crossing = NewAlert("crossed", D3, "6.0", None, True, *none, "on_publication", False, when)
    with write(db):
        rev = kit.alerts.state_of(db, monitor.id).rev
        state = MonitorState(rev, *(None,) * 9, monitor_id=monitor.id)
        evaluation = Evaluation((crossing,), state, ())
        (alert,) = kit.alerts.record_evaluation(db, monitor.id, rev, evaluation)
    return alert


def add_cover(kit, db, *, now=COVER_SET_AT, actor=1, **given):
    new = kit.covers.NewCover(
        given.get("owner", 1),
        given.get("cover", 2),
        given.get("topics", (10,)),
        given.get("starts", at(14)),
        given.get("ends", at(21)),
        given.get("reason"),
    )
    return kit.store.add_cover(
        db,
        new,
        actor_id=actor,
        people=kit.people,
        issuer_topics=ISSUERS,
        owner_topics=OWN_TOPICS,
        now=now,
    )


def name_cover(kit, db, **given):
    with write(db):
        return add_cover(kit, db, **given)


def end(kit, db, cover_ref, when, **given):
    actor = kit.people[given.get("actor", 1)]
    with write(db):
        return kit.store.end_cover(db, cover_ref, rev=given.get("rev", 1), actor=actor, now=when)


def cover_list(kit, db, when, *, actor=2):
    with write(db):
        return kit.store.cover_inbox(db, actor=kit.people[actor], now=when)


def mark_seen(kit, db, receipt_id, when, **given):
    rev, actor = given.get("rev", 1), given.get("actor", 2)
    with write(db):
        return kit.store.cover_mark_seen(db, receipt_id, rev=rev, actor=kit.people[actor], now=when)


def log(kit, db, when, **given):
    cover_ref, actor = given.get("cover_ref", 1), given.get("actor", 2)
    action = given.get("action", "view_thesis")
    with write(db):
        kit.store.log_access(
            db, cover_ref, actor=kit.people[actor], action=action, subject="thesis", now=when
        )


def test_unknown_account_id_is_invalid(kit, recorded_db):
    db, _ = recorded_db
    before = snapshot(db)
    for given in ({"owner": 9}, {"cover": 9}, {"actor": 9}):
        with pytest.raises(InvalidValue) as unknown, write(db):
            add_cover(kit, db, **given)
        assert unknown.value.field == "people"
    assert snapshot(db) == before


def test_set_by_is_the_actor_id(kit, recorded_db):
    db, _ = recorded_db
    owned = name_cover(kit, db, topics=(11, 10))
    expected = kit.covers.Cover(
        1, 1, 2, (11, 10), frozenset({"id:p", "id:q"}), at(14), at(21), 1, None, "active", 1, None
    )
    assert owned == expected
    row = db.execute(
        "SELECT set_by, set_at, topic_ids, issuer_keys, starts, ends, reason, state, rev,"
        " ended_by, ended_at FROM covers WHERE id = 1"
    ).fetchone()
    assert row[:2] == (1, at(12).isoformat())
    assert json.loads(row[2]) == [11, 10]
    assert json.loads(row[3]) == ["id:p", "id:q"]
    assert row[4:] == (at(14).isoformat(), at(21).isoformat(), None, "active", 1, None, None)
    admin = name_cover(kit, db, actor=4, now=at(16, 9), starts=at(15), reason="away", cover=3)
    assert (admin.id, admin.set_by, admin.reason, admin.cover_id) == (2, 4, "away", 3)
    assert db.execute("SELECT set_by, reason FROM covers WHERE id = 2").fetchone() == (4, "away")
    assert kit.store.covers_of(db, 1) == (owned, admin)
    assert kit.store.covers_of(db, 3) == ()


def test_a_refused_cover_writes_nothing(kit, recorded_db):
    db, _ = recorded_db
    add_monitor(kit, db)
    before = snapshot(db)
    for given, code in (
        ({"actor": 4, "reason": "away"}, "admin_future_start"),
        ({"actor": 4, "starts": at(12)}, "reason_required"),
        ({"actor": 3}, "not_owner_or_admin"),
        ({"topics": (30,)}, "not_issuer_topic"),
    ):
        with pytest.raises(kit.covers.CoverRefused) as refused, write(db):
            add_cover(kit, db, **given)
        assert refused.value.code == code
        assert str(refused.value) == code
    assert snapshot(db) == before


def test_c1_cover_gets_a_copy_for_their_issuers_only(kit, recorded_db):
    db, _ = recorded_db
    first = add_monitor(kit, db, issuer="id:p")
    second = add_monitor(kit, db, issuer="id:q")
    name_cover(kit, db)
    inside = raise_alert(kit, db, first, at(16, 9))
    other_issuer = raise_alert(kit, db, second, at(16, 9))
    at_the_end = raise_alert(kit, db, first, at(21))
    before_start = raise_alert(kit, db, first, at(13, 23, 59, 59))
    assert [inside.id, other_issuer.id, at_the_end.id, before_start.id] == [1, 2, 3, 4]
    assert db.execute(RECEIPTS).fetchall() == [
        (1, 1, "owner", None, "new", 1),
        (1, 2, "cover", 1, "new", 1),
        (2, 1, "owner", None, "new", 1),
        (3, 1, "owner", None, "new", 1),
        (4, 1, "owner", None, "new", 1),
    ]
    assert len(kit.alerts.inbox(db, 1)) == 4
    assert kit.alerts.inbox(db, 2) == ()
    listed = ((inside, cover_receipt(kit, 2, 1, 1)),)
    assert cover_list(kit, db, at(16, 10)) == listed
    assert cover_list(kit, db, at(20, 23, 59, 59)) == listed
    assert cover_list(kit, db, at(21)) == ()
    assert cover_list(kit, db, at(13, 23, 59, 59)) == ()
    assert db.execute(ACCESS).fetchall() == [
        (1, 2, "list_alerts", "alerts", at(16, 10).isoformat()),
        (1, 2, "list_alerts", "alerts", at(20, 23, 59, 59).isoformat()),
    ]


def test_c2_cover_named_later(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    raise_alert(kit, db, monitor, at(15, 10))
    raise_alert(kit, db, monitor, at(15, 11))
    with write(db):
        kit.alerts.mark_seen(db, 2, rev=1, actor_id=1, now=at(15, 12))
    named = name_cover(kit, db, actor=4, now=at(16, 9), starts=at(15), ends=at(22), reason="away")
    assert (named.id, named.set_by, named.reason) == (1, 4, "away")
    assert db.execute(RECEIPTS).fetchall() == [
        (1, 1, "owner", None, "new", 1),
        (2, 1, "owner", None, "seen", 2),
        (1, 2, "cover", 1, "new", 1),
    ]
    created = db.execute("SELECT created_at FROM receipts WHERE id = 3").fetchone()
    assert created == (at(16, 9).isoformat(),)
    name_cover(kit, db, now=at(16, 10), starts=at(15), ends=at(23))
    assert len(db.execute(RECEIPTS).fetchall()) == 3


def test_c4_return_list(kit, recorded_db, tmp_path):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    first = raise_alert(kit, db, monitor, at(16, 9))
    assert cover_list(kit, db, at(16, 9, 30)) == ((first, cover_receipt(kit, 2, 1, 1)),)
    seen = mark_seen(kit, db, 2, at(16, 10))
    log(kit, db, at(16, 10, 5))
    ended = end(kit, db, 1, at(18))
    second = raise_alert(kit, db, monitor, at(19, 9))
    cover = kit.covers.Cover(
        1, 1, 2, (10,), frozenset({"id:p"}), at(14), at(21), 1, None, "ended", 2, at(18)
    )
    assert ended == cover
    after_seen = cover_receipt(kit, 2, 1, 1, state="seen", rev=2, seen_at=at(16, 10))
    assert seen == after_seen
    accessed = (
        ("list_alerts", "alerts", at(16, 9, 30)),
        ("mark_seen", "alert:1", at(16, 10)),
        ("view_thesis", "thesis", at(16, 10, 5)),
    )
    alerts = ((first, owner_receipt(kit, 1, 1), after_seen),)
    entry = kit.store.ReturnEntry(cover, at(18), alerts, accessed)
    assert kit.store.return_list(db, 1) == (entry,)
    assert kit.store.PROMPT == "does_this_change_your_view"
    assert db.execute(BY_ALERT, (second.id,)).fetchall() == [(1, "owner")]
    assert kit.store.return_list(db, 3) == ()
    with database(tmp_path / "scheduled.sqlite") as other:
        scheduled = add_monitor(kit, other)
        name_cover(kit, other)
        inside = raise_alert(kit, other, scheduled, at(16, 9))
        outside = raise_alert(kit, other, scheduled, at(22, 9))
        closed = end(kit, other, 1, at(23))
        assert (closed.state, closed.ended_at, closed.rev) == ("ended", at(23), 2)
        (window,) = kit.store.return_list(other, 1)
        assert window.window_end == at(21)
        both = (owner_receipt(kit, 1, 1), cover_receipt(kit, 2, 1, 1))
        assert window.alerts == ((inside, *both),)
        assert other.execute(BY_ALERT, (outside.id,)).fetchall() == [(1, "owner")]


def test_c5_revocation_between_check_and_use(kit, recorded_db):
    db, path = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    raise_alert(kit, db, monitor, at(16, 9))
    with closing(connect(path)) as cover_side, closing(connect(path, timeout=0)) as owner_side:
        assert len(cover_list(kit, cover_side, at(16, 10))) == 1
        cover_side.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError):
            owner_side.execute("BEGIN IMMEDIATE")
        cover_side.rollback()
        end(kit, owner_side, 1, at(16, 11))
        before = snapshot(cover_side)
        with pytest.raises(kit.alerts.Missing), write(cover_side):
            kit.store.cover_mark_seen(cover_side, 2, rev=1, actor=kit.people[2], now=at(16, 12))
        assert cover_list(kit, cover_side, at(16, 12)) == ()
        assert snapshot(cover_side) == before
        assert cover_side.execute(RECEIPTS).fetchall()[1] == (1, 2, "cover", 1, "new", 1)
        assert len(cover_side.execute(ACCESS).fetchall()) == 1


def test_c6_two_owners_one_issuer(kit, recorded_db):
    db, _ = recorded_db
    first = add_monitor(kit, db, owner=1)
    third = add_monitor(kit, db, owner=3)
    name_cover(kit, db)
    mine = raise_alert(kit, db, first, at(16, 9))
    theirs = raise_alert(kit, db, third, at(16, 9))
    assert db.execute(RECEIPTS).fetchall() == [
        (1, 1, "owner", None, "new", 1),
        (1, 2, "cover", 1, "new", 1),
        (2, 3, "owner", None, "new", 1),
    ]
    assert [alert for alert, _ in cover_list(kit, db, at(16, 10))] == [mine]
    assert theirs.id == 2
    assert kit.store.return_list(db, 3) == ()
    assert kit.store.covers_of(db, 3) == ()
    with pytest.raises(kit.alerts.Missing):
        mark_seen(kit, db, 3, at(16, 10))


def test_c7_overlapping_covers(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    name_cover(kit, db, starts=at(16), ends=at(23))
    alert = raise_alert(kit, db, monitor, at(16, 10))
    assert db.execute(RECEIPTS).fetchall() == [
        (1, 1, "owner", None, "new", 1),
        (1, 2, "cover", 1, "new", 1),
    ]
    assert len(cover_list(kit, db, at(16, 10, 30))) == 1
    assert [row[0] for row in db.execute(ACCESS).fetchall()] == [1, 2]
    end(kit, db, 1, at(17))
    assert cover_list(kit, db, at(18)) == ((alert, cover_receipt(kit, 2, 1, 1)),)
    assert [row[0] for row in db.execute(ACCESS).fetchall()] == [1, 2, 2]
    end(kit, db, 2, at(19))
    assert cover_list(kit, db, at(19, 1)) == ()
    assert len(db.execute(ACCESS).fetchall()) == 3
    with pytest.raises(kit.alerts.Missing):
        mark_seen(kit, db, 2, at(19, 1))
    assert db.execute(RECEIPTS).fetchall()[1] == (1, 2, "cover", 1, "new", 1)


def test_mark_seen_logs_under_the_lowest_authorising_cover(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    name_cover(kit, db, starts=at(16), ends=at(23))
    raise_alert(kit, db, monitor, at(16, 10))
    mark_seen(kit, db, 2, at(16, 11))
    assert db.execute(ACCESS).fetchall() == [(1, 2, "mark_seen", "alert:1", at(16, 11).isoformat())]
    end(kit, db, 1, at(17))
    log(kit, db, at(18), cover_ref=2, action="open_session")
    assert db.execute(ACCESS).fetchall()[-1][:3] == (2, 2, "open_session")


def test_s6_receipts_are_independent(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    alert = raise_alert(kit, db, monitor, at(16, 9))
    seen = mark_seen(kit, db, 2, at(16, 10))
    assert seen == cover_receipt(kit, 2, 1, 1, state="seen", rev=2, seen_at=at(16, 10))
    assert kit.alerts.inbox(db, 1) == ((alert, owner_receipt(kit, 1, 1)),)
    assert db.execute(RECEIPTS).fetchall() == [
        (1, 1, "owner", None, "new", 1),
        (1, 2, "cover", 1, "seen", 2),
    ]


def test_s7_stale_mark_seen(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    raise_alert(kit, db, monitor, at(16, 9))
    mark_seen(kit, db, 2, at(16, 10))
    before = snapshot(db)
    for rev in (1, 2, 3):
        with pytest.raises(kit.alerts.RevisionConflict) as conflict:
            mark_seen(kit, db, 2, at(16, 11), rev=rev)
        assert (conflict.value.id, conflict.value.rev, conflict.value.state) == (2, 2, "seen")
        assert str(conflict.value) == "The row changed"
    assert snapshot(db) == before
    assert len(db.execute(ACCESS).fetchall()) == 1


def test_failed_log_releases_nothing(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    raise_alert(kit, db, monitor, at(16, 9))
    with write(db):
        db.execute(
            "CREATE TRIGGER recorded_log_fails BEFORE INSERT ON cover_access"
            " BEGIN SELECT RAISE(ABORT, 'log refused'); END"
        )
    before = snapshot(db)
    released = []
    with pytest.raises(sqlite3.DatabaseError, match="log refused"), write(db):
        released.append(kit.store.cover_inbox(db, actor=kit.people[2], now=at(16, 10)))
    with pytest.raises(sqlite3.DatabaseError, match="log refused"), write(db):
        released.append(
            kit.store.cover_mark_seen(db, 2, rev=1, actor=kit.people[2], now=at(16, 10))
        )
    assert released == []
    assert snapshot(db) == before
    assert db.execute(RECEIPTS).fetchall()[1] == (1, 2, "cover", 1, "new", 1)


def test_expired_cover_reads_nothing_and_marks_nothing(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    raise_alert(kit, db, monitor, at(16, 9))
    before = snapshot(db)
    for when in (at(21), at(22), at(13, 23, 59, 59)):
        assert cover_list(kit, db, when) == ()
        with pytest.raises(kit.alerts.Missing):
            mark_seen(kit, db, 2, when)
        with pytest.raises(kit.alerts.Missing):
            log(kit, db, when)
    assert snapshot(db) == before


def test_end_cover_permissions(kit, recorded_db):
    db, _ = recorded_db
    kit.people[2] = kit.covers.Person(2, "admin", False)
    name_cover(kit, db)
    stranger = kit.covers.Person(3, "analyst", False)
    disabled_owner = kit.covers.Person(1, "analyst", True)
    ordinary_cover = kit.covers.Person(2, "analyst", False)
    for actor in (kit.people[2], kit.people[5], stranger, disabled_owner, ordinary_cover):
        before = snapshot(db)
        with pytest.raises(kit.alerts.Missing), write(db):
            kit.store.end_cover(db, 1, rev=7, actor=actor, now=at(17))
        assert snapshot(db) == before
        with pytest.raises(kit.alerts.Missing), write(db):
            kit.store.end_cover(db, 1, rev=1, actor=actor, now=at(17))
        assert snapshot(db) == before
    with pytest.raises(kit.alerts.Missing), write(db):
        kit.store.end_cover(db, 99, rev=1, actor=kit.people[4], now=at(17))
    with pytest.raises(kit.alerts.RevisionConflict) as stale, write(db):
        kit.store.end_cover(db, 1, rev=7, actor=kit.people[4], now=at(17))
    assert (stale.value.id, stale.value.rev, stale.value.state) == (1, 1, "active")
    assert db.execute(COVER_ROW, (1,)).fetchone() == ("active", 1, None, None)
    ended = end(kit, db, 1, at(17, 1), actor=4)
    assert (ended.state, ended.rev, ended.ended_at) == ("ended", 2, at(17, 1))
    assert db.execute(COVER_ROW, (1,)).fetchone() == ("ended", 2, 4, at(17, 1).isoformat())
    for rev in (1, 2):
        with pytest.raises(kit.alerts.RevisionConflict) as twice:
            end(kit, db, 1, at(17, 2), rev=rev, actor=4)
        assert (twice.value.id, twice.value.rev, twice.value.state) == (1, 2, "ended")
    name_cover(kit, db, cover=3)
    assert end(kit, db, 2, at(18)).rev == 2
    assert db.execute(COVER_ROW, (2,)).fetchone() == ("ended", 2, 1, at(18).isoformat())


def test_access_log_is_append_only_and_bound_to_the_actor(kit, recorded_db):
    db, _ = recorded_db
    name_cover(kit, db)
    log(kit, db, at(16, 9))
    assert db.execute(ACCESS).fetchall() == [(1, 2, "view_thesis", "thesis", at(16, 9).isoformat())]
    for when, actor, cover_ref in (
        (at(16, 9), 3, 1),
        (at(16, 9), 4, 1),
        (at(16, 9), 1, 1),
        (at(16, 9), 2, 99),
        (at(21), 2, 1),
    ):
        with pytest.raises(kit.alerts.Missing):
            log(kit, db, when, actor=actor, cover_ref=cover_ref)
    for action in ("delete_everything", "", None):
        with pytest.raises(InvalidValue) as bad, write(db):
            kit.store.log_access(
                db, 1, actor=kit.people[2], action=action, subject="x", now=at(16, 9)
            )
        assert bad.value.field == "action"
    with pytest.raises(sqlite3.DatabaseError), write(db):
        db.execute("UPDATE cover_access SET actor_id = 3")
    with pytest.raises(sqlite3.DatabaseError), write(db):
        db.execute("DELETE FROM cover_access")
    assert len(db.execute(ACCESS).fetchall()) == 1
    end(kit, db, 1, at(16, 10))
    with pytest.raises(kit.alerts.Missing):
        log(kit, db, at(16, 11))


def test_admin_who_is_not_the_cover_sees_nothing(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    alert = raise_alert(kit, db, monitor, at(16, 9))
    assert kit.alerts.inbox(db, 4) == ()
    assert cover_list(kit, db, at(16, 10), actor=4) == ()
    for receipt_id in (1, 2):
        with pytest.raises(kit.alerts.Missing):
            mark_seen(kit, db, receipt_id, at(16, 10), actor=4)
    with pytest.raises(kit.alerts.Missing):
        log(kit, db, at(16, 10), actor=4)
    assert kit.alerts.authorising_covers(db, alert.id, at(16, 10), viewer_id=4) == ()
    assert db.execute(ACCESS).fetchall() == []
    assert cover_list(kit, db, at(16, 10), actor=1) == ()
    assert [row[1] for row in db.execute(RECEIPTS).fetchall()] == [1, 2]


def test_writes_outside_a_transaction_are_refused(kit, recorded_db):
    db, _ = recorded_db
    new = kit.covers.NewCover(1, 2, (10,), at(14), at(21), None)
    outside = (
        lambda: kit.store.add_cover(
            db,
            new,
            actor_id=1,
            people=kit.people,
            issuer_topics=ISSUERS,
            owner_topics=OWN_TOPICS,
            now=at(12),
        ),
        lambda: kit.store.end_cover(db, 1, rev=1, actor=kit.people[1], now=at(12)),
        lambda: kit.store.cover_inbox(db, actor=kit.people[2], now=at(12)),
        lambda: kit.store.cover_mark_seen(db, 1, rev=1, actor=kit.people[2], now=at(12)),
        lambda: kit.store.log_access(
            db, 1, actor=kit.people[2], action="view_thesis", subject="x", now=at(12)
        ),
    )
    for ghost in (kit.covers.Person(2, "analyst", True), kit.covers.Person(2, "reader", False)):
        outside += (
            lambda ghost=ghost: kit.store.cover_inbox(db, actor=ghost, now=at(12)),
            lambda ghost=ghost: kit.store.cover_mark_seen(db, 1, rev=1, actor=ghost, now=at(12)),
            lambda ghost=ghost: kit.store.log_access(
                db, 1, actor=ghost, action="view_thesis", subject="x", now=at(12)
            ),
        )
    for call in outside:
        with pytest.raises(InvalidValue) as refused:
            call()
        assert refused.value.field == "transaction"
    assert not db.in_transaction
    assert snapshot(db) == [[] for _ in TABLES]


def test_naive_times_floats_and_bool_revs_are_refused_at_the_store(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    raise_alert(kit, db, monitor, at(16, 9))
    naive = datetime(2026, 12, 16, 10)
    disabled = kit.covers.Person(2, "analyst", True)
    before = snapshot(db)
    for call in (
        lambda: kit.store.cover_mark_seen(db, 2, rev=True, actor=disabled, now=at(17)),
        lambda: add_cover(kit, db, now=naive),
        lambda: add_cover(kit, db, starts=naive),
        lambda: kit.store.end_cover(db, 1, rev=True, actor=kit.people[1], now=at(17)),
        lambda: kit.store.end_cover(db, 1, rev=1, actor=kit.people[1], now=naive),
        lambda: kit.store.end_cover(db, 1, rev=1, actor=object(), now=at(17)),
        lambda: kit.store.cover_inbox(db, actor=kit.people[2], now=naive),
        lambda: kit.store.cover_mark_seen(db, 2, rev=1.0, actor=kit.people[2], now=at(17)),
        lambda: kit.store.cover_mark_seen(db, 2, rev=True, actor=kit.people[2], now=at(17)),
        lambda: kit.store.cover_mark_seen(db, 2, rev=1, actor=kit.people[2], now=naive),
        lambda: kit.store.cover_mark_seen(db, 0, rev=1, actor=kit.people[2], now=at(17)),
        lambda: kit.store.log_access(
            db, 1, actor=kit.people[2], action="view_thesis", subject="", now=at(17)
        ),
    ):
        with pytest.raises(InvalidValue), write(db):
            call()
    assert snapshot(db) == before
    for ghost in (disabled, kit.covers.Person(2, "reader", False)):
        with pytest.raises(InvalidValue) as malformed, write(db):
            kit.store.cover_mark_seen(db, 2, rev=True, actor=ghost, now=at(17))
        assert malformed.value.field == "rev"
    assert snapshot(db) == before


def test_a_people_entry_must_carry_its_own_key(kit, recorded_db):
    db, _ = recorded_db
    kit.people[3] = kit.covers.Person(1, "analyst", False)
    before = snapshot(db)
    with pytest.raises(InvalidValue) as mismatched, write(db):
        add_cover(kit, db, actor=3)
    assert mismatched.value.field == "people"
    assert snapshot(db) == before


def test_a_cover_is_refused_per_row_not_per_person(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    name_cover(kit, db, starts=at(18), ends=at(23))
    raise_alert(kit, db, monitor, at(16))
    end(kit, db, 1, at(17))
    assert cover_list(kit, db, at(19)) == ()
    with pytest.raises(kit.alerts.Missing):
        mark_seen(kit, db, 2, at(19))
    assert db.execute(RECEIPTS).fetchall()[1] == (1, 2, "cover", 1, "new", 1)


def test_receipt_cover_ref_is_the_lowest_authorising_cover(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    raise_alert(kit, db, monitor, at(15, 10))
    first = name_cover(kit, db, now=at(15, 9), starts=at(15, 9, 30))
    assert db.execute(RECEIPTS).fetchall() == [(1, 1, "owner", None, "new", 1)]
    second = name_cover(kit, db, now=at(16), starts=at(15))
    assert (first.id, second.id) == (1, 2)
    assert db.execute(RECEIPTS).fetchall() == [
        (1, 1, "owner", None, "new", 1),
        (1, 2, "cover", 1, "new", 1),
    ]


def test_account_ids_above_the_database_range_are_invalid_values(kit, recorded_db):
    db, _ = recorded_db
    huge = 2**63
    kit.people[huge] = kit.covers.Person(huge, "analyst", False)
    with pytest.raises(InvalidValue) as named, write(db):
        add_cover(kit, db, cover=huge)
    assert named.value.field == "cover_id"
    name_cover(kit, db)
    before = snapshot(db)
    giant = kit.covers.Person(huge, "analyst", False)
    with pytest.raises(InvalidValue) as ended, write(db):
        kit.store.end_cover(db, 1, rev=1, actor=giant, now=at(17))
    assert ended.value.field == "people"
    assert snapshot(db) == before


def change_account(kit, ident, **given):
    """The account snapshot a later call is handed: the same account, one field changed."""
    old = kit.people[ident]
    kit.people[ident] = kit.covers.Person(
        ident, given.get("profile_type", old.profile_type), given.get("disabled", old.disabled)
    )


def plain_missing(kit, call):
    """A refusal is the bare `Missing` an unknown row gives: same type, no args, no text."""
    with pytest.raises(kit.alerts.Missing) as refused:
        call()
    assert type(refused.value) is kit.alerts.Missing
    assert refused.value.args == ()
    assert str(refused.value) == str(kit.alerts.Missing())


def refused_calls(kit, db, when, rev=1):
    """The four cover reads, each in its own transaction, with the account now in `kit.people`."""
    assert cover_list(kit, db, when) == ()
    plain_missing(kit, lambda: mark_seen(kit, db, 2, when, rev=rev))
    plain_missing(kit, lambda: mark_seen(kit, db, 2, when, rev=7))
    plain_missing(kit, lambda: log(kit, db, when))


def held_state(db):
    return (snapshot(db), db.execute(RECEIPTS).fetchall(), db.execute(ACCESS).fetchall())


def test_c10_disabled_cover_reads_nothing(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    alert = raise_alert(kit, db, monitor, at(16, 9))
    change_account(kit, 2, disabled=True)
    before = held_state(db)
    refused_calls(kit, db, at(16, 13))
    assert held_state(db) == before
    assert db.execute(RECEIPTS).fetchall() == [
        (1, 1, "owner", None, "new", 1),
        (1, 2, "cover", 1, "new", 1),
    ]
    assert db.execute("SELECT state, rev FROM covers").fetchall() == [("active", 1)]
    assert db.execute(ACCESS).fetchall() == []
    (entry,) = kit.store.return_list(db, 1)
    assert entry.alerts == ((alert, owner_receipt(kit, 1, 1), cover_receipt(kit, 2, 1, 1)),)
    assert entry.access == ()


def test_c11_cover_role_is_checked_at_each_call(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    alert = raise_alert(kit, db, monitor, at(16, 9))
    change_account(kit, 2, profile_type="reader")
    before = held_state(db)
    refused_calls(kit, db, at(16, 13))
    assert held_state(db) == before
    assert db.execute(ACCESS).fetchall() == []
    change_account(kit, 2, profile_type="admin")
    assert cover_list(kit, db, at(16, 13)) == ((alert, cover_receipt(kit, 2, 1, 1)),)
    assert db.execute(ACCESS).fetchall() == [
        (1, 2, "list_alerts", "alerts", at(16, 13).isoformat())
    ]
    assert db.execute(RECEIPTS).fetchall()[0] == (1, 1, "owner", None, "new", 1)
    assert db.execute(RECEIPTS).fetchall()[1] == (1, 2, "cover", 1, "new", 1)


def test_c12_cover_enabled_again_reads_everything_held(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    first = raise_alert(kit, db, monitor, at(16, 9))
    change_account(kit, 2, disabled=True)
    refused_calls(kit, db, at(16, 13))
    second = raise_alert(kit, db, monitor, at(17, 9))
    assert db.execute(BY_ALERT, (second.id,)).fetchall() == [(1, "owner"), (2, "cover")]
    change_account(kit, 2, disabled=False)
    assert cover_list(kit, db, at(17, 13)) == (
        (second, cover_receipt(kit, 4, 2, 1)),
        (first, cover_receipt(kit, 2, 1, 1)),
    )
    assert db.execute(ACCESS).fetchall() == [
        (1, 2, "list_alerts", "alerts", at(17, 13).isoformat())
    ]
    seen = mark_seen(kit, db, 2, at(17, 13, 5))
    assert seen == cover_receipt(kit, 2, 1, 1, state="seen", rev=2, seen_at=at(17, 13, 5))
    assert db.execute(ACCESS).fetchall()[-1] == (
        1,
        2,
        "mark_seen",
        f"alert:{first.id}",
        at(17, 13, 5).isoformat(),
    )
    owner_rows = [row for row in db.execute(RECEIPTS).fetchall() if row[2] == "owner"]
    assert owner_rows == [(1, 1, "owner", None, "new", 1), (2, 1, "owner", None, "new", 1)]


def cover_reads(kit, db, actor, when):
    """The three cover reads as calls, the third with a stale and the second with a fresh rev."""
    return (
        lambda: kit.store.cover_inbox(db, actor=actor, now=when),
        lambda: kit.store.cover_mark_seen(db, 2, rev=1, actor=actor, now=when),
        lambda: kit.store.cover_mark_seen(db, 2, rev=7, actor=actor, now=when),
        lambda: kit.store.log_access(
            db, 1, actor=actor, action="view_thesis", subject="thesis", now=when
        ),
    )


def statements_run(kit, db, call):
    """Run `call` in a transaction opened first, tracing every statement, then roll back."""
    db.execute("BEGIN IMMEDIATE")
    seen = []
    db.set_trace_callback(seen.append)
    try:
        call()
    except kit.alerts.Missing:
        pass
    finally:
        db.set_trace_callback(None)
        db.rollback()
    return seen


def test_refused_cover_runs_no_statement_on_iq_db(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    raise_alert(kit, db, monitor, at(16, 9))
    when = at(16, 13)
    for ident, given in ((2, {"disabled": True}), (2, {"profile_type": "reader"})):
        change_account(kit, ident, **given)
        calls = cover_reads(kit, db, kit.people[ident], when)
        for call in calls:
            assert statements_run(kit, db, call) == []
        kit.people[ident] = kit.covers.Person(ident, "analyst", False)


def test_account_check_comes_before_the_revision(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    raise_alert(kit, db, monitor, at(16, 9))
    change_account(kit, 2, disabled=True)
    with pytest.raises(kit.alerts.Missing):
        mark_seen(kit, db, 2, at(16, 10), rev=7)
    change_account(kit, 2, disabled=False)
    with pytest.raises(kit.alerts.RevisionConflict) as conflict:
        mark_seen(kit, db, 2, at(16, 10), rev=7)
    assert (conflict.value.id, conflict.value.rev, conflict.value.state) == (2, 1, "new")


def test_malformed_actor_is_an_invalid_value(kit, recorded_db):
    db, _ = recorded_db
    monitor = add_monitor(kit, db)
    name_cover(kit, db)
    raise_alert(kit, db, monitor, at(16, 9))
    person = kit.covers.Person
    bad = (
        object(),
        person(2, "owner", False),
        person(True, "analyst", False),
        person(2, "analyst", 0),
    )
    before = snapshot(db)
    for actor in bad:
        calls = cover_reads(kit, db, actor, at(16, 10))
        for call in calls:
            with pytest.raises(InvalidValue) as refused, write(db):
                call()
            assert refused.value.field == "people"
    assert snapshot(db) == before
