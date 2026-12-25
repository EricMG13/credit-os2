"""Task 16 acceptance examples for recording IQ usage."""

import logging
import os
import sqlite3
from datetime import UTC, datetime
from decimal import Decimal, localcontext

import pytest

from deploy_workflow.iq import chat
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Spend, usage_of
from deploy_workflow.iq.store import Store

JAN = "2026-01"
FEB = "2026-02"
JANUARY = datetime(2026, 1, 20, tzinfo=UTC)
FEBRUARY = datetime(2026, 2, 3, tzinfo=UTC)
MODEL = "copilot-luna-xhigh"


@pytest.fixture
def store(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    Store(tmp_path)
    return ChatStore(tmp_path)


@pytest.fixture
def spend():
    return Spend(call=lambda model: Decimal("1.00"))


def _session(db):
    return chat.new_session(db, 1, MODEL, context_bytes=0, now=JANUARY).id


def _running(spend, db, session_id, *, begin=True):
    session = chat.session(db, session_id)
    sent = spend.send(
        db,
        session,
        rev=session.rev,
        text="Example question",
        pins=(),
        private_pick=False,
        accept_private=False,
        seat_tokens=None,
        now=JANUARY,
    )
    generation = chat.acquire_generation(db, sent.answer.id)
    assert generation is not None
    if begin:
        assert chat.begin_send(db, sent.answer.id, generation, 8, now=JANUARY)
    return sent.hold.id, generation


def _ended(db, session_id, *, state="unknown", settled=None, now=JANUARY):
    generation = chat.session(db, session_id).generation + 1
    at = now.isoformat()
    db.execute("UPDATE sessions SET generation = ? WHERE id = ?", (generation, session_id))
    message_state = {"unknown": "interrupted", "settled": "complete", "released": "stopped"}[state]
    (message_id,) = db.execute(
        """INSERT INTO messages (session_id, seq, role, kind, body, state, host_requests,
                                 generation, created_at)
           VALUES (?, ?, 'assistant', 'turn', '', ?, ?, ?, ?) RETURNING id""",
        (session_id, generation, message_state, int(state != "released"), generation, at),
    ).fetchone()
    (hold_id,) = db.execute(
        """INSERT INTO holds (account_id, message_id, month, model, cap, allowance,
                              context_tokens, usd, settled_usd, first_settled_at, state)
           VALUES (1, ?, ?, ?, 8, 2, 1050000, '16.00', ?, ?, ?) RETURNING id""",
        (message_id, at[:7], MODEL, settled, at if settled is not None else None, state),
    ).fetchone()
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, message_id))
    return hold_id, generation


def _settled(db, session_id):
    hold, generation = _ended(db, session_id, state="settled", settled="15.00")
    db.execute(
        """INSERT INTO charges (session_id, hold_id, request_id, nano_aiu, usd,
                               reported_at, late, month)
           VALUES (?, ?, 'settled-charge', '1500000000000', '15.00', ?, 0, '2026-01')""",
        (session_id, hold, datetime(2026, 1, 19, tzinfo=UTC).isoformat()),
    )
    return hold, generation


def _usage(request_id="r1", nano=100_000_000_000, *, status="complete"):
    return usage_of(
        {
            "apiCallId": request_id,
            "aiCreditsStatus": status,
            "copilotUsage": {"totalNanoAiu": nano},
            "finishReason": "stop",
            "inputTokens": 123,
            "outputTokens": 42,
        }
    )


def _post(spend, db, session_id, generation, usage, **options):
    if options.keys() - {"now"}:
        raise TypeError("unexpected post option")
    now = options.get("now", JANUARY)
    return spend.record_usage(db, session_id, usage, generation=generation, now=now)


def _budget(spend, db, amount="100.00"):
    spend.set_budget(db, 1, Decimal(amount), MODEL, actor_id=7, now=JANUARY)


def _charges(db):
    return [
        (request, hold, None if usd is None else Decimal(usd), late, month)
        for request, hold, usd, late, month in db.execute(
            "SELECT request_id, hold_id, usd, late, month FROM charges ORDER BY rowid"
        )
    ]


def _hold(db, hold_id):
    return tuple(
        db.execute(
            "SELECT state, settled_usd, first_settled_at FROM holds WHERE id = ?", (hold_id,)
        ).fetchone()
    )


def _counts(db, hold_id):
    return tuple(
        db.execute(
            "SELECT usage_events, unkeyed_usage, last_finish FROM messages WHERE hold_id = ?",
            (hold_id,),
        ).fetchone()
    )


