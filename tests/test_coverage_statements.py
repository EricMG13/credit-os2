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


def test_alsn_ltm_t49_and_coverage_data_bind_without_violating_stated_only() -> None:
    """ALSN T4.9 rows dated 2026-09-30 with LTM formula/denominator bind to LTM Q3 2026."""
    periods = """### Period table
| Period | Start | End |
| --- | --- | --- |
| FY2025 | 2025-01-01 | 2025-12-31 |
| Q3 2026 | 2026-07-01 | 2026-09-30 |
| 9M 2026 | 2026-01-01 | 2026-09-30 |
| LTM Q3 2026 | 2025-10-01 | 2026-09-30 |
"""
    coverage_data = """### Coverage data
| Field | Period | Value | Unit | Basis |
| --- | --- | --- | --- | --- |
| revenue | LTM Q3 2026 | 5243 | US$m | Calculation K16 |
| gross leverage | LTM Q3 2026 | 3.31 | x | Calculation K67 |
| net leverage | LTM Q3 2026 | 2.90 | x | Calculation K68 |
| interest cover | LTM Q3 2026 | 6.55 | x | Calculation K69 |
"""
    t49 = (
        "### T4.9 Calculation register\n"
        "| Metric Name | Formula | Numerator Value | Numerator Source"
        " | Denominator Value | Denominator Source | Period | Currency"
        " | Unit | Calculated Value | Calculation Status | Evidence Quality Tier"
        " | Limitations |\n" + "| --- " * 13 + "|\n"
        "| Total debt / EBITDA | Total debt / LTM EBITDA (Reported) | 4012"
        " | T4.6 Total Debt 9M 2026 | 1211 | T4.8 LTM EBITDA (Reported)"
        " | 2026-09-30 | USD | US$m | 3.31 | Calculated | Tier 2b"
        " | Nine months of Off-Highway in EBITDA |\n"
        "| Net debt / EBITDA | Net debt / LTM EBITDA (Reported) | 3515"
        " | Net debt data 2026-09-30 | 1211 | T4.8 LTM EBITDA (Reported)"
        " | 2026-09-30 | USD | US$m | 2.90 | Calculated | Tier 2b"
        " | Nine months of Off-Highway in EBITDA |\n"
        "| EBITDA / cash interest | LTM EBITDA (Reported) / LTM Cash Interest Paid | 1211"
        " | T4.8 | 185 | T4.8 LTM cash interest paid"
        " | 2026-09-30 | USD | US$m | 6.55 | Calculated | Tier 2b"
        " | One pre-acquisition quarter of interest |\n"
        "| Net debt / FY2026 guidance midpoint adjusted EBITDA"
        " | Net debt / guidance midpoint | 3515 | Net debt data 2026-09-30"
        " | 1555 | Earnings release | 2026-09-30 | USD | x | 2.26"
        " | Estimated | Tier 2c | Management guidance |\n"
        "| Off-Highway share of nine-month sales"
        " | Off-Highway net sales / consolidated net sales | 2032"
        " | Segment schedule 9M 2026 | 4506 | T4.4 9M 2026"
        " | 2026-09-30 | USD | fraction | 0.4510 | Calculated | Tier 2b | None |\n"
    )
    expected = {
        "total_debt_to_ebitda": Decimal("3.31"),
        "net_debt_to_ebitda": Decimal("2.90"),
        "ebitda_to_cash_interest": Decimal("6.55"),
    }
    for md in (periods + t49 + coverage_data, periods + t49, periods + coverage_data):
        res = extract_statements(
            issuer_key="alsn", run_folder="r1", run_as_of="2026-09-30", markdown=md
        )
        for metric, val in expected.items():
            ratio = res.ratio(metric, "LTM Q3 2026")
            assert (ratio.origin, ratio.value, ratio.unit) == ("stated", val, "x"), metric
            assert ratio.cohort_key == ("LTM", "2026-Q3", "consolidated", "multiple", "USD")
            if t49 in md:
                assert ratio.physical_cell is not None
                assert ratio.physical_cell.statement_kind == "T4.9"

    # Non-LTM T4.9 rows dated 2026-09-30 and ambiguous multi-LTM periods must never bind.
    non_ltm = t49.replace("Total debt / LTM EBITDA (Reported)", "Total debt / 9M EBITDA")
    non_ltm = non_ltm.replace("T4.8 LTM EBITDA (Reported)", "T4.4 9M EBITDA")
    res_non_ltm = extract_statements(
        issuer_key="alsn", run_folder="r2", run_as_of="2026-09-30", markdown=periods + non_ltm
    )
    assert res_non_ltm.ratio("total_debt_to_ebitda", "LTM Q3 2026").value is None

    two_ltms = periods + "| LTM Q3 2026 pro forma | 2025-10-01 | 2026-09-30 |\n"
    res_ambig = extract_statements(
        issuer_key="alsn", run_folder="r3", run_as_of="2026-09-30", markdown=two_ltms + t49
    )
    assert res_ambig.ratio("net_debt_to_ebitda", "LTM Q3 2026").value is None


