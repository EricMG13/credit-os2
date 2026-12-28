"""Boundary of the wait-or-refuse decision: a reserve that fits the cap exactly once other
threads' open holds are freed waits for them; one that cannot fit even then is refused."""

import threading
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.model.budget import Budget, BudgetExhausted

D = Decimal
CFG = "sol-medium"
JOIN_S = 20


def test_reserve_exactly_to_cap_admitted_after_hold_released_unspent(tmp_path: Path) -> None:
    b = Budget(D("1"), tmp_path)
    held = threading.Event()
    release = threading.Event()
    outcome: dict[str, object] = {}

    def holder() -> None:
        b.reserve("a", D("0.5"), None, config_id=CFG)
        held.set()
        release.wait(JOIN_S)
        b.settle("a", D("0"))

    def waiter() -> None:
        try:
            b.reserve("b", D("1"), None, config_id=CFG)
            outcome["result"] = "admitted"
        except BudgetExhausted:
            outcome["result"] = "exhausted"

    ta = threading.Thread(target=holder)
    ta.start()
    assert held.wait(JOIN_S)
    tb = threading.Thread(target=waiter)
    tb.start()
    tb.join(0.5)
    assert tb.is_alive()
    assert "result" not in outcome
    release.set()
    ta.join(JOIN_S)
    tb.join(JOIN_S)
    assert not ta.is_alive() and not tb.is_alive()
    assert outcome["result"] == "admitted"
    assert b.reserved == D("1")


def test_reserve_above_cap_alone_is_refused(tmp_path: Path) -> None:
    b = Budget(D("1"), tmp_path)
    with pytest.raises(BudgetExhausted):
        b.reserve("a", D("1.01"), None, config_id=CFG)
