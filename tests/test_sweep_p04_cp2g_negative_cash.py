"""Ruling 2026-11-13-negative-cash-not-calculable item 1/2/3/4 on CP-2G's own T2H.5/T2H.6 tables.
Expected values are hand-computed. liquidity_headroom is accessible liquidity less the minimum, so
it is not calculable when accessible liquidity is not (test names say so)."""

from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from deploy_workflow.owners import cp2g, cp2h, cpos_forecast
from deploy_workflow.owners.period_basis import DEFAULT_BASIS

NEG = "Not calculable: cash is negative before funding"
V = lambda x: cp2g.Val(D(x))


def _book(divs, margin="0.3", cash=50, min_liq=100):
    ops = cp2g.Operands(
        revenue=V(1000),
        ebitda=V(300),
        interest=V(40),
        taxes=V(20),
        wc=V(10),
        capex=V(30),
        fcf=V(200),
        debt=V(1000),
        cash=cp2g.Val(None, "no cash") if cash is None else V(cash),
        undrawn=V(100),
    )
    t = lambda x: (D(x),) * 3
    drivers = cp2g.Drivers(
        revenue_growth=t("0.02"),
        ebitda_margin=t(margin),
        capex_pct_revenue=t("0.03"),
        tax_wc_pct_revenue=t("0.03"),
        interest_rate=t("0.04"),
        dividends=tuple(D(d) for d in divs),
        debt_repayment=t(0),
    )
    path = {c: cp2g.forecast(operands=ops, drivers=drivers, shock=None) for c in cp2g.CASES}
    run = SimpleNamespace(
        ops=ops,
        basis=DEFAULT_BASIS,
        tl0=cp2g._ratio(ops.debt, ops.ebitda, cp2g.NC_EBITDA),
        a25_fcf=V(200),
        path=path,
        min_liq=None if min_liq is None else D(min_liq),
        scenario=None,
    )
    b = cp2g._Book(DEFAULT_BASIS)
    cp2g._t2h6(b, run)
    for case in ("base",):
        for t_, yr in enumerate(path[case].years):
            cp2g._t2h5_row(b, run, case, t_, yr)
    return b, run


def _f(b, tbl, row, field):
    return b.by_id[f"{tbl}.{row}.{field}"].fact


def _three(b, row):
    return (
        _f(b, "T2H.5", row, "accessible_liquidity"),
        _f(b, "T2H.6", row, "net_leverage"),
        _f(b, "T2H.6", row, "liquidity_headroom"),
    )


def test_negative_year_publishes_net_leverage_liquidity_and_headroom_missing_positive_year_known():
    # base fcf 204.8 / 209.696 / 214.68992, distributions 0 / 500 / 0:
    # cash 254.8 / -35.504 / 179.18592
    b, run = _book([0, 500, 0])
    assert _f(b, "T2H.5", "b27", "closing_cash").amount == D("-35.504")  # the gap stays published
    for fact in _three(b, "b27"):
        assert (fact.status, fact.amount, fact.limitation) == ("missing", None, NEG)
    liq, lev, head = _three(b, "b26")
    assert (liq.amount, head.amount) == (D("354.8"), D("254.8"))
    assert abs(lev.amount - D("745.2") / D(306)) < D("1e-25")  # (1000 - 254.8) / 306
    liq, _, head = _three(b, "b28")
    assert (liq.amount, head.amount) == (D("279.18592"), D("179.18592"))
    # item 3: the computed year, which the break tests read, is unchanged
    year = run.path["base"].years[1]
    assert cp2g._tested("liquidity", year).amount == D("64.496")  # -35.504 + 100
    assert abs(cp2g._tested("net_leverage", year).amount - D("1035.504") / D("312.12")) < D("1e-25")


def test_negative_cash_reason_replaces_ebitda_reason_for_net_leverage():
    b, _ = _book([0, 500, 0], margin="-0.3")  # EBITDA <= 0 and cash negative from year 1
    _, lev, _ = _three(b, "b26")
    assert (lev.status, lev.limitation) == ("missing", NEG)


def test_headroom_follows_accessible_liquidity_reason_over_minimum_not_assessed():
    b, _ = _book([0, 500, 0], min_liq=None)
    assert _three(b, "b27")[2].limitation == NEG  # not the "minimum liquidity" reason
    assert _three(b, "b26")[2].limitation == cp2g.NC_LIQUIDITY  # positive year as before


def test_closing_cash_exactly_zero_keeps_all_three_known():
    b, _ = _book(["254.8", 0, 0])  # cash 50 + 204.8 - 254.8 = 0
    assert _f(b, "T2H.5", "b26", "closing_cash").amount == D(0)
    assert [f.status for f in _three(b, "b26")] == ["known"] * 3


def test_missing_closing_cash_is_unchanged_and_not_the_negative_cash_reason():
    b, _ = _book([0, 500, 0], cash=None)
    assert all(f.limitation != NEG for f in _three(b, "b26"))


def test_reason_is_the_one_cpos_forecast_publishes():
    assert cp2g.NC_NEGATIVE_CASH == cpos_forecast.NEGATIVE_CASH == NEG


@pytest.mark.parametrize("direction", ["Above"])
def test_cp2h_net_leverage_trigger_on_negative_cash_year_is_unsettled_with_that_reason(direction):
    b, _ = _book([0, 500, 0])
    term = cp2h.TriggerTerm("A", "Downgrade", "Net debt to EBITDA", direction, "5x", D(5), "")
    test = cp2h._Test("r1", term, cp2h.METRICS[term.metric])
    assert test.reason(_f(b, "T2H.6", "b27", "net_leverage")) == (NEG, "missing")
    assert test.reason(_f(b, "T2H.6", "b26", "net_leverage")) is None  # settled: a number
