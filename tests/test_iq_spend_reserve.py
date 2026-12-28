"""Task 14 acceptance examples for IQ turn reservations."""

import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from threading import Barrier

import pytest

from deploy_workflow.iq import chat
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.holds import ModelUnavailable
from deploy_workflow.iq.spend import LabelWouldRise, Refused, Sent, Spend
from deploy_workflow.iq.store import Store

JAN = "2026-01"
FEB = "2026-02"
NOW = datetime(2026, 1, 31, 23, 59, 59, tzinfo=UTC)
NEXT = datetime(2026, 2, 1, tzinfo=UTC)
LUNA = "copilot-luna-xhigh"
SOL = "copilot-sol-high"
OPUS = "copilot-opus-high"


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


def _budget(spend, db, account=1, limit="100.00"):
    spend.set_budget(db, account, Decimal(limit), LUNA, actor_id=7, now=NOW)


def _session(db, account=1, *, model=LUNA, context=0):
    return chat.new_session(db, account, model, context_bytes=context, now=NOW)


def _seed_spent(db, account, amount):
    earlier = _session(db, account)
    (answer_id,) = db.execute(
        """INSERT INTO messages (session_id, seq, role, kind, body, state, created_at)
           VALUES (?, 1, 'assistant', 'turn', '', 'complete', ?) RETURNING id""",
        (earlier.id, NOW.isoformat()),
    ).fetchone()
    (hold_id,) = db.execute(
        """INSERT INTO holds (account_id, message_id, month, model, cap, allowance,
                              context_tokens, usd, settled_usd, first_settled_at, state)
           VALUES (?, ?, '2026-01', ?, 8, 2, 1050000, '16.00', ?, ?, 'settled')
           RETURNING id""",
        (account, answer_id, LUNA, amount, NOW.isoformat()),
    ).fetchone()
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, answer_id))


def _seed_stop(db, cause, month):
    db.execute(
        """INSERT INTO stops (account_id, cause, month, opened_at, state)
           VALUES (1, ?, ?, ?, 'open')""",
        (cause, month, NOW.isoformat()),
    )


def _send(spend, db, session, **options):
    defaults = {
        "rev": session.rev,
        "text": "What is a covenant?",
        "pins": (),
        "private_pick": False,
        "accept_private": False,
        "seat_tokens": None,
        "now": NOW,
    }
    return spend.send(db, session, **(defaults | options))


def _assert_refused(db, session, result, status, cause):
    assert isinstance(result, Refused)
    assert (result.status, result.cause) == (status, cause)
    assert chat.transcript(db, session.id) == (result.analyst, result.answer)
    rows = (result.analyst, result.answer)
    assert [(row.role, row.state, row.cause, row.hold_id) for row in rows] == [
        ("analyst", "refused", cause, None),
        ("assistant", "refused", cause, None),
    ]
    current = chat.session(db, session.id)
    assert (current.rev, current.context_bytes, current.label) == (
        2,
        session.context_bytes,
        session.label,
    )
    (event,) = chat.events_after(db, session.id, 0).events
    assert (event.message_id, event.kind, json.loads(event.body)) == (
        result.answer.id,
        "state",
        {"state": "refused", "rev": 2, "cause": cause},
    )


def _held(db, account=1):
    return [
        tuple(row)
        for row in db.execute(
            "SELECT message_id, usd FROM holds WHERE account_id = ? AND state = 'held'",
            (account,),
        )
    ]


def test_1a_2_budget_100_spent_90_refuses(store, spend):
    with store.write() as db:
        _budget(spend, db)
        _seed_spent(db, 1, "90.00")
        session = _session(db)
        result = _send(spend, db, session, private_pick=True, accept_private=True)

    with store.read() as db:
        _assert_refused(db, session, result, 402, "monthly budget")
        assert _held(db) == []
        assert db.execute("SELECT COUNT(*) FROM holds").fetchone()[0] == 1
        assert tuple(db.execute("SELECT id FROM stops")) == ()


def test_refusal_check_accepts_equivalent_event_json(store, spend, monkeypatch):
    dumps = chat.json.dumps

    def with_spaces(value, *args, **kwargs):
        kwargs.pop("separators", None)
        return dumps(value, *args, **kwargs)

    monkeypatch.setattr(chat.json, "dumps", with_spaces)
    test_1a_2_budget_100_spent_90_refuses(store, spend)


