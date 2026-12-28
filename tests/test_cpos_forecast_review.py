"""Review fix C5-S1: a flow base under a bare date header is a twelve-month column only when
CP-1's own period tables date that period as twelve months. Hand-written synthetic inputs."""

import json

import pytest

from deploy_workflow.credit_os.cashflow import grid_cells, read_cashflow
from deploy_workflow.owners import cpos_forecast

_FLOWS = {"revenue": "1000", "ebitda": "300", "interest": "36", "taxes": "20", "wc": "10"}
_FLOWS["capex"] = "40"
_BALANCES = {"fcf": "194", "debt": "600", "cash": "100", "undrawn": "50"}
_PATHS = {
    "revenue_growth": "0.05",
    "ebitda_margin": "0.30",
    "capex_pct_revenue": "0.04",
    "tax_wc_pct_revenue": "0.10",
    "interest_rate": "0.06",
    "dividends": "20",
    "debt_repayment": "50",
}
_PERIOD_ROWS = {
    "twelve": ["| FY2025 | 2024-07-01 | 2025-06-30 |"],
    "nine": ["| 9M 2025 | 2024-10-01 | 2025-06-30 |"],
    "none": [],
    "both": ["| FY2025 | 2024-07-01 | 2025-06-30 |", "| Q4 2025 | 2025-04-01 | 2025-06-30 |"],
}


def _cp1(header: str, periods: str) -> str:
    rows = [
        f"| {k} | {'(10)' if k == 'wc' else v} | USD millions | Synthetic. | 10-K |"
        for k, v in _FLOWS.items()
    ]
    rows += [f"| {k} | {v} | USD millions | Synthetic. | 10-K |" for k, v in _BALANCES.items()]
    period_table = ["| Period | Start | End |", "| --- | --- | --- |", *_PERIOD_ROWS[periods]]
    return "\n".join(
        [
            *(period_table if _PERIOD_ROWS[periods] else []),
            "",
            f"| Line item | {header} | Unit | Basis | Source |",
            "| --- | --- | --- | --- | --- |",
            *rows,
            "",
        ]
    )


def _block(header: str, first_year: int) -> str:
    base = {k: {"amount": v, "reason": None, "row": k, "period": header} for k, v in _FLOWS.items()}
    base |= {
        k: {"amount": v, "reason": None, "row": k, "period": header} for k, v in _BALANCES.items()
    }
    drivers = {
        name: {
            "values": [v] * 3,
            "category": "Analyst Interpretation",
            "rationale": "Synthetic.",
            "limitation": None,
        }
        for name, v in _PATHS.items()
    }
    inputs = {
        "schema_version": "cpos-forecast-inputs/1",
        "base": base,
        "base_drivers": drivers,
        "downside_shock": {"ebitda_decline": "0.20", "rate_increase": "0.10"},
        "years": [
            {
                "year": first_year + i,
                "start": f"{first_year + i - 1}-07-01",
                "end": f"{first_year + i}-06-30",
            }
            for i in range(3)
        ],
        "scope_limits": ["Synthetic; not analytical review."],
    }
    return f"### Forecast inputs (machine-readable)\n\n```json\n{json.dumps(inputs)}\n```\n"


def _parse(header: str, periods: str, first_year: int = 2026):
    return cpos_forecast.parse(_block(header, first_year), _cp1(header, periods), "CP-2G")


@pytest.fixture
def written_forecast():
    block = _block("FY2025", 2026)
    document = json.loads(block.split("```json\n")[1].split("\n```")[0])
    document.update(currency="USD", scale=1)
    document["forecast_lines"] = [
        {
            "case": case,
            "year": year,
            "lines": {
                metric: {"amount": None, "reason": "No separate forecast was written."}
                for metric in cpos_forecast.FORECAST_METRICS
            },
            "business_units": {},
            "business_units_reason": "Only consolidated revenue was forecast.",
        }
        for case in ("REFERENCE", "DOWNSIDE")
        for year in (2026, 2027, 2028)
    ]
    document["forecast_lines"][0]["lines"]["fcf"] = {
        "amount": "0.0000",
        "basis": "Synthetic forecast with all operating cash allocated to capex.",
    }
    return document


