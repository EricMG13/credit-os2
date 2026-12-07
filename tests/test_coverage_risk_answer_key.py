"""Frozen coordinator answer key for PR 2B-2 (coverage_engine.risk_extractors).

DO NOT EDIT by implementers. Verified by SHA-256 against Spec 2.3 and 7 #6.
Expected values are independent literals from proof/handoffs/CP-1, CP-2A, CP-4, CP-4C.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from react_frontend.coverage_engine.risk_extractors import (
    extract_covenants,
    extract_downside_stress,
    extract_maturities_and_liquidity,
    extract_recovery,
)

REPO = Path(__file__).resolve().parent.parent
PROOF = REPO / "proof/handoffs"


def test_cp4c_independent_recovery_bars_and_shifting_fulcrum() -> None:
    """Spec 7 #6: CP-4C Base 100%/37.5%, Downside 75%/0%, shifting fulcrum, never stacked."""
    prof = extract_recovery(markdown=(PROOF / "CP-4C.md").read_text(encoding="utf-8"))
    assert set(prof.scenarios) >= {"Base", "Downside"}

    base = prof.scenarios["Base"]
    assert base.fulcrum_class == "Senior unsecured notes"
    by_base = {c.class_name: c for c in base.classes}
    assert by_base["Senior secured term loan"].recovery_pct == Decimal("100.00")
    assert by_base["Senior secured term loan"].stacked is False
    assert by_base["Senior secured term loan"].is_fulcrum is False
    assert by_base["Senior unsecured notes"].recovery_pct == Decimal("37.50")
    assert by_base["Senior unsecured notes"].is_fulcrum is True
    assert by_base["Senior unsecured notes"].stacked is False

    down = prof.scenarios["Downside"]
    assert down.fulcrum_class == "Senior secured term loan"
    by_down = {c.class_name: c for c in down.classes}
    assert by_down["Senior secured term loan"].recovery_pct == Decimal("75.00")
    assert by_down["Senior secured term loan"].is_fulcrum is True
    assert by_down["Senior unsecured notes"].recovery_pct == Decimal("0.00")
    assert by_down["Senior unsecured notes"].is_fulcrum is False


def test_cp1_unstacked_maturities_and_withheld_24m_liquidity_ratio() -> None:
    """Spec 7 #6: CP-1 has missing FY2027 -> unstacked bars & withheld 24M ratio."""
    prof = extract_maturities_and_liquidity(
        markdown=(PROOF / "CP-1.md").read_text(encoding="utf-8"),
        as_of=date(2025, 12, 31),
    )
    assert prof.stacked_by_seniority is False
    assert prof.seniority_note == "Seniority split not supplied"
    by_period = {b.period: b for b in prof.annual_bars}
    assert by_period["FY2026"].amount == Decimal(500)
    assert by_period["FY2027"].amount is None and by_period["FY2027"].gap_reason is not None
    assert by_period["FY2028"].amount == Decimal(1250)
    assert prof.coverage_24m_ratio is None and prof.coverage_24m_gap is not None


def test_complete_24m_maturities_ratio_zero_due_and_perimeter_mismatch() -> None:
    """Complete 24M schedule computes ratio; zero due sets status; perimeter mismatch withholds."""
    liq_hdr = (
        "| Period | Cash | Undrawn committed facilities | Reporting unit | Basis and limitation |"
    )
    md_complete = (
        f"## Findings\n### Chart data: liquidity\n{liq_hdr}\n"
        "| --- | --- | --- | --- | --- |\n"
        "| FY2025 | 300 | 300 | US$m | Consolidated as of 2025-12-31 |\n\n"
        "### Chart data: debt maturities\n"
        "| Period | Debt maturing | Reporting unit | Basis and limitation |\n"
        "| --- | --- | --- | --- |\n"
        "| FY2026 | 200 | US$m | Consolidated |\n"
        "| FY2027 | 100 | US$m | Consolidated |\n"
    )
    ok = extract_maturities_and_liquidity(
        markdown=md_complete,
        as_of=date(2025, 12, 31),
        entity_perimeter="consolidated",
        liquidity_perimeter="consolidated",
    )
    assert ok.coverage_24m_ratio == Decimal("2.00") and ok.coverage_24m_gap is None

    mismatch = extract_maturities_and_liquidity(
        markdown=md_complete,
        as_of=date(2025, 12, 31),
        entity_perimeter="restricted_group",
        liquidity_perimeter="consolidated",
    )
    assert mismatch.coverage_24m_ratio is None and mismatch.coverage_24m_gap is not None

    md_zero = md_complete.replace("| FY2026 | 200 |", "| FY2026 | 0 |").replace(
        "| FY2027 | 100 |", "| FY2027 | 0 |"
    )
    zero = extract_maturities_and_liquidity(
        markdown=md_zero,
        as_of=date(2025, 12, 31),
        entity_perimeter="consolidated",
        liquidity_perimeter="consolidated",
    )
    assert zero.coverage_24m_ratio is None
    assert zero.coverage_24m_status == "No maturities due within 24M"


def test_cp4_covenants_headroom_eligibility_and_not_the_tested_ratio_label() -> None:
    """Spec 2.3 #1: explicit direction/unit/test_date/waiver/applies; CP-1 marker labelled."""
    prof = extract_covenants(
        markdown=(PROOF / "CP-4.md").read_text(encoding="utf-8"),
        financial_leverage=Decimal("4.88"),
    )
    by_name = {t.name: t for t in prof.tests}
    net_lev = by_name["Net leverage"]
    assert net_lev.test_direction == "max"
    assert (net_lev.threshold, net_lev.current) == (Decimal("5.0"), Decimal("4.2"))
    assert net_lev.financial_marker == Decimal("4.88")
    assert net_lev.financial_marker_label == "not the tested ratio"

    ic = by_name["Interest cover"]
    assert ic.test_direction == "min" and ic.threshold == Decimal("2.0")

    min_liq = by_name["Minimum liquidity"]
    assert min_liq.current is None and min_liq.bullet_eligible is False


def test_cp2a_downside_stress_dumbbells_preserve_gaps() -> None:
    """CP-2A T2DS.4 extracts Base->Downside pairs and preserves Not calculated gaps."""
    prof = extract_downside_stress(markdown=(PROOF / "CP-2A.md").read_text(encoding="utf-8"))
    assert len(prof.scenarios) >= 2
    # ruling 2026-12-06 D2: the proof CP-2A designates s02 Downside, so s00 -> s02, gaps kept
    assert prof.gap_reason is None
    assert [
        (
            d.metric,
            d.base_scenario,
            d.downside_scenario,
            d.base_value,
            d.downside_value,
            d.gap_reason,
        )
        for d in prof.dumbbells
    ] == [
        ("Stressed FCF (USD millions)", "s00", "s02", Decimal("10.00"), Decimal("-5.1250"), None),
        ("All-in cover (x)", "s00", "s02", Decimal("3.10"), Decimal("1.40"), None),
        (
            "Net leverage (x)",
            "s00",
            "s02",
            Decimal("1.25"),
            None,
            "Not calculated: net debt is missing",
        ),
    ]
