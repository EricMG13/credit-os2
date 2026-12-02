"""Pin and structure tests of the cp4c T4E.5 / T4E.7 / T4E.9 composers (P05 R02, refactoring).

Oracle: no documented oracle covers these cells, so the expected literals are a characterisation
of the
pre-refactor output, each figure hand-derived from the fixture inputs (waterfall arithmetic,
comments
below). Fixture: claims c01 = 500 (CP-1 total debt, secured), c02 = 60 (trade payables, closing
balance); total claims 560. Valuations (EBITDA x multiple): v01 base FY2026 120 x 6 = 720, v02 down
FY2026 90 x 5 = 450, v03 down FY2027 95 x 2 = 190 (the stress case). All amounts are USD MILLIONS.
"""

import ast
import hashlib
import re
import subprocess
import sys
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from deploy_vii.business_context import Quote
from deploy_vii.contracts import Fact, Run, Source, Span
from deploy_vii.preparation import PreparedPack
from deploy_workflow.owners import cp4c as c
from deploy_workflow.owners.period_basis import DEFAULT_BASIS as B

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src/deploy_workflow/owners/cp4c.py"
_PREFIXES = ("T4E.5", "T4E.7", "T4E.9")
_MISSING = "Not calculable: EBITDA was not reported"


def _fact(fid, label="l", **kw):
    kw.setdefault("status", "known")
    return Fact(fact_id=fid, label=label, **kw)


def _money(**kw):
    return {"unit": "MILLIONS", "scale": D(1000000), "currency": "USD", **kw}


def _t410(metric, amount):
    return _fact(
        f"T4.10.{metric}",
        f"{B.ltm_column} · {metric}",
        table_id="T4.10",
        row_id=metric,
        field="v",
        amount=amount,
        period=B.ltm_period,
        **_money(),
    )


def _ebitda(case, year, n, amt, missing):
    fid = f"T2H.4.{c.CASE_ROW[case]}{n}.ebitda"
    period = f"{year}: 2026-01-01 to 2026-12-31"
    if missing:
        return c.Cp2gEbitda(
            case, year, _fact(fid, "EBITDA", status="missing", limitation=_MISSING, period=period)
        )
    return c.Cp2gEbitda(case, year, _fact(fid, "EBITDA", amount=amt, period=period, **_money()))