def _forecast_text(document):
    return f"{cpos_forecast.HEADING}\n\n```json\n{json.dumps(document)}\n```\n"


def test_publisher_preserves_the_written_fcf_and_legacy_arithmetic(written_forecast):
    cp1 = _cp1("FY2025", "twelve").encode()
    output = cpos_forecast.model_files(cp1, _forecast_text(written_forecast).encode())
    new = json.loads(output["forecast_exact.json"])
    expected = {
        "revenue": {"amount": None, "basis": None, "reason": "No separate forecast was written."},
        "fcf": {
            "amount": "0.0000",
            "basis": "Synthetic forecast with all operating cash allocated to capex.",
            "reason": None,
        },
    }
    written = new["written_forecast"]
    assert written["unit"] == "USD millions"
    first = written["years"][0]
    assert (first["case"], first["year"]) == ("REFERENCE", 2026)
    assert {key: first["lines"][key] for key in expected} == expected
    del written_forecast["forecast_lines"]
    old = cpos_forecast.model_files(cp1, _forecast_text(written_forecast).encode())
    previous = json.loads(old["forecast_exact.json"])
    assert "written_forecast" not in previous
    assert new["outputs"] == previous["outputs"]


def test_written_statement_binds_case_year_and_preserves_basis_and_gaps(written_forecast):
    written = written_forecast["forecast_lines"]
    ref = written[0]
    ref["business_units"] = {"Engine Components": {"amount": "86.50", "basis": "Written basis."}}
    del ref["business_units_reason"]
    ref["cost_label"] = "Direct service costs"
    written.reverse()
    files = cpos_forecast.model_files(
        _cp1("FY2025", "twelve").encode(), _forecast_text(written_forecast).encode()
    )
    grid, error = read_cashflow(files, None)
    assert error is None and grid is not None
    statement = grid["written"]
    assert statement["units"] == "USD millions"
    assert [(c["case"], c["label"]) for c in statement["columns"]] == [
        (case, f"FY{year}E") for case in ("REFERENCE", "DOWNSIDE") for year in (2026, 2027, 2028)
    ]
    assert statement["columns"][0]["start"] == "2025-07-01"
    assert statement["columns"][0]["end"] == "2026-06-30"
    rows = {row["id"]: row for row in statement["rows"]}
    first, second = rows["fcf"]["cells"][:2]
    assert first == {
        "exact": "0.0000",
        "display": "0",
        "reason": None,
        "status": "value",
        "basis": "Synthetic forecast with all operating cash allocated to capex.",
    }
    assert second == {
        "exact": None,
        "status": "na",
        "display": "n.a.",
        "reason": "No separate forecast was written.",
    }
    unit = rows["business_unit:Engine Components"]["cells"]
    assert unit[0]["exact"] == "86.50" and unit[0]["display"] == "87"
    assert unit[0]["basis"] == "Written basis."
    assert unit[3]["reason"] == "Only consolidated revenue was forecast."
    assert rows["cost_of_sales"]["cells"][0]["line"] == "Direct service costs"
    assert rows["cost_of_sales"]["label"] == "Cost of sales or issuer cost line"
    assert any(row["label"] == "Cash proxy (not issuer free cash flow)" for row in grid["rows"])
    assert rows["fcf"]["label"] == "Free cash flow"
    capacity = grid_cells(grid)
    assert read_cashflow(files, None, budget=capacity) == (grid, None)
    unavailable, problem = read_cashflow(files, None, budget=capacity - 1)
    assert unavailable is None and problem is not None and problem[0] == "limit"


