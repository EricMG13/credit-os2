"""Causal tests for H-01: sparse financing cash classifications and sparse add-backs."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from test_financial_workflow import financials, make_pack

from deploy_vii import financial_contracts as fc
from deploy_vii.contracts import Citation
from deploy_vii.financial_adapter import _accounts, _addbacks, _periods, kernel_registers
from deploy_vii.financial_reconciliation import reconcile_financials
from deploy_vii.financial_validation import validate_financial_review
from deploy_vii.model import history, statements
from deploy_vii.model.registers import Cp1Registers
from deploy_vii.model_readiness import assess_model_readiness
from deploy_vii.period_reconciliation import reconcile_periods
from deploy_vii.preparation import PreparedPack

CITE = Citation(source_id="S1", source_sha256="a" * 64, locator="p.1", quote="Sparse.")
COMP = fc.Disclosure(status="complete", explanation="Complete.", citations=(CITE,))
SCOPE: dict[str, Any] = {
    "currency": "USD",
    "unit": "MILLIONS",
    "accounting_basis": "IFRS",
    "entity_perimeter": "consolidated group",
}
_LEASE = "lease_payments_in_financing"
_FIN = frozenset({"cfs-lease-payments-in-financing", "cfs-interest-paid-in-financing"})
_PALL = (
    ("Q1_24", "2024", 1, "QUARTER", "2024-01-01", "2024-03-31", ()),
    ("Q2_24", "2024", 2, "QUARTER", "2024-04-01", "2024-06-30", ()),
    ("Q3_24", "2024", 3, "QUARTER", "2024-07-01", "2024-09-30", ()),
    ("Q4_24", "2024", 4, "QUARTER", "2024-10-01", "2024-12-31", ()),
    ("H1_24", "2024", 2, "YTD", "2024-01-01", "2024-06-30", ("Q1_24", "Q2_24")),
    ("FY_24", "2024", None, "FY", "2024-01-01", "2024-12-31", ("Q1_24", "Q2_24", "Q3_24", "Q4_24")),
    ("Q1_25", "2025", 1, "QUARTER", "2025-01-01", "2025-03-31", ()),
    ("Q2_25", "2025", 2, "QUARTER", "2025-04-01", "2025-06-30", ()),
    ("H1_25", "2025", 2, "YTD", "2025-01-01", "2025-06-30", ("Q1_25", "Q2_25")),
)
_Val = int | Literal["missing", "not_applicable"]
_Mode = Literal["absent", "not_applicable", "missing"]


def _obs(oid: str, val: _Val, cite: Citation = CITE) -> fc.Observation:
    ok = isinstance(val, int)
    return fc.Observation(
        observation_id=oid,
        status="known" if ok else val,
        amount=Decimal(val) if ok else None,
        citations=(cite,),
        reason=None if ok else str(val),
    )


def _ab(pid: str, val: _Val, cite: Citation = CITE) -> fc.AddbackObservation:
    rs: Literal["REALIZED", "NOT_STATED"] = "REALIZED" if isinstance(val, int) else "NOT_STATED"
    return fc.AddbackObservation(
        addback_id="restruct",
        addback_label="R",
        classification="RESTRUCTURING",
        realization_status=rs,
        display_priority=1,
        period_id=pid,
        value=_obs(f"ab-{pid}", val, cite),
        source_definition="O",
        classification_citations=(cite,),
    )


def _acct(m: str, pid: str, val: _Val) -> fc.AccountObservation:
    return fc.AccountObservation(metric_id=m, period_id=pid, value=_obs(f"{m}-{pid}", val))


def _frame(pdefs: tuple[Any, ...], sa: list[fc.AccountObservation], abs_r: tuple[Any, ...]) -> Any:
    ps = {
        **SCOPE,
        "audit_status": "unaudited",
        "expense_presentation": "by_function",
        "citations": (CITE,),
        "presentation_citations": (CITE,),
    }
    eb_cfo = {"Q1_25": (100, 80), "Q2_25": (110, 90), "H1_25": (210, 170)}
    d = date.fromisoformat
    keys = ("period_id", "fiscal_year", "fiscal_quarter", "period_type") + (
        "start_date",
        "end_date",
        "day_count",
        "component_period_ids",
    )
    periods = tuple(
        fc.FinancialPeriod(
            **dict(zip(keys, (p, fy, fq, pt, d(s), d(e), (d(e) - d(s)).days + 1, c), strict=True)),
            **ps,
        )
        for p, fy, fq, pt, s, e, c in pdefs
    )
    ms = ("revenue", "cogs", "opex_including_da", "depreciation_amortization", "cfo_ncfo")
    rows = [
        _acct(m, p[0], v)
        for p in pdefs
        for eb, cfo in (eb_cfo[p[0]] if len(pdefs) == 3 else (100, 80),)
        for m, v in zip(ms, (eb + 10, 0, -10, 0, cfo), strict=True)
    ] + sa
    b: dict[str, Any] = {
        **dict.fromkeys(["segments", "kpis", "facilities", "pro_forma", "segment_allocation"], ()),
        "book_id": "main",
        "periods": periods,
        "accounts": tuple(rows),
        "addbacks": abs_r,
        "addback_disclosure": COMP,
        "segment_disclosure": COMP,
        **SCOPE,
    }
    book = fc.FinancialBook(**b)
    regs = Cp1Registers(
        _periods(book), _accounts(book), _addbacks(book), (), (), (), (), "USD", "MILLIONS"
    )
    cols = history.historical_columns(regs)
    return statements.statement_frame(history.account_frame(regs, cols), cols, regs)


def _two_q(q2_ab: _Mode, q2_l: _Mode = "absent", q1_l: int | None = None) -> dict[str, Any]:
    sa = [_acct(_LEASE, "Q1_25", q1_l)] if q1_l is not None else []
    if q2_l != "absent":
        sa.append(_acct(_LEASE, "Q2_25", q2_l))
    abs_r = (_ab("Q1_25", 5),) + (() if q2_ab == "absent" else (_ab("Q2_25", q2_ab),))
    return _frame(_PALL[-3:], sa, abs_r)


def _patch(sl: fc.StatementLine, mode: str) -> fc.StatementLine | None:
    if sl.line_id not in _FIN:
        if sl.item_id == "ebitda_adjusted" and sl.period_id in ("q1-2025", "fy-2025"):
            v = sl.value.model_copy(update={"amount": (sl.value.amount or Decimal(0)) + 5})
            return sl.model_copy(update={"value": v})
        return sl
    if mode == "absent" or (mode == "missing_q2" and sl.period_id != "q2-2025"):
        return None if mode == "absent" else sl
    val: _Val = (
        -2
        if mode == "partial_known"
        and sl.item_id == _LEASE
        and sl.period_id in ("q1-2025", "fy-2025")
        else ("missing" if mode == "missing_q2" and sl.item_id == _LEASE else "not_applicable")
    )
    return sl.model_copy(
        update={"value": _obs(sl.value.observation_id, val, sl.value.citations[0])}
    )


def _wf(
    fin_mode: str = "absent", q2_ab: _Mode = "absent"
) -> tuple[PreparedPack, fc.FinancialReview]:
    pack = make_pack()
    raw = financials(pack)["financial"]
    raw["pack_sha256"] = pack.content_hash()
    raw["books"][0].update(SCOPE)
    for p in raw["books"][0]["periods"]:
        p.update(SCOPE)
    rev = fc.FinancialReview.model_validate_json(json.dumps(raw))
    book = rev.books[0]
    cite = book.statement_lines[0].value.citations[0]
    lines = tuple(x for sl in book.statement_lines if (x := _patch(sl, fin_mode)) is not None)
    abs_r = (_ab("q1-2025", 5, cite), _ab("fy-2025", 5, cite)) + (
        (_ab("q2-2025", q2_ab, cite),) if q2_ab != "absent" else ()
    )
    return pack, rev.model_copy(
        update={"books": (book.model_copy(update={"statement_lines": lines, "addbacks": abs_r}),)}
    )


def _checks(pack: PreparedPack, rev: fc.FinancialReview) -> tuple[Any, ...]:
    c1 = reconcile_financials(pack, rev, "consolidated").checks
    return (*c1, *reconcile_periods(pack, rev, "consolidated").checks)


def _fy(checks: tuple[Any, ...]) -> list[Any]:
    return [c for c in checks if c.check_type == "FY_QUARTERS" and c.metric_id == _LEASE]


def _ready(pack: PreparedPack, rev: fc.FinancialReview) -> Any:
    assert validate_financial_review(pack, rev) == ()
    return assess_model_readiness(pack, rev, "consolidated").readiness


def test_h01_two_quarter_answer_key() -> None:
    expected = (("Q:Q1_25", 105, 80), ("Q:Q2_25", 110, 90), ("YTD:H1_25", 215, 170))
    sparse_modes: tuple[_Mode, ...] = ("absent", "not_applicable")
    for q2_ab in sparse_modes:
        for q2_l in sparse_modes:
            f = _two_q(q2_ab, q2_l)
            for col, eb, cfo in expected:
                assert (f[col]["adjusted_ebitda"].value, f[col]["cfo_adjusted"].value) == (eb, cfo)
    for q2_l in sparse_modes:
        f = _two_q("absent", q2_l, q1_l=-2)
        c = (f["Q:Q1_25"]["cfo_adjusted"].value, f["Q:Q2_25"]["cfo_adjusted"].value)
        assert (c, f["YTD:H1_25"]["cfo_adjusted"].value) == ((78, 90), 168)
    f_ab, f_fn = _two_q("missing"), _two_q("absent", "missing")
    for col in ("Q:Q2_25", "YTD:H1_25"):
        assert f_ab[col]["adjusted_ebitda"].reason == "COMPONENT_MISSING"
        assert f_fn[col]["cfo_adjusted"].reason == "COMPONENT_MISSING"


def test_h01_ltm_explicit_not_applicable_computes_while_absent_fails_closed() -> None:
    q1 = [_acct(_LEASE, "Q1_25", -2)]
    na_l = q1 + [_acct(_LEASE, p[0], "not_applicable") for p in _PALL if p[0] != "Q1_25"]
    na_ab = tuple(_ab(p[0], 5 if p[0] == "Q1_25" else "not_applicable") for p in _PALL)
    ok = _frame(_PALL, na_l, na_ab)["LTM:H1_25"]
    assert (ok["adjusted_ebitda"].value, ok["cfo_adjusted"].value) == (405, 318)
    abs_ = _frame(_PALL, q1, (_ab("Q1_25", 5),))["LTM:H1_25"]
    assert abs_["adjusted_ebitda"].reason == "COMPONENT_MISSING" == abs_["cfo_adjusted"].reason


def test_h01_readiness_and_reconciliations_accept_sparse_rows() -> None:
    eb_b = "ADJUSTED_EBITDA_BRIDGE"
    sparse_modes: tuple[_Mode, ...] = ("absent", "not_applicable")
    for fin_mode in ("absent", "not_applicable", "partial_known"):
        for q2_ab in sparse_modes:
            pack, review = _wf(fin_mode=fin_mode, q2_ab=q2_ab)
            assert _ready(pack, review).status == "ready"
            checks = _checks(pack, review)
            assert not [c for c in checks if c.check_type == eb_b and c.status == "BLOCK"]
            if fin_mode == "partial_known":
                assert all(c.status == "PASS" for c in _fy(checks)) and _fy(checks)


def test_h01_missing_sparse_rows_block_readiness_and_fail_closed() -> None:
    r_ab = _ready(*_wf(q2_ab="missing"))
    assert r_ab.status == "blocked" and "addback:restruct" in r_ab.missing_metric_ids
    pack_fn, rev_fn = _wf(fin_mode="missing_q2")
    r_fn = _ready(pack_fn, rev_fn)
    assert r_fn.status == "blocked" and f"acct:{_LEASE}" in r_fn.missing_metric_ids
    fy = _fy(_checks(pack_fn, rev_fn))
    assert len(fy) == 2 and all(c.status == "BLOCK" for c in fy)
    regs = kernel_registers(pack_fn, rev_fn, "consolidated")
    cols = history.historical_columns(regs)
    sf = statements.statement_frame(history.account_frame(regs, cols), cols, regs)
    assert sf["Q:q2-2025"]["cfo_adjusted"].reason == "COMPONENT_MISSING"
