"""P05-Q21: cp3c money cells keep two places; 0.425 US$ m is not spelled "0"."""

from datetime import date
from decimal import Decimal as D

from deploy_workflow.owners import cp3c as c
from deploy_workflow.owners.period_basis import DEFAULT_BASIS as B

M, LTM = "MILLIONS", B.ltm_period


def f1(tid, period, amt):
    return c.Cp1Fact(
        tid, period, "known", amount=D(str(amt)), unit=M, value_class="source", currency="USD"
    )


def t1(tid, period, text):
    return c.Cp1Fact(tid, period, "known", text=text, value_class="source")


def d(fid, amt=None, text=None, unit=None):
    return c.Cp2dFact(
        fid,
        "known",
        amount=None if amt is None else D(str(amt)),
        text=text,
        unit=unit,
        period="p",
        value_class="calculated",
        currency="USD" if amt is not None else None,
    )


sp = B.schedule_period
fac = c.FacilityTerms(
    "F1",
    "USD",
    t1("T4.18", sp, "Term loan"),
    t1("T4.18", sp, "SECURED"),
    t1("T4.18", sp, "SENIOR"),
    f1("T4.18", sp, 10),
)
cp1 = c.Cp1Operands(
    f1("T4.10", B.bs_period, 100),
    f1("T4.10", B.bs_period, 50),
    f1("T4.10", LTM, 80),
    f1("T4.10", LTM, -10),
    (fac,),
)
wall = (
    c.WallRow(
        "F1",
        d("T2E.4.r01.principal", 100, unit=M),
        d("T2E.4.r01.maturity", text="2027-06-30"),
        d("T2E.4.r01.months", 18, unit="months"),
        d("T2E.4.r01.inside", text="Yes"),
    ),
)
cp2d = c.Cp2dOperands(
    d("T2E.3.r03", 24, unit="months"),
    d("T2E.3.r01", 24, unit=M),
    d("T2E.5.r04", 30, unit=M),
    d("T2E.5.r07", 0, unit=M),
    wall,
)
paths = tuple(
    c.PathAssessment(
        kind=k,
        feasibility="Insufficient Information",
        category="Insufficient Information",
        text="Text here.",
        credit_implication="Implication here.",
        basis_refs=(),
        limitation="Not evidenced.",
    )
    for k in c.KINDS
)
sub = c.RefinancingRiskSubmission(
    repricing=c.StepUp(bps=50, rationale="Because."), repricing_absence=None, paths=paths
)


def _compute():
    return c.compute(
        c.Cp3cInputs(
            balance_date=date(2025, 12, 31),
            as_of=date(2026, 1, 10),
            currency="USD",
            cp1=cp1,
            cp2d=cp2d,
            submission=sub,
            offered={},
        )
    )


def test_subunit_money_cell_and_claim_keep_decimals():
    r = _compute()
    cells = {x.fact_id: x for t in r.tables for row in t.rows for x in row.cells}
    claim = next(x.text for x in r.claims if x.claim_id == "CP-3C-COST-01")
    added = cells["T3D.3.r06"]
    assert added.amount == D("0.425")  # hand: 85 x 50 / 10000
    assert added.shown == "0.43"  # two places, ROUND_HALF_UP
    assert "adds 0 US$ m" not in claim
    assert "adds 0.43 US$ m" in claim


def test_upstream_trace_keeps_two_places_like_the_cells():
    small_fac = c.FacilityTerms(
        "F1",
        "USD",
        t1("T4.18", sp, "Term loan"),
        t1("T4.18", sp, "SECURED"),
        t1("T4.18", sp, "SENIOR"),
        f1("T4.18", sp, "0.25"),
    )
    small_cp1 = c.Cp1Operands(
        cp1.cash_closing,
        cp1.undrawn_rcf,
        cp1.adjusted_ebitda,
        f1("T4.10", LTM, "-0.3"),
        (small_fac,),
    )
    small_wall = (
        c.WallRow(
            "F1",
            d("T2E.4.r01.principal", "0.4", unit=M),
            wall[0].maturity_date,
            wall[0].months,
            wall[0].inside_horizon,
        ),
    )
    small_cp2d = c.Cp2dOperands(
        cp2d.horizon, cp2d.run_rate, cp2d.minimum_cash, cp2d.funding_gap, small_wall
    )
    r = c.compute(
        c.Cp3cInputs(
            balance_date=date(2025, 12, 31),
            as_of=date(2026, 1, 10),
            currency="USD",
            cp1=small_cp1,
            cp2d=small_cp2d,
            submission=sub,
            offered={},
        )
    )
    rows = {x[0]: x for x in r.trace.rows}
    assert rows["cp2d.F1.principal"][3] == "0.40"
    assert rows["cash_interest"][3] == "(0.30)"
    assert rows["F1.annual_amortisation"][3] == "0.25"