def test_t49_ltm_date_binding_rejects_pro_forma_and_hybrid_9m_while_allowing_ltm_q_labels() -> None:
    """Reject pro-forma LTM and 9M/LTM flow hybrids; allow explicit 'LTM Q3 2026' hints."""
    periods = """### Period table
| Period | Start | End |
| --- | --- | --- |
| LTM Q3 2026 | 2025-10-01 | 2026-09-30 |
"""
    hdr = (
        "### T4.9 Calculation register\n"
        "| Metric Name | Formula | Numerator Value | Numerator Source"
        " | Denominator Value | Denominator Source | Period | Currency"
        " | Unit | Calculated Value | Calculation Status | Evidence Quality Tier"
        " | Limitations |\n" + "| --- " * 13 + "|\n"
    )
    pro_forma_row = (
        "| Net debt / EBITDA | Net debt / pro forma LTM EBITDA | 3515"
        " | Net debt data 2026-09-30 | 1400 | Pro forma LTM EBITDA"
        " | 2026-09-30 | USD | US$m | 2.51 | Calculated | Tier 2b | Pro forma |\n"
    )
    hybrid_flow_row = (
        "| EBITDA / cash interest | EBITDA / LTM cash interest | 1007"
        " | T4.4 9M 2026 | 185 | T4.8 LTM cash interest paid"
        " | 2026-09-30 | USD | US$m | 5.44 | Calculated | Tier 2b | Hybrid |\n"
    )
    explicit_ltm_q_row = (
        "| Net debt / EBITDA | Net debt / LTM Q3 2026 EBITDA (Reported) | 3515"
        " | Net debt data 2026-09-30 | 1211 | T4.8 LTM Q3 2026 EBITDA"
        " | 2026-09-30 | USD | US$m | 2.90 | Calculated | Tier 2b | None |\n"
    )

    pf_res = extract_statements(
        issuer_key="alsn",
        run_folder="pf",
        run_as_of="2026-09-30",
        markdown=periods + hdr + pro_forma_row,
    )
    assert pf_res.ratio("net_debt_to_ebitda", "LTM Q3 2026").value is None

    hy_res = extract_statements(
        issuer_key="alsn",
        run_folder="hy",
        run_as_of="2026-09-30",
        markdown=periods + hdr + hybrid_flow_row,
    )
    assert hy_res.ratio("ebitda_to_cash_interest", "LTM Q3 2026").value is None

    ok_res = extract_statements(
        issuer_key="alsn",
        run_folder="ok",
        run_as_of="2026-09-30",
        markdown=periods + hdr + explicit_ltm_q_row,
    )
    ratio = ok_res.ratio("net_debt_to_ebitda", "LTM Q3 2026")
    assert (ratio.origin, ratio.value, ratio.unit) == ("stated", Decimal("2.90"), "x")


def test_t49_ltm_binding_ignores_fiscal_periods_cited_from_filings_in_source_cells() -> None:
    """A Denominator Source citing the filings an LTM is built from still binds the LTM ratio."""
    periods = """### Period table
| Period | Start | End |
| --- | --- | --- |
| LTM Q3 2026 | 2025-10-01 | 2026-09-30 |
"""
    hdr = (
        "### T4.9 Calculation register\n"
        "| Metric Name | Formula | Numerator Value | Numerator Source"
        " | Denominator Value | Denominator Source | Period | Currency"
        " | Unit | Calculated Value | Calculation Status | Evidence Quality Tier"
        " | Limitations |\n" + "| --- " * 13 + "|\n"
    )
    sources = (
        "10-K FY2025 p41; 10-Q Q3 2026 p5 (FY2025 + 9M 2026 - 9M 2025)",
        "ALSN-Q3-2026-10Q.htm.jsonl, page 5",
    )
    for source in sources:
        row = (
            "| Net debt / EBITDA | Net debt / LTM EBITDA (Reported) | 3515"
            f" | Net debt data 2026-09-30 | 1211 | {source}"
            " | 2026-09-30 | USD | US$m | 2.90 | Calculated | Tier 2b | None |\n"
        )
        res = extract_statements(
            issuer_key="alsn",
            run_folder="src",
            run_as_of="2026-09-30",
            markdown=periods + hdr + row,
        )
        ratio = res.ratio("net_debt_to_ebitda", "LTM Q3 2026")
        assert (ratio.origin, ratio.value, ratio.unit) == ("stated", Decimal("2.90"), "x"), source
