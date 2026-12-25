"""Task 18 acceptance examples: stops by month, late charges and the budget state."""

import os
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from deploy_workflow.iq import chat
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import BudgetState, Refused, Sent, Spend, usage_of
from deploy_workflow.iq.store import Store

JAN = "2026-01"
FEB = "2026-02"
JANUARY = datetime(2026, 1, 20, 9, tzinfo=UTC)
JANUARY_END = datetime(2026, 1, 20, 10, tzinfo=UTC)
FEBRUARY = datetime(2026, 2, 3, tzinfo=UTC)
MODEL = "copilot-luna-xhigh"
OPUS = "copilot-opus-high"
ABOVE = "charge above its hold"
BUDGET = "monthly budget"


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


def _session(db, now=JANUARY):
    return chat.new_session(db, 1, MODEL, context_bytes=0, now=now).id


def _budget(spend, db, amount="100.00", now=JANUARY, model=MODEL):
    spend.set_budget(db, 1, Decimal(amount), model, actor_id=7, now=now)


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


def _usage(request_id, nano):
    return usage_of(
        {
            "apiCallId": request_id,
            "aiCreditsStatus": "complete",
            "copilotUsage": {"totalNanoAiu": nano},
            "finishReason": "stop",
        }
    )


def _send(spend, db, now):
    session = chat.session(db, _session(db, now))
    return spend.send(
        db,
        session,
        rev=session.rev,
        text="Example question",
        pins=(),
        private_pick=False,
        accept_private=False,
        seat_tokens=None,
        now=now,
    )


def _running(spend, db, now):
    sent = _send(spend, db, now)
    assert isinstance(sent, Sent)
    generation = chat.acquire_generation(db, sent.answer.id)
    assert generation == 1
    assert chat.begin_send(db, sent.answer.id, generation, 8, now=now)
    return sent.answer, generation


def _spent(spend, db, nano, now, prior=None):
    """A running hold charged `nano`, then ended; `prior` settled dollars first."""
    if prior is not None:
        _ended(db, _session(db, now), state="settled", settled=prior, now=now)
    answer, generation = _running(spend, db, now)
    usage = _usage(f"r-{now.isoformat()}", nano)
    assert spend.record_usage(db, answer.session_id, usage, generation=generation, now=now)
    spend.finish(db, answer.id, "complete", now=now)
    return answer


def _january_exhausted(spend, db):
    _budget(spend, db)
    _spent(spend, db, 1_600_000_000_000, JANUARY, prior="84.00")
    assert spend.month_total(db, 1, JAN) == Decimal("100.00")


def _february_exhausted(spend, db):
    _spent(spend, db, 1_600_000_000_000, FEBRUARY, prior="84.00")
    assert spend.month_total(db, 1, FEB) == Decimal("100.00")


def _stops(spend, db):
    return [(stop.cause, stop.month) for stop in spend.open_stops(db, 1)]


def _open(spend, db, cause, month=None):
    (stop,) = [s for s in spend.open_stops(db, 1) if (s.cause, s.month) == (cause, month)]
    return stop


def _clear(spend, db, stop, now=JANUARY_END):
    return spend.clear_stop(db, stop.id, actor_id=9, reason="Example reason", now=now)


def _charges(db):
    return [
        (request, hold, Decimal(usd), late, month)
        for request, hold, usd, late, month in db.execute(
            "SELECT request_id, hold_id, usd, late, month FROM charges ORDER BY rowid"
        )
    ]


