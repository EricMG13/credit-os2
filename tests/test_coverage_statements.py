from decimal import Decimal
from pathlib import Path

from deploy_workflow.credit_os.source import sections_of
from react_frontend.coverage_engine.statements import check_forecast_eligibility, extract_statements

RUN = {"issuer_key": "test", "run_folder": "r1", "run_as_of": "2024-12-31"}
PERIOD = "FY2024"
DATES = """### Period table
| Period | Start | End |
| --- | --- | --- |
| FY2024 / 2024-12-31 | 2024-01-01 | 2024-12-31 |
"""


def test_sections_preserve_locators_and_compute_all_statement_ratios() -> None:
    statement = """### T4.4 Income statement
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
"""
    section = sections_of(statement)[0]
    section["blocks"][0]["rows"][0]["line"] = 40
    result = extract_statements(**RUN, sections=[*sections_of(DATES), section])
    margins = {"gross_margin": 55, "ebit_margin": 25, "ebitda_margin": 40, "net_margin": 21}
    expenses = {"sga_pct": 12, "rd_pct": 4, "capex_pct": 10, "fcf_margin": 16, "fcf_conversion": 40}
    for metric, value in (margins | expenses | {"debt_to_cap": 40}).items():
        ratio = result.ratio(metric, PERIOD)
        assert (ratio.value, ratio.origin, ratio.unit) == (Decimal(value), "computed", "%")
        assert ratio.cohort_key == ("FY", "2024-Q4", "consolidated", "percent", "USD")
    assert result.cells[0].physical_line == 40
    assert result.canonical("capex", PERIOD).value == Decimal(-20)
    statement = statement.replace("| 200 |", "| 100000 |").replace("| 42 |", "| -1 |")
    for label in ("YTD 2024", "PYTD 2024", "PF FY2024"):
        markdown = (DATES + statement).replace(PERIOD, label)
        ratio = extract_statements(**RUN, markdown=markdown).ratio("net_margin", label)
        assert (str(ratio.value), ratio.cohort_key) == ("0.00", None)


def test_stated_ratios_preserve_values_currency_and_gaps() -> None:
    register = """
### T4.9 Calculation register
| Metric Name | Period | Currency | Unit | Calculated Value | Calculation Status | Limitations |
| --- | --- | --- | --- | --- | --- | --- |
| Gross margin | FY2024 | USD | % | 12 | Not Calculable | |
| Net margin | FY2024 | USD | % | Not supplied: earnings | Stated | |
| Gross margin | FY2024 | USD | US$m | 0.50 | Stated | Margin in %, not a fraction |
| EBITDA margin (%) | FY2024 | USD | US$m | 0.48 | Calculated | Fraction, not percentage |
| Net income margin fraction | FY2024 | USD | US$m | 0.22 | Calculated | Includes minorities |
| Free cash flow conversion | FY2024 | USD | fraction | 1.25 | Calculated | Fraction |
| EBIT margin | FY2024 | | pct | 25 | Stated | Register basis |
| SG&A % | FY2024 | USD | ratio | 0.12 | Stated | SG&A / revenue |
| CapEx % | FY2024 | USD | US$m | 0.05 | Stated | No word here |
| R&D % | FY2024 | USD | US$m | 0.50 | Stated | Not a decimal fraction; stated as percentage |
| Revenue growth yoy | FY2024 | USD | % | 6 | Stated | |

### Coverage data
| Field | Period | Value (%) | Unit | Basis |
| --- | --- | --- | --- | --- |
| EBIT margin | FY2024 | 25 | | Income statement |

### T4.4 Income statement
| Line item | FY2024 | Unit | Consolidation basis |
| --- | --- | --- | --- |
| Revenue | 100 | USD millions | consolidated |
| Revenue | 40 | EUR millions | standalone |
| SG&A | 5 | all | consolidated |
"""
    result = extract_statements(**RUN, markdown=DATES + register)
    gaps = [(c.value_decimal, c.gap_reason) for c in result.cells[:2]]
    assert gaps == [(None, "Not Calculable"), (None, "Not supplied: earnings")]
    assert result.cells[0].physical_line == 9
    expected = {"ebitda_margin": 48, "net_margin": 22, "sga_pct": 12, "fcf_conversion": 125}
    assert result.ratio("revenue_growth", PERIOD).value == Decimal(6)
    for metric, value in expected.items():
        ratio = result.ratio(metric, PERIOD)
        assert (ratio.origin, ratio.value, ratio.unit) == ("stated", Decimal(value), "%")
    duplicate = result.ratio("ebit_margin", PERIOD)
    assert (duplicate.origin, duplicate.value, duplicate.note) == ("stated", 25, "Register basis")
    assert duplicate.cohort_key == ("FY", "2024-Q4", "consolidated", "percent", "USD")
    # Unit "US$m" with "%" only in prose is ambiguous: a gap, not a guess (H2).
    assert result.ratio("gross_margin", PERIOD).value is None
    assert result.ratio("rd_pct", PERIOD).value is None
    assert result.ratio("capex_pct", PERIOD).value is None
    assert result.canonical("sga", PERIOD).currency is None
    mismatch = DATES + register.replace("| FY2024 | | pct", "| FY2024 | EUR | pct")
    ratio = extract_statements(**RUN, markdown=mismatch).ratio("ebit_margin", PERIOD)
    assert ratio.gap_reason == "Conflicting stated ratios"
    cols = "| Field | Period | Unit | Value | Limitations | Note | Basis | Basis and limitation |"
    n_tbl = (
        f"{DATES}\n### Coverage data\n{cols}\n|{' --- |' * 8}\n"
        "| Net debt / EBITDA | FY2024 | x | 4.88 | None | R1 | B1 | B1 |\n"
        "| EBITDA / cash interest | FY2024 | x | 3.29 | N/A | - | null | – |\n"
    )
    nr = extract_statements(**RUN, markdown=n_tbl)
    assert nr.ratio("net_debt_to_ebitda", PERIOD).note == "R1; B1"
    assert nr.ratio("ebitda_to_cash_interest", PERIOD).note is None