@pytest.mark.parametrize("fault", ["unit", "scale", "coordinate", "repetition", "amount", "span"])
def test_malformed_written_statement_is_a_forecast_file_issue(written_forecast, fault):
    files = cpos_forecast.model_files(
        _cp1("FY2025", "twelve").encode(), _forecast_text(written_forecast).encode()
    )
    exact = json.loads(files["forecast_exact.json"])
    statement = exact["written_forecast"]
    if fault == "unit":
        statement["unit"] = "GBP millions"
    elif fault == "scale":
        exact["scale"] = True
    elif fault == "coordinate":
        statement["years"][0]["year"] = 2025
    elif fault == "repetition":
        exact["outputs"]["REFERENCE"]["years"].append(exact["outputs"]["REFERENCE"]["years"][0])
    elif fault == "span":
        exact["outputs"]["REFERENCE"]["years"][0]["planning_start"] = "2025-99-99"
    else:
        statement["years"][0]["lines"]["fcf"]["amount"] = "1e999"
    files["forecast_exact.json"] = json.dumps(exact).encode()
    assert read_cashflow(files, None) == (None, ("file", "forecast_exact.json"))


def test_statement_budgets_all_supported_business_units_across_case_years(written_forecast):
    for index, entry in enumerate(written_forecast["forecast_lines"]):
        del entry["business_units_reason"]
        entry["business_units"] = {
            f"Business unit {index * 40 + offset}": {"amount": "1.25", "basis": "Synthetic."}
            for offset in range(40)
        }
    files = cpos_forecast.model_files(
        _cp1("FY2025", "twelve").encode(), _forecast_text(written_forecast).encode()
    )
    grid, problem = read_cashflow(files, None)
    assert problem is None and grid is not None
    written = grid["written"]
    assert sum(row["id"].startswith("business_unit:") for row in written["rows"]) == 240
    assert read_cashflow(files, None, budget=grid_cells(grid))[1] is None
    assert read_cashflow(files, None, budget=grid_cells(grid) - 1)[0] is None


def test_written_thousands_keep_their_unit_beside_computed_millions(written_forecast):
    cp1 = _cp1("FY2025", "twelve").replace("USD millions", "GBP thousands")
    for metric, operand in written_forecast["base"].items():
        amount = operand["amount"]
        printed = f"({amount})" if metric == "wc" else amount
        thousands = f"({amount}000)" if metric == "wc" else amount + "000"
        cp1 = cp1.replace(f"| {metric} | {printed} |", f"| {metric} | {thousands} |")
        operand["amount"] = amount + "000"
    for name in ("dividends", "debt_repayment"):
        driver = written_forecast["base_drivers"][name]
        driver["values"] = [value + "000" for value in driver["values"]]
    written_forecast.update(currency="GBP", scale=1000)
    year = written_forecast["forecast_lines"][0]
    year["cost_label"] = "Direct service costs"
    year["lines"]["cost_of_sales"] = {"amount": "-123.4500", "basis": "Synthetic direct costs."}
    output = cpos_forecast.model_files(cp1.encode(), _forecast_text(written_forecast).encode())
    exact = json.loads(output["forecast_exact.json"])
    assert exact["units"] == "GBP millions"
    assert "Calculated figures are GBP millions." in exact["scope_limits"][1]
    assert exact["written_forecast"]["unit"] == "GBP thousands"
    assert exact["written_forecast"]["years"][0]["cost_label"] == "Direct service costs"
    assert exact["written_forecast"]["years"][0]["lines"]["cost_of_sales"]["amount"] == "-123.4500"
    assert exact["outputs"]["REFERENCE"]["years"][0]["revenue"]["amount"] == "1050"
    grid, error = read_cashflow(output, None)
    assert error is None and grid is not None
    assert grid["units"] == "GBP millions"
    assert grid["written"]["units"] == "GBP thousands"
    costs = next(row for row in grid["written"]["rows"] if row["id"] == "cost_of_sales")
    assert costs["cells"][0]["exact"] == "-123.4500"


@pytest.mark.parametrize("fault", ["duplicate", "wrong year", "unknown case", "missing case"])
def test_written_forecast_coordinates_are_complete_and_unique(written_forecast, fault):
    entries = written_forecast["forecast_lines"]
    match = "exactly one entry per case and fiscal year"
    if fault == "duplicate":
        entries[-1] = entries[0]
    elif fault == "wrong year":
        entries[-1]["year"] = 2029
    elif fault == "unknown case":
        entries[-1]["case"] = "BASE"
        match = "case"
    else:
        entries.pop()
    with pytest.raises(ValueError, match=match):
        cpos_forecast.parse(_forecast_text(written_forecast), _cp1("FY2025", "twelve"))


