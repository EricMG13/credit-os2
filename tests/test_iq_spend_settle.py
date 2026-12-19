"""Task 17 acceptance examples for IQ settlement and Stop."""

import json
import os
import sqlite3
from datetime import UTC, datetime
from decimal import Decimal, localcontext

import pytest

from deploy_workflow.iq import chat
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Sent, Spend, usage_of
from deploy_workflow.iq.store import Store

START = datetime(2026, 1, 20, 9, tzinfo=UTC)
END = datetime(2026, 1, 20, 10, tzinfo=UTC)
LATER = datetime(2026, 2, 3, tzinfo=UTC)
MONTH = "2026-01"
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


def _reserve(db, spend, *, earlier=False, begin=True):
    spend.set_budget(db, 1, Decimal("100.00"), MODEL, actor_id=7, now=START)
    if earlier:
        previous = chat.new_session(db, 1, MODEL, context_bytes=0, now=START)
        (message_id,) = db.execute(
            """INSERT INTO messages (session_id, seq, role, kind, body, state, created_at)
               VALUES (?, 1, 'assistant', 'turn', '', 'complete', ?) RETURNING id""",
            (previous.id, START.isoformat()),
        ).fetchone()
        db.execute(
            """INSERT INTO holds (account_id, message_id, month, model, cap, allowance,
                                   context_tokens, usd, settled_usd, first_settled_at, state)
               VALUES (1, ?, '2026-01', ?, 8, 2, 1050000, '84.00', '84.00', ?, 'settled')""",
            (message_id, MODEL, START.isoformat()),
        )
    session = chat.new_session(db, 1, MODEL, context_bytes=0, now=START)
    sent = spend.send(
        db,
        session,
        rev=session.rev,
        text="Example question",
        pins=(),
        private_pick=False,
        accept_private=False,
        seat_tokens=None,
        now=START,
    )
    assert isinstance(sent, Sent)
    generation = chat.acquire_generation(db, sent.answer.id)
    assert generation == 1
    if begin:
        assert chat.begin_send(db, sent.answer.id, generation, 8, now=START)
    return sent.answer


def _charge(db, spend, answer, request, nano, **options):
    fields = {"finish": "stop", "status": "complete", "at": START} | options
    if fields.keys() - {"finish", "status", "at"}:
        raise TypeError("unexpected charge option")
    return spend.record_usage(
        db,
        answer.session_id,
        usage_of(
            {
                "apiCallId": request,
                "aiCreditsStatus": fields["status"],
                "finishReason": fields["finish"],
                "copilotUsage": {"totalNanoAiu": nano},
            }
        ),
        generation=1,
        now=fields["at"],
    )


def _finish(db, spend, answer, state="complete", **options):
    return spend.finish(db, answer.id, state, now=END, **options)


def _current(db, answer):
    return chat.transcript(db, answer.session_id)[-1]


def _states(db, answer):
    return [
        json.loads(event.body)["state"]
        for event in chat.events_after(db, answer.session_id, 0).events
        if event.kind == "state" and event.message_id == answer.id
    ]


def _stops(db, spend):
    return [(stop.cause, stop.month) for stop in spend.open_stops(db, 1)]


def _assert_unknown(hold):
    assert hold.state == "unknown"
    assert hold.settled_usd is None


def test_settles_at_the_exact_sum(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend)
        _charge(db, spend, answer, "r1", 40_000_000_000)
        _charge(db, spend, answer, "r2", 35_000_000_000)
        with localcontext() as context:
            context.prec = 1
            hold = _finish(db, spend, answer)
            total = spend.month_total(db, 1, MONTH)
        assert hold.state == "settled"
        assert hold.settled_usd == Decimal("0.75")
        assert total == Decimal("0.75")


def test_1a_5_charge_above_its_hold(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend)
        _charge(db, spend, answer, "r1", 1_750_000_000_000)
        hold = _finish(db, spend, answer)
        assert hold.usd == Decimal("16.00")
        assert hold.state == "settled"
        assert hold.settled_usd == Decimal("17.50")
        assert _stops(db, spend) == [("charge above its hold", None)]


@pytest.mark.parametrize(
    ("count", "amount", "stops"),
    [(16, "16.00", []), (17, "17.00", [("charge above its hold", None)])],
)
def test_1a_14_a_seventeenth_charge(store, spend, count, amount, stops):
    with store.write() as db:
        answer = _reserve(db, spend)
        for index in range(count):
            _charge(db, spend, answer, f"r{index}", 100_000_000_000)
        hold = _finish(db, spend, answer, "capped")
        assert hold.state == "settled"
        assert hold.settled_usd == Decimal(amount)
        assert _stops(db, spend) == stops
        blocking = spend.blocking(db, 1, MONTH)
        assert (blocking.cause if blocking else None) == (
            "charge above its hold" if count == 17 else None
        )