def test_1a_18_late_charge(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        hold, generation = _settled(db, session)
        late = _usage("late", 200_000_000_000)
        result = spend.record_usage(db, session, late, generation=generation, now=FEBRUARY)
        assert result == "late"
        assert _charges(db)[1:] == [("late", hold, Decimal("2.00"), 1, FEB)]
        assert spend.cumulative(db, hold) == Decimal("17.00")
        assert _stops(spend, db) == [(ABOVE, None)]
        blocking = spend.blocking(db, 1, FEB)
        assert blocking is not None
        assert blocking.cause == ABOVE
        assert spend.month_total(db, 1, JAN) == Decimal("15.00")
        assert spend.month_total(db, 1, FEB) == Decimal("2.00")
        state = spend.state(db, 1, now=FEBRUARY)
        assert (state.state, state.cause, state.remedy) == ("Stopped", ABOVE, "clear")


def test_a_late_charge_is_not_counted_twice(store, spend):
    with store.write() as db:
        _budget(spend, db)
        session = _session(db)
        hold, generation = _settled(db, session)
        late = _usage("late", 200_000_000_000)
        now = datetime(2026, 1, 21, tzinfo=UTC)
        assert spend.record_usage(db, session, late, generation=generation, now=now) == "late"
        before = db.total_changes
        assert spend.record_usage(db, session, late, generation=generation, now=now) == "replay"
        assert db.total_changes == before
        assert len(_charges(db)) == 2
        assert spend.month_total(db, 1, JAN) == Decimal("17.00")
        assert spend.month_total(db, 1, FEB) == Decimal(0)
        assert spend.cumulative(db, hold) == Decimal("17.00")


def test_a_late_charge_can_take_the_month_over_budget(store, spend):
    with store.write() as db:
        _budget(spend, db)
        _budget(spend, db, "100.00", now=FEBRUARY)
        _ended(db, _session(db, FEBRUARY), state="settled", settled="99.75", now=FEBRUARY)
        session = _session(db)
        hold, generation = _settled(db, session)
        late = _usage("late", 50_000_000_000)
        assert spend.record_usage(db, session, late, generation=generation, now=FEBRUARY) == "late"
        assert spend.month_total(db, 1, FEB) == Decimal("100.25")
        assert spend.cumulative(db, hold) == Decimal("15.50")
        assert _stops(spend, db) == [(BUDGET, FEB)]


def test_consecutive_exhausted_months(store, spend):
    with store.write() as db:
        _january_exhausted(spend, db)
        assert _stops(spend, db) == [(BUDGET, JAN)]
        _february_exhausted(spend, db)
        assert _stops(spend, db) == [(BUDGET, JAN), (BUDGET, FEB)]
        refused = _send(spend, db, FEBRUARY)
        assert isinstance(refused, Refused)
        assert (refused.status, refused.cause) == (402, BUDGET)


def test_a_late_charge_exhausts_the_second_month(store, spend):
    with store.write() as db:
        _january_exhausted(spend, db)
        _ended(db, _session(db, FEBRUARY), state="settled", settled="99.75", now=FEBRUARY)
        session = _session(db)
        _, generation = _settled(db, session)
        assert _stops(spend, db) == [(BUDGET, JAN)]
        late = _usage("late", 50_000_000_000)
        assert spend.record_usage(db, session, late, generation=generation, now=FEBRUARY) == "late"
        assert spend.month_total(db, 1, FEB) == Decimal("100.25")
        assert _stops(spend, db) == [(BUDGET, JAN), (BUDGET, FEB)]


def test_raising_the_budget_does_not_clear_the_months_stop(store, spend):
    with store.write() as db:
        _january_exhausted(spend, db)
        _february_exhausted(spend, db)
        stop = _open(spend, db, BUDGET, FEB)
        _budget(spend, db, "200.00", now=FEBRUARY)
        assert spend.blocking(db, 1, FEB) == stop
        state = spend.state(db, 1, now=FEBRUARY)
        assert state == BudgetState(50, "Stopped", BUDGET, stop.opened_at, "clear")


def test_clearing_one_months_stop(store, spend):
    with store.write() as db:
        _january_exhausted(spend, db)
        _february_exhausted(spend, db)
        january = _open(spend, db, BUDGET, JAN)
        february = _open(spend, db, BUDGET, FEB)
        _budget(spend, db, "200.00", now=FEBRUARY)
        cleared = _clear(spend, db, january, JANUARY_END)
        assert (cleared.id, cleared.state, cleared.cleared_by) == (january.id, "cleared", 9)
        assert cleared.reason == "Example reason"
        assert spend.blocking(db, 1, JAN) is None
        assert spend.blocking(db, 1, FEB) == february
        refused = _send(spend, db, FEBRUARY)
        assert isinstance(refused, Refused)
        assert (refused.status, refused.cause) == (402, BUDGET)
        _clear(spend, db, february, FEBRUARY)
        assert spend.open_stops(db, 1) == ()
        assert isinstance(_send(spend, db, FEBRUARY), Sent)
        rows = db.execute(
            "SELECT id, state, cleared_by, cleared_at, reason FROM stops ORDER BY id"
        ).fetchall()
        assert [tuple(row) for row in rows] == [
            (january.id, "cleared", 9, JANUARY_END.isoformat(), "Example reason"),
            (february.id, "cleared", 9, FEBRUARY.isoformat(), "Example reason"),
        ]


def test_clearing_one_cause_leaves_the_other(store, spend):
    with store.write() as db:
        _budget(spend, db)
        _spent(spend, db, 1_750_000_000_000, JANUARY, prior="84.00")
        assert spend.month_total(db, 1, JAN) == Decimal("101.50")
        assert _stops(spend, db) == [(ABOVE, None), (BUDGET, JAN)]
        _clear(spend, db, _open(spend, db, ABOVE))
        blocking = spend.blocking(db, 1, JAN)
        assert blocking is not None
        assert blocking.cause == BUDGET
        refused = _send(spend, db, JANUARY_END)
        assert isinstance(refused, Refused)
        assert refused.cause == BUDGET
        _clear(spend, db, _open(spend, db, BUDGET, JAN))
        assert spend.open_stops(db, 1) == ()
        assert spend.blocking(db, 1, JAN) is None
        state = spend.state(db, 1, now=JANUARY_END)
        assert state == BudgetState(101, "Stopped", BUDGET, None, "raise")


def test_month_rollover(store, spend):
    with store.write() as db:
        _january_exhausted(spend, db)
        stop = _open(spend, db, BUDGET, JAN)
        assert spend.state(db, 1, now=FEBRUARY) == BudgetState(0, "OK", None, None, None)
        assert isinstance(_send(spend, db, FEBRUARY), Sent)
        assert spend.open_stops(db, 1) == (stop,)


def test_clear_stop_needs_a_reason_and_keeps_the_row(store, spend):
    with store.write() as db:
        _january_exhausted(spend, db)
        stop = _open(spend, db, BUDGET, JAN)
        for reason in ("", " ", "\t\n"):
            before = db.total_changes
            with pytest.raises(ValueError, match=r"."):
                spend.clear_stop(db, stop.id, actor_id=9, reason=reason, now=JANUARY_END)
            assert db.total_changes == before
        before = db.total_changes
        with pytest.raises(ValueError, match=r"."):
            spend.clear_stop(db, stop.id + 100, actor_id=9, reason="Example", now=JANUARY_END)
        assert db.total_changes == before
        assert spend.open_stops(db, 1) == (stop,)

        cleared = spend.clear_stop(db, stop.id, actor_id=9, reason="Example", now=JANUARY_END)
        assert (cleared.state, cleared.cleared_by, cleared.reason) == ("cleared", 9, "Example")
        assert (cleared.cause, cleared.month, cleared.opened_at) == (BUDGET, JAN, stop.opened_at)
        assert db.execute("SELECT count(*) FROM stops").fetchone()[0] == 1
        before = db.total_changes
        with pytest.raises(ValueError, match=r"."):
            spend.clear_stop(db, stop.id, actor_id=5, reason="Other", now=FEBRUARY)
        assert db.total_changes == before
        row = db.execute("SELECT cleared_by, reason, cleared_at FROM stops").fetchone()
        assert tuple(row) == (9, "Example", JANUARY_END.isoformat())


@pytest.mark.parametrize(
    ("settled", "expected"),
    [
        ("799.99", BudgetState(79, "OK", None, None, None)),
        ("800.00", BudgetState(80, "Warning", None, None, None)),
        ("984.00", BudgetState(98, "Warning", None, None, None)),
        ("984.01", BudgetState(98, "Stopped", BUDGET, None, "raise")),
    ],
)
def test_state_words(store, spend, settled, expected):
    with store.write() as db:
        _budget(spend, db, "1000.00")
        _ended(db, _session(db), state="settled", settled=settled)
        assert spend.state(db, 1, now=JANUARY_END) == expected
        assert spend.open_stops(db, 1) == ()


def test_state_words_with_an_open_stop(store, spend):
    with store.write() as db:
        _budget(spend, db, "1000.00")
        _spent(spend, db, 1_750_000_000_000, JANUARY)
        stop = _open(spend, db, ABOVE)
        assert stop.opened_at == "2026-01-20T09:00:00+00:00"
        state = spend.state(db, 1, now=JANUARY_END)
        since = "2026-01-20T09:00:00+00:00"
        assert state == BudgetState(1, "Stopped", ABOVE, since, "clear")


def test_the_state_uses_the_analysts_current_model(store):
    listed = Spend()
    with store.write() as db:
        _budget(listed, db, "200.00", model=MODEL)
        _ended(db, _session(db), state="settled", settled="30.00")
        assert listed.state(db, 1, now=JANUARY_END) == BudgetState(15, "OK", None, None, None)
        _budget(listed, db, "200.00", model=OPUS)
        assert listed.state(db, 1, now=JANUARY_END) == BudgetState(
            15, "Stopped", BUDGET, None, "raise"
        )
        assert listed.open_stops(db, 1) == ()
        assert db.execute("SELECT count(*) FROM stops").fetchone()[0] == 0


def test_highest_ratio(store, spend):
    with store.write() as db:
        assert spend.highest_ratio(db) is None
        _ended(db, _session(db), state="settled", settled="17.50")
        _ended(db, _session(db), state="settled", settled="0.75")
        assert spend.highest_ratio(db) == "1.10"


def test_highest_ratio_of_the_late_charge_hold(store, spend):
    with store.write() as db:
        session = _session(db)
        hold, generation = _settled(db, session)
        late = _usage("late", 200_000_000_000)
        assert spend.record_usage(db, session, late, generation=generation, now=FEBRUARY) == "late"
        assert spend.cumulative(db, hold) == Decimal("17.00")
        assert spend.highest_ratio(db) == "1.07"


def test_highest_ratio_counts_an_unknown_hold(store, spend):
    with store.write() as db:
        session = _session(db)
        hold, _ = _ended(db, session, state="unknown")
        db.execute(
            """INSERT INTO charges (session_id, hold_id, request_id, nano_aiu, usd,
                                   reported_at, late, month)
               VALUES (?, ?, 'unknown-charge', '2000000000000', '20.00', ?, 0, '2026-01')""",
            (session, hold, JANUARY.isoformat()),
        )
        assert spend.highest_ratio(db) == "1.25"


JAN_OPENED = "2026-01-20T09:00:00+00:00"


def test_the_state_with_both_causes_open_names_the_stop_and_its_time(store, spend):
    with store.write() as db:
        _budget(spend, db)
        _spent(spend, db, 1_750_000_000_000, JANUARY, prior="84.00")
        assert _stops(spend, db) == [(ABOVE, None), (BUDGET, JAN)]
        state = spend.state(db, 1, now=JANUARY_END)
        assert state == BudgetState(101, "Stopped", ABOVE, JAN_OPENED, "clear")


def test_the_state_with_no_budget_and_no_stop(store, spend):
    with store.write() as db:
        assert spend.open_stops(db, 1) == ()
        state = spend.state(db, 1, now=JANUARY)
        assert state == BudgetState(None, "Stopped", BUDGET, None, "raise")


def test_highest_ratio_ignores_held_holds(store, spend):
    with store.write() as db:
        _ended(db, _session(db), state="settled", settled="17.50")
        _ended(db, _session(db), state="settled", settled="0.75")
        session = _session(db)
        hold, _ = _ended(db, session, state="unknown")
        db.execute("UPDATE holds SET state = 'held' WHERE id = ?", (hold,))
        db.execute(
            """INSERT INTO charges (session_id, hold_id, request_id, nano_aiu, usd,
                                   reported_at, late, month)
               VALUES (?, ?, 'held-charge', '4000000000000', '40.00', ?, 0, '2026-01')""",
            (session, hold, JANUARY.isoformat()),
        )
        assert spend.highest_ratio(db) == "1.10"


def test_january_stays_stopped_after_february_opens_its_own_stop(store, spend):
    with store.write() as db:
        _january_exhausted(spend, db)
        _february_exhausted(spend, db)
        state = spend.state(db, 1, now=JANUARY_END)
        assert state == BudgetState(100, "Stopped", BUDGET, JAN_OPENED, "clear")


def test_the_state_uses_the_settings_in_force(store, spend):
    with store.write() as db:
        _budget(spend, db)
        _ended(db, _session(db), state="settled", settled="70.00")
        # Default hold: cap 8 * allowance 2 * price 1.00 = 16.00; 70.00 + 16.00 = 86.00 fits 100.00.
        assert spend.state(db, 1, now=JANUARY_END) == BudgetState(70, "OK", None, None, None)
        spend.set_settings(db, 16, 2, actor_id=7, now=JANUARY)
        # Cap 16 * allowance 2 * price 1.00 = 32.00; 70.00 + 32.00 = 102.00 exceeds 100.00.
        state = spend.state(db, 1, now=JANUARY_END)
        assert state == BudgetState(70, "Stopped", BUDGET, None, "raise")


def test_highest_ratio_of_exactly_two(store, spend):
    with store.write() as db:
        _ended(db, _session(db), state="settled", settled="32.00")
        assert spend.highest_ratio(db) == "2.00"


def test_clear_stop_messages(store, spend):
    with store.write() as db:
        _january_exhausted(spend, db)
        stop = _open(spend, db, BUDGET, JAN)
        with pytest.raises(ValueError, match=r"^A reason is required to clear a stop\.$"):
            spend.clear_stop(db, stop.id, actor_id=9, reason=" ", now=JANUARY_END)
        with pytest.raises(ValueError, match=r"^No open stop with that id\.$"):
            spend.clear_stop(db, stop.id + 100, actor_id=9, reason="Example", now=JANUARY_END)


def test_a_budget_for_a_model_no_longer_held_stays_stopped(store, spend):
    with store.write() as db:
        _ended(db, _session(db), state="settled", settled="30.00")
        db.execute(
            """INSERT INTO budgets (account_id, month, limit_usd, model, actor_id, at)
               VALUES (1, ?, '100.00', 'copilot-terra-high', 7, ?)""",
            (JAN, JANUARY.isoformat()),
        )
        assert spend.open_stops(db, 1) == ()
        state = spend.state(db, 1, now=JANUARY_END)
        assert state == BudgetState(30, "Stopped", BUDGET, None, "raise")


@pytest.mark.parametrize("reason", ["\x00", "\x00Example", "a\x00b"])
def test_a_reason_with_a_nul_is_refused_and_writes_nothing(store, spend, reason):
    with store.write() as db:
        _january_exhausted(spend, db)
        stop = _open(spend, db, BUDGET, JAN)
        before = db.total_changes
        with pytest.raises(ValueError, match=r"^The reason may not contain a NUL character\.$"):
            spend.clear_stop(db, stop.id, actor_id=9, reason=reason, now=JANUARY_END)
        assert db.total_changes == before
        assert spend.open_stops(db, 1) == (stop,)


@pytest.mark.parametrize(
    ("stop_id", "actor_id"), [(True, 9), ("1", 9), (None, 9), (1, "nobody"), (1, True)]
)
def test_clear_stop_refuses_wrong_argument_types(store, spend, stop_id, actor_id):
    with store.write() as db:
        _january_exhausted(spend, db)
        stop = _open(spend, db, BUDGET, JAN)
        before = db.total_changes
        with pytest.raises(TypeError, match=r"^The stop and actor ids must be integers\.$"):
            spend.clear_stop(db, stop_id, actor_id=actor_id, reason="Example", now=JANUARY_END)
        assert db.total_changes == before
        assert spend.open_stops(db, 1) == (stop,)
