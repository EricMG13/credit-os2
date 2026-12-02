"""P05 sweep fixes in `deploy_workflow.owners.cp4c`: expected values are hand-written literals."""

from __future__ import annotations

import dataclasses
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from deploy_vii.business_context import Quote
from deploy_vii.contracts import Fact, Run, Source, Span
from deploy_vii.preparation import PreparedPack
from deploy_workflow.owners import cp4c as c
from deploy_workflow.owners.period_basis import DEFAULT_BASIS as B


def _fact(fid: str, label: str = "l", **kw: object) -> Fact:
    kw.setdefault("status", "known")
    return Fact(fact_id=fid, label=label, **kw)  # type: ignore[arg-type]


def _t410(metric: str, amount: D, **kw: object) -> Fact:
    base: dict[str, object] = {
        "table_id": "T4.10",
        "row_id": metric,
        "field": "v",
        "amount": amount,
        "unit": "MILLIONS",
        "currency": B.currency,
        "scale": D(1_000_000),
        "period": B.ltm_period,
    }
    base.update(kw)
    return _fact(f"T4.10.{metric}", f"{B.ltm_column} · {metric}", **base)


def _cp1(total_debt: Fact | None = None) -> c.Cp1Head:
    return c.Cp1Head(
        "accepted",
        (total_debt or _t410("total_debt", D(500)), _t410("ebitda", D(100))),
        "TLB",
        _fact(
            "T4.18.TLB.secured_status",
            table_id="T4.18",
            row_id="TLB",
            field="secured_status",
            text="SECURED",
        ),
        _fact(
            "T4.18.TLB.seniority",
            table_id="T4.18",
            row_id="TLB",
            field="seniority",
            text="SENIOR",
        ),
    )


def _cp2g() -> c.Cp2gHead:
    def e(case: str, year: str, n: int, amt: int) -> c.Cp2gEbitda:
        row = c.CASE_ROW[case]
        return c.Cp2gEbitda(
            case,
            year,
            _fact(
                f"T2H.4.{row}{n}.ebitda",
                "EBITDA",
                amount=D(amt),
                unit="MILLIONS",
                currency=B.currency,
                scale=D(1_000_000),
                period=f"{year}: 2026-01-01 to 2026-12-31",
            ),
        )

    ebitda = tuple(
        e(cs, f"FY{2026 + i}", 26 + i, a)
        for cs, amts in (("base", (120, 130, 140)), ("down", (90, 95, 100)))
        for i, a in enumerate(amts)
    )
    return c.Cp2gHead(
        "accepted",
        ebitda,
        _fact("T2H.7.b01.base_first", text="FY2026"),
        _fact("T2H.7.b01.down_first", text="FY2027"),
        _fact("T2H.3.d01.source", text="CP-2A T2B.1.s01.ebitda_decline"),
        _fact("T2H.3.d02.source", text="CP-2A T2B.1.s01.interest_increase"),
    )


def _cp2a(period: str = "Scenario") -> c.Cp2aHead:
    def a(name: str, **kw: object) -> Fact:
        return _fact(
            f"T2B.1.s01.{name}", table_id="T2B.1", row_id="s01", field=name, period=period, **kw
        )

    return c.Cp2aHead(
        "accepted",
        (
            a("name", text="Downside"),
            a("ebitda_decline", amount=D("0.25"), unit="decimal_fraction"),
            a("interest_increase", amount=D("0.1"), unit="decimal_fraction"),
        ),
    )


def _cp4() -> c.Cp4Head:
    return c.Cp4Head(
        "accepted",
        (
            _fact(
                "T4C.11.r1.facility_id",
                table_id="T4C.11",
                row_id="r1",
                field="facility_id",
                text="TLB",
            ),
            _fact(
                "T4C.11.r1.facility",
                table_id="T4C.11",
                row_id="r1",
                field="facility",
                text="Term Loan B",
            ),
            _fact("T4.10.r1.permits", table_id="T4.10", row_id="r1", field="permits", text="No"),
            _fact(
                "T4.10.r1.conditions",
                table_id="T4.10",
                row_id="r1",
                field="conditions",
                text=c._PINNED_CONDITIONS,
            ),
            _fact(c.CP4_RATING, text=c._PINNED_RATING),
        ),
    )


