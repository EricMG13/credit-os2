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


def _period_facts(pid: str, kind: str = "QUARTER") -> list[Fact]:
    start, end, quarter = (
        PERIODS[pid] if pid in PERIODS else ("2025-01-01", "2025-12-31", "not_applicable")
    )
    text = {
        "period_id": pid,
        "period_type": kind,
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
            status="not_applicable" if f == "fiscal_quarter" and kind == "FY" else "known",
            limitation="ANNUAL_PERIOD" if f == "fiscal_quarter" and kind == "FY" else None,
            text=None if f == "fiscal_quarter" and kind == "FY" else text[f],
        )
        for f in _PERIOD_FIELDS
    ]


def _column(pid: str, prefix: str = "Q") -> str:
    payload = "".join(f"{len(p)}:{p}" for p in ("historical", f"{prefix}:{pid}"))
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
    periods: Mapping[str, tuple[str, str, str]] = PERIODS,
    current_lim: str | None = None,
) -> list[Fact]:
    unit, currency, scale = _unit(measure)
    last_pid = tuple(periods)[-1]
    prefix = "Q" if last_pid.startswith("q") else "FY"
    out = [
        Fact(
            fact_id=f"m-{measure}",
            label=measure,
            table_id="T4.10",
            row_id=measure,
            field="field_1",
            text=measure,
            period=last_pid,
            basis=SCOPE,
        )
    ]
    for pid, (start, end, _) in periods.items():
        amount = vals.get((measure, pid), D(1))
        known_lim = current_lim if pid == last_pid else None
        out.append(
            Fact(
                fact_id=f"v-{measure}-{pid}",
                label=measure,
                table_id="T4.10",
                row_id=measure,
                field=_column(pid, prefix),
                amount=amount,
                status="known" if amount is not None else "missing",
                limitation=known_lim if amount is not None else lim,
                unit=unit,
                currency=currency,
                scale=scale,
                period=f"{pid}: {start} to {end}",
                basis=SCOPE,
            )
        )
    return out


def _compose(facts: list[Fact], prior_id: str, current_id: str) -> dict[str, Fact]:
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
    report = build_earnings_delta_in(cp1_view(module), prior_id, current_id, "USD")
    attempt = SimpleNamespace(number=1, inputs=())
    run = SimpleNamespace(
        run_id="r1", issuer_id="i1", as_of=module.as_of, method_version="deploy-v-r14"
    )
    limits = _own_limits(report, owner=True)
    out = compose_delta(module, report, _operands(module, report), (), limits, attempt, run)
    return {f.fact_id: f for f in out.facts}


def _facts(
    prior: Mapping[str, D | None],
    current: Mapping[str, D | None],
    lim: str = "Four quarters are required",
    current_lims: Mapping[str, str] | None = None,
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
        c_lim = (current_lims or {}).get(measure)
        facts += _measure_facts(measure, vals, m_lim, current_lim=c_lim)
    return _compose(facts, "q1-2025", "q2-2025")


def _gap_facts(current_lims: Mapping[str, str]) -> dict[str, Fact]:
    fy = {"fy-2025": ("2025-01-01", "2025-12-31", "not_applicable")}
    facts = _period_facts("fy-2025", "FY")
    for measure in _MEASURES:
        facts += _measure_facts(measure, {}, periods=fy, current_lim=current_lims.get(measure))
    return _compose(facts, "fy-2024", "fy-2025")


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


def test_compose_delta_is_not_rebound_and_unsettled_delta_keeps_limitation() -> None:
    assert not hasattr(compose_delta, "__wrapped__")
    for measure, token in (("revenue", "ZERO_DENOMINATOR"), ("ebitda", "NEGATIVE_DENOMINATOR")):
        gap = _gap_facts({measure: f"{token}; missing prior"})[f"cp1b:T1B.1:{measure}:delta"]
        assert (gap.status, gap.limitation) == (
            "missing",
            f"COMPARATIVE_NOT_SUPPLIED; {token}; missing prior",
        )
    for token in ("ZERO_DENOMINATOR", "NEGATIVE_DENOMINATOR"):
        delta = _facts({"net_debt": None}, {"net_debt": D(1)}, f"{token}; missing prior")[
            "cp1b:T1B.2:net_debt:delta"
        ]
        assert (delta.status, delta.limitation) == ("missing", f"{token}; missing prior")
    kept = _facts(
        {"net_debt": D(1)}, {"net_debt": D(1)}, current_lims={"net_debt": "ZERO_DENOMINATOR; keep"}
    )["cp1b:T1B.2:net_debt:delta"]
    assert (kept.status, kept.limitation) == ("known", "ZERO_DENOMINATOR; keep")