def test_1a_3_two_tabs_one_hold(store, spend):
    def send(session, ready):
        ready.wait(timeout=5)
        with store.write() as db:
            return _send(spend, db, session)

    with ThreadPoolExecutor(max_workers=2) as pool:
        for account in range(1, 101):
            with store.write() as db:
                _budget(spend, db, account)
                _seed_spent(db, account, "70.00")
                sessions = [_session(db, account), _session(db, account)]
            ready = Barrier(2)
            futures = [pool.submit(send, session, ready) for session in sessions]
            results = [future.result(timeout=35) for future in futures]
            (sent,) = [result for result in results if isinstance(result, Sent)]
            ((refused_session, refused),) = [
                (session, result)
                for session, result in zip(sessions, results, strict=True)
                if isinstance(result, Refused)
            ]
            with store.read() as db:
                _assert_refused(db, refused_session, refused, 402, "monthly budget")
                assert sent.hold.usd == Decimal("16.00")
                assert _held(db, account) == [(sent.answer.id, "16.00")]
                assert spend.month_total(db, account, JAN) == Decimal("86.00")


@pytest.mark.parametrize(("spent", "fits"), [("84.00", True), ("84.01", False)])
def test_total_plus_hold_equal_to_the_budget_passes(store, spend, spent, fits):
    with store.write() as db, localcontext() as context:
        context.prec = 1
        _budget(spend, db)
        _seed_spent(db, 1, spent)
        session = _session(db)
        result = _send(spend, db, session)

    with store.read() as db:
        if fits:
            assert isinstance(result, Sent)
            assert result.hold.usd == Decimal("16.00")
            assert _held(db) == [(result.answer.id, "16.00")]
            assert spend.month_total(db, 1, JAN) == Decimal("100.00")
        else:
            _assert_refused(db, session, result, 402, "monthly budget")
            assert _held(db) == []
            assert spend.month_total(db, 1, JAN) == Decimal("84.01")
        assert tuple(db.execute("SELECT id FROM stops")) == ()


def test_large_exhausted_budget_still_refuses(store):
    spend = Spend()
    spent = "1" + "0" * 117 + ".00"
    with store.write() as db:
        _budget(spend, db, limit=spent)
        _seed_spent(db, 1, spent)
        assert spend.month_total(db, 1, JAN) == Decimal(spent)
        session = _session(db)
        result = _send(spend, db, session)
        _assert_refused(db, session, result, 402, "monthly budget")
        assert _held(db) == []


def test_no_budget_refuses(store, spend):
    with store.write() as db:
        _budget(spend, db, account=2)
        session = _session(db)
        result = _send(spend, db, session)
    with store.read() as db:
        _assert_refused(db, session, result, 402, "monthly budget")
        assert tuple(db.execute("SELECT id FROM holds")) == ()
        assert tuple(db.execute("SELECT id FROM stops")) == ()


def test_an_open_stop_refuses_with_its_cause(store, spend):
    with store.write() as db:
        _seed_stop(db, "charge above its hold", None)
        session = _session(db)
        result = _send(spend, db, session, now=NEXT)
    with store.read() as db:
        _assert_refused(db, session, result, 402, "charge above its hold")
        assert tuple(db.execute("SELECT id FROM holds")) == ()
        assert db.execute("SELECT COUNT(*) FROM stops").fetchone()[0] == 1


def test_a_budget_stop_blocks_only_its_month(store, spend):
    with store.write() as db:
        _budget(spend, db)
        _seed_stop(db, "monthly budget", JAN)
        session = _session(db)
        refused = _send(spend, db, session)

    with store.read() as db:
        _assert_refused(db, session, refused, 402, "monthly budget")
    with store.write() as db:
        sent = _send(spend, db, session, rev=2, now=NEXT)
    assert isinstance(sent, Sent)
    assert sent.hold.month == FEB
    with store.read() as db:
        assert chat.transcript(db, session.id) == (
            refused.analyst,
            refused.answer,
            sent.analyst,
            sent.answer,
        )
        rows = db.execute("SELECT month, state FROM stops")
        assert [tuple(row) for row in rows] == [(JAN, "open")]