def _inputs(missing_v02):
    cp1 = c.Cp1Head(
        "accepted",
        (_t410("total_debt", D(500)), _t410("ebitda", D(100))),
        "TLB",
        _fact(
            "T4.18.TLB.secured_status",
            table_id="T4.18",
            row_id="TLB",
            field="secured_status",
            text="SECURED",
        ),
        _fact(
            "T4.18.TLB.seniority", table_id="T4.18", row_id="TLB", field="seniority", text="SENIOR"
        ),
    )
    amts = (("base", (120, 130, 140)), ("down", (90, 95, 100)))
    ebitda = tuple(
        _ebitda(cs, f"FY{2026 + i}", 26 + i, D(a), missing_v02 and (cs, i) == ("down", 0))
        for cs, row in amts
        for i, a in enumerate(row)
    )
    g = c.Cp2gHead(
        "accepted",
        ebitda,
        _fact("T2H.7.b01.base_first", text="FY2026"),
        _fact("T2H.7.b01.down_first", text="FY2027"),
        _fact("T2H.3.d01.source", text="CP-2A T2B.1.s01.ebitda_decline"),
        _fact("T2H.3.d02.source", text="CP-2A T2B.1.s01.interest_increase"),
    )

    def a(name, **kw):
        return _fact(
            f"T2B.1.s01.{name}", table_id="T2B.1", row_id="s01", field=name, period="Scenario", **kw
        )

    cp2a = c.Cp2aHead(
        "accepted",
        (
            a("name", text="Downside"),
            a("ebitda_decline", amount=D("0.25"), unit="decimal_fraction"),
            a("interest_increase", amount=D("0.1"), unit="decimal_fraction"),
        ),
    )

    def cp4f(fid, **kw):
        return _fact(
            fid,
            table_id=fid.split(".")[0] + "." + fid.split(".")[1],
            row_id="r1",
            field=fid.split(".")[3],
            **kw,
        )

    cp4 = c.Cp4Head(
        "accepted",
        (
            cp4f("T4C.11.r1.facility_id", text="TLB"),
            cp4f("T4C.11.r1.facility", text="Term Loan B"),
            cp4f("T4.10.r1.permits", text="No"),
            cp4f("T4.10.r1.conditions", text=c._PINNED_CONDITIONS),
            _fact(c.CP4_RATING, text=c._PINNED_RATING),
        ),
    )
    page = (
        "NORTHBRIDGE SYNTHETIC GROUP\nUSD; amounts in millions; unaudited.\n"
        "CONSOLIDATED BALANCE SHEET\n"
        f"Period end  Opening 2024-12-31  {B.bs_column}\n"
        "Trade payables  17  60\nTerm loan  400  500"
    )
    src = Source(
        source_id="financial",
        name="Financials",
        status="ready",
        sha256="a" * 64,
        spans=(Span(locator="page:4", text=page),),
        extraction_status="complete",
    )
    run = Run(
        run_id="r1", issuer_id="n", issuer_name="N", as_of=date(2026, 3, 1), case_kind="synthetic"
    )
    ctx = c.Cp4cContext(
        pack=PreparedPack(run=run, sources=(src,)), cp1=cp1, cp2a=cp2a, cp2g=g, cp4=cp4
    )

    def cl(cid, name, kind, rank, source, **kw):
        return c.ClaimClass(
            class_id=cid,
            name=name,
            kind=kind,
            rank=rank,
            amount_source=source,
            amount_quote=kw.get("q"),
            period_column=kw.get("col"),
            support=(),
            rationale="r",
            category="Documentary Fact",
            limitation=None,
        )

    claims = (
        cl("c01", "Term loan", "secured_debt", "1", "cp1_total_debt"),
        cl(
            "c02",
            "Trade creditors",
            "unsecured_trade",
            "2",
            "source_row",
            q=Quote(source_id="financial", locator="page:4", quote="Trade payables"),
            col=B.bs_column,
        ),
    )

    def val(i, case, yr, m):
        return c.Valuation(
            case_id=f"v{i:02d}",
            label=["base case", "downside case", "stress case"][i - 1],
            ebitda_case=case,
            ebitda_year=yr,
            multiple=m,
            rationale="r",
            category="Analyst Interpretation",
            limitation=None,
        )

    vals = (
        val(1, "base", "FY2026", "6"),
        val(2, "down", "FY2026", "5"),
        val(3, "down", "FY2027", "2"),
    )

    def fj(i, ids):
        return c.FulcrumJudgment(
            case_id=f"v{i:02d}",
            class_ids=ids,
            rationale="r",
            category="Analyst Interpretation",
            limitation=None,
        )

    def pj(i, tr):
        return c.PlanJudgment(
            case_id=f"v{i:02d}",
            treatments=tuple(c.Treatment(class_id=x, treatment=y) for x, y in tr),
            rationale="r",
            category="Analyst Interpretation",
            limitation=None,
        )

    broke = [
        ("c01", "Receives reorganised equity"),
        ("c02", "No recovery"),
        ("equity", "No recovery"),
    ]
    if missing_v02:
        ful2, plan2 = fj(2, ()), pj(2, [(k, "Not determined") for k in ("c01", "c02", "equity")])
    else:
        ful2, plan2 = fj(2, ("c01",)), pj(2, broke)
    sub = c.RestructuringSubmission(
        claims=claims,
        valuation=vals,
        fulcrum=(fj(1, ("equity",)), ful2, fj(3, ("c01",))),
        plan=(
            pj(
                1, [("c01", "Paid in full"), ("c02", "Paid in full"), ("equity", "Equity retained")]
            ),
            plan2,
            pj(3, broke),
        ),
        assessment=c.Assessment(
            rationale="r", category="Analyst Interpretation", confidence="Medium", limitation=None
        ),
        gaps=(),
    )
    return c.Cp4cInputs(context=ctx, submission=sub)


