"""Property checks for exact IQ charge settlement and replay."""

import sqlite3
from contextlib import closing
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st
from test_iq_spend_settle import LATER, MONTH, _charge, _finish, _reserve

from deploy_workflow.iq import chat
from deploy_workflow.iq.chat_schema import DDL
from deploy_workflow.iq.spend import Spend


@settings(max_examples=200, derandomize=True)
@given(
    cents=st.lists(st.integers(min_value=0, max_value=1_000), min_size=1, max_size=8),
    data=st.data(),
)
def test_keyed_usage_replays_settle_at_the_exact_sum(cents, data):
    requests = tuple(enumerate(cents))
    replays = data.draw(st.lists(st.sampled_from(requests), min_size=1, max_size=8))
    delivery = data.draw(st.permutations([*requests, *replays]))
    spend = Spend(call=lambda model: Decimal("1.00"))

    with closing(sqlite3.connect(":memory:")) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN")
        for statement in DDL:
            db.execute(statement)
        answer = _reserve(db, spend)
        seen = set()
        total = Decimal("16.00")
        for request, amount in delivery:
            if seen and request not in seen:
                assert chat.authorise(db, answer.id, 8) == len(seen) + 1
            recorded = _charge(db, spend, answer, f"r{request}", amount * 1_000_000_000)
            assert recorded == ("replay" if request in seen else "charge")
            seen.add(request)
            after = spend.month_total(db, 1, MONTH)
            assert after >= total
            total = after

        assert sorted(row[0] for row in db.execute("SELECT request_id FROM charges")) == [
            f"r{request}" for request in range(len(cents))
        ]
        expected = Decimal(sum(cents)) / Decimal("100")
        hold = _finish(db, spend, answer)
        assert hold.state == "settled"
        assert hold.settled_usd == expected
        assert spend.month_total(db, 1, MONTH) == expected

        assert _charge(db, spend, answer, "late", 100_000_000_000, at=LATER) == "late"
        assert spend.month_total(db, 1, MONTH) == expected
        assert spend.month_total(db, 1, "2026-02") == Decimal("1.00")