def test_1a_16_one_readable_one_incomplete(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend)
        _charge(db, spend, answer, "r1", 100_000_000_000, finish="tool_calls")
        assert chat.authorise(db, answer.id, 8) == 2
        _charge(db, spend, answer, "r2", 100_000_000_000, status="partial")
        _assert_unknown(_finish(db, spend, answer, "stopped"))
        assert _current(db, answer).state == "stopped"
        assert spend.month_total(db, 1, MONTH) == Decimal("16.00")
        assert spend.open_stops(db, 1) == ()


def test_usage_without_a_request_id_makes_the_hold_unknown(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend)
        _charge(db, spend, answer, "r1", 75_000_000_000)
        _charge(db, spend, answer, None, 25_000_000_000)
        _assert_unknown(_finish(db, spend, answer))
        assert spend.month_total(db, 1, MONTH) == Decimal("16.00")


@pytest.mark.parametrize("tool_finish", ["tool_calls", "tool_use"])
def test_both_tool_finish_reasons_leave_it_unknown(store, spend, tool_finish):
    with store.write() as db:
        answer = _reserve(db, spend)
        _charge(db, spend, answer, "r1", 100_000_000_000, finish=tool_finish)
        _assert_unknown(_finish(db, spend, answer))
        assert spend.month_total(db, 1, MONTH) == Decimal("16.00")


@pytest.mark.parametrize("missing", ["final", "middle"])
def test_a_missing_final_usage_hidden_by_a_retry(store, spend, missing):
    with store.write() as db:
        answer = _reserve(db, spend)
        _charge(db, spend, answer, "r1", 100_000_000_000)
        _charge(db, spend, answer, "r2", 100_000_000_000)
        assert chat.authorise(db, answer.id, 8) == 2
        if missing == "middle":
            assert chat.authorise(db, answer.id, 8) == 3
            _charge(db, spend, answer, "r3", 100_000_000_000)
        current = _current(db, answer)
        assert current.usage_events == current.host_requests
        assert current.host_requests == (2 if missing == "final" else 3)
        _assert_unknown(_finish(db, spend, answer))


@pytest.mark.parametrize("priced", [True, False])
def test_failed_after_a_send(store, spend, priced):
    with store.write() as db:
        answer = _reserve(db, spend)
        if priced:
            _charge(db, spend, answer, "r1", 75_000_000_000)
        hold = _finish(db, spend, answer, "failed", cause="RuntimeError")
        assert _current(db, answer).state == "failed"
        if priced:
            assert hold.state == "settled"
            assert hold.settled_usd == Decimal("0.75")
            assert spend.month_total(db, 1, MONTH) == Decimal("0.75")
        else:
            _assert_unknown(hold)
            assert spend.month_total(db, 1, MONTH) == Decimal("16.00")


def test_failed_before_a_send_is_released(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend, begin=False)
        hold = _finish(db, spend, answer, "failed", cause="not sent")
        assert hold.state == "released"
        assert _current(db, answer).state == "failed"
        assert spend.month_total(db, 1, MONTH) == Decimal(0)


def test_an_idle_message_with_incomplete_pricing(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend)
        _charge(db, spend, answer, "r1", 100_000_000_000, status="partial")
        hold = _finish(db, spend, answer)
        assert _current(db, answer).state == "complete"
        _assert_unknown(hold)
        assert hold.forced is False


@pytest.mark.parametrize(
    ("state", "force"),
    [("interrupted", True), ("capped", True), ("stopped", True), ("stopped", False)],
)
def test_a_forced_unknown_is_never_settled(store, spend, state, force):
    with store.write() as db:
        answer = _reserve(db, spend)
        _charge(db, spend, answer, "r1", 75_000_000_000)
        hold = _finish(db, spend, answer, state, forced_unknown=force)
        assert _current(db, answer).state == state
        assert hold.forced is force
        if force:
            _assert_unknown(hold)
            assert spend.month_total(db, 1, MONTH) == Decimal("16.00")
        else:
            assert hold.state == "settled"
            assert hold.settled_usd == Decimal("0.75")
            assert spend.month_total(db, 1, MONTH) == Decimal("0.75")


def test_forcing_releases_when_nothing_was_sent(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend, begin=False)
        hold = _finish(db, spend, answer, "stopped", forced_unknown=True)
        assert hold.state == "released"
        assert hold.forced is False
        assert spend.month_total(db, 1, MONTH) == Decimal(0)


