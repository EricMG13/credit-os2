"""Coverage statement regressions at the handoff boundary."""

from decimal import Decimal
from pathlib import Path

from deploy_workflow.credit_os.source import sections_of
from react_frontend.coverage_engine.statements import check_forecast_eligibility, extract_statements

RUN = {"issuer_key": "test", "run_folder": "r1", "run_as_of": "2024-12-31"}
PERIOD = "FY2024"
DATES = """### Period table
| Period | Start | End |
| --- | --- | --- |
| FY2024 | 2024-01-01 | 2024-12-31 |
"""


def test_sections_preserve_locators_and_compute_all_statement_ratios() -> None:
    section = sections_of("""### T4.4 Income statement
| Line item | FY2024 | Unit |
| --- | --- | --- |
| Revenue | 200 | USD millions |
| Gross profit | 110 | USD millions |
| EBIT | 50 | USD millions |
| Reported EBITDA | 80 | USD millions |
| Net income | 42 | USD millions |
| SG&A | 24 | USD millions |
| R&D | 8 | USD millions |
| CapEx | (20) | USD millions |
| FCF | 32 | USD millions |
| Total debt | 120 | USD millions |
| Total equity | 180 | USD millions |
""")[0]
    section["blocks"][0]["rows"][0]["line"] = 40
    result = extract_statements(**RUN, sections=[*sections_of(DATES), section])
    margins = {"gross_margin": 55, "ebit_margin": 25, "ebitda_margin": 40, "net_margin": 21}
    expenses = {"sga_pct": 12, "rd_pct": 4, "capex_pct": 10}
    expected = margins | expenses | {"fcf_margin": 16, "fcf_conversion": 40, "debt_to_cap": 40}
    for metric, value in expected.items():
        ratio = result.ratio(metric, PERIOD)
        assert (ratio.value, ratio.origin, ratio.unit) == (Decimal(value), "computed", "%")
        assert ratio.cohort_key == ("FY", "2024-Q4", "consolidated", "percent", "USD")
    assert result.cells[0].physical_line == 40
    assert result.canonical("capex", PERIOD).value == Decimal(-20)


def test_stated_ratios_preserve_values_currency_and_gaps() -> None:
    register = """
### T4.9 Calculation register
| Metric Name | Period | Currency | Unit | Calculated Value | Calculation Status | Limitations |
| --- | --- | --- | --- | --- | --- | --- |
| Gross margin | FY2024 | USD | % | 12 | Not Calculable | |
| Net margin | FY2024 | USD | % | Not supplied: earnings | Stated | |
| Gross margin | FY2024 | USD | US$m | 59.00 | Stated | Percentage, not fraction |
| EBITDA margin (%) | FY2024 | USD | US$m | 0.48 | Calculated | Fraction, not percentage |
| Net income margin fraction | FY2024 | USD | US$m | 0.22 | Calculated | Includes minorities |
| Free cash flow conversion | FY2024 | USD | US$m | 0.40 | Calculated | Fraction |
| EBIT margin | FY2024 | USD | pct | 25 | Stated | Register basis |

### Coverage data
| Field | Period | Value | Unit | Basis |
| --- | --- | --- | --- | --- |
| EBIT margin | FY2024 | 25 | % | Income statement |
"""
    result = extract_statements(**RUN, markdown=DATES + register)
    assert [(c.value_decimal, c.gap_reason) for c in result.cells[:2]] == [
        (None, "Not Calculable"),
        (None, "Not supplied: earnings"),
    ]
    assert result.cells[0].physical_line == 9
    expected = {"gross_margin": 59, "ebitda_margin": 48, "net_margin": 22, "fcf_conversion": 40}
    for metric, value in expected.items():
        ratio = result.ratio(metric, PERIOD)
        assert (ratio.origin, ratio.value, ratio.unit) == ("stated", Decimal(value), "%")
    duplicate = result.ratio("ebit_margin", PERIOD)
    assert (duplicate.origin, duplicate.value, duplicate.note) == (
        "stated",
        Decimal(25),
        "Register basis",
    )
    assert duplicate.cohort_key == ("FY", "2024-Q4", "consolidated", "percent", "USD")


def test_conflicting_period_tables_withhold_period() -> None:
    other = DATES.replace("Period table", "T4.2 Entity period key").replace("12-31", "12-30")
    result = extract_statements(**RUN, markdown=DATES + other)
    assert PERIOD not in result.periods
    assert result.period_gaps == ({"period": PERIOD, "reason": "Period table ambiguous"},)


def test_raw_forecast_runs_stated_scale_check() -> None:
    handoffs = Path(__file__).resolve().parents[1] / "proof/handoffs"
    cp1 = (handoffs / "CP-1.md").read_text(encoding="utf-8")
    forecast = (handoffs / "CP-2G.md").read_text(encoding="utf-8")
    assert check_forecast_eligibility(cp1_markdown=cp1, forecast_markdown=forecast).eligible
    unscaled = forecast.split(' "forecast_lines":', 1)[0].split(', "currency":', 1)[0] + "}\n```\n"
    withheld = check_forecast_eligibility(
        cp1_markdown=cp1.replace("USD millions", "USD thousands"), forecast_markdown=unscaled
    )
    assert not withheld.eligible and withheld.suppress_handoff_tables
    assert withheld.reason and "the forecast inputs state no `scale`" in withheld.reason
