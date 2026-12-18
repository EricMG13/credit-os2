"""Task 13 acceptance examples for IQ settings, budgets and monthly spend."""

import os
from datetime import UTC, datetime
from decimal import Decimal, localcontext

import pytest

from deploy_workflow.iq import chat
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.holds import ModelUnavailable
from deploy_workflow.iq.spend import BudgetTooLow, Settings, Spend, month_of
from deploy_workflow.iq.store import Store

JAN = "2026-01"
FEB = "2026-02"
CREATED = datetime(2026, 1, 31, 18, tzinfo=UTC)
NOW = datetime(2026, 1, 31, 23, 59, 59, tzinfo=UTC)
NEXT = datetime(2026, 2, 1, tzinfo=UTC)
FIRST_SETTLED = "2026-01-31T20:00:00+00:00"
LUNA = "copilot-luna-xhigh"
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


def _seed_hold(db, state, *, account=1, settled=None, first_settled_at=None):
    session = chat.new_session(db, account, LUNA, context_bytes=0, now=CREATED)
    message_state = {
        "held": "saved",
        "settled": "complete",
        "unknown": "interrupted",
        "released": "stopped",
    }[state]
    (message_id,) = db.execute(
        """INSERT INTO messages (session_id, seq, role, kind, body, state, created_at)
           VALUES (?, 1, 'assistant', 'turn', '', ?, ?) RETURNING id""",
        (session.id, message_state, CREATED.isoformat()),
    ).fetchone()
    (hold_id,) = db.execute(
        """INSERT INTO holds (account_id, message_id, month, model, cap, allowance,
                              context_tokens, usd, settled_usd, first_settled_at, state)
           VALUES (?, ?, ?, ?, 8, 2, 1050000, '16.00', ?, ?, ?) RETURNING id""",
        (account, message_id, JAN, LUNA, settled, first_settled_at, state),
    ).fetchone()
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, message_id))
    return session.id, hold_id


