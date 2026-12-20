"""Sweep analytical Q-042: a known delta carries none of the growth-only denominator tokens."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

from deploy_vii.contracts import Fact, Module
from deploy_workflow.earnings import _MEASURES, _PERIOD_FIELDS, build_earnings_delta_in
from deploy_workflow.earnings_workflow import _operands, _own_limits, compose_delta
from deploy_workflow.owners.cp1b import cp1_view

SCOPE = "IFRS · consolidated group"
PERIODS = {
    "q1-2025": ("2025-01-01", "2025-03-31", "1"),
    "q2-2025": ("2025-04-01", "2025-06-30", "2"),
}


def _period_facts(pid: str) -> list[Fact]:
    start, end, quarter = PERIODS[pid]
    text = {
        "period_id": pid,
        "period_type": "QUARTER",
        "fiscal_year": "2025",
        "fiscal_quarter": quarter,
        "start_date": start,
        "end_date": end,
        "currency": "USD",
        "unit": "MILLIONS",
        "accounting_basis": "IFRS",
        "entity_perimeter": "consolidated group",
    }
    return [
        Fact(
            fact_id=f"p-{pid}-{f}",
            label=f,
            table_id="T4.14",
            row_id=pid,
            field=f,
            period=pid,
            basis=SCOPE,
            text=text[f],
        )
        for f in _PERIOD_FIELDS
    ]


def _column(pid: str) -> str:
    payload = "".join(f"{len(p)}:{p}" for p in ("historical", f"Q:{pid}"))
    return "model-basis:" + hashlib.sha256(payload.encode()).hexdigest()


def _unit(measure: str) -> tuple[str, str | None, D]:
    if measure == "ebitda_margin":
        return "PERCENT", None, D(1)
    if measure.endswith("_leverage_reported"):
        return "MULTIPLE", None, D(1)
    return "MILLIONS", "USD", D(1000000)


def _measure_facts(
    measure: str,
    vals: dict[tuple[str, str], D | None],
    lim: str = "Four quarters are required",
) -> list[Fact]:
    unit, currency, scale = _unit(measure)
    out = [
        Fact(
            fact_id=f"m-{measure}",
            label=measure,
            table_id="T4.10",
            row_id=measure,
            field="field_1",
            text=measure,
            period="q2-2025",
            basis=SCOPE,
        )
    ]
    for pid, (start, end, _) in PERIODS.items():
        amount = vals.get((measure, pid), D(1))
        out.append(
            Fact(
                fact_id=f"v-{measure}-{pid}",
                label=measure,
                table_id="T4.10",
                row_id=measure,
                field=_column(pid),
                amount=amount,
                status="known" if amount is not None else "missing",
                limitation=None if amount is not None else lim,
                unit=unit,
                currency=currency,
                scale=scale,
                period=f"{pid}: {start} to {end}",
                basis=SCOPE,
            )
        )
    return out


def _facts(
    prior: Mapping[str, D | None],
    current: Mapping[str, D | None],
    lim: str = "Four quarters are required",
) -> dict[str, Fact]:
    vals: dict[tuple[str, str], D | None] = {
        ("total_leverage_reported", "q1-2025"): None,
        ("net_leverage_reported", "q1-2025"): None,
    }
    for measure, amount in prior.items():
        vals[(measure, "q1-2025")] = amount
        vals[(measure, "q2-2025")] = current[measure]
    facts = [f for pid in PERIODS for f in _period_facts(pid)]
    for measure in _MEASURES:
        m_lim = lim if measure in prior else "Four quarters are required"
        facts += _measure_facts(measure, vals, m_lim)
    module = Module(
        run_id="r1",
        issuer_id="i1",
        as_of=date(2025, 7, 1),
        method_version="deploy-v-r14",
        module_id="CP-1",
        status="accepted",
        attempt=1,
        inputs=(),
        facts=tuple(facts),
        tables=(),
        claims=(),
        limitations=(),
    )
    report = build_earnings_delta_in(cp1_view(module), "q1-2025", "q2-2025", "USD")
    attempt = SimpleNamespace(number=1, inputs=())
    run = SimpleNamespace(
        run_id="r1", issuer_id="i1", as_of=module.as_of, method_version="deploy-v-r14"
    )
    limits = _own_limits(report, owner=True)
    out = compose_delta(module, report, _operands(module, report), (), limits, attempt, run)
    return {f.fact_id: f for f in out.facts}


def test_zero_prior_delta_has_no_growth_limitation_and_growth_keeps_it() -> None:
    # revenue 0 -> 0: the delta is a known 0; only the growth has a zero denominator
    facts = _facts({"revenue": D(0)}, {"revenue": D(0)})
    delta, growth = facts["cp1b:T1B.1:revenue:delta"], facts["cp1b:T1B.1:revenue:growth"]
    assert (delta.status, delta.amount, delta.limitation) == ("known", D(0), None)
    assert (growth.status, growth.limitation) == ("missing", "ZERO_DENOMINATOR")


def test_negative_prior_delta_has_no_growth_limitation_and_growth_keeps_it() -> None:
    # EBITDA -10 -> -10: the delta is a known 0 (the composer states flat pairs only); the
    # growth off a negative base is not meaningful
    facts = _facts({"ebitda": D(-10)}, {"ebitda": D(-10)})
    delta, growth = facts["cp1b:T1B.1:ebitda:delta"], facts["cp1b:T1B.1:ebitda:growth"]
    assert (delta.status, delta.amount, delta.limitation) == ("known", D(0), None)
    assert (growth.status, growth.limitation) == ("missing", "NEGATIVE_DENOMINATOR")


def test_unsettled_delta_keeps_limitation() -> None:
    t1b1_zero = _facts({"revenue": None}, {"revenue": D(1)}, "ZERO_DENOMINATOR; missing prior")
    rev_delta = t1b1_zero["cp1b:T1B.1:revenue:delta"]
    assert (rev_delta.status, rev_delta.limitation) == (
        "missing",
        "ZERO_DENOMINATOR; missing prior",
    )
    t1b1_neg = _facts({"ebitda": None}, {"ebitda": D(1)}, "NEGATIVE_DENOMINATOR; missing prior")
    ebitda_delta = t1b1_neg["cp1b:T1B.1:ebitda:delta"]
    assert (ebitda_delta.status, ebitda_delta.limitation) == (
        "missing",
        "NEGATIVE_DENOMINATOR; missing prior",
    )
    facts = _facts({"net_debt": None}, {"net_debt": D(1)}, "ZERO_DENOMINATOR; missing prior")
    net_debt_delta = facts["cp1b:T1B.2:net_debt:delta"]
    assert (net_debt_delta.status, net_debt_delta.limitation) == (
        "missing",
        "ZERO_DENOMINATOR; missing prior",
    )
    neg_facts = _facts(
        {"net_debt": None}, {"net_debt": D(1)}, "NEGATIVE_DENOMINATOR; missing prior"
    )
    neg_delta = neg_facts["cp1b:T1B.2:net_debt:delta"]
    assert (neg_delta.status, neg_delta.limitation) == (
        "missing",
        "NEGATIVE_DENOMINATOR; missing prior",
    )
