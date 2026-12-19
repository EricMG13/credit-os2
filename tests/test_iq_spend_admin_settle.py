"""Task 19 acceptance examples: Admin settlement and the Admin floor in the totals."""

import dataclasses
import os
import time
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from deploy_workflow.iq import chat
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Refused, Sent, Spend, UnknownHold, usage_of
from deploy_workflow.iq.store import Store

JAN = "2026-01"
FEB = "2026-02"
START = datetime(2026, 1, 5, 9, tzinfo=UTC)
END = datetime(2026, 1, 5, 10, tzinfo=UTC)
JAN10 = datetime(2026, 1, 10, 12, tzinfo=UTC)
JAN15 = datetime(2026, 1, 15, 12, tzinfo=UTC)
JAN16 = datetime(2026, 1, 16, 12, tzinfo=UTC)
JAN20 = datetime(2026, 1, 20, 9, tzinfo=UTC)
JAN25 = datetime(2026, 1, 25, 12, tzinfo=UTC)
FEB3 = datetime(2026, 2, 3, tzinfo=UTC)
FEB5 = datetime(2026, 2, 5, tzinfo=UTC)
MODEL = "copilot-luna-xhigh"
ABOVE = "charge above its hold"
BUDGET = "monthly budget"
REASON = "Example reason"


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


def _reserve(db, spend, *, prior=False, budget="100.00", begin=True):
    spend.set_budget(db, 1, Decimal(budget), MODEL, actor_id=7, now=START)
    if prior:
        _ended(
            db, chat.new_session(db, 1, MODEL, context_bytes=0, now=START).id, "settled", "84.00"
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


def _ended(db, session_id, state, settled=None, **options):
    """A typed ended hold of 16.00; `settled` is its settled dollars."""
    if options.keys() - {"account", "now"}:
        raise TypeError("unexpected hold option")
    account = options.get("account", 1)
    now = options.get("now", START)
    generation = chat.session(db, session_id).generation + 1
    at = now.isoformat()
    db.execute("UPDATE sessions SET generation = ? WHERE id = ?", (generation, session_id))
    message_state = {"unknown": "interrupted", "settled": "complete"}[state]
    (message_id,) = db.execute(
        """INSERT INTO messages (session_id, seq, role, kind, body, state, host_requests,
                                 generation, created_at)
           VALUES (?, ?, 'assistant', 'turn', '', ?, 1, ?, ?) RETURNING id""",
        (session_id, generation, message_state, generation, at),
    ).fetchone()
    (hold_id,) = db.execute(
        """INSERT INTO holds (account_id, message_id, month, model, cap, allowance,
                              context_tokens, usd, settled_usd, first_settled_at, state)
           VALUES (?, ?, ?, ?, 8, 2, 1050000, '16.00', ?, ?, ?) RETURNING id""",
        (account, message_id, at[:7], MODEL, settled, at if settled is not None else None, state),
    ).fetchone()
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, message_id))
    return hold_id, generation


def _typed_charge(db, session_id, hold, request, usd):
    db.execute(
        """INSERT INTO charges (session_id, hold_id, request_id, nano_aiu, usd,
                               reported_at, late, month)
           VALUES (?, ?, ?, '1', ?, ?, 0, '2026-01')""",
        (session_id, hold, request, usd, START.isoformat()),
    )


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


def _unknown_1a_16(db, spend, **options):
    """The 1a-16 hold: 16.00, one readable charge of 1.00, one marked not complete."""
    answer = _reserve(db, spend, **options)
    _charge(db, spend, answer, "r1", 100_000_000_000, finish="tool_calls")
    assert chat.authorise(db, answer.id, 8) == 2
    _charge(db, spend, answer, "r2", 100_000_000_000, status="partial")
    hold = spend.finish(db, answer.id, "stopped", now=END)
    assert (hold.state, hold.settled_usd) == ("unknown", None)
    return answer, hold.id


def _settle(spend, db, hold_id, percent, now=JAN10):
    return spend.admin_settle(db, hold_id, Decimal(percent), actor_id=9, reason=REASON, now=now)