def test_1a_12_holds_at_listed_prices(store):
    spend = Spend()
    with store.write() as db:
        _budget(spend, db, limit="1000.00")
        for model, expected in [(LUNA, "5.736"), (SOL, "114.72"), (OPUS, "175.36")]:
            session = _session(db, model=model)
            result = _send(spend, db, session)
            assert isinstance(result, Sent)
            assert result.hold.usd == Decimal(expected)
            assert result.hold.model == model
        unavailable = _session(db, model="copilot-terra-high")
        with pytest.raises(ModelUnavailable):
            _send(spend, db, unavailable)

    with store.read() as db:
        assert chat.session(db, unavailable.id) == unavailable
        assert chat.transcript(db, unavailable.id) == ()
        assert chat.events_after(db, unavailable.id, 0).events == ()
        rows = db.execute("SELECT model, usd, typeof(usd) FROM holds ORDER BY id")
        assert [(model, Decimal(usd), storage) for model, usd, storage in rows] == [
            (LUNA, Decimal("5.736"), "text"),
            (SOL, Decimal("114.72"), "text"),
            (OPUS, Decimal("175.36"), "text"),
        ]


def test_a_hold_records_what_it_was_made_with(store, spend):
    pin = chat.Pin("id:xp", "P2", "digest", "public")
    with store.write() as db:
        _budget(spend, db)
        session = _session(db, model=OPUS)
        result = _send(spend, db, session, seat_tokens=400_000, text="café", pins=(pin,))

    assert isinstance(result, Sent)
    assert (result.analyst.body, result.analyst.state, result.answer.state) == (
        "café",
        "complete",
        "saved",
    )
    assert (result.analyst.hold_id, result.answer.hold_id, result.answer.pins) == (
        None,
        result.hold.id,
        (pin,),
    )
    assert result.hold.account_id == 1
    assert result.hold.message_id == result.answer.id
    assert (result.hold.month, result.hold.model) == (JAN, OPUS)
    assert (result.hold.cap, result.hold.allowance, result.hold.context_tokens) == (8, 2, 400_000)
    assert (result.hold.state, result.hold.usd) == ("held", Decimal("16.00"))
    assert result.hold.settled_usd is None
    assert result.hold.first_settled_at is None
    assert result.hold.forced is False
    with store.read() as db:
        current = chat.session(db, session.id)
        assert (current.rev, current.context_bytes) == (2, 5)
        assert chat.transcript(db, session.id) == (result.analyst, result.answer)
        row = db.execute(
            """SELECT id, account_id, message_id, month, model, cap, allowance, context_tokens,
                      usd, settled_usd, first_settled_at, state, forced FROM holds"""
        ).fetchone()
        assert tuple(row) == (
            result.answer.hold_id,
            1,
            result.answer.id,
            JAN,
            OPUS,
            8,
            2,
            400_000,
            "16.00",
            None,
            None,
            "held",
            0,
        )
        (event,) = chat.events_after(db, session.id, 0).events
        assert (event.message_id, event.kind, json.loads(event.body)) == (
            result.answer.id,
            "state",
            {"state": "saved", "rev": 2},
        )


def test_a_settings_change_applies_to_the_next_reservation(store, spend):
    with store.write() as db:
        _budget(spend, db)
        first = _send(spend, db, _session(db))
    assert isinstance(first, Sent)
    with store.write() as db:
        spend.set_settings(db, 4, 3, actor_id=7, now=NOW)
        second = _send(spend, db, _session(db))
    assert isinstance(second, Sent)
    assert (first.hold.usd, first.hold.cap, first.hold.allowance) == (Decimal("16.00"), 8, 2)
    assert (second.hold.usd, second.hold.cap, second.hold.allowance) == (Decimal("12.00"), 4, 3)
    with store.read() as db:
        rows = db.execute("SELECT usd, cap, allowance FROM holds ORDER BY id")
        assert [tuple(row) for row in rows] == [("16.00", 8, 2), ("12.00", 4, 3)]


@pytest.mark.parametrize(("starting_bytes", "seat_tokens"), [(1_045_904, None), (395_904, 400_000)])
def test_a_chat_too_long_is_refused_413(store, spend, starting_bytes, seat_tokens):
    with store.write() as db:
        _seed_stop(db, "charge above its hold", None)
        session = _session(db, model=OPUS, context=starting_bytes)
        result = _send(spend, db, session, text="x", seat_tokens=seat_tokens)

    with store.read() as db:
        _assert_refused(db, session, result, 413, "too long for its model")
        assert tuple(db.execute("SELECT id FROM holds")) == ()


def test_the_seat_limit_boundary_sends_at_395_904(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db, model=OPUS, context=395_903)
        assert isinstance(_send(spend, db, session, text="x", seat_tokens=400_000), Sent)