def _seed_charge(db, hold, request_id, amount, **options):
    if options.keys() - {"late_month", "reported_at"}:
        raise TypeError("unexpected charge option")
    late_month = options.get("late_month")
    reported_at = options.get("reported_at")
    session_id, hold_id = hold
    month = late_month or (JAN if hold_id is not None and amount is not None else None)
    at = reported_at or ({JAN: NOW, FEB: NEXT}[late_month] if late_month else CREATED)
    db.execute(
        """INSERT INTO charges (session_id, hold_id, request_id, usd, reported_at, late, month)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (session_id, hold_id, request_id, amount, at.isoformat(), late_month is not None, month),
    )


def _seed_stop(db, account, cause, month):
    (stop_id,) = db.execute(
        """INSERT INTO stops (account_id, cause, month, opened_at, state)
           VALUES (?, ?, ?, ?, 'open') RETURNING id""",
        (account, cause, month, NOW.isoformat()),
    ).fetchone()
    return stop_id


def test_month_total_rule(store, spend):
    with store.write() as db:
        settled = _seed_hold(db, "settled", settled="15.00", first_settled_at=FIRST_SETTLED)
        _seed_charge(db, settled, "late", "2.00", late_month=JAN)
        _seed_hold(db, "held")
        over = _seed_hold(db, "unknown")
        _seed_charge(db, over, "first", "8.50")
        _seed_charge(db, over, "second", "9.00")
        under = _seed_hold(db, "unknown")
        _seed_charge(db, under, "first", "1.00")
        session_id, _ = _seed_hold(db, "released")
        _seed_charge(db, (session_id, None), "unattributed", "3.00")

    with store.read() as db:
        assert spend.month_total(db, 1, JAN) == Decimal("66.50")


def test_reopened_hold_keeps_late_postings_in_their_arrival_month(store, spend):
    with store.write() as db:
        reopened = _seed_hold(db, "unknown", first_settled_at=FIRST_SETTLED)
        _seed_charge(db, reopened, "original", "15.00")
        _seed_charge(db, reopened, "same-month", "2.00", late_month=JAN)
        _seed_charge(db, reopened, "unreadable", None, reported_at=NOW)
        _seed_charge(db, reopened, "next-month", "3.00", late_month=FEB)
        (reported_after_settlement,) = db.execute(
            """SELECT c.reported_at > h.first_settled_at
               FROM charges AS c JOIN holds AS h ON h.id = c.hold_id
               WHERE h.id = ? AND c.request_id = 'unreadable'""",
            (reopened[1],),
        ).fetchone()
        assert reported_after_settlement == 1
        other_account = _seed_hold(
            db, "settled", account=2, settled="7.00", first_settled_at=FIRST_SETTLED
        )
        _seed_charge(db, other_account, "other", "4.00", late_month=FEB)

    with store.read() as db, localcontext() as context:
        context.prec = 1
        assert spend.month_total(db, 1, JAN) == Decimal("18.00")
        assert spend.month_total(db, 1, FEB) == Decimal("3.00")
        assert spend.month_total(db, 2, JAN) == Decimal("7.00")
        assert spend.month_total(db, 2, FEB) == Decimal("4.00")


@pytest.mark.parametrize(
    ("instant", "expected"),
    [
        ("2026-01-31T23:59:59Z", JAN),
        ("2026-02-01T00:00:00Z", FEB),
        ("2026-01-31T19:00:00-05:00", FEB),
    ],
)
def test_a_month_is_utc(instant, expected):
    assert month_of(datetime.fromisoformat(instant)) == expected


def test_a_new_month_starts_at_zero_and_keeps_the_budget(store, spend):
    with store.write() as db:
        spend.set_budget(db, 1, Decimal("100.00"), LUNA, actor_id=7, now=NOW)
        _seed_hold(db, "held")

    with store.read() as db:
        assert spend.month_total(db, 1, JAN) == Decimal("16.00")
        assert spend.month_total(db, 1, FEB) == Decimal(0)
        assert spend.budget(db, 1, FEB) == (Decimal("100.00"), LUNA)


def test_no_budget_is_none(store, spend):
    with store.write() as db:
        assert spend.budget(db, 1, FEB) is None
        spend.set_budget(db, 1, Decimal("100.00"), LUNA, actor_id=7, now=NEXT)
        assert spend.budget(db, 1, JAN) is None
        assert spend.budget(db, 2, FEB) is None


def test_settings_default_and_bounds(store, spend):
    with store.write() as db:
        assert spend.settings(db) == Settings(8, 2)
        invalid = [(1, 2), (0, 2), (8, 0), (1.5, 2), ("8", 2), (True, 2), (8, True)]
        for cap, allowance in invalid:
            with pytest.raises(ValueError):
                spend.set_settings(db, cap, allowance, actor_id=7, now=NOW)
        assert db.execute("SELECT COUNT(*) FROM iq_settings").fetchone()[0] == 0

        assert spend.set_settings(db, 4, 3, actor_id=7, now=NOW) == Settings(4, 3)
        assert spend.set_settings(db, 2, 1, actor_id=8, now=NEXT) == Settings(2, 1)

    with store.read() as db:
        assert spend.settings(db) == Settings(2, 1)
        rows = db.execute("SELECT cap, allowance, actor_id, at FROM iq_settings ORDER BY rowid")
        assert [tuple(row) for row in rows] == [
            (4, 3, 7, "2026-01-31T23:59:59+00:00"),
            (2, 1, 8, "2026-02-01T00:00:00+00:00"),
        ]


@pytest.mark.parametrize(("cap", "allowance"), [(2**63, 2), (8, 2**63)])
def test_settings_above_sqlite_integer_limit_append_nothing(store, spend, cap, allowance):
    with store.write() as db:
        with pytest.raises(ValueError):
            spend.set_settings(db, cap, allowance, actor_id=7, now=NOW)
        assert db.execute("SELECT COUNT(*) FROM iq_settings").fetchone()[0] == 0


@pytest.mark.parametrize(
    ("model", "cap", "too_low", "accepted"),
    [(LUNA, 8, "5.73", "5.74"), (OPUS, 8, "175.35", "175.36"), (LUNA, 16, "11.47", "11.48")],
)
def test_a_budget_below_one_hold_is_refused(store, model, cap, too_low, accepted):
    spend = Spend()
    with store.write() as db:
        if cap == 16:
            spend.set_settings(db, 16, 2, actor_id=7, now=NOW)
        with pytest.raises(BudgetTooLow):
            spend.set_budget(db, 1, Decimal(too_low), model, actor_id=7, now=NOW)
        assert db.execute("SELECT COUNT(*) FROM budgets").fetchone()[0] == 0
        spend.set_budget(db, 1, Decimal(accepted), model, actor_id=7, now=NOW)
        assert spend.budget(db, 1, JAN) == (Decimal(accepted), model)


def test_each_of_the_five_models_is_saved_and_read_back(store, spend):
    models = (
        "copilot-luna-xhigh",
        "copilot-sol-medium",
        "copilot-sol-high",
        "copilot-opus-medium",
        "copilot-opus-high",
    )
    with store.write() as db:
        with pytest.raises(ModelUnavailable):
            spend.set_budget(db, 1, Decimal("200.00"), "copilot-terra-high", actor_id=7, now=NOW)
        assert db.execute("SELECT COUNT(*) FROM budgets").fetchone()[0] == 0
        for model in models:
            spend.set_budget(db, 1, Decimal("200.00"), model, actor_id=7, now=NOW)
            assert spend.budget(db, 1, JAN) == (Decimal("200.00"), model)


def test_budget_changes_are_appended(store, spend):
    with store.write() as db:
        spend.set_budget(db, 1, Decimal("100.00"), LUNA, actor_id=7, now=NOW)
        spend.set_budget(db, 1, Decimal("120.00"), OPUS, actor_id=8, now=NOW)
        spend.set_budget(db, 1, Decimal("150.00"), LUNA, actor_id=7, now=NEXT)
        spend.set_budget(db, 1, Decimal("130.00"), OPUS, actor_id=8, now=NOW)

    with store.read() as db:
        assert spend.budget(db, 1, JAN) == (Decimal("130.00"), OPUS)
        assert spend.budget(db, 1, FEB) == (Decimal("130.00"), OPUS)
        rows = db.execute("SELECT month, limit_usd, model, actor_id, at FROM budgets ORDER BY id")
        assert [tuple(row) for row in rows] == [
            (JAN, "100.00", LUNA, 7, "2026-01-31T23:59:59+00:00"),
            (JAN, "120.00", OPUS, 8, "2026-01-31T23:59:59+00:00"),
            (FEB, "150.00", LUNA, 7, "2026-02-01T00:00:00+00:00"),
            (JAN, "130.00", OPUS, 8, "2026-01-31T23:59:59+00:00"),
        ]


def test_the_last_appended_row_is_in_force_after_a_clock_step_back(store, spend):
    with store.write() as db:
        spend.set_budget(db, 1, Decimal("150.00"), LUNA, actor_id=7, now=NEXT)
        spend.set_budget(db, 1, Decimal("130.00"), OPUS, actor_id=8, now=NOW)
        assert spend.budget(db, 1, FEB) == (Decimal("130.00"), OPUS)


def test_blocking_is_by_cause_and_month(store, spend):
    with store.write() as db:
        january = _seed_stop(db, 1, "monthly budget", JAN)
        over_hold = _seed_stop(db, 2, "charge above its hold", None)
        assert spend.blocking(db, 1, JAN).id == january
        assert spend.blocking(db, 1, FEB) is None
        assert spend.blocking(db, 2, JAN).id == over_hold
        assert spend.blocking(db, 2, FEB).id == over_hold

        february = _seed_stop(db, 1, "monthly budget", FEB)
        assert spend.blocking(db, 1, FEB).id == february
        db.execute(
            """UPDATE stops
               SET state = 'cleared', cleared_by = 7, cleared_at = ?, reason = 'Reviewed'
               WHERE id = ?""",
            (NEXT.isoformat(), february),
        )
        assert spend.blocking(db, 1, FEB) is None
        assert {row.id for row in spend.open_stops(db, 1)} == {january}
        assert {row.id for row in spend.open_stops(db)} == {january, over_hold}


def test_charge_above_hold_takes_precedence_over_monthly_budget_stop(store, spend):
    with store.write() as db:
        _seed_stop(db, 1, "monthly budget", JAN)
        over_hold = _seed_stop(db, 1, "charge above its hold", None)
        assert spend.blocking(db, 1, JAN).id == over_hold


def test_amounts_are_money_text_in_the_store_and_decimal_out(store, spend):
    with store.write() as db, localcontext() as context:
        context.prec = 1
        spend.set_budget(db, 1, Decimal("100.01"), LUNA, actor_id=7, now=NOW)
        row = db.execute("SELECT limit_usd, typeof(limit_usd) FROM budgets").fetchone()
        assert tuple(row) == ("100.01", "text")
        limit, _ = spend.budget(db, 1, JAN)
        total = spend.month_total(db, 1, JAN)
        assert isinstance(limit, Decimal) and limit == Decimal("100.01")
        assert isinstance(total, Decimal) and total == Decimal(0)


def test_invalid_budget_values_append_nothing(store, spend):
    with store.write() as db:
        with pytest.raises(TypeError):
            spend.set_budget(db, 1, 100.0, LUNA, actor_id=7, now=NOW)
        for amount in ("0", "-1", "100.001", "NaN", "Infinity"):
            with pytest.raises(ValueError):
                spend.set_budget(db, 1, Decimal(amount), LUNA, actor_id=7, now=NOW)
        assert db.execute("SELECT COUNT(*) FROM budgets").fetchone()[0] == 0