def test_1a_17_a_replayed_event_adds_nothing(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend)
        assert _charge(db, spend, answer, "r1", 75_000_000_000) == "charge"
        assert _charge(db, spend, answer, "r1", 75_000_000_000) == "replay"
        assert db.execute("SELECT count(*) FROM charges").fetchone()[0] == 1
        hold = _finish(db, spend, answer)
        assert hold.state == "settled"
        assert hold.settled_usd == Decimal("0.75")
        before = db.total_changes
        assert spend.finish(db, answer.id, "complete", now=LATER) == hold
        assert db.total_changes == before
        assert _states(db, answer) == ["saved", "sending", "complete"]


@pytest.mark.parametrize(
    ("nano", "total", "stops"),
    [
        (1_600_000_000_000, "100.00", [("monthly budget", "2026-01")]),
        (1_599_000_000_000, "99.99", []),
    ],
)
def test_exact_exhaustion_opens_the_budget_stop(store, spend, nano, total, stops):
    with store.write() as db:
        answer = _reserve(db, spend, earlier=True)
        _charge(db, spend, answer, "r1", nano)
        assert spend.open_stops(db, 1) == ()
        spend.finish(db, answer.id, "complete", now=LATER)
        assert spend.month_total(db, 1, MONTH) == Decimal(total)
        assert _stops(db, spend) == stops
        assert spend.blocking(db, 1, "2026-02") is None


def test_both_causes_open_at_once(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend, earlier=True)
        _charge(db, spend, answer, "r1", 1_750_000_000_000)
        _finish(db, spend, answer)
        assert spend.month_total(db, 1, MONTH) == Decimal("101.50")
        assert _stops(db, spend) == [
            ("charge above its hold", None),
            ("monthly budget", "2026-01"),
        ]


def test_unknown_usage_alone_opens_no_stop(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend)
        _assert_unknown(_finish(db, spend, answer))
        assert spend.month_total(db, 1, MONTH) == Decimal("16.00")
        assert spend.open_stops(db, 1) == ()


def test_an_unknown_end_at_the_budget_opens_no_stop(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend, earlier=True)
        assert spend.month_total(db, 1, MONTH) == Decimal("100.00")
        hold = _finish(db, spend, answer, "interrupted", forced_unknown=True)
        _assert_unknown(hold)
        assert spend.month_total(db, 1, MONTH) == Decimal("100.00")
        assert spend.open_stops(db, 1) == ()


def test_a_partial_charge_then_a_complete_end_opens_no_stop(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend, earlier=True)
        _charge(db, spend, answer, "r1", 100_000_000_000, status="partial")
        _assert_unknown(_finish(db, spend, answer))
        assert spend.month_total(db, 1, MONTH) == Decimal("100.00")
        assert spend.open_stops(db, 1) == ()


def test_an_interrupted_end_without_forcing_is_still_forced_unknown(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend)
        _charge(db, spend, answer, "r1", 75_000_000_000)
        hold = _finish(db, spend, answer, "interrupted")
        _assert_unknown(hold)
        assert hold.forced is True
        assert spend.month_total(db, 1, MONTH) == Decimal("16.00")


def test_a_hold_with_a_recorded_charge_is_never_released(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend, begin=False)
        db.execute("UPDATE messages SET state = 'sending' WHERE id = ?", (answer.id,))
        assert _charge(db, spend, answer, "r1", 75_000_000_000) == "charge"
        hold = _finish(db, spend, answer)
        _assert_unknown(hold)
        assert spend.month_total(db, 1, MONTH) == Decimal("16.00")


@pytest.mark.parametrize("state", ["stopped", "interrupted"])
def test_forcing_a_hold_that_sent_nothing_but_has_a_charge_leaves_it_unknown(store, spend, state):
    with store.write() as db:
        answer = _reserve(db, spend, begin=False)
        db.execute("UPDATE messages SET state = 'sending' WHERE id = ?", (answer.id,))
        assert _charge(db, spend, answer, "r1", 75_000_000_000) == "charge"
        hold = _finish(db, spend, answer, state, forced_unknown=True)
        _assert_unknown(hold)
        assert hold.forced is False
        assert spend.month_total(db, 1, MONTH) == Decimal("16.00")
        assert spend.open_stops(db, 1) == ()


def test_unkeyed_usage_on_a_hold_that_sent_nothing_leaves_it_unknown(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend, begin=False)
        db.execute("UPDATE messages SET state = 'sending' WHERE id = ?", (answer.id,))
        assert _charge(db, spend, answer, None, 25_000_000_000) == "counted"
        hold = _finish(db, spend, answer)
        _assert_unknown(hold)
        assert spend.month_total(db, 1, MONTH) == Decimal("16.00")


def test_a_charge_on_a_recovered_unsent_message_is_never_released(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend, begin=False)
        chat.recover(db, now=END)
        assert _charge(db, spend, answer, "r1", 75_000_000_000) == "charge"
        hold = _finish(db, spend, answer, "failed", cause="not sent")
        _assert_unknown(hold)
        assert spend.month_total(db, 1, MONTH) == Decimal("16.00")