_PAGE = (
    "NORTHBRIDGE SYNTHETIC GROUP\nUSD; amounts in millions; unaudited.\n"
    "CONSOLIDATED BALANCE SHEET\n"
    f"Period end  Opening 2024-12-31  {B.bs_column}\nTrade payables  17  60\nTerm loan  400  500"
)


def _ctx(cp1: c.Cp1Head | None = None, cp2a: c.Cp2aHead | None = None) -> c.Cp4cContext:
    src = Source(
        source_id="financial",
        name="Financials",
        status="ready",
        sha256="a" * 64,
        spans=(Span(locator="page:4", text=_PAGE),),
        extraction_status="complete",
    )
    run = Run(
        run_id="r1", issuer_id="n", issuer_name="N", as_of=date(2026, 3, 1), case_kind="synthetic"
    )
    return c.Cp4cContext(
        pack=PreparedPack(run=run, sources=(src,)),
        cp1=cp1 or _cp1(),
        cp2a=cp2a or _cp2a(),
        cp2g=_cp2g(),
        cp4=_cp4(),
    )


def _claim(cid: str, name: str, kind: str, src: str, row: str | None = None) -> c.ClaimClass:
    return c.ClaimClass(
        class_id=cid,
        name=name,
        kind=kind,  # type: ignore[arg-type]
        rank=cid[-1],  # type: ignore[arg-type]
        amount_source=src,  # type: ignore[arg-type]
        amount_quote=None
        if row is None
        else Quote(source_id="financial", locator="page:4", quote=row),
        period_column=None if row is None else B.bs_column,
        support=(),
        rationale="r",
        category="Documentary Fact",
        limitation=None,
    )