def test_new_pin_requires_lines_while_the_archived_block_still_parses(written_forecast):
    del written_forecast["forecast_lines"]
    cp1 = _cp1("FY2025", "twelve")
    old = _forecast_text(written_forecast)
    assert cpos_forecast.parse(old, cp1).forecast_lines is None
    with pytest.raises(ValueError, match="add `forecast_lines`"):
        cpos_forecast.parse(old, cp1, require_lines=True)


def test_written_forecast_refuses_duplicate_json_lines(written_forecast):
    block = _forecast_text(written_forecast).replace('"0.0000"', '"9", "amount": "0.0000"')
    with pytest.raises(ValueError, match="repeat a JSON key"):
        cpos_forecast.parse(block, _cp1("FY2025", "twelve"))


@pytest.mark.parametrize("bad", [{"amount": 1}, {"amount": None}, {"amount": "0", "basis": " "}])
def test_written_forecast_requires_exact_decimal_text_and_support(written_forecast, bad):
    written_forecast["forecast_lines"][0]["lines"]["fcf"] = bad
    with pytest.raises(ValueError, match="forecast_lines"):
        cpos_forecast.parse(_forecast_text(written_forecast), _cp1("FY2025", "twelve"))


def test_bare_interim_date_with_no_twelve_month_dating_is_refused():
    with pytest.raises(ValueError, match="not a period the Forecast page can read"):
        _parse("2025-06-30", "none")


def test_bare_date_that_cp1_dates_as_a_nine_month_period_is_refused():
    with pytest.raises(ValueError, match="not a period the Forecast page can read"):
        _parse("2025-06-30", "nine")


def test_bare_date_that_cp1_dates_as_a_twelve_month_fy_end_is_accepted():
    assert _parse("2025-06-30", "twelve").years[0].year == 2026


def test_fy_label_with_a_date_is_accepted():
    assert _parse("FY2025 / 2025-06-30", "none").years[0].year == 2026


def test_ltm_header_is_accepted():
    assert _parse("LTM 2025-06-30", "none").years[0].year == 2026


_REFUSED = [
    ("(2025-06-30)", "nine"),
    ("2025-06-30 (unaudited)", "nine"),
    ("Period ended 2025-06-30", "nine"),
    ("(2025-06-30)", "none"),
    ("As at 2025-06-30", "none"),
    ("June 2025 (2025-06-30)", "nine"),
    ("1Q25 (2025-03-31)", "none"),
    ("Year ended 2025-06-30", "nine"),
    ("2Q 2025-06-30", "twelve"),
]
_ACCEPTED = [
    ("(2025-06-30)", "twelve"),
    ("Period ended 2025-06-30", "twelve"),
    ("Year ended 2025-06-30", "none"),
    ("Year ended 2025-06-30", "twelve"),
    ("(2025-06-30)", "both"),
    ("Year ended 2025-06-30", "both"),
]


@pytest.mark.parametrize(("header", "periods"), _REFUSED)
def test_a_decorated_date_header_without_twelve_month_dating_is_refused(header, periods):
    with pytest.raises(ValueError, match="not a period the Forecast page can read"):
        _parse(header, periods)


@pytest.mark.parametrize(("header", "periods"), _ACCEPTED)
def test_a_decorated_date_header_with_twelve_month_dating_or_year_is_accepted(header, periods):
    assert _parse(header, periods).years[0].year == 2026


@pytest.mark.parametrize(
    "header",
    [
        "1Q25 (2025-03-31)",
        "2Q 2025-06-30",
        "1H25 (2025-06-30)",
        "Quarter 2025",
        "Half year 2025",
        "Quarter ended 2025",
    ],
)
def test_part_year_headers_do_not_read_as_a_year(header):
    assert cpos_forecast._reads_as_year_or_ltm(header) is False


@pytest.mark.parametrize(
    "header",
    ["FY2024 / 2025-02-01", "Year ended 2024-12-31", "LTM 2025-06-30", "FY2024A", "FY24", "2024"],
)
def test_year_and_ltm_headers_still_read_as_a_year(header):
    assert cpos_forecast._reads_as_year_or_ltm(header) is True
