"""CP-2G content check: cumulative analyst repayment may equal, not exceed, the opening debt."""

from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from deploy_workflow.owners import cp2g as g
from deploy_workflow.owners.period_basis import DEFAULT_BASIS as BASIS

V = lambda x: g.Val(D(x))


def _issues(monkeypatch: pytest.MonkeyPatch, repayments: list[str]) -> tuple[str, ...]:
    """Only the repayment check is under test: the prose checks and CP-2A break checks are
    switched off, the submission and context are the minimum content_issues reads."""
    for name in ("_text_issues", "_limitation_issues", "_break_issues"):
        monkeypatch.setattr(g, name, lambda *a, **k: [])
    monkeypatch.setattr(g.prose, "bind", lambda facts: {})
    driver = SimpleNamespace(values=("0", "0", "0"), rationale="", limitation=None)
    drivers = {name: driver for name in g.DRIVERS}
    drivers["debt_repayment"] = SimpleNamespace(values=repayments, rationale="", limitation=None)
    monkeypatch.setattr(g, "_driver", lambda base, name: drivers[name])
    ops = g.Operands(
        revenue=V(1), ebitda=V(1), interest=V(1), taxes=V(1), wc=V(1), capex=V(1), fcf=V(1),
        debt=V("1000"), cash=V(1), undrawn=V(0),
    )  # fmt: skip
    monkeypatch.setattr(g.Operands, "from_cp1", classmethod(lambda cls, facts, basis: ops))
    sub = SimpleNamespace(
        base_drivers=None,
        downside=SimpleNamespace(scenario="s1", rationale="", limitation=None),
        break_metrics=None,
        minimum_liquidity=SimpleNamespace(rationale=""),
        assessment=SimpleNamespace(rationale="", limitation=None, confidence="Low"),
        gaps=(),
    )
    ctx = SimpleNamespace(
        cp1_facts=(), basis=BASIS, prose_facts=lambda: (), names=(),
        cp2a=SimpleNamespace(scenarios=[SimpleNamespace(row="s1")]),
    )  # fmt: skip
    return g.content_issues(SimpleNamespace(submission=sub, context=ctx))  # type: ignore[arg-type]


def test_cumulative_repayment_equal_to_opening_debt_is_not_an_issue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _issues(monkeypatch, ["400", "400", "200"]) == ()


def test_cumulative_repayment_a_fraction_above_opening_debt_is_an_issue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _issues(monkeypatch, ["400", "400", "200.0001"]) == (
        "base_drivers.debt_repayment.values[2]: repayment exceeds the opening debt balance",
    )
