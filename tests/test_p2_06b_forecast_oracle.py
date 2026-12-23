"""Python forecast oracle through handoff validation, publication and the cash flow grid."""

import hashlib
import json
from dataclasses import replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Any

import pytest

from deploy_workflow.credit_os.cashflow import read_cashflow
from deploy_workflow.owners import cp2g, cpos_forecast
from deploy_workflow.owners.period_basis import DEFAULT_BASIS, PeriodRefused
from tests.test_cpos_forecast_review import _block, _cp1, _forecast_text
from tests.test_qa_s6_facilities import _cp1 as _facility_cp1
from tests.test_qa_s6_facility_rows import (
    LATEST,
    MATURITY,
    OTHER,
    _maturity_register,
    _s6e_answer,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1.2344501", "1.2345"),
        ("1.2344500", "1.2344"),
        ("1.2345500", "1.2346"),
        ("-1.2344501", "-1.2345"),
        ("-1.2344500", "-1.2344"),
    ],
)
def test_display_rounds_once_under_the_oracle_context(value: str, expected: str) -> None:
    with localcontext(prec=6, rounding=ROUND_HALF_UP):
        assert str(cp2g.quantize_4dp(Decimal(value))) == expected


def test_february_year_end_includes_the_leap_day() -> None:
    basis = replace(
        DEFAULT_BASIS,
        base_year=2027,
        ltm_start=date(2026, 3, 1),
        ltm_end=date(2027, 2, 28),
        years=(2028, 2029, 2030),
    )
    cp2g.require_calendar(basis)
    assert cp2g.fy_periods(basis)[0] == "FY2028: 2027-03-01 to 2028-02-29"
    assert cp2g.fy_span_period(basis) == "FY2028-FY2030: 2027-03-01 to 2030-02-28"


@pytest.mark.parametrize("start", [date(2024, 7, 2), date(2024, 10, 1), date(2023, 7, 1)])
def test_short_long_and_unaligned_fiscal_bases_are_refused(start: date) -> None:
    basis = replace(DEFAULT_BASIS, ltm_start=start, ltm_end=date(2025, 6, 30))
    with pytest.raises(PeriodRefused, match="12-month"):
        cp2g.require_calendar(basis)


@pytest.fixture
def july_june_block() -> dict[str, Any]:
    return json.loads(_block("FY2025", 2026).split("```json\n")[1].split("\n```")[0])


def _set_share(drivers: dict[str, Any], key: str, share: str) -> None:
    drivers[key] = {**drivers["tax_wc_pct_revenue"], "values": [share] * 3}


@pytest.mark.parametrize("start", ["2025-07-16", "2025-06-24"])
def test_handoff_refuses_out_of_range_year(july_june_block: dict[str, Any], start: str) -> None:
    july_june_block["years"][0]["start"] = start
    with pytest.raises(ValueError, match="12-month"):
        cpos_forecast.parse(_forecast_text(july_june_block), _cp1("FY2025", "twelve"))


def test_handoff_accepts_52_and_53_week_planning_years(july_june_block: dict[str, Any]) -> None:
    july_june_block["years"] = [
        {"year": 2026, "start": "2025-02-02", "end": "2026-01-31"},
        {"year": 2027, "start": "2026-02-01", "end": "2027-01-30"},
        {"year": 2028, "start": "2027-01-31", "end": "2028-02-05"},
    ]
    cp1 = _cp1("FY2025", "twelve").replace("2024-07-01 | 2025-06-30", "2024-02-04 | 2025-02-01")

    inputs = cpos_forecast.parse(_forecast_text(july_june_block), cp1)

    assert [span.model_dump() for span in inputs.years] == july_june_block["years"]


@pytest.mark.parametrize("case", ["base_drivers", "upside_drivers", "downside_drivers"])
def test_handoff_refuses_split_shares_that_disagree_with_the_combined_driver(
    july_june_block: dict[str, Any], case: str
) -> None:
    base = july_june_block["base_drivers"]
    _set_share(base, "cash_tax_pct_revenue", "0.12")
    _set_share(base, "working_capital_pct_revenue", "-0.02")
    if case == "base_drivers":
        _set_share(base, "cash_tax_pct_revenue", "0.13")
    else:
        july_june_block[case] = {"cash_tax_pct_revenue": {**base["cash_tax_pct_revenue"]}}
        july_june_block[case]["cash_tax_pct_revenue"]["values"] = ["0.12", "0.13", "0.12"]
    message = "must sum exactly" if case == "base_drivers" else rf"{case}: .*must sum exactly"
    with pytest.raises(ValueError, match=message):
        cpos_forecast.parse(_forecast_text(july_june_block), _cp1("FY2025", "twelve"))