def test_stop_before_the_first_authorisation(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend, begin=False)
        before = db.total_changes
        stopped = spend.stop(db, answer.session_id, now=END)
        assert stopped is not None
        assert stopped.stop_requested and stopped.state == "saved"
        assert db.total_changes == before + 1
        assert db.execute("SELECT state FROM holds").fetchone()[0] == "held"
        assert _states(db, answer) == ["saved"]
        assert not chat.begin_send(db, answer.id, 1, 8, now=END)
        hold = _finish(db, spend, answer, "stopped")
        assert hold.state == "released"
        assert spend.month_total(db, 1, MONTH) == Decimal(0)
        assert _states(db, answer) == ["saved", "stopped"]


@pytest.mark.parametrize(
    ("begin", "force", "first_at"),
    [(True, False, END), (False, False, None), (True, True, None)],
)
def test_first_settled_at_is_set_once(store, spend, begin, force, first_at):
    with store.write() as db:
        answer = _reserve(db, spend, begin=begin)
        if begin:
            _charge(db, spend, answer, "r1", 75_000_000_000)
        hold = _finish(db, spend, answer, "stopped", forced_unknown=force)
        assert hold.first_settled_at == first_at
        if first_at is None:
            return

        assert _charge(db, spend, answer, "r2", None, at=LATER) == "reopened"
        reopened = spend.finish(db, answer.id, "stopped", now=LATER)
        _assert_unknown(reopened)
        assert reopened.first_settled_at == END


def test_stop_on_a_running_message_only_requests(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend)
        hold = tuple(db.execute("SELECT * FROM holds").fetchone())
        before = db.total_changes
        stopped = spend.stop(db, answer.session_id, now=END)
        assert stopped is not None
        assert stopped.stop_requested and stopped.state == "sending"
        assert db.total_changes == before + 1
        assert tuple(db.execute("SELECT * FROM holds").fetchone()) == hold
        assert _states(db, answer) == ["saved", "sending"]


def test_stop_with_nothing_running_is_none(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend, begin=False)
        _finish(db, spend, answer, "stopped")
        before = db.total_changes
        assert spend.stop(db, answer.session_id, now=END) is None
        assert db.total_changes == before


def _refuse_stop_insert(db):
    db.execute(
        """CREATE TEMP TRIGGER refuse_test_stop BEFORE INSERT ON stops
           BEGIN SELECT RAISE(ABORT, 'test stop write failed'); END"""
    )


def _hold_values(db, answer):
    return tuple(
        db.execute(
            "SELECT state, settled_usd, first_settled_at FROM holds WHERE id = ?",
            (answer.hold_id,),
        ).fetchone()
    )


def test_settlement_is_one_transaction(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend, earlier=True)

    with pytest.raises(sqlite3.IntegrityError, match="test stop write failed"), store.write() as db:
        _charge(db, spend, answer, "r1", 1_600_000_000_000)
        _refuse_stop_insert(db)
        _finish(db, spend, answer)

    with store.read() as db:
        assert _current(db, answer).state == "sending"
        assert _states(db, answer) == ["saved", "sending"]
        assert chat.session(db, answer.session_id).rev == 2
        assert _hold_values(db, answer) == ("held", None, None)
        assert db.execute("SELECT count(*) FROM charges").fetchone()[0] == 0
        assert spend.open_stops(db, 1) == ()


def test_a_caught_settlement_failure_leaves_the_previous_charge(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend, earlier=True)
        _charge(db, spend, answer, "r1", 1_600_000_000_000)

    with store.write() as db:
        _refuse_stop_insert(db)
        with pytest.raises(sqlite3.IntegrityError, match="test stop write failed"):
            _finish(db, spend, answer)

    with store.read() as db:
        assert _states(db, answer) == ["saved", "sending"]
        assert spend.cumulative(db, answer.hold_id) == Decimal("16.00")
        assert _hold_values(db, answer) == ("held", None, None)
        assert spend.open_stops(db, 1) == ()


@pytest.mark.parametrize("begin", [True, False])
def test_finish_handles_an_already_recovered_message(store, spend, begin):
    with store.write() as db:
        answer = _reserve(db, spend, begin=begin)
        if begin:
            _charge(db, spend, answer, "r1", 75_000_000_000)
        chat.recover(db, now=END)
        recovered = _current(db, answer)
        before = _states(db, answer)
        hold = _finish(
            db, spend, answer, recovered.state, cause=recovered.cause, forced_unknown=begin
        )
        assert _states(db, answer) == before
        assert _current(db, answer) == recovered
        if begin:
            _assert_unknown(hold)
            assert hold.forced is True
            assert spend.month_total(db, 1, MONTH) == Decimal("16.00")
        else:
            assert hold.state == "released"
            assert spend.month_total(db, 1, MONTH) == Decimal(0)
