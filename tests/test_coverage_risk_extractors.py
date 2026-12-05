"""Unit tests for react_frontend.coverage_engine.risk_extractors."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.credit_os.source import structured
from react_frontend.coverage_engine.risk_extractors import (
    extract_covenants,
    extract_downside_stress,
    extract_maturities_and_liquidity,
    extract_recovery,
)

PROOF = Path(__file__).resolve().parent.parent / "proof/handoffs"


def _secs(name: str) -> list[dict[str, object]]:
    return structured((PROOF / name).read_bytes(), strict=False)[0]


def test_data_js_sections_input_for_all_four_extractors() -> None:
    mat = extract_maturities_and_liquidity(sections=_secs("CP-1.md"), as_of=date(2025, 12, 31))
    assert mat.stacked_by_seniority is False and mat.coverage_24m_status == "withheld"

    cov = extract_covenants(sections=_secs("CP-4.md"), financial_leverage=Decimal("4.88"))
    assert {t.name: t for t in cov.tests}["Net leverage"].bullet_eligible is False

    rec = extract_recovery(sections=_secs("CP-4C.md"))
    assert rec.scenarios["Base"].fulcrum_class == "Senior unsecured notes"

    ds = extract_downside_stress(sections=_secs("CP-2A.md"))
    fcf = {d.metric: d for d in ds.dumbbells}["Stressed FCF (USD millions)"]
    assert fcf.base_value == Decimal("10.00")
    assert fcf.downside_value == Decimal("-5.1250")
    assert fcf.gap_reason is None


def test_covenant_bullet_eligibility_requires_date_waiver_and_applies() -> None:
    hdr = (
        "| Test | Threshold | Current | Headroom | Direction | Unit "
        "| Test date | Waiver | Applies |"
    )
    md = (
        f"## Findings\n### Chart data: covenant headroom\n{hdr}\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
        "| Net leverage | 5.0 | 4.2 | 0.8x | Passes at or below | x | 2025-03-31 | None | Yes |\n"
        "| CapEx cap | 100 | 80 | 20 | Passes at or below | US$m | 2025-03-31 | Waived | No |\n"
    )
    lev, capex = extract_covenants(markdown=md, financial_leverage=Decimal("4.50")).tests
    assert lev.bullet_eligible is True and lev.gap_reason is None
    assert lev.waiver_status == "None" and lev.applies is True
    assert lev.financial_marker == Decimal("4.50")
    assert lev.financial_marker_label == "not the tested ratio"
    assert (
        capex.bullet_eligible is False and capex.applies is False and capex.financial_marker is None
    )


def test_stacked_seniority_maturities_and_unit_normalization() -> None:
    md = (
        "## Findings\n### Chart data: liquidity\n"
        "| Period | Cash | Undrawn committed facilities | Reporting unit |\n"
        "| --- | --- | --- | --- |\n"
        "| FY2025 | 200 | 400 | US$m |\n\n"
        "### Chart data: debt maturities\n"
        "| Period | Seniority | Debt maturing | Reporting unit |\n"
        "| --- | --- | --- | --- |\n"
        "| FY2026 | 1L | 100 | USD millions |\n"
        "| FY2026 | 2L | 50 | USD millions |\n"
        "| FY2027 | 1L | 150 | USD millions |\n"
    )
    prof = extract_maturities_and_liquidity(markdown=md, as_of=date(2025, 12, 31))
    assert prof.stacked_by_seniority is True and prof.seniority_note is None
    assert [b.seniority for b in prof.annual_bars] == ["1L", "2L", "1L"]
    assert prof.coverage_24m_status == "computed" and prof.coverage_24m_ratio == Decimal("2.00")

    bad = md.replace("| FY2027 | 1L | 150 | USD millions |", "| FY2027 | 1L | 150 | EURm |")
    withheld = extract_maturities_and_liquidity(markdown=bad, as_of=date(2025, 12, 31))
    assert withheld.coverage_24m_ratio is None and withheld.coverage_24m_status == "withheld"


def test_recovery_bounds_and_fallback_table() -> None:
    md = (
        "## Findings\n### Recovery by class\n"
        "| Scenario | Class | Recovery | Unit |\n| --- | --- | --- | --- |\n"
        "| Base | 1L | 105.00 | % |\n| Base | 2L | 25.00 | % |\n"
    )
    c1, c2 = extract_recovery(markdown=md).scenarios["Base"].classes
    assert c1.recovery_pct is None and c1.gap_reason is not None and c1.stacked is False
    assert c2.recovery_pct == Decimal("25.00") and c2.stacked is False


@pytest.mark.parametrize(
    ("scenario_header", "rows", "columns"),
    [
        ("Scenario", ("s00 — control", "s01 - mild", "s02 — severe"), ("s00", "s01", "s02")),
        (
            "Scenario ID | Name",
            ("s00 | Control", "s01 | Mild", "s02 | Severe"),
            ("Control", "Mild", "SEVERE"),
        ),
    ],
)
def test_downside_uses_written_shocks(
    scenario_header: str,
    rows: tuple[str, str, str],
    columns: tuple[str, str, str],
) -> None:
    control, mild, severe = rows
    base_col, mild_col, severe_col = columns
    md = (
        "## Findings\n#### T2DS.1 Scenarios\n"
        f"| {scenario_header} | EBITDA decline s | Cash-interest rate increase k |\n"
        f"| {'--- |' * (scenario_header.count('|') + 3)}\n"
        f"| {control} | 0 | 0 |\n| {mild} | 0.2 (20%) | 0 |\n"
        f"| {severe} | 0.1 (10%) | 0.2000 fraction; 20% |\n\n"
        "#### T2DS.4 Stressed flows and metrics\n"
        f"| Metric | {base_col} | {severe_col} | {mild_col} | Notes | Other |\n"
        "| --- | --- | --- | --- | --- | --- |\n| Cover | 3.10 | 1.40 | 2.00 | 0 | 0 |\n"
    )
    profile = extract_downside_stress(markdown=md)
    assert [(s.scenario_id, s.name.casefold()) for s in profile.scenarios] == [
        ("s00", "control"),
        ("s01", "mild"),
        ("s02", "severe"),
    ]
    (bar,) = profile.dumbbells
    assert (bar.base_scenario, bar.downside_scenario, bar.downside_value) == (
        base_col,
        severe_col,
        Decimal("1.40"),
    )
    filtered = md.replace(f" | {severe_col} | {mild_col}", "").replace(" | 1.40 | 2.00", "")
    filtered = filtered.replace(
        "| --- | --- | --- | --- | --- | --- |", "| --- | --- | --- | --- |"
    )
    assert extract_downside_stress(markdown=filtered).dumbbells == ()


@pytest.mark.parametrize(
    ("period", "amount", "unit", "gap"),
    [
        ("Thereafter (FY2026 onward)", "100", "US$m", "Missing maturity schedule for 2026"),
        ("Q1 2026", "100", "US$m", "Missing maturity schedule for 2026"),
        ("FY2026", "-100", "US$m", "Negative maturity amount"),
        (
            "FY2026",
            "100",
            "Not supplied: no unit",
            "Liquidity (Cash and Undrawn committed facilities) not supplied",
        ),
    ],
)
def test_maturity_schedule_withholds_invalid_inputs(
    period: str, amount: str, unit: str, gap: str
) -> None:
    md = (
        "## Findings\n### Chart data: liquidity\n"
        "| Period | Cash | Undrawn committed facilities | Reporting unit |\n"
        "| --- | --- | --- | --- |\n"
        f"| FY2025 / 2025-09-30 | 300 | 300 | {unit} |\n| FY2024 | 200 | 200 | {unit} |\n\n"
        "### Chart data: debt maturities\n"
        "| Period | Seniority | Debt maturing | Reporting unit |\n| --- | --- | --- | --- |\n"
        f"| {period} | Not applicable: unsplit | {amount} | {unit} |\n"
        f"| FY2027 | Not applicable: unsplit | 100 | {unit} |\n"
    )
    profile = extract_maturities_and_liquidity(markdown=md, as_of=date(2025, 12, 31))
    assert profile.coverage_24m_status == "withheld" and profile.coverage_24m_gap == gap
    assert (
        profile.stacked_by_seniority is False
        and profile.seniority_note == "Seniority split not supplied"
    )
    assert extract_maturities_and_liquidity(markdown=md).total_liquidity == Decimal(600)
    earlier = extract_maturities_and_liquidity(markdown=md, as_of=date(2024, 12, 31))
    assert earlier.total_liquidity == Decimal(400)


@pytest.mark.parametrize(
    ("unit", "tested", "waiver", "headroom", "expected"),
    [
        ("Not supplied: unknown", "2025-03-31", "None", "20 US$m", ("20", "unit")),
        ("x", "Unknown", "None", "0.8x", ("0.8", "test_date")),
        ("bps", "2025-03-31", "Not applicable", "25 bps", ("25", "waiver_status")),
        ("%", "TBD", "None", "15%", ("15", "test_date")),
    ],
)
def test_covenant_gap_fields_preserve_headroom(
    unit: str, tested: str, waiver: str, headroom: str, expected: tuple[str, str]
) -> None:
    value, gap = expected
    md = (
        "## Findings\n### Chart data: covenant headroom\n"
        "| Test | Threshold | Current | Headroom | Direction | Reporting unit | Test date "
        "| Waiver status | Applies |\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
        f"| Net leverage | 5.0 | 4.2 | {headroom} | Passes at or below "
        f"| {unit} | {tested} | {waiver} | Yes |\n"
    )
    (test,) = extract_covenants(markdown=md).tests
    assert test.bullet_eligible is False and test.gap_reason == gap
    assert test.headroom == Decimal(value)
    malformed = md.replace(f"| {headroom} |", "| 20 trailing |")
    assert extract_covenants(markdown=malformed).tests[0].headroom is None