def test_a_first_send_counts_the_starting_context(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db, model=OPUS, context=1_045_900)
        refused = _send(spend, db, session, text="abcde")
        _assert_refused(db, session, refused, 413, "too long for its model")
        assert _held(db) == []
        sent = _send(spend, db, session, rev=2, text="abcd")
    assert isinstance(sent, Sent)
    with store.read() as db:
        assert chat.session(db, session.id).context_bytes == 1_045_904
        assert _held(db) == [(sent.answer.id, "16.00")]


def test_a_private_pick_needs_the_accept(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        with pytest.raises(LabelWouldRise):
            _send(spend, db, session, private_pick=True)

    with store.read() as db:
        assert chat.session(db, session.id) == session
        assert session.label == "public"
        assert chat.transcript(db, session.id) == ()
        assert chat.events_after(db, session.id, 0).events == ()
        assert _held(db) == []
    with store.write() as db:
        result = _send(spend, db, session, private_pick=True, accept_private=True)
    assert isinstance(result, Sent)
    with store.read() as db:
        current = chat.session(db, session.id)
        assert (current.label, current.rev) == ("private", 2)


def test_a_private_pin_needs_the_accept_even_without_the_flag(store, spend):
    pin = chat.Pin("id:xp", "P2", "digest", "private")
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        with pytest.raises(LabelWouldRise):
            _send(spend, db, session, pins=(pin,))
        assert chat.transcript(db, session.id) == ()
        with pytest.raises(TypeError):
            _send(spend, db, session, private_pick=True, accept_private="false")
        with pytest.raises(TypeError):
            _send(spend, db, session, private_pick=1, accept_private=True)
        assert chat.session(db, session.id) == session
        assert session.label == "public"
        assert chat.transcript(db, session.id) == ()
        assert chat.events_after(db, session.id, 0).events == ()
        assert _held(db) == []

        result = _send(spend, db, session, pins=(pin,), accept_private=True)
        assert isinstance(result, Sent)
        assert result.answer.pins == (pin,)
        assert chat.session(db, session.id).label == "private"


def test_a_private_pick_refuses_before_pricing(store, spend):
    with store.write() as db:
        session = _session(db, model="copilot-terra-high")
        with pytest.raises(LabelWouldRise):
            _send(spend, db, session, private_pick=True)
        assert chat.transcript(db, session.id) == ()


def test_send_saves_message_and_hold_together(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        db.execute(
            """CREATE TRIGGER refuse_hold_link BEFORE UPDATE OF hold_id ON messages
               WHEN EXISTS (SELECT 1 FROM holds WHERE id = NEW.hold_id AND message_id = NEW.id)
               BEGIN SELECT RAISE(ABORT, 'hold link failed'); END"""
        )
        with pytest.raises(sqlite3.IntegrityError, match="hold link failed"):
            _send(spend, db, session, private_pick=True, accept_private=True)

    with store.read() as db:
        assert chat.session(db, session.id) == session
        assert chat.transcript(db, session.id) == ()
        assert chat.events_after(db, session.id, 0).events == ()
        assert tuple(db.execute("SELECT id FROM holds")) == ()


def test_send_reads_context_and_label_inside_the_write(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db, model=OPUS, context=1_045_899)
    with store.write() as db:
        chat.add_context(db, session.id, 5)
        chat.raise_label(db, session.id, now=NOW)
    with store.write() as db:
        result = _send(spend, db, session, text="x", private_pick=True)

    assert isinstance(result, Refused)
    assert (result.status, result.cause) == (413, "too long for its model")
    with store.read() as db:
        current = chat.session(db, session.id)
        assert (current.rev, current.context_bytes, current.label) == (2, 1_045_904, "private")
        assert _held(db) == []


@pytest.mark.parametrize(
    ("state", "rev", "error"),
    [("archived", 0, chat.RevConflict), ("archived", 1, chat.Closed), ("open", 2, chat.Running)],
)
def test_turn_checks_precede_label_and_pricing(store, spend, state, rev, error):
    with store.write() as db:
        session = _session(db, model="copilot-terra-high")
        if state == "archived":
            db.execute("UPDATE sessions SET state = 'archived' WHERE id = ?", (session.id,))
        else:
            chat.add_turn(db, session, text="Earlier turn", pins=(), raise_private=False, now=NOW)
        before = chat.transcript(db, session.id)
        events = chat.events_after(db, session.id, 0).events
        with pytest.raises(error):
            _send(spend, db, session, rev=rev, private_pick=True)
        assert chat.transcript(db, session.id) == before
        assert chat.events_after(db, session.id, 0).events == events
        assert _held(db) == []
