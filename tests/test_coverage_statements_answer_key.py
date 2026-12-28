"""Frozen coordinator answer key for PR 2A (coverage_engine.statements + forecast eligibility).

DO NOT EDIT by implementers. Verified by SHA-256 against Spec 2.1, 7 #3, 7 #6, Ruling 1.1,
#371, and #427/#428/#358. Expected values are independent hand-computed literals.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from react_frontend.coverage_engine.statements import (
    check_forecast_eligibility,
    extract_statements,
)

REPO = Path(__file__).resolve().parent.parent
TDG_HANDOFF = REPO / "tests/fixtures/live_2026_11_15/earnings_update-CP-1-draft3-accepted.md"


def _tdg_text() -> str:
    return TDG_HANDOFF.read_text(encoding="utf-8")


def test_tdg_retained_statements_periods_and_stated_first_ratios() -> None:
    """Spec 7 #3: T4.2 dates, NET SALES=7940, Gross profit=4672, CapEx=-165, T4.9 stated first."""
    res = extract_statements(
        issuer_key="tdg",
        run_folder="tdg-2024-09-30",
        run_as_of="2024-09-30",
        markdown=_tdg_text(),
    )
    assert "FY2024" in res.periods and "FY2023" in res.periods
    fy24 = res.periods["FY2024"]
    assert (fy24.period_kind, fy24.period_start, fy24.period_end, fy24.calendar_quarter) == (
        "FY",
        date(2023, 10, 1),
        date(2024, 9, 30),
        "2024-Q3",
    )

    rev = res.canonical("revenue", "FY2024")
    assert not rev.ambiguous and rev.value == Decimal(7940)
    assert rev.currency == "USD" and rev.scale == "millions"
    assert res.canonical("gross_profit", "FY2024").value == Decimal(4672)
    assert res.canonical("capex", "FY2024").value == Decimal(-165)
    assert res.canonical("total_debt", "FY2024").value == Decimal(24880)
    assert res.canonical("total_equity", "FY2024").value == Decimal(-6283)

    gm = res.ratio("gross_margin", "FY2024")
    assert (gm.origin, gm.value, gm.unit) == ("stated", Decimal("59.00"), "%")

    capex_pct = res.ratio("capex_pct", "FY2024")
    assert (capex_pct.origin, capex_pct.value, capex_pct.unit) == ("stated", Decimal("2.00"), "%")

    d_to_cap = res.ratio("debt_to_cap", "FY2024")
    assert d_to_cap.value is None and d_to_cap.gap_reason is not None

    rev_cells = [
        c
        for c in res.cells
        if c.statement_kind == "T4.4" and c.period_label == "FY2024" and c.raw_text == "7940"
    ]
    assert len(rev_cells) == 1
    assert rev_cells[0].physical_line > 0 and rev_cells[0].written_heading == "NET SALES"


def test_tdg_companion_fallback_computed_ratios_and_negative_capex_note() -> None:
    """Spec 7 #3 fallback: omit T4.9 Gross margin & Capex/revenue -> 58.84% and 2.08%."""
    lines = [
        line
        for line in _tdg_text().splitlines()
        if not line.startswith(("| Gross margin fraction |", "| Capex / revenue |"))
    ]
    res = extract_statements(
        issuer_key="tdg",
        run_folder="tdg-fallback",
        run_as_of="2024-09-30",
        markdown="\n".join(lines),
    )
    gm = res.ratio("gross_margin", "FY2024")
    assert (gm.origin, gm.value, gm.unit) == ("computed", Decimal("58.84"), "%")

    capex_pct = res.ratio("capex_pct", "FY2024")
    assert (capex_pct.origin, capex_pct.value, capex_pct.unit) == ("computed", Decimal("2.08"), "%")
    assert capex_pct.note is not None and "negative" in capex_pct.note.casefold()


