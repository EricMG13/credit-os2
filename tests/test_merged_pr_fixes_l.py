"""Finding 10 (D1558): the Admin floor of a hold is the largest of its settlements."""

from decimal import Decimal

from tests.test_iq_spend_admin_settle import (
    FEB3,
    JAN,
    JAN10,
    JAN15,
    JAN20,
    _reopen,
    _settle,
    _unknown_1a_16,
    spend,
    store,
)

__all__ = ["spend", "store"]


def test_a_lower_second_admin_settlement_leaves_the_floor_at_the_largest(store, spend):
    with store.write() as db:
        answer, hold_id = _unknown_1a_16(db, spend)
        db.execute("UPDATE holds SET usd = '10.00' WHERE id = ?", (hold_id,))
        _settle(spend, db, hold_id, "80", now=JAN10)  # 8.00 of the 10.00 hold
        _reopen(db, spend, answer, JAN15)
        _settle(spend, db, hold_id, "10", now=JAN20)  # 1.00, lower than before
        _reopen(db, spend, answer, FEB3, "reopen-2")
        assert spend.cumulative(db, hold_id) == Decimal("8.00")


def test_a_lower_second_settlement_keeps_the_floor_while_settled(store, spend):
    with store.write() as db:
        answer, hold_id = _unknown_1a_16(db, spend)
        db.execute("UPDATE holds SET usd = '10.00' WHERE id = ?", (hold_id,))
        _settle(spend, db, hold_id, "80", now=JAN10)
        _reopen(db, spend, answer, JAN15)
        _settle(spend, db, hold_id, "10", now=JAN20)
        assert spend.cumulative(db, hold_id) == Decimal("8.00")
        assert spend.month_total(db, 1, JAN) == Decimal("8.00")


def test_a_first_admin_settlement_works_on_a_fresh_unknown_hold(store, spend):
    with store.write() as db:
        _, hold_id = _unknown_1a_16(db, spend)
        hold = _settle(spend, db, hold_id, "10")
        assert (hold.state, hold.settled_usd) == ("settled", Decimal("1.60"))


def test_admin_figures_that_differ_past_float_precision_keep_the_larger(store, spend):
    larger, smaller = "1.00000000000000010", "1.00000000000000009"
    with store.write() as db:
        _, hold_id = _unknown_1a_16(db, spend)
        for usd in (larger, smaller):  # largest first: rowid DESC would pick the smaller
            db.execute(
                """INSERT INTO admin_settlements (hold_id, percent, usd, actor_id, reason, at)
                   VALUES (?, '10', ?, 9, 'probe', ?)""",
                (hold_id, usd, JAN10.isoformat()),
            )
        assert spend.cumulative(db, hold_id) == Decimal(larger)
        assert spend.month_total(db, 1, JAN) == Decimal("16.00")
