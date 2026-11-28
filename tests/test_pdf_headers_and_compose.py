"""Regression tests for pdf_headers (H-03, M-4) and statement_compose (H-05, H-1, M-5)."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any, Literal

import pytest

from deploy_vii.statement_extract import ExtractedLine, ExtractedTable
from deploy_workflow import statement_compose as sc
from deploy_workflow.financial_workflow import _spec_row
from deploy_workflow.pdf_headers import _complete_dates_duration_header, mapping_headers

_T = "Consolidated Statements of Income\n"
_K = Literal["detail", "subtotal", "total"]
_EXP = ("Three Months Ended December 31 | Year Ended December 31", "2024 | 2023")
_FY = ("FY 2024-12-31 | FY 2023-12-31",)


def test_duration_and_mixed_headers() -> None:
    for hdr, expected in (
        ("Three Months Ended December 31   Year Ended December 31\n2024    2023", _EXP),
        ("Year Ended December 31\n2024    2023", _FY),
        ("Year Ended December 31   Twelve Months Ended December 31\n2024   2023", _FY),
    ):
        assert mapping_headers(f"{_T}{hdr}\nR 1 2", first_data_line=4, statement="IS") == expected
    h = mapping_headers(
        f"{_T}Twelve Months Ended December 31   Three Months Ended December 31\n2024   2023\nR",
        first_data_line=4,
        statement="IS",
    )
    assert h == ("Year Ended December 31 | Three Months Ended December 31", "2024 | 2023")
    assert _spec_row(h, 0) == [
        ("flow", "FY", "2024-12-31", "12"),
        ("flow", "QUARTER", "2023-12-31", "3"),
    ]


def test_complete_dates_mixed_and_bs_residue_rejection() -> None:
    full = f"{_T}Three Months Ended December 31, 2024   Year Ended December 31, 2023\nR 1 2"
    hdr = mapping_headers(full, first_data_line=3, statement="IS")
    assert hdr == _EXP and _spec_row(hdr, 0) == [
        ("flow", "QUARTER", "2024-12-31", "3"),
        ("flow", "FY", "2023-12-31", "12"),
    ]
    assert _complete_dates_duration_header(
        "Twelve Months Ended December 31, 2024", ["2024-12-31"]
    ) == ("FY 2024-12-31",)
    span = "Three Months Ended December 31   Year Ended December 31"
    assert _complete_dates_duration_header(span, ["2024-12-31", "2023-12-31"]) == _EXP
    bs = (
        "Consolidated Balance Sheets\n"
        "Three Months Ended December 31, 2024   Year Ended December 31, 2023\nCash"
    )
    assert mapping_headers(bs, first_data_line=3, statement="BS") is None


def _compose(
    lid: str, *, col: str = "FY_2024", ocr: bool = True, **extra: object
) -> sc.Composition:
    spec: list[tuple[str, str, str, str, _K]] = [
        ("Cash", "100", "bs_cash", "cash", "detail"),
        ("Total assets", "100", lid, sc.TOTAL_ASSETS, "total"),
        ("Total liabilities", "60", "bs_liab", sc.TOTAL_LIABILITIES, "total"),
        ("Total equity", "40", "bs_eq", sc.TOTAL_EQUITY, "total"),
        ("Total liabilities and equity", "100", "bs_le", sc.TOTAL_LIABILITIES_AND_EQUITY, "total"),
    ]
    rows = tuple(
        ExtractedLine("page:1", i, lbl, (v,), (Decimal(v),), 0, None)
        for i, (lbl, v, *_) in enumerate(spec, 1)
    )
    rmap = {i: sc.RowJudgment(x, item, k, "signed") for i, (_, _, x, item, k) in enumerate(spec, 1)}
    tbl = ExtractedTable("page:1", ("December 31, 2024",), rows, source_id="S1")
    fn: Callable[..., sc.Composition] = sc.compose_unit
    return fn(
        tbl,
        source_id="S1",
        source_sha256="a" * 64,
        unit_locator="page:1",
        kind="BS",
        column_periods=(col,),
        row_map=rmap,
        declared_periods={"FY_2024"},
        ocr=ocr,
        ocr_verified=True,
        **extra,
    )


def test_ocr_bs_contract_refused_and_undeclared_columns_fail_closed() -> None:
    res = _compose("")
    assert sc.BS_LIABILITIES_PLUS_EQUITY not in res.checks_applied
    assert sc.BS_LIABILITIES_PLUS_EQUITY in dict(res.checks_not_applied)
    assert any(x.label == "Total assets" and x.reason == sc.REFUSED for x in res.left_to_model)
    assert res.lines == () and any(x.reason == sc.OCR_UNCHECKED for x in res.left_to_model)
    res_u = _compose("bs_a", col="UNDECLARED")
    assert sc.BS_LIABILITIES_PLUS_EQUITY not in res_u.checks_applied
    why = dict(res_u.checks_not_applied)[sc.BS_LIABILITIES_PLUS_EQUITY]
    assert why == "no column maps a declared period"


def test_compose_unit_valid_and_option_validation() -> None:
    ok = _compose("bs_total_assets", ocr=False)
    assert sc.BS_LIABILITIES_PLUS_EQUITY in ok.checks_applied and not ok.issues
    assert len(ok.lines) == 5
    with pytest.raises(TypeError, match="unexpected keyword argument 'ocr_verifed'"):
        _compose("bs_a", ocr_verifed=False)
    fn: Any = sc.compose_unit
    with pytest.raises(TypeError, match="missing required keyword-only argument"):
        fn(ExtractedTable("p", ("h",), (), source_id="S1"), unit_locator="p")