def _stops(spend, db):
    return [(stop.cause, stop.month) for stop in spend.open_stops(db, 1)]


def _replay(spend, db, session_id, generation, usage, **options):
    if options.keys() - {"now"}:
        raise TypeError("unexpected replay option")
    now = options.get("now", JANUARY)
    before = db.total_changes
    assert _post(spend, db, session_id, generation, usage, now=now) == "replay"
    assert db.total_changes == before


def test_sixteen_unkeyed_events_count(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        hold, generation = _running(spend, db, session)
        for index in range(16):
            request_id = "" if index == 0 else None
            assert _post(spend, db, session, generation, _usage(request_id)) == "counted"
        assert _counts(db, hold) == (16, 16, "stop")
        assert _charges(db) == []
        assert spend.unattributed(db) == 0


def test_duplicates_count_once(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        hold, generation = _running(spend, db, session)
        assert _post(spend, db, session, generation, _usage()) == "charge"
        _replay(spend, db, session, generation, _usage())
        assert [(row[0], row[1]) for row in _charges(db)] == [("r1", hold)]
        assert _counts(db, hold) == (1, 0, "stop")


def test_an_incomplete_charge_counts(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        hold, generation = _running(spend, db, session)
        assert _post(spend, db, session, generation, _usage(status="partial")) == "charge"
        assert _charges(db) == [("r1", hold, None, 0, None)]
        assert _counts(db, hold) == (1, 0, "stop")


def test_a_count_above_64_bits_is_stored_as_text(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        _, generation = _running(spend, db, session)
        assert _post(spend, db, session, generation, _usage(nano=10**30)) == "charge"
        row = db.execute(
            "SELECT nano_aiu, typeof(nano_aiu), input_tokens, output_tokens, finish FROM charges"
        ).fetchone()
        assert tuple(row) == ("1000000000000000000000000000000", "text", 123, 42, "stop")


def test_two_interrupted_turns_and_a_replay_of_the_first(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        first, old = _ended(db, session)
        assert _post(spend, db, session, old, _usage("a1")) == "charge"
        second, _ = _ended(db, session)
        before = (_hold(db, first), _hold(db, second))
        _, current = _running(spend, db, session, begin=False)
        _replay(spend, db, session, old, _usage("a1"))
        assert _post(spend, db, session, old, _usage("a2")) == "unattributed"
        _replay(spend, db, session, current, _usage("a2"))
        assert [(row[0], row[1]) for row in _charges(db)] == [("a1", first), ("a2", None)]
        assert (_hold(db, first), _hold(db, second)) == before


def test_a_replay_after_a_new_send(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        first, old = _ended(db, session)
        assert _post(spend, db, session, old, _usage("a1")) == "charge"
        current, generation = _running(spend, db, session)
        _replay(spend, db, session, generation, _usage("a1"))
        assert _counts(db, current) == (0, 0, None)
        assert [(row[0], row[1]) for row in _charges(db)] == [("a1", first)]


def test_a_replay_after_settlement(store, spend):
    with store.write() as db:
        session = _session(db)
        hold, generation = _settled(db, session)
        usage = _usage("settled-charge", 1_500_000_000_000)
        _replay(spend, db, session, generation, usage, now=FEBRUARY)
        assert _hold(db, hold) == ("settled", "15.00", JANUARY.isoformat())
        assert len(_charges(db)) == 1


def test_a_charge_on_an_ended_unknown_hold_runs_the_checks(store, spend):
    with store.write() as db, localcontext() as context:
        context.prec = 1
        _budget(spend, db)
        session = _session(db)
        hold, generation = _ended(db, session)
        assert _post(spend, db, session, generation, _usage("a1", 1_500_000_000_000)) == "charge"
        usage = _usage("a2", 200_000_000_000)
        assert _post(spend, db, session, generation, usage) == "charge"
        assert spend.cumulative(db, hold) == Decimal("17.00")
        assert spend.month_total(db, 1, JAN) == Decimal("17.00")
        assert _stops(spend, db) == [("charge above its hold", None)]
        _replay(spend, db, session, generation, usage)


def test_an_unkeyed_event_on_an_ended_unknown_hold(store, spend):
    with store.write() as db:
        session = _session(db)
        hold, generation = _ended(db, session)
        assert _post(spend, db, session, generation, _usage(None)) == "charge"
        assert _hold(db, hold) == ("unknown", None, None)
        assert _charges(db) == []


def test_the_exception_ends_at_the_next_generation(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        hold, old = _ended(db, session)
        assert _post(spend, db, session, old, _usage("a1", 1_500_000_000_000)) == "charge"
        _running(spend, db, session, begin=False)
        usage = _usage("a2", 200_000_000_000)
        assert _post(spend, db, session, old, usage) == "unattributed"
        assert spend.cumulative(db, hold) == Decimal("15.00")
        assert _stops(spend, db) == []
        _replay(spend, db, session, old, usage)


def test_an_unreadable_charge_after_settlement_reopens_the_hold(store, spend):
    with store.write() as db:
        session = _session(db)
        hold, generation = _settled(db, session)
        usage = _usage(status="partial")
        assert _post(spend, db, session, generation, usage, now=FEBRUARY) == "reopened"
        assert _hold(db, hold) == ("unknown", None, JANUARY.isoformat())
        assert _charges(db)[-1] == ("r1", hold, None, 0, None)
        assert spend.month_total(db, 1, JAN) == Decimal("16.00")
        assert spend.month_total(db, 1, FEB) == Decimal(0)
        _replay(spend, db, session, generation, usage, now=FEBRUARY)


def _late_then_reopen(spend, db, session, now):
    hold, generation = _settled(db, session)
    late = _usage("late", 200_000_000_000)
    partial = _usage("partial", status="partial")
    assert _post(spend, db, session, generation, late, now=now) == "late"
    assert spend.cumulative(db, hold) == Decimal("17.00")
    assert _post(spend, db, session, generation, partial, now=now) == "reopened"
    _replay(spend, db, session, generation, late, now=now)
    _replay(spend, db, session, generation, partial, now=now)


def test_reopening_after_a_late_charge_counts_it_once(store, spend):
    with store.write() as db:
        _late_then_reopen(spend, db, _session(db), FEBRUARY)
        january = spend.month_total(db, 1, JAN)
        february = spend.month_total(db, 1, FEB)
        assert (january, february, january + february) == (
            Decimal("16.00"),
            Decimal("2.00"),
            Decimal("18.00"),
        )


def test_reopening_after_a_same_month_late_charge(store, spend):
    with store.write() as db:
        _late_then_reopen(spend, db, _session(db), datetime(2026, 1, 21, tzinfo=UTC))
        assert spend.month_total(db, 1, JAN) == Decimal("18.00")
        assert spend.month_total(db, 1, FEB) == Decimal(0)


def test_an_unkeyed_reopening_runs_the_checks(store, spend):
    with store.write() as db:
        _budget(spend, db)
        _ended(db, _session(db), state="settled", settled="84.00")
        session = _session(db)
        hold, generation = _settled(db, session)
        assert spend.month_total(db, 1, JAN) == Decimal("99.00")
        existing = _charges(db)
        assert _post(spend, db, session, generation, _usage(None), now=FEBRUARY) == "reopened"
        assert _charges(db) == existing
        assert _hold(db, hold) == ("unknown", None, JANUARY.isoformat())
        assert spend.month_total(db, 1, JAN) == Decimal("100.00")
        assert _stops(spend, db) == [("monthly budget", JAN)]
        _budget(spend, db, "200.00")
        (stop,) = spend.open_stops(db, 1)
        assert spend.blocking(db, 1, JAN) == stop


def test_an_ended_unkeyed_event_keeps_unkeyed_within_usage_events(store, spend):
    with store.write() as db:
        session = _session(db)
        hold, generation = _settled(db, session)
        assert _post(spend, db, session, generation, _usage(None), now=FEBRUARY) == "reopened"
        usage_events, unkeyed, _ = _counts(db, hold)
        assert (usage_events, unkeyed) == (1, 1)


def test_a_readable_charge_after_a_reopening_is_late_in_its_arrival_month(store, spend):
    with store.write() as db:
        _budget(spend, db)
        _ended(db, _session(db), state="settled", settled="99.00", now=FEBRUARY)
        session = _session(db)
        hold, generation = _settled(db, session)
        assert _post(spend, db, session, generation, _usage(None), now=FEBRUARY) == "reopened"
        assert spend.month_total(db, 1, JAN) == Decimal("16.00")
        assert spend.month_total(db, 1, FEB) == Decimal("99.00")
        usage = _usage()
        assert _post(spend, db, session, generation, usage, now=FEBRUARY) == "late"
        assert [row for row in _charges(db) if row[0] == "r1"] == [
            ("r1", hold, Decimal("1.00"), 1, FEB)
        ]
        assert spend.month_total(db, 1, FEB) == Decimal("100.00")
        assert _stops(spend, db) == [("monthly budget", FEB)]
        assert spend.month_total(db, 1, JAN) == Decimal("16.00")
        assert _hold(db, hold) == ("unknown", None, JANUARY.isoformat())
        _replay(spend, db, session, generation, usage, now=FEBRUARY)


def test_a_charge_inside_a_running_hold_opens_nothing(store, spend):
    with store.write() as db:
        _budget(spend, db)
        _ended(db, _session(db), state="settled", settled="84.00")
        session = _session(db)
        hold, generation = _running(spend, db, session)
        assert _post(spend, db, session, generation, _usage()) == "charge"
        assert spend.month_total(db, 1, JAN) == Decimal("100.00")
        assert _stops(spend, db) == []
        assert _post(spend, db, session, generation, _usage("r2", 1_650_000_000_000)) == "charge"
        assert spend.cumulative(db, hold) == Decimal("17.50")
        assert spend.month_total(db, 1, JAN) == Decimal("101.50")
        assert set(_stops(spend, db)) == {("monthly budget", JAN), ("charge above its hold", None)}


def test_a_charge_on_a_released_hold_makes_it_unknown(store, spend):
    with store.write() as db:
        session = _session(db)
        hold, generation = _ended(db, session, state="released")
        assert spend.month_total(db, 1, JAN) == Decimal(0)
        assert _post(spend, db, session, generation, _usage()) == "charge"
        assert _hold(db, hold) == ("unknown", None, None)
        assert spend.month_total(db, 1, JAN) == Decimal("16.00")


def test_an_unkeyed_event_on_a_released_hold_makes_it_unknown(store, spend):
    with store.write() as db:
        _budget(spend, db, "16.00")
        session = _session(db)
        hold, generation = _ended(db, session, state="released")
        assert _post(spend, db, session, generation, _usage(None)) == "charge"
        assert _hold(db, hold) == ("unknown", None, None)
        assert spend.month_total(db, 1, JAN) == Decimal("16.00")
        assert _stops(spend, db) == [("monthly budget", JAN)]
        assert _charges(db) == []


def test_an_unattributed_charge_is_in_no_month(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        _, generation = _running(spend, db, session, begin=False)
        assert _post(spend, db, session, generation, _usage()) == "unattributed"
        assert _charges(db) == [("r1", None, Decimal("1.00"), 0, None)]
        assert spend.month_total(db, 1, JAN) == Decimal("16.00")
        assert spend.unattributed(db) == 1
        assert _post(spend, db, session, generation, _usage(None)) == "unattributed"
    with store.read() as db:
        assert spend.unattributed(db) == 2
        assert len(_charges(db)) == 1


def test_a_second_stop_of_the_same_cause_and_month_is_not_opened(store, spend):
    with store.write() as db:
        _budget(spend, db, "16.00")
        session = _session(db)
        _, generation = _running(spend, db, session)
        assert _post(spend, db, session, generation, _usage("r1", 1_750_000_000_000)) == "charge"
        first = spend.open_stops(db, 1)
        assert {(stop.cause, stop.month) for stop in first} == {
            ("monthly budget", JAN),
            ("charge above its hold", None),
        }
        assert _post(spend, db, session, generation, _usage("r2")) == "charge"
        assert spend.open_stops(db, 1) == first
        assert len(_charges(db)) == 2


def test_usage_is_logged_as_a_category_only(store, spend, caplog):
    with store.write() as db, caplog.at_level(logging.DEBUG):
        session = _session(db)
        usage = _usage("request-text-must-not-be-logged", 8_765_432_100_000)
        assert _post(spend, db, session, 0, usage) == "unattributed"
        assert "unattributed" in caplog.text
        assert session in caplog.text
        for secret in ("request-text-must-not-be-logged", "87.654321", "8765432100000"):
            assert secret not in caplog.text


def test_a_failed_usage_write_rolls_back_even_when_the_caller_catches_it(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        hold, generation = _running(spend, db, session)
        db.execute(
            """CREATE TEMP TRIGGER refuse_test_stop BEFORE INSERT ON stops
               BEGIN SELECT RAISE(ABORT, 'test stop write failed'); END"""
        )
        with pytest.raises(sqlite3.IntegrityError, match="test stop write failed"):
            _post(spend, db, session, generation, _usage(nano=1_750_000_000_000))
        assert _counts(db, hold) == (0, 0, None)
        assert _charges(db) == []
        assert _stops(spend, db) == []
