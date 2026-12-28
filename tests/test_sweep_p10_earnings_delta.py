"""Earnings delta arithmetic (F-17, T-145, T-147; docs/rulings/2026-11-16-earnings-update-cp1a.md).

Expected values are written by hand. Negative-base growth is deliberately not asserted: the answer
key (delta / |prior|) and the code (missing, NEGATIVE_DENOMINATOR) differ, an open owner decision.
"""

from __future__ import annotations

import hashlib
from decimal import Decimal as D

import pytest

from deploy_vii.contracts import Fact, ModuleView
from deploy_workflow.earnings import EarningsDeltaPoint, build_earnings_delta_in

SCOPE = "IFRS · consolidated group"
PERIODS = {"FY2023": ("2023-01-01", "2023-12-31"), "FY2024": ("2024-01-01", "2024-12-31")}
MEASURES = (
    "revenue", "ebitda", "adjusted_ebitda", "ebitda_margin", "cfo_reported", "capex", "fcf",
    "cash_closing", "total_debt", "net_debt", "total_leverage_reported", "net_leverage_reported",
)  # fmt: skip
PERIOD_FIELDS = (
    "period_id", "period_type", "fiscal_year", "fiscal_quarter", "start_date", "end_date",
    "currency", "unit", "accounting_basis", "entity_perimeter",
)  # fmt: skip


def _column(period_id: str) -> str:
    payload = "".join(f"{len(p)}:{p}" for p in ("historical", f"FY:{period_id}"))
    return "model-basis:" + hashlib.sha256(payload.encode()).hexdigest()


def _unit(measure: str) -> tuple[str, str | None, D]:
    if measure == "ebitda_margin":
        return "PERCENT", None, D(1)
    if measure.endswith("_leverage_reported"):
        return "MULTIPLE", None, D(1)
    return "MILLIONS", "USD", D(1000000)


def _period_facts(pid: str) -> list[Fact]:
    start, end = PERIODS[pid]
    text = {
        "period_id": pid, "period_type": "FY", "fiscal_year": pid[2:], "start_date": start,
        "end_date": end, "currency": "USD", "unit": "MILLIONS", "accounting_basis": "IFRS",
        "entity_perimeter": "consolidated group",
    }  # fmt: skip
    facts = []
    for field in PERIOD_FIELDS:
        extra = (
            {"status": "not_applicable", "limitation": "annual"}
            if field == "fiscal_quarter"
            else {"text": text[field]}
        )
        facts.append(
            Fact(fact_id=f"p-{pid}-{field}", label=field, table_id="T4.14", row_id=pid,
                 field=field, period=pid, basis=SCOPE, **extra)  # type: ignore[arg-type]
        )  # fmt: skip
    return facts


def _measure_facts(
    measure: str, periods: tuple[str, ...], values: dict[str, D | None]
) -> list[Fact]:
    facts = [
        Fact(fact_id=f"m-{measure}", label=measure, table_id="T4.10", row_id=measure,
             field="field_1", text=measure, period="FY2024", basis=SCOPE)
    ]  # fmt: skip
    unit, currency, scale = _unit(measure)
    for pid in periods:
        start, end = PERIODS[pid]
        amount = values.get(pid, D(1))
        facts.append(
            Fact(fact_id=f"v-{measure}-{pid}", label=measure, table_id="T4.10", row_id=measure,
                 field=_column(pid), amount=amount,
                 status="known" if amount is not None else "missing",
                 limitation=None if amount is not None else "not reported", unit=unit,
                 currency=currency, scale=scale, period=f"{pid}: {start} to {end}", basis=SCOPE)
        )  # fmt: skip
    return facts


def _module(measure: str, values: dict[str, D | None], periods: tuple[str, ...]) -> ModuleView:
    """A CP-1 view; `values` set `measure` per period (None = missing); every other cell is 1."""
    facts = [f for pid in periods for f in _period_facts(pid)]
    for m in MEASURES:
        facts += _measure_facts(m, periods, values if m == measure else {})
    return ModuleView(
        module_id="CP-1", title="t", aliases=(), status="accepted", artifact_sha256="a" * 64,
        facts=tuple(facts),
    )  # fmt: skip


def _point(view: ModuleView, measure: str, prior: str = "FY2023") -> EarningsDeltaPoint:
    report = build_earnings_delta_in(view, prior, "FY2024", "USD")
    return next(p for p in report.points if p.measure_id == measure)


def _pair(measure: str, prior: D | None, current: D | None) -> EarningsDeltaPoint:
    view = _module(measure, {"FY2023": prior, "FY2024": current}, ("FY2023", "FY2024"))
    return _point(view, measure)


def test_revenue_delta_and_growth() -> None:
    point = _pair("revenue", D("1000.00"), D("1100.00"))
    assert point.delta == D("100.00")
    assert point.growth == D("0.1")
    assert (point.delta_status, point.growth_status) == ("known", "known")
    assert point.reason is None


def test_margin_delta_is_percentage_points() -> None:
    point = _pair("ebitda_margin", D("0.25"), D("0.30"))
    assert point.delta == D("5.00")
    assert point.delta_unit == "PERCENTAGE_POINTS"
    assert point.growth is None
    assert point.growth_status == "not_applicable"


def test_zero_prior_growth_is_missing_not_zero() -> None:
    point = _pair("revenue", D(0), D(5))
    assert point.delta == D(5)
    assert point.growth is None
    assert point.growth_status == "missing"
    assert point.reason is not None and "ZERO_DENOMINATOR" in point.reason


def test_missing_prior_fact_gives_missing_not_zero() -> None:
    point = _pair("revenue", None, D(5))
    assert point.delta is None
    assert point.delta_status == "missing"
    assert point.growth is None
    assert point.growth_status == "missing"
    assert point.prior_value is None


def test_absent_prior_period_gives_missing_not_zero() -> None:
    view = _module("revenue", {"FY2024": D(5)}, ("FY2024",))
    point = _point(view, "revenue", prior="FY2022")
    assert point.delta is None
    assert point.delta_status == "missing"
    assert point.growth is None
    assert point.growth_status == "missing"
    assert point.reason is not None and "COMPARATIVE_NOT_SUPPLIED" in point.reason


def test_same_period_is_refused() -> None:
    view = _module("revenue", {}, ("FY2023", "FY2024"))
    with pytest.raises(ValueError, match="incompatible_periods"):
        build_earnings_delta_in(view, "FY2024", "FY2024", "USD")