def _reopen(db, spend, answer, at, request="reopen"):
    assert _charge(db, spend, answer, request, 100_000_000_000, status="partial", at=at) == (
        "reopened"
    )


def _stops(spend, db):
    return [(stop.cause, stop.month) for stop in spend.open_stops(db, 1)]


def _stop_rows(db):
    return [tuple(row) for row in db.execute("SELECT cause, state FROM stops ORDER BY id")]


def _admin_rows(db):
    return [
        (row[0], row[1], Decimal(row[2]))
        for row in db.execute("SELECT hold_id, percent, usd FROM admin_settlements ORDER BY rowid")
    ]


def _hold_row(db, hold_id):
    row = db.execute(
        "SELECT state, settled_usd, first_settled_at FROM holds WHERE id = ?", (hold_id,)
    ).fetchone()
    return tuple(row)


def _unknown_ids(spend, db):
    return [unknown.hold_id for unknown in spend.unknown_holds(db)]


def _refused_send(spend, db, now):
    session = chat.new_session(db, 1, MODEL, context_bytes=0, now=now)
    refused = spend.send(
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
    assert isinstance(refused, Refused)
    return refused


def test_unknown_holds_show_a_percent_and_no_amount(store, spend):
    with store.write() as db:
        _, hold_id = _unknown_1a_16(db, spend)
        (unknown,) = spend.unknown_holds(db)
        assert isinstance(unknown, UnknownHold)
        assert [field.name for field in dataclasses.fields(unknown)] == [
            "hold_id",
            "account_id",
            "at",
            "seen_percent",
        ]
        assert (unknown.hold_id, unknown.account_id) == (hold_id, 1)
        assert unknown.seen_percent == "6.25"
        assert all(isinstance(value, int | str) for value in dataclasses.astuple(unknown))
        with pytest.raises(dataclasses.FrozenInstanceError):
            unknown.seen_percent = "7.00"


def test_1a_16_admin_settles_with_a_reason(store, spend):
    with store.write() as db:
        _, hold_id = _unknown_1a_16(db, spend)
        for reason in ("", "   "):
            with pytest.raises(ValueError, match="reason"):
                spend.admin_settle(db, hold_id, Decimal(10), actor_id=9, reason=reason, now=JAN10)
        with pytest.raises(ValueError, match="charges seen"):
            _settle(spend, db, hold_id, "6.24")
        assert _admin_rows(db) == []
        assert _hold_row(db, hold_id)[0] == "unknown"

        hold = _settle(spend, db, hold_id, "10")
        assert (hold.state, hold.settled_usd) == ("settled", Decimal("1.60"))
        assert spend.month_total(db, 1, JAN) == Decimal("1.60")
        row = db.execute(
            "SELECT hold_id, percent, usd, actor_id, reason, at FROM admin_settlements"
        ).fetchall()
        assert [tuple(r) for r in row] == [(hold_id, "10", row[0][2], 9, REASON, JAN10.isoformat())]
        assert Decimal(row[0][2]) == Decimal("1.60")
        assert _unknown_ids(spend, db) == []


@pytest.mark.parametrize("percent", ["0", "-10", "6.255", "NaN", "Infinity"])
def test_a_bad_percent_writes_nothing(store, spend, percent):
    with store.write() as db:
        _, hold_id = _unknown_1a_16(db, spend)
        with pytest.raises(ValueError, match="percent"):
            _settle(spend, db, hold_id, percent)
        assert _admin_rows(db) == []
        assert _hold_row(db, hold_id) == ("unknown", None, None)


def test_a_settlement_checks_the_month_afresh(store, spend):
    with store.write() as db:
        _, hold_id = _unknown_1a_16(db, spend, prior=True)
        assert spend.month_total(db, 1, JAN) == Decimal("100.00")
        assert _stops(spend, db) == []
        _settle(spend, db, hold_id, "100")
        assert spend.month_total(db, 1, JAN) == Decimal("100.00")
        assert _stops(spend, db) == [(BUDGET, JAN)]


def test_admin_settle_takes_unknown_holds_only(store, spend):
    with store.write() as db:
        held = _reserve(db, spend)
        settled = _reserve(db, spend)
        _charge(db, spend, settled, "s1", 100_000_000_000)
        settled_hold = spend.finish(db, settled.id, "complete", now=END)
        assert settled_hold.state == "settled"
        released = _reserve(db, spend, begin=False)
        released_hold = spend.finish(db, released.id, "stopped", now=END)
        assert released_hold.state == "released"
        before = [
            _hold_row(db, hold_id) for hold_id in (held.hold_id, settled_hold.id, released_hold.id)
        ]
        for hold_id in (held.hold_id, settled_hold.id, released_hold.id):
            with pytest.raises(ValueError, match="unknown"):
                _settle(spend, db, hold_id, "100")
        assert _admin_rows(db) == []
        assert before == [
            _hold_row(db, hold_id) for hold_id in (held.hold_id, settled_hold.id, released_hold.id)
        ]
        with pytest.raises(chat.Missing):
            _settle(spend, db, 9999, "100")


def test_a_forced_unknown_hold_can_be_settled(store, spend):
    with store.write() as db:
        answer = _reserve(db, spend)
        _charge(db, spend, answer, "r1", 75_000_000_000)
        forced = spend.finish(db, answer.id, "interrupted", forced_unknown=True, now=END)
        assert (forced.state, forced.forced) == ("unknown", True)
        assert spend.month_total(db, 1, JAN) == Decimal("16.00")
        assert _unknown_ids(spend, db) == [forced.id]
        hold = _settle(spend, db, forced.id, "10")
        assert (hold.state, hold.settled_usd) == ("settled", Decimal("1.60"))
        assert spend.month_total(db, 1, JAN) == Decimal("1.60")


def test_a_settlement_above_the_hold_opens_the_stop(store, spend):
    with store.write() as db:
        _, hold_id = _unknown_1a_16(db, spend)
        hold = _settle(spend, db, hold_id, "110")
        assert hold.settled_usd == Decimal("17.60")
        assert _stops(spend, db) == [(ABOVE, None)]
        blocking = spend.blocking(db, 1, JAN)
        assert blocking is not None
        assert blocking.cause == ABOVE


def test_a_late_charge_on_an_admin_settled_hold(store, spend):
    with store.write() as db:
        answer, hold_id = _unknown_1a_16(db, spend)
        _settle(spend, db, hold_id, "10")
        assert _charge(db, spend, answer, "late", 200_000_000_000, at=FEB3) == "late"
        assert spend.month_total(db, 1, JAN) == Decimal("1.60")
        assert spend.month_total(db, 1, FEB) == Decimal("2.00")
        assert spend.cumulative(db, hold_id) == Decimal("3.60")


def test_a_reopened_hold_is_settled_again(store, spend):
    with store.write() as db:
        answer, hold_id = _unknown_1a_16(db, spend)
        _settle(spend, db, hold_id, "10")
        _reopen(db, spend, answer, FEB3)
        assert _unknown_ids(spend, db) == [hold_id]
        hold = _settle(spend, db, hold_id, "20", now=FEB5)
        assert hold.settled_usd == Decimal("3.20")
        assert _admin_rows(db) == [
            (hold_id, "10", Decimal("1.60")),
            (hold_id, "20", Decimal("3.20")),
        ]
        assert _unknown_ids(spend, db) == []


def test_a_second_settlement_after_a_late_charge_and_a_reopening(store, spend):
    with store.write() as db:
        answer, hold_id = _unknown_1a_16(db, spend)
        _settle(spend, db, hold_id, "10")
        assert _charge(db, spend, answer, "late", 200_000_000_000, at=FEB3) == "late"
        _reopen(db, spend, answer, FEB5)
        (unknown,) = spend.unknown_holds(db)
        assert unknown.seen_percent == "6.25"
        with pytest.raises(ValueError, match="charges seen"):
            _settle(spend, db, hold_id, "6.24", now=FEB5)
        _settle(spend, db, hold_id, "20", now=FEB5)
        assert spend.month_total(db, 1, JAN) == Decimal("3.20")
        assert spend.month_total(db, 1, FEB) == Decimal("2.00")
        assert spend.cumulative(db, hold_id) == Decimal("5.20")


def test_a_posting_after_a_reopening_leaves_the_floor_and_survives_a_second_settlement(
    store, spend
):
    with store.write() as db:
        spend.set_budget(db, 1, Decimal("100.00"), MODEL, actor_id=7, now=START)
        spend.set_budget(db, 1, Decimal("100.00"), MODEL, actor_id=7, now=FEB3)
        _ended(
            db,
            chat.new_session(db, 1, MODEL, context_bytes=0, now=START).id,
            "settled",
            "99.00",
            now=FEB3,
        )
        session = chat.new_session(db, 1, MODEL, context_bytes=0, now=START).id
        hold_id, generation = _ended(db, session, "settled", "15.00", now=JAN20)
        _typed_charge(db, session, hold_id, "settled-charge", "15.00")
        reopen = usage_of(
            {
                "aiCreditsStatus": "complete",
                "copilotUsage": {"totalNanoAiu": 1},
                "finishReason": "stop",
            }
        )
        assert (
            spend.record_usage(db, session, reopen, generation=generation, now=FEB3) == "reopened"
        )
        late = usage_of(
            {
                "apiCallId": "late",
                "aiCreditsStatus": "complete",
                "copilotUsage": {"totalNanoAiu": 100_000_000_000},
                "finishReason": "stop",
            }
        )
        assert spend.record_usage(db, session, late, generation=generation, now=FEB3) == "late"
        assert spend.month_total(db, 1, FEB) == Decimal("100.00")
        assert _stops(spend, db) == [(BUDGET, FEB)]
        (unknown,) = spend.unknown_holds(db)
        assert unknown.seen_percent == "93.75"
        with pytest.raises(ValueError, match="charges seen"):
            _settle(spend, db, hold_id, "93.74", now=FEB5)
        hold = _settle(spend, db, hold_id, "93.75", now=FEB5)
        assert hold.settled_usd == Decimal("15.00")
        assert hold.first_settled_at == JAN20
        assert spend.month_total(db, 1, JAN) == Decimal("15.00")
        assert spend.month_total(db, 1, FEB) == Decimal("100.00")
        assert _stops(spend, db) == [(BUDGET, FEB)]
        assert spend.cumulative(db, hold_id) == Decimal("16.00")


def test_a_reopened_hold_keeps_the_admin_figure_above_the_hold(store, spend):
    with store.write() as db:
        answer, hold_id = _unknown_1a_16(db, spend)
        _settle(spend, db, hold_id, "110")
        assert spend.month_total(db, 1, JAN) == Decimal("17.60")
        assert _stops(spend, db) == [(ABOVE, None)]
        _reopen(db, spend, answer, FEB3)
        assert _hold_row(db, hold_id)[0] == "unknown"
        assert spend.month_total(db, 1, JAN) == Decimal("17.60")
        assert spend.month_total(db, 1, FEB) == Decimal(0)
        (unknown,) = spend.unknown_holds(db)
        assert unknown.seen_percent == "6.25"
        assert spend.cumulative(db, hold_id) == Decimal("17.60")
        assert spend.highest_ratio(db) == "1.10"
        assert _stops(spend, db) == [(ABOVE, None)]
        assert _stop_rows(db) == [(ABOVE, "open")]


def test_a_reopened_hold_counts_the_hold_above_a_lower_admin_figure(store, spend):
    with store.write() as db:
        answer, hold_id = _unknown_1a_16(db, spend)
        _settle(spend, db, hold_id, "10")
        assert spend.month_total(db, 1, JAN) == Decimal("1.60")
        _reopen(db, spend, answer, FEB3)
        assert spend.month_total(db, 1, JAN) == Decimal("16.00")
        assert spend.cumulative(db, hold_id) == Decimal("1.60")


def test_the_largest_admin_settlement_governs(store, spend):
    with store.write() as db:
        answer, hold_id = _unknown_1a_16(db, spend)
        _settle(spend, db, hold_id, "110", now=JAN10)
        assert spend.month_total(db, 1, JAN) == Decimal("17.60")
        _reopen(db, spend, answer, JAN15, "reopen-1")
        assert spend.month_total(db, 1, JAN) == Decimal("17.60")
        _settle(spend, db, hold_id, "20", now=JAN20)
        # D1558: the 20% settlement (3.20) is below the earlier 17.60, which stays the figure.
        assert spend.month_total(db, 1, JAN) == Decimal("17.60")
        assert _admin_rows(db) == [
            (hold_id, "110", Decimal("17.60")),
            (hold_id, "20", Decimal("3.20")),
        ]
        assert spend.cumulative(db, hold_id) == Decimal("17.60")
        _reopen(db, spend, answer, JAN25, "reopen-2")
        assert spend.month_total(db, 1, JAN) == Decimal("17.60")

        # The later row carries the earlier `at` after a clock step; the largest figure governs.
        session = chat.new_session(db, 2, MODEL, context_bytes=0, now=START).id
        stepped, _ = _ended(db, session, "unknown", account=2)
        db.execute(
            "UPDATE holds SET first_settled_at = ? WHERE id = ?", (JAN20.isoformat(), stepped)
        )
        _typed_charge(db, session, stepped, "stepped-charge", "1.00")
        for percent, usd, at in (("20", "3.20", JAN20), ("110", "17.60", JAN10)):
            db.execute(
                """INSERT INTO admin_settlements (hold_id, percent, usd, actor_id, reason, at)
                   VALUES (?, ?, ?, 9, ?, ?)""",
                (stepped, percent, usd, REASON, at.isoformat()),
            )
        assert spend.month_total(db, 2, JAN) == Decimal("17.60")
        assert spend.cumulative(db, stepped) == Decimal("17.60")


def test_a_reopened_admin_figure_keeps_the_month_over_budget(store, spend):
    with store.write() as db:
        answer, hold_id = _unknown_1a_16(db, spend, prior=True)
        _settle(spend, db, hold_id, "110", now=JAN10)
        assert spend.month_total(db, 1, JAN) == Decimal("101.60")
        assert sorted(_stops(spend, db), key=str) == [(ABOVE, None), (BUDGET, JAN)]
        _reopen(db, spend, answer, JAN15)
        assert spend.month_total(db, 1, JAN) == Decimal("101.60")
        state = spend.state(db, 1, now=JAN15)
        assert (state.percent, state.state, state.cause) == (101, "Stopped", ABOVE)
        assert sorted(_stops(spend, db), key=str) == [(ABOVE, None), (BUDGET, JAN)]
        assert len(_stop_rows(db)) == 2
        refused = _refused_send(spend, db, JAN16)
        assert (refused.status, refused.cause) == (402, ABOVE)


def test_a_cleared_overrun_stop_reopens_with_the_admin_figure(store, spend):
    with store.write() as db:
        answer, hold_id = _unknown_1a_16(db, spend)
        _settle(spend, db, hold_id, "110", now=JAN10)
        assert spend.month_total(db, 1, JAN) == Decimal("17.60")
        (stop,) = spend.open_stops(db, 1)
        spend.clear_stop(db, stop.id, actor_id=9, reason=REASON, now=JAN10)
        assert spend.open_stops(db, 1) == ()
        _reopen(db, spend, answer, JAN15)
        assert spend.cumulative(db, hold_id) == Decimal("17.60")
        assert _stop_rows(db) == [(ABOVE, "cleared"), (ABOVE, "open")]
        refused = _refused_send(spend, db, JAN16)
        assert (refused.status, refused.cause) == (402, ABOVE)


def test_a_late_posting_and_a_reopening_keep_the_admin_figure_in_the_ratio(store, spend):
    with store.write() as db:
        answer, hold_id = _unknown_1a_16(db, spend)
        _settle(spend, db, hold_id, "110", now=JAN10)
        assert _charge(db, spend, answer, "late", 200_000_000_000, at=FEB3) == "late"
        assert spend.month_total(db, 1, FEB) == Decimal("2.00")
        _reopen(db, spend, answer, FEB5)
        assert spend.month_total(db, 1, JAN) == Decimal("17.60")
        assert spend.month_total(db, 1, FEB) == Decimal("2.00")
        assert spend.cumulative(db, hold_id) == Decimal("19.60")
        assert spend.highest_ratio(db) == "1.23"
        assert _stop_rows(db) == [(ABOVE, "open")]


def test_the_admin_figure_counts_against_a_new_reservation(store, spend):
    with store.write() as db:
        answer, hold_id = _unknown_1a_16(db, spend, prior=True, budget="117.00")
        _settle(spend, db, hold_id, "110", now=JAN10)
        assert spend.month_total(db, 1, JAN) == Decimal("101.60")
        assert _stops(spend, db) == [(ABOVE, None)]
        (stop,) = spend.open_stops(db, 1)
        spend.clear_stop(db, stop.id, actor_id=9, reason=REASON, now=JAN10)
        _reopen(db, spend, answer, JAN15)
        assert spend.month_total(db, 1, JAN) == Decimal("101.60")
        (again,) = spend.open_stops(db, 1)
        spend.clear_stop(db, again.id, actor_id=9, reason=REASON, now=JAN15)
        assert spend.open_stops(db, 1) == ()
        refused = _refused_send(spend, db, JAN16)
        assert (refused.status, refused.cause) == (402, BUDGET)
        assert _stop_rows(db) == [(ABOVE, "cleared"), (ABOVE, "cleared")]


def test_a_float_percent_is_a_type_error(store, spend):
    with store.write() as db:
        _, hold_id = _unknown_1a_16(db, spend)
        with pytest.raises(TypeError):
            spend.admin_settle(db, hold_id, 10.0, actor_id=9, reason=REASON, now=JAN10)
        assert _admin_rows(db) == []
        assert _hold_row(db, hold_id)[0] == "unknown"


def _unknown_with_charge(db, usd, now=START):
    """A typed unknown hold of 16.00 with one non-late readable charge of `usd`, if given."""
    session = chat.new_session(db, 1, MODEL, context_bytes=0, now=START).id
    hold_id, _ = _ended(db, session, "unknown", now=now)
    if usd is not None:
        _typed_charge(db, session, hold_id, "typed", usd)
    return hold_id


def _too_many(percent):
    return (
        {"percent": Decimal(percent)},
        ValueError,
        r"The percent takes at most two decimal places\.",
    )


REFUSED = [
    _too_many("10.000"),
    _too_many("100.0000"),
    _too_many("6.255"),
    ({"percent": Decimal("1E+6")}, ValueError, r"The percent is too large\."),
    ({"percent": Decimal("1E+4400")}, ValueError, r"The percent is too large\."),
    ({"percent": Decimal("1E+1000000")}, ValueError, r"The percent is too large\."),
    ({"reason": "a\x00b"}, ValueError, r"A reason is required to settle a hold\."),
    ({"reason": " "}, ValueError, r"A reason is required to settle a hold\."),
    ({"hold_id": "1"}, TypeError, r"The hold and actor ids must be integers\."),
    ({"actor_id": 1.0}, TypeError, r"The hold and actor ids must be integers\."),
    ({"percent": 10.0}, TypeError, r"The percent must be a Decimal\."),
    ({"percent": Decimal(0)}, ValueError, r"The percent must be above zero\."),
    ({"hold_id": 9999}, chat.Missing, r"Hold not found\."),
    ({"hold_id": "settled"}, ValueError, r"Only an unknown hold can be settled by the Admin\."),
    (
        {"percent": Decimal("6.25"), "charge": "1.0001"},
        ValueError,
        r"The percent is below the charges seen\.",
    ),
]


@pytest.mark.parametrize(("over", "error", "text"), REFUSED)
def test_a_refused_settlement_writes_nothing(store, spend, over, error, text):
    with store.write() as db:
        hold_id = _unknown_with_charge(db, over.get("charge", "1.00"))
        given = {"hold_id": hold_id, "percent": Decimal(10), "actor_id": 9, "reason": REASON}
        given |= {key: value for key, value in over.items() if key != "charge"}
        if given["hold_id"] == "settled":
            session = chat.new_session(db, 1, MODEL, context_bytes=0, now=START).id
            given["hold_id"], _ = _ended(db, session, "settled", "1.00")
        started = time.perf_counter()
        with pytest.raises(error, match=rf"^{text}$"):
            spend.admin_settle(db, given.pop("hold_id"), given.pop("percent"), now=JAN10, **given)
        if over.get("percent") == Decimal("1E+1000000"):
            assert time.perf_counter() - started < 1
        assert _admin_rows(db) == []
        assert _hold_row(db, hold_id) == ("unknown", None, None)


@pytest.mark.parametrize(
    ("charge", "percent", "text"),
    [
        (None, "1", "0.16"),
        (None, "0.50", "0.08"),
        ("1.00", "1E+2", "16.00"),
        ("1.00", "999999.99", "159999.9984"),
        ("1.0001", "6.26", "1.0016"),
        ("1.00", "10", "1.60"),
    ],
)
def test_a_settled_amount_is_exact_with_two_places_at_least(store, spend, charge, percent, text):
    with store.write() as db:
        hold_id = _unknown_with_charge(db, charge)
        assert _settle(spend, db, hold_id, percent).settled_usd == Decimal(text)
        (held,) = db.execute("SELECT settled_usd FROM holds WHERE id = ?", (hold_id,)).fetchone()
        (written,) = db.execute("SELECT usd FROM admin_settlements").fetchone()
        assert (held, written) == (text, text)


def test_unknown_hold_at_is_the_message_time(store, spend):
    with store.write() as db:
        hold_id = _unknown_with_charge(db, "1.00", now=JAN20)
        (unknown,) = spend.unknown_holds(db)
        (created,) = db.execute(
            "SELECT created_at FROM messages WHERE hold_id = ?", (hold_id,)
        ).fetchone()
        assert unknown.at == created == "2026-01-20T09:00:00+00:00"


def test_the_fallbacks_of_cumulative_and_a_small_hold(store, spend):
    cheap = Spend(call=lambda _model: Decimal("0.10"))
    with store.write() as db:
        assert spend.cumulative(db, _unknown_with_charge(db, "0.50")) == Decimal("0.50")
        cheap.set_settings(db, 2, 1, actor_id=7, now=START)
        _reserve(db, cheap)
        assert cheap.month_total(db, 1, JAN) == Decimal("16.20")


def test_cumulative_of_a_missing_hold_is_missing(store, spend):
    with store.write() as db, pytest.raises(chat.Missing, match=r"^Hold not found\.$"):
        spend.cumulative(db, 9999)


@pytest.mark.parametrize(
    ("percent", "text"),
    [
        ("6.26", "2736424300966499352650.5425645"),
        ("999999.99", "437128478211223057984911986.90009175"),
    ],
)
def test_a_settled_amount_of_many_digits_is_never_rounded(store, spend, percent, text):
    with store.write() as db:
        hold_id = _unknown_with_charge(db, None)
        db.execute(
            "UPDATE holds SET usd = '43712848258250788380999.08250000' WHERE id = ?", (hold_id,)
        )
        _settle(spend, db, hold_id, percent)
        (held,) = db.execute("SELECT settled_usd FROM holds WHERE id = ?", (hold_id,)).fetchone()
        (written,) = db.execute("SELECT usd FROM admin_settlements").fetchone()
        assert (held, written) == (text, text)


@pytest.mark.parametrize(
    ("usd", "percent", "text"),
    [("99.99", "9E+5", "899910.00"), ("16", "9E+5", "144000.00"), ("16", "5E+4", "8000.00")],
)
def test_a_percent_with_an_exponent_is_settled_exactly(store, spend, usd, percent, text):
    with store.write() as db:
        hold_id = _unknown_with_charge(db, None)
        db.execute("UPDATE holds SET usd = ? WHERE id = ?", (usd, hold_id))
        assert _settle(spend, db, hold_id, percent).settled_usd == Decimal(text)
        (held,) = db.execute("SELECT settled_usd FROM holds WHERE id = ?", (hold_id,)).fetchone()
        (written,) = db.execute("SELECT usd FROM admin_settlements").fetchone()
        assert (held, written) == (text, text)


def test_seen_percent_of_a_charge_just_over_a_step_rounds_up(store, spend):
    with store.write() as db:
        _unknown_with_charge(db, "1.0001")
        (unknown,) = spend.unknown_holds(db)
        assert unknown.seen_percent == "6.26"