def test_ambiguous_alias_withheld_and_bare_ratio_never_coerced_371() -> None:
    """Conflicting aliases withhold value; bare non-ratio T4.9 rows never coerce to %."""
    hdr = (
        "| Metric Name | Formula | Numerator Value | Numerator Source"
        " | Denominator Value | Denominator Source | Period | Currency"
        " | Unit | Calculated Value | Calculation Status | Evidence Quality Tier"
        " | Limitations |"
    )
    sep = "| --- " * 13 + "|"
    row1 = (
        "| Custom indicator | n/d | 1 | s | 2 | s | Q3-2026 | USD | US$m"
        " | 0.45 | Stated | 1 | Bare count without percent semantics |"
    )
    row2 = (
        "| Total debt / EBITDA | d/e | 1000 | s | 200 | s | Q3-2026 | USD | US$m"
        " | 5.00 | Calculated | 1 | Ratio |"
    )
    md = (
        "## Findings\n### Period table\n| Period | Start | End |\n| --- | --- | --- |\n"
        "| Q3-2026 | 2026-07-01 | 2026-09-30 |\n\n"
        "### T4.4 Income statement\n| Line item | Q3-2026 | Unit | Basis | Source |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| Revenue | 500 | USD millions | Reported | 10-Q |\n"
        "| Net sales | 525 | USD millions | Reported | 10-Q |\n"
        "| Gross profit | 250 | USD millions | Reported | 10-Q |\n\n"
        f"### T4.9 Calculation register\n{hdr}\n{sep}\n{row1}\n{row2}\n"
    )
    res = extract_statements(
        issuer_key="ambig", run_folder="r1", run_as_of="2026-09-30", markdown=md
    )
    assert res.periods["Q3-2026"].period_kind == "FQ"
    assert res.periods["Q3-2026"].calendar_quarter == "2026-Q3"

    rev = res.canonical("revenue", "Q3-2026")
    assert rev.ambiguous is True and rev.value is None and len(rev.candidates) == 2

    lev = res.ratio("total_debt_to_ebitda", "Q3-2026")
    assert (lev.origin, lev.value, lev.unit) == ("stated", Decimal("5.00"), "x")


def test_exact_decimal_scale_conversion_and_cross_currency_refusal() -> None:
    """Thousands <-> millions rescale ONLY with explicit matching currency & scale."""
    md_ok = (
        "## Findings\n### Period table\n| Period | Start | End |\n| --- | --- | --- |\n"
        "| FY2024 | 2024-01-01 | 2024-12-31 |\n\n"
        "### T4.4 Income statement\n| Line item | FY2024 | Unit | Basis | Source |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| Revenue | 1000000 | USD thousands | Reported | 10-K |\n"
        "| Gross profit | 400 | USD millions | Reported | 10-K |\n"
        "| EBITDA (Reported) | 200 | USD millions | Reported | 10-K |\n\n"
        "### T4.6 Balance sheet\n| Line item | FY2024 | Unit | Basis | Source |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| Total Debt | 600 | USD millions | Reported | 10-K |\n"
        "| Total Equity | 400 | USD millions | Reported | 10-K |\n"
    )
    ok = extract_statements(
        issuer_key="scale", run_folder="r2", run_as_of="2024-12-31", markdown=md_ok
    )
    gm = ok.ratio("gross_margin", "FY2024")
    assert (gm.origin, gm.value, gm.unit) == ("computed", Decimal("40.00"), "%")
    dtc = ok.ratio("debt_to_cap", "FY2024")
    assert (dtc.origin, dtc.value, dtc.unit) == ("computed", Decimal("60.00"), "%")

    md_ccy = md_ok.replace("USD millions", "EUR millions")
    bad = extract_statements(
        issuer_key="ccy", run_folder="r3", run_as_of="2024-12-31", markdown=md_ccy
    )
    gm_bad = bad.ratio("gross_margin", "FY2024")
    assert gm_bad.value is None and gm_bad.gap_reason is not None


def test_published_model_forecast_eligibility_427_428() -> None:
    """#427/#428/#358: withheld run suppresses models & handoff tables; CP-1-only allowed."""
    withheld = check_forecast_eligibility(
        run_record={"folder": "r-bad", "forecastWithheld": "the forecast inputs state no `scale`"},
        models=[{"runFolder": "r-bad", "source": "CP-1"}],
    )
    assert withheld.eligible is False and withheld.suppress_handoff_tables is True
    assert withheld.reason is not None and "scale" in withheld.reason

    cp1_only = check_forecast_eligibility(
        run_record={"folder": "r-cp1"},
        models=[{"runFolder": "r-cp1", "source": "CP-1"}],
    )
    assert cp1_only.eligible is True and cp1_only.suppress_handoff_tables is False
    assert cp1_only.source == "CP-1"

    no_model = check_forecast_eligibility(run_record={"folder": "r-none"}, models=[])
    assert no_model.eligible is False and no_model.suppress_handoff_tables is False