def _cells(result):
    """(fact_id, amount, text, unit, period, status, limitation, currency) of the T4E cells."""
    return [
        (
            f.fact_id,
            None if f.amount is None else str(f.amount),
            f.text,
            f.unit,
            f.period,
            f.status,
            f.limitation,
            f.currency,
        )
        for f in (x.fact for x in result.cells)
        if f.fact_id.startswith(_PREFIXES)
    ]


def _digest(result):
    return hashlib.sha256(repr(result.cells).encode()).hexdigest()


# Scenario A, all three valuations settled.
# T4E.5 recovery: v01 720 covers 560 -> 1 and 1; v02 450: c01 450/500 = 0.9, c02 0; v03 190: c01
# 190/500 = 0.38, c02 0.
# vs_first_pp = (recovery - v01 recovery) x 100: v02 c01 (0.9-1)x100 = -10, c02 -100; v03 c01
# (0.38-1)x100 = -62, c02 -100.
# The v01 rows are the base, not_applicable, with the gap period the LTM period (the module's
# quirk); the equity
# rows have no claim amount, so no recovery.
# T4E.7 ev_cover = EV / total claims: 720/560 = 9/7 = 1.285714...; 450/560 = 0.8035714...; 190/560
# = 0.3392857...
# break_multiple = claims through the fulcrum rank / EBITDA: v02 500/90 = 5.5555...; v03 500/95 =
# 5.2631578...;
# v01 breaks at equity, so not applicable.
# T4E.9: ev 720/450/190, total claims 560, creditor distributions 560/450/190, residual to equity
# 160/0/0,
# balance = ev - distributions - residual = 0 each.
EXPECTED_A = [
    (
        "T4E.5.v01c01.recovery",
        "1",
        None,
        "PERCENT",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v01c01.vs_first_pp",
        None,
        None,
        "pp",
        "LTM Q4 25: 2025-01-01 to 2025-12-31",
        "not_applicable",
        "The first valuation is the comparison base",
        None,
    ),
    (
        "T4E.5.v01c02.recovery",
        "1",
        None,
        "PERCENT",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v01c02.vs_first_pp",
        None,
        None,
        "pp",
        "LTM Q4 25: 2025-01-01 to 2025-12-31",
        "not_applicable",
        "The first valuation is the comparison base",
        None,
    ),
    (
        "T4E.5.v01eq.recovery",
        None,
        None,
        "PERCENT",
        "FY2026: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "Equity has no claim amount, so no recovery percentage",
        None,
    ),
    (
        "T4E.5.v01eq.vs_first_pp",
        None,
        None,
        "pp",
        "FY2026: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "Equity has no claim amount, so no recovery percentage",
        None,
    ),
    (
        "T4E.5.v02c01.recovery",
        "0.9",
        None,
        "PERCENT",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v02c01.vs_first_pp",
        "-10",
        None,
        "pp",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v02c02.recovery",
        "0",
        None,
        "PERCENT",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v02c02.vs_first_pp",
        "-100",
        None,
        "pp",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v02eq.recovery",
        None,
        None,
        "PERCENT",
        "FY2026: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "Equity has no claim amount, so no recovery percentage",
        None,
    ),
    (
        "T4E.5.v02eq.vs_first_pp",
        None,
        None,
        "pp",
        "FY2026: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "Equity has no claim amount, so no recovery percentage",
        None,
    ),
    (
        "T4E.5.v03c01.recovery",
        "0.38",
        None,
        "PERCENT",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v03c01.vs_first_pp",
        "-62",
        None,
        "pp",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v03c02.recovery",
        "0",
        None,
        "PERCENT",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v03c02.vs_first_pp",
        "-100",
        None,
        "pp",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v03eq.recovery",
        None,
        None,
        "PERCENT",
        "FY2027: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "Equity has no claim amount, so no recovery percentage",
        None,
    ),
    (
        "T4E.5.v03eq.vs_first_pp",
        None,
        None,
        "pp",
        "FY2027: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "Equity has no claim amount, so no recovery percentage",
        None,
    ),
    (
        "T4E.7.v01.value_break",
        None,
        "Equity (every creditor class is paid in full)",
        None,
        None,
        "known",
        None,
        None,
    ),
    ("T4E.7.v01.analyst_fulcrum", None, "Equity", None, None, "known", None, None),
    ("T4E.7.v01.agreement", None, "Agrees with the waterfall", None, None, "known", None, None),
    (
        "T4E.7.v01.ev_cover",
        "1.2857142857142857142857142857142857143",
        None,
        "MULTIPLE",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.7.v01.break_multiple",
        None,
        None,
        "MULTIPLE",
        "FY2026: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "No creditor class is impaired",
        None,
    ),
    (
        "T4E.9.v01.ev",
        "720",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v01.total_claims",
        "560",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v01.creditor_distributions",
        "560",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v01.equity_residual",
        "160",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v01.balance",
        "0",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    ("T4E.7.v02.value_break", None, "Term loan", None, None, "known", None, None),
    ("T4E.7.v02.analyst_fulcrum", None, "Term loan", None, None, "known", None, None),
    ("T4E.7.v02.agreement", None, "Agrees with the waterfall", None, None, "known", None, None),
    (
        "T4E.7.v02.ev_cover",
        "0.80357142857142857142857142857142857143",
        None,
        "MULTIPLE",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.7.v02.break_multiple",
        "5.5555555555555555555555555555555555556",
        None,
        "MULTIPLE",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.9.v02.ev",
        "450",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v02.total_claims",
        "560",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v02.creditor_distributions",
        "450",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v02.equity_residual",
        "0",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v02.balance",
        "0",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    ("T4E.7.v03.value_break", None, "Term loan", None, None, "known", None, None),
    ("T4E.7.v03.analyst_fulcrum", None, "Term loan", None, None, "known", None, None),
    ("T4E.7.v03.agreement", None, "Agrees with the waterfall", None, None, "known", None, None),
    (
        "T4E.7.v03.ev_cover",
        "0.33928571428571428571428571428571428571",
        None,
        "MULTIPLE",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.7.v03.break_multiple",
        "5.2631578947368421052631578947368421053",
        None,
        "MULTIPLE",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.9.v03.ev",
        "190",
        None,
        "MILLIONS",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v03.total_claims",
        "560",
        None,
        "MILLIONS",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v03.creditor_distributions",
        "190",
        None,
        "MILLIONS",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v03.equity_residual",
        "0",
        None,
        "MILLIONS",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v03.balance",
        "0",
        None,
        "MILLIONS",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
]

# Scenario B: the down FY2026 EBITDA is missing, so v02 has no EV: every v02 figure is missing
# with that
# reason (never 0), its total claims stay 560, the v01 base still gives not_applicable, and v03 is
# as in A.
EXPECTED_B = [
    (
        "T4E.5.v01c01.recovery",
        "1",
        None,
        "PERCENT",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v01c01.vs_first_pp",
        None,
        None,
        "pp",
        "LTM Q4 25: 2025-01-01 to 2025-12-31",
        "not_applicable",
        "The first valuation is the comparison base",
        None,
    ),
    (
        "T4E.5.v01c02.recovery",
        "1",
        None,
        "PERCENT",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v01c02.vs_first_pp",
        None,
        None,
        "pp",
        "LTM Q4 25: 2025-01-01 to 2025-12-31",
        "not_applicable",
        "The first valuation is the comparison base",
        None,
    ),
    (
        "T4E.5.v01eq.recovery",
        None,
        None,
        "PERCENT",
        "FY2026: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "Equity has no claim amount, so no recovery percentage",
        None,
    ),
    (
        "T4E.5.v01eq.vs_first_pp",
        None,
        None,
        "pp",
        "FY2026: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "Equity has no claim amount, so no recovery percentage",
        None,
    ),
    (
        "T4E.5.v02c01.recovery",
        None,
        None,
        "PERCENT",
        "FY2026: 2026-01-01 to 2026-12-31",
        "missing",
        "Not calculable: EBITDA was not reported",
        None,
    ),
    (
        "T4E.5.v02c01.vs_first_pp",
        None,
        None,
        "pp",
        "LTM Q4 25: 2025-01-01 to 2025-12-31",
        "missing",
        "Not calculable: EBITDA was not reported",
        None,
    ),
    (
        "T4E.5.v02c02.recovery",
        None,
        None,
        "PERCENT",
        "FY2026: 2026-01-01 to 2026-12-31",
        "missing",
        "Not calculable: EBITDA was not reported",
        None,
    ),
    (
        "T4E.5.v02c02.vs_first_pp",
        None,
        None,
        "pp",
        "LTM Q4 25: 2025-01-01 to 2025-12-31",
        "missing",
        "Not calculable: EBITDA was not reported",
        None,
    ),
    (
        "T4E.5.v02eq.recovery",
        None,
        None,
        "PERCENT",
        "FY2026: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "Equity has no claim amount, so no recovery percentage",
        None,
    ),
    (
        "T4E.5.v02eq.vs_first_pp",
        None,
        None,
        "pp",
        "FY2026: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "Equity has no claim amount, so no recovery percentage",
        None,
    ),
    (
        "T4E.5.v03c01.recovery",
        "0.38",
        None,
        "PERCENT",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v03c01.vs_first_pp",
        "-62",
        None,
        "pp",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v03c02.recovery",
        "0",
        None,
        "PERCENT",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v03c02.vs_first_pp",
        "-100",
        None,
        "pp",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.5.v03eq.recovery",
        None,
        None,
        "PERCENT",
        "FY2027: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "Equity has no claim amount, so no recovery percentage",
        None,
    ),
    (
        "T4E.5.v03eq.vs_first_pp",
        None,
        None,
        "pp",
        "FY2027: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "Equity has no claim amount, so no recovery percentage",
        None,
    ),
    (
        "T4E.7.v01.value_break",
        None,
        "Equity (every creditor class is paid in full)",
        None,
        None,
        "known",
        None,
        None,
    ),
    ("T4E.7.v01.analyst_fulcrum", None, "Equity", None, None, "known", None, None),
    ("T4E.7.v01.agreement", None, "Agrees with the waterfall", None, None, "known", None, None),
    (
        "T4E.7.v01.ev_cover",
        "1.2857142857142857142857142857142857143",
        None,
        "MULTIPLE",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.7.v01.break_multiple",
        None,
        None,
        "MULTIPLE",
        "FY2026: 2026-01-01 to 2026-12-31",
        "not_applicable",
        "No creditor class is impaired",
        None,
    ),
    (
        "T4E.9.v01.ev",
        "720",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v01.total_claims",
        "560",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v01.creditor_distributions",
        "560",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v01.equity_residual",
        "160",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v01.balance",
        "0",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.7.v02.value_break",
        None,
        None,
        None,
        None,
        "missing",
        "Not calculable: EBITDA was not reported",
        None,
    ),
    ("T4E.7.v02.analyst_fulcrum", None, "None named", None, None, "known", None, None),
    ("T4E.7.v02.agreement", None, "Value break not determinable", None, None, "known", None, None),
    (
        "T4E.7.v02.ev_cover",
        None,
        None,
        "MULTIPLE",
        "FY2026: 2026-01-01 to 2026-12-31",
        "missing",
        "Not calculable: EBITDA was not reported",
        None,
    ),
    (
        "T4E.7.v02.break_multiple",
        None,
        None,
        "MULTIPLE",
        "FY2026: 2026-01-01 to 2026-12-31",
        "missing",
        "Not calculable: EBITDA was not reported",
        None,
    ),
    (
        "T4E.9.v02.ev",
        None,
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "missing",
        "Not calculable: EBITDA was not reported",
        None,
    ),
    (
        "T4E.9.v02.total_claims",
        "560",
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v02.creditor_distributions",
        None,
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "missing",
        "Not calculable: EBITDA was not reported",
        None,
    ),
    (
        "T4E.9.v02.equity_residual",
        None,
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "missing",
        "Not calculable: EBITDA was not reported",
        None,
    ),
    (
        "T4E.9.v02.balance",
        None,
        None,
        "MILLIONS",
        "FY2026: 2026-01-01 to 2026-12-31",
        "missing",
        "Not calculable: EBITDA was not reported",
        None,
    ),
    ("T4E.7.v03.value_break", None, "Term loan", None, None, "known", None, None),
    ("T4E.7.v03.analyst_fulcrum", None, "Term loan", None, None, "known", None, None),
    ("T4E.7.v03.agreement", None, "Agrees with the waterfall", None, None, "known", None, None),
    (
        "T4E.7.v03.ev_cover",
        "0.33928571428571428571428571428571428571",
        None,
        "MULTIPLE",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.7.v03.break_multiple",
        "5.2631578947368421052631578947368421053",
        None,
        "MULTIPLE",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        None,
    ),
    (
        "T4E.9.v03.ev",
        "190",
        None,
        "MILLIONS",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v03.total_claims",
        "560",
        None,
        "MILLIONS",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v03.creditor_distributions",
        "190",
        None,
        "MILLIONS",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v03.equity_residual",
        "0",
        None,
        "MILLIONS",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
    (
        "T4E.9.v03.balance",
        "0",
        None,
        "MILLIONS",
        "FY2027: 2026-01-01 to 2026-12-31",
        "known",
        None,
        "USD",
    ),
]

_ORDER_ROWS = {
    "T4E.5": [
        "v01c01",
        "v01c02",
        "v01eq",
        "v02c01",
        "v02c02",
        "v02eq",
        "v03c01",
        "v03c02",
        "v03eq",
    ],
    "T4E.7": ["v01", "v02", "v03"],
    "T4E.9": ["v01", "v02", "v03"],
}
# sha256 of repr(result.cells) at the pre-refactor commit: a regression guard, not an oracle.
_HASH_A = "ab7fbb4d049dbab4fc94bdd1c9f9169a2fc5fd7b9bdd3b50e2afb81f4ab0ec76"
_HASH_B = "f1f8ba4f13ec8430872f57cacd807cb1c876ed766533689e51874407356a24f9"


def _check(result, expected):
    assert _cells(result) == expected
    got = {
        t.table_id: [r.row_id for r in t.rows] for t in result.tables if t.table_id in _ORDER_ROWS
    }
    assert got == _ORDER_ROWS


def test_t4e_cells_pinned_all_settled():
    result = c.compute(_inputs(False))
    _check(result, EXPECTED_A)
    assert _digest(result) == _HASH_A


def test_t4e_cells_pinned_with_missing_ebitda():
    result = c.compute(_inputs(True))
    _check(result, EXPECTED_B)
    assert _digest(result) == _HASH_B


def test_missing_is_distinct_from_zero():
    a = {x[0]: x for x in _cells(c.compute(_inputs(False)))}
    b = {x[0]: x for x in _cells(c.compute(_inputs(True)))}
    assert a["T4E.5.v02c02.recovery"][1] == "0" and a["T4E.5.v02c02.recovery"][5] == "known"
    assert b["T4E.5.v02c02.recovery"][1] is None and b["T4E.5.v02c02.recovery"][5] == "missing"
    assert b["T4E.5.v02c02.vs_first_pp"][4] == B.ltm_period  # the gap carries the LTM period


_FUNCS = ("_fulcrum_and_totals", "_allocation", "_t4e7_row", "_t4e9_row", "_vs_first")


def test_composers_pass_complexity_rules():
    tree = ast.parse(_SRC.read_text())
    lines = {
        n.name: n.lineno
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name in _FUNCS
    }
    assert set(lines) == set(_FUNCS), f"missing functions: {set(_FUNCS) - set(lines)}"
    out = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--config",
            "tools/ruff-gate.toml",
            "--output-format",
            "concise",
            str(_SRC),
        ],
        capture_output=True,
        text=True,
        cwd=_ROOT,
        check=False,
    ).stdout
    bad = []
    for line in out.splitlines():
        m = re.match(r".+?:(\d+):\d+: (PLR09\d\d|C901) ", line)
        if m and int(m.group(1)) in lines.values():
            bad.append(line)
    assert not bad, bad