def test_bad_headers_and_conflicting_dates_leave_gaps() -> None:
    for heading in ("T4.9 Calculation register", "Coverage data", "Net debt data"):
        table = f"### {heading}\n| Field | Amount |\n| --- | --- |\n| capex | 12 |\n"
        assert not extract_statements(**RUN, markdown=DATES + table).cells, heading
    other = DATES.replace("Period table", "T4.2 Entity period key").replace("12-31", "12-30")
    result = extract_statements(**RUN, markdown=DATES + other)
    assert PERIOD not in result.periods
    assert result.period_gaps == ({"period": PERIOD, "reason": "Period table ambiguous"},)


def test_raw_forecast_runs_stated_scale_check() -> None:
    handoffs = Path(__file__).resolve().parents[1] / "proof/handoffs"
    cp1 = (handoffs / "CP-1.md").read_text(encoding="utf-8")
    statements = extract_statements(**RUN, markdown=cp1)
    for year, amount, pct in [("FY2023", -80, "3.81"), ("FY2024", -90, "4.00")]:
        assert statements.canonical("capex", year).value == amount
        assert statements.ratio("capex_pct", year).value == Decimal(pct)
    forecast = (handoffs / "CP-2G.md").read_text(encoding="utf-8")
    assert check_forecast_eligibility(cp1_markdown=cp1, forecast_markdown=forecast).eligible
    unscaled = forecast.split(' "forecast_lines":', 1)[0].split(', "currency":', 1)[0] + "}\n```\n"
    withheld = check_forecast_eligibility(
        cp1_markdown=cp1.replace("USD millions", "USD thousands"), forecast_markdown=unscaled
    )
    assert not withheld.eligible and withheld.suppress_handoff_tables
    assert withheld.reason and "the forecast inputs state no `scale`" in withheld.reason
    for source in ({"module": "CP-1"}, {"path": "runs/r1/CP-1.md"}):
        model = {"runFolder": "r2", "sources": [None, {"run": "r1", **source}]}
        published = check_forecast_eligibility(run_record={"folder": "r1"}, models=[model])
        assert published.source == "CP-1"


def _gross_margin_row(limitation: str) -> object:
    register = (
        "### T4.9 Calculation register\n"
        "| Metric Name | Period | Currency | Unit | Calculated Value | Calculation Status"
        " | Limitations |\n| --- | --- | --- | --- | --- | --- | --- |\n"
        f"| Gross margin | FY2024 | USD | US$m | 0.59 | Calculated | {limitation} |\n"
    )
    return extract_statements(**RUN, markdown=DATES + register).ratio("gross_margin", PERIOD)


def test_percent_is_never_inferred_from_limitation_prose() -> None:
    for limitation in (
        "Ratio of gross profit to net sales.",
        "Ratio of gross profit to net sales. prior year was 57%.",
        "Fraction. Rounded to two decimals; tariff of 10% not reflected.",
    ):
        ratio = _gross_margin_row(limitation)
        assert (ratio.origin, ratio.value, ratio.unit) == ("stated", Decimal("59.00"), "%"), (
            limitation
        )


def test_ambiguous_unit_with_percent_prose_is_a_gap_not_a_guess() -> None:
    ratio = _gross_margin_row("Margin in %, tariff of 10% not reflected")
    assert (ratio.origin, ratio.value) == ("missing", None)


def test_unstated_leverage_ratios_are_gaps_not_computed() -> None:
    statements = """### T4.4 Income statement
| Line item | FY2024 | Unit |
| --- | --- | --- |
| Reported EBITDA | 80 | USD millions |
| Net debt | 160 | USD millions |
| Total debt | 240 | USD millions |
| Cash interest paid | 20 | USD millions |
"""
    result = extract_statements(**RUN, markdown=DATES + statements)
    for metric in ("net_debt_to_ebitda", "total_debt_to_ebitda", "ebitda_to_cash_interest"):
        ratio = result.ratio(metric, PERIOD)
        assert (ratio.origin, ratio.value) == ("missing", None), metric
        assert ratio.gap_reason, metric


def test_billions_and_millions_operands_convert_exactly() -> None:
    statement = """### T4.6 Balance sheet
| Line item | FY2024 | Unit |
| --- | --- | --- |
| Total debt | 1.2 | USD bn |
| Total equity | 1800 | USD m |
"""
    result = extract_statements(**RUN, markdown=DATES + statement)
    ratio = result.ratio("debt_to_cap", PERIOD)
    assert (ratio.value, ratio.origin, ratio.unit) == (Decimal(40), "computed", "%")
    assert not result.canonical("total_debt", PERIOD).ambiguous


def test_prose_only_fraction_above_one_is_an_ambiguous_scale_gap() -> None:
    register = (
        "### T4.9 Calculation register\n"
        "| Metric Name | Period | Currency | Unit | Calculated Value | Calculation Status"
        " | Limitations |\n| --- | --- | --- | --- | --- | --- | --- |\n"
        "| Gross margin | FY2024 | USD | US$m | 59 | Calculated"
        " | Ratio of gross profit to net sales; 59% of sales |\n"
    )
    ratio = extract_statements(**RUN, markdown=DATES + register).ratio("gross_margin", PERIOD)
    assert (ratio.origin, ratio.value) == ("missing", None)
    assert ratio.gap_reason and "Ambiguous scale" in ratio.gap_reason