@pytest.mark.parametrize("separate", [False, True])
def test_published_grid_routes_tax_and_adds_working_capital_only_when_recorded(
    july_june_block: dict[str, Any], *, separate: bool
) -> None:
    if separate:
        base = july_june_block["base_drivers"]
        _set_share(base, "cash_tax_pct_revenue", "0.12")
        _set_share(base, "working_capital_pct_revenue", "-0.02")
        july_june_block["upside_drivers"] = {
            "cash_tax_pct_revenue": {**base["cash_tax_pct_revenue"], "values": ["0.13"] * 3},
            "tax_wc_pct_revenue": {**base["tax_wc_pct_revenue"], "values": ["0.11"] * 3},
        }
    files = cpos_forecast.model_files(
        _cp1("FY2025", "twelve").encode(), _forecast_text(july_june_block).encode()
    )
    exact = json.loads(files["forecast_exact.json"])
    first = exact["outputs"]["REFERENCE"]["years"][0]
    assert (first["planning_start"], first["planning_end"]) == ("2025-07-01", "2026-06-30")
    assert first["tax_wc"]["amount"] == "105"
    grid, problem = read_cashflow(files, None)
    assert problem is None and grid is not None
    rows = {row["label"]: row for row in grid["rows"]}
    labels = list(rows)
    at = labels.index("Cash taxes")
    column = next(
        i
        for i, c in enumerate(grid["columns"])
        if (c["group"], c["label"]) == ("Base case", "FY2026E")
    )
    tax = rows["Cash taxes"]["cells"][column]
    combined = "Cash taxes and working capital, combined"
    if separate:
        assert labels[at : at + 3] == ["Cash taxes", "Working capital", combined]
        assert tax["exact"] == "126"
        assert rows["Working capital"]["cells"][column]["exact"] == "-21"
        assert first["cash_tax"]["amount"] == "126"
        assert first["working_capital"]["amount"] == "-21"
        upside = exact["outputs"]["UPSIDE"]["years"][0]
        assert [upside[key]["amount"] for key in ("cash_tax", "working_capital", "tax_wc")] == [
            "136.5",
            "-21",
            "115.5",
        ]
    else:
        assert labels[at : at + 2] == ["Cash taxes", combined]
        assert "Working capital" not in rows
        assert tax["status"] == "nm"
        assert {"cash_tax", "working_capital"}.isdisjoint(first)


@pytest.mark.parametrize(
    ("driver", "published", "absent"),
    [
        ("cash_tax_pct_revenue", "cash_tax", "working_capital"),
        ("working_capital_pct_revenue", "working_capital", "cash_tax"),
    ],
)
def test_one_supplied_zero_stays_distinct_from_an_omitted_component(
    july_june_block: dict[str, Any], driver: str, published: str, absent: str
) -> None:
    _set_share(july_june_block["base_drivers"], driver, "0")
    files = cpos_forecast.model_files(
        _cp1("FY2025", "twelve").encode(), _forecast_text(july_june_block).encode()
    )
    first = json.loads(files["forecast_exact.json"])["outputs"]["REFERENCE"]["years"][0]
    assert first[published] == {"amount": "0", "reason": None}
    assert absent not in first
    assert first["tax_wc"]["amount"] == "105"


def test_legacy_exact_file_keeps_its_frozen_bytes() -> None:
    cp1 = _facility_cp1() + _maturity_register((OTHER, MATURITY), (LATEST, MATURITY))
    files = cpos_forecast.model_files(cp1.encode(), _s6e_answer(1).encode())
    # Recorded before this slice in test_s6e_v1_without_facilities_preserves_each_file.
    assert hashlib.sha256(files["forecast_exact.json"]).hexdigest() == (
        "23ab10ea0d0a12d1543c10325020f8fcbf59449e114dc2a863e8138e446fabcb"
    )