def _submission(
    claims: tuple[c.ClaimClass, ...],
    plans: list[list[tuple[str, str]]],
    fulcrum: tuple[str, str, str] = ("c02", "c02", "c02"),
) -> c.RestructuringSubmission:
    def val(i: int, case: str, yr: str, m: str) -> c.Valuation:
        return c.Valuation(
            case_id=f"v{i:02d}",
            label=["base case", "downside case", "stress case"][i - 1],
            ebitda_case=case,  # type: ignore[arg-type]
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
    ful = tuple(
        c.FulcrumJudgment(
            case_id=f"v{i:02d}",
            class_ids=(fulcrum[i - 1],),
            rationale="r",
            category="Analyst Interpretation",
            limitation=None,
        )
        for i in (1, 2, 3)
    )
    plan = tuple(
        c.PlanJudgment(
            case_id=f"v{i:02d}",
            treatments=tuple(c.Treatment(class_id=a, treatment=t) for a, t in plans[i - 1]),
            rationale="r",
            category="Analyst Interpretation",
            limitation=None,
        )
        for i in (1, 2, 3)
    )
    return c.RestructuringSubmission(
        claims=claims,
        valuation=vals,
        fulcrum=ful,
        plan=plan,
        assessment=c.Assessment(
            rationale="r", category="Analyst Interpretation", confidence="Medium", limitation=None
        ),
        gaps=(),
    )


def _inputs(
    ctx: c.Cp4cContext, claims: tuple[c.ClaimClass, ...], plan_rows: list[tuple[str, str]]
) -> c.Cp4cInputs:
    return c.Cp4cInputs(context=ctx, submission=_submission(claims, [plan_rows] * 3))


def test_q28_two_classes_on_one_row_are_refused() -> None:
    c1 = _claim("c01", "Term loan", "secured_debt", "cp1_total_debt")
    c2 = _claim("c02", "Trade creditors", "unsecured_trade", "source_row", "Trade payables")
    c3 = _claim("c03", "Trade again", "other_liability", "source_row", "Trade payables")
    ok_plan = [
        ("c01", "Paid in full"),
        ("c02", "Receives reorganised equity"),
        ("equity", "No recovery"),
    ]
    two = [*ok_plan[:2], ("c03", "No recovery"), ok_plan[2]]
    ctx = _ctx()
    control = c.content_issues(_inputs(ctx, (c1, c2), ok_plan))
    dup = c.content_issues(_inputs(ctx, (c1, c2, c3), two))
    assert not any("same row" in x for x in control)
    assert [x for x in dup if "same row" in x] == [
        "claims[2]: c03 cites the same row as c02 (financial page:4 Trade payables)"
    ]


def test_q24_copied_decline_keeps_the_period_cp2a_states() -> None:
    stated = "LTM Q3 25: 2024-10-01 to 2025-09-30"
    c1 = _claim("c01", "Term loan", "secured_debt", "cp1_total_debt")
    c2 = _claim("c02", "Trade creditors", "unsecured_trade", "source_row", "Trade payables")
    paid = [("c01", "Paid in full"), ("c02", "Paid in full"), ("equity", "Equity retained")]
    cut = [
        ("c01", "Receives reorganised equity"),
        ("c02", "No recovery"),
        ("equity", "No recovery"),
    ]
    sub = _submission((c1, c2), [paid, cut, cut], ("equity", "c01", "c01"))
    ctx = _ctx(cp2a=_cp2a(stated))
    assert B.ltm_period != stated
    result = c.compute(c.Cp4cInputs(context=ctx, submission=sub))
    cells = {x.fact.fact_id: x.fact for x in result.cells}
    copied = cells["T4E.3.v02.ebitda_decline"]
    assert cells["T4E.1.u_cp2a.basis"].text == f"Base period {stated}"
    assert copied.period == stated
    assert copied.amount == D("0.25")


def _upstream(cp1: c.Cp1Head, cp2g: c.Cp2gHead | None = None) -> c.Upstream:
    return SimpleNamespace(cp1=cp1, cp2g=cp2g or _cp2g())  # type: ignore[return-value]


def test_q12_cp1_total_debt_not_usd_millions_is_refused() -> None:
    bad = _t410("total_debt", D(5000), unit="THOUSANDS", scale=D(1000), currency="EUR")
    want = (
        "CP-4C: CP-1 total_debt T4.10.total_debt must be USD MILLIONS at scale 1000000, "
        "not EUR THOUSANDS at scale 1000"
    )
    with pytest.raises(ValueError) as refused:
        c.select_cp1(_cp1(bad).t410, B)
    assert str(refused.value) == want
    assert c._selection_error(_upstream(_cp1(bad)), B) == want
    assert c._selection_error(_upstream(_cp1()), B) is None  # control: USD MILLIONS 1e6


def test_q12_cp2g_ebitda_not_usd_millions_is_refused() -> None:
    head = _cp2g()
    first = head.ebitda[0].fact
    bad = first.model_copy(update={"unit": "UNITS", "scale": D(1), "currency": "GBP"})
    ebitda = (dataclasses.replace(head.ebitda[0], fact=bad), *head.ebitda[1:])
    want = (
        f"CP-4C: CP-2G EBITDA {first.fact_id} must be USD MILLIONS at scale 1000000, "
        "not GBP UNITS at scale 1"
    )
    got = c._selection_error(_upstream(_cp1(), dataclasses.replace(head, ebitda=ebitda)), B)
    assert got == want


def _same_line_issues(second_quote: str) -> list[str]:
    c1 = _claim("c01", "Term loan", "secured_debt", "cp1_total_debt")
    c2 = _claim("c02", "Trade creditors", "unsecured_trade", "source_row", "Trade payables")
    c3 = _claim("c03", "Trade again", "other_liability", "source_row", second_quote)
    plan = [
        ("c01", "Paid in full"),
        ("c02", "Receives reorganised equity"),
        ("c03", "No recovery"),
        ("equity", "No recovery"),
    ]
    out = c.content_issues(_inputs(_ctx(), (c1, c2, c3), plan))
    return [x for x in out if "same row" in x]


def test_q28_round2_different_quotes_reaching_one_line_are_refused() -> None:
    assert _same_line_issues("Trade payables  17") == [
        "claims[2]: c03 cites the same row as c02 (financial page:4 Trade payables  17)"
    ]
    assert _same_line_issues("Trade payables  17  60") == [
        "claims[2]: c03 cites the same row as c02 (financial page:4 Trade payables  17  60)"
    ]
