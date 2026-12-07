"""Risk extractor regressions alongside the frozen proof-handoff answer key."""

from datetime import date
from decimal import Decimal
from pathlib import Path

from deploy_workflow.credit_os.source import structured
from react_frontend.coverage_engine.risk_extractors import (
    extract_covenants,
    extract_downside_stress,
    extract_maturities_and_liquidity,
    extract_recovery,
)

PROOF = Path(__file__).resolve().parent.parent / "proof/handoffs"
END = date(2025, 12, 31)
CONSOLIDATED = "Consolidated group as of 2025-12-31"
LIQ = "Chart data: liquidity\nPeriod | Cash | Undrawn committed facilities | Unit"
MAT = "Chart data: debt maturities\nPeriod | Seniority | Debt maturing | Unit"
COV = """Chart data: covenant headroom
Test | Threshold | Current | Headroom | Direction | Unit | Test date | Waiver | Applies"""


def _table(data: str, *, basis: str = "") -> str:
    heading, header, *rows = data.splitlines()
    if basis:
        header += " | Basis"
        rows = [f"{row} | {basis}" for row in rows]
    rule = " | ".join(["---"] * (header.count("|") + 1))
    return f"### {heading}\n" + "".join(f"| {row} |\n" for row in (header, rule, *rows)) + "\n"


def test_structured_inputs() -> None:
    def sections(module: str) -> list[dict[str, object]]:
        return structured((PROOF / f"{module}.md").read_bytes(), strict=False)[0]

    mat = extract_maturities_and_liquidity(sections=sections("CP-1"), as_of=END)
    assert not mat.stacked_by_seniority and mat.coverage_24m_status == "withheld"
    cov = extract_covenants(sections=sections("CP-4"))
    assert not next(t for t in cov.tests if t.name == "Net leverage").bullet_eligible
    rec = extract_recovery(sections=sections("CP-4C"))
    assert rec.scenarios["Base"].fulcrum_class == "Senior unsecured notes"
    ds = extract_downside_stress(sections=sections("CP-2A"))
    # ruling 2026-12-06 D2: the proof CP-2A designates s02 Downside, so s00 -> s02, gaps kept
    assert ds.gap_reason is None and [d.downside_scenario for d in ds.dumbbells] == [
        "s02",
        "s02",
        "s02",
    ]


def test_covenant_eligibility_and_units() -> None:
    md = _table(f"""{COV}
Net leverage | 5 | 4.2 | 0.8x | max | x | 2025-03-31 | None | Yes
CapEx | 100 | 80 | 20 | max | US$m | 2025-03-31 | Waived | No
Cross-unit | 5 | 4.2 | 20 US$m | max | x | 2025-03-31 | None | Yes
Equity | 25% | 30% | 5.0 pp | min | % | 2025-03-31 | None | Yes
Spread | 300bps | 275 bp | 25bps | max | bps | 2025-03-31 | None | Yes
Lite | 5 | 4.2 | 0.8x | max | x | Covenant-lite | Not tested | Yes
Threshold | 5 US$m | 4.2x | 0.8x | max | x | 2025-03-31 | None | Yes
Current | 5x | Not disclosed | 0.8x | max | x | 2025-03-31 | None | Yes""")
    tests = extract_covenants(markdown=md, financial_leverage=Decimal("4.50")).tests
    lev, capex, cross, eq, bp, lite, th, cu = tests
    assert lev.bullet_eligible and lev.gap_reason is None and lev.applies is True
    assert (lev.waiver_status, lev.financial_marker) == ("None", Decimal("4.50"))
    assert lev.financial_marker_label == "not the tested ratio"
    assert not capex.bullet_eligible and capex.applies is False and capex.financial_marker is None
    assert cross.headroom is None and not cross.bullet_eligible and cross.gap_reason
    assert eq.bullet_eligible and eq.headroom == 5
    assert bp.bullet_eligible and (bp.threshold, bp.current, bp.headroom) == (300, 275, 25)
    assert (lite.bullet_eligible, lite.test_date, lite.waiver_status) == (False, None, None)
    assert lite.gap_reason == "Covenant-lite; Not tested"
    assert th.threshold is None and not th.bullet_eligible and th.gap_reason
    assert cu.current is None and cu.gap_reason == "Not disclosed"
    for unit, tested, waiver, headroom, val, gap in (
        ("Not supplied: unknown", "2025-03-31", "None", "20 US$m", "20", "unit"),
        ("x", "Unknown", "None", "0.8x", "0.8", "test_date"),
        ("bps", "2025-03-31", "Not applicable", "25 bps", "25", "waiver_status"),
        ("%", "TBD", "None", "15%", "15", "test_date"),
    ):
        fields = f"5 | 4.2 | {headroom} | max | {unit} | {tested} | {waiver} | Yes"
        md = _table(f"{COV}\nTest | {fields}")
        (row,) = extract_covenants(markdown=md).tests
        assert (row.bullet_eligible, row.headroom, row.gap_reason) == (False, Decimal(val), gap)
        malformed = md.replace(f" | {headroom} |", " | 20 trailing |")
        assert extract_covenants(markdown=malformed).tests[0].headroom is None


def test_stacked_maturities_sort_and_require_matching_units() -> None:
    md = _table(f"{LIQ}\nFY2025 | 200 | 400 | US$m", basis=CONSOLIDATED) + _table(
        f"""{MAT}
Thereafter | 1L | 10 | US$m
FY2027 | 1L | 150 | USD millions
FY2026 | 1L | 100 | USD millions
FY2026 | 2L | 50 | USD millions
2028+ | Not supplied: no split | Not supplied: missing | US$m""",
        basis=CONSOLIDATED,
    )
    prof = extract_maturities_and_liquidity(markdown=md, as_of=END)
    assert prof.stacked_by_seniority and prof.seniority_note is None
    periods = [b.period for b in prof.annual_bars]
    assert periods == ["FY2026", "FY2026", "FY2027", "Thereafter", "2028+"]
    assert [b.seniority for b in prof.annual_bars] == ["1L", "2L", "1L", "1L", None]
    assert (prof.coverage_24m_status, prof.coverage_24m_ratio) == ("computed", 2)
    bad = md.replace("150 | USD millions", "150 | EURm")
    prof = extract_maturities_and_liquidity(markdown=bad, as_of=END)
    assert (prof.coverage_24m_status, prof.coverage_24m_ratio) == ("withheld", None)


def test_24m_withholds_invalid_annual_inputs() -> None:
    for period, amount, unit, gap in (
        ("Thereafter (FY2026 onward)", 100, "US$m", "Missing maturity schedule for 2026"),
        ("Q1 2026", 100, "US$m", "Missing maturity schedule for 2026"),
        ("FY2026", -100, "US$m", "Negative maturity amount"),
        ("FY2026", 100, "", "Liquidity (Cash and Undrawn committed facilities) not supplied"),
    ):
        md = _table(
            f"{LIQ}\nFY2025 / 2025-12-31 | 300 | 300 | {unit}\nFY2024 | 200 | 200 | {unit}",
            basis=CONSOLIDATED,
        ).replace(
            f"FY2024 | 200 | 200 | {unit} | {CONSOLIDATED}",
            f"FY2024 | 200 | 200 | {unit} | Consolidated group as of 2024-12-31",
        )
        md += _table(
            f"{MAT}\n{period} | | {amount} | {unit}\nFY2027 | | 100 | {unit}", basis=CONSOLIDATED
        )
        prof = extract_maturities_and_liquidity(markdown=md, as_of=END)
        assert (prof.coverage_24m_status, prof.coverage_24m_gap) == ("withheld", gap)
        assert not prof.stacked_by_seniority
        assert prof.seniority_note == "Seniority split not supplied"
        assert extract_maturities_and_liquidity(markdown=md).total_liquidity == 600
        old = extract_maturities_and_liquidity(markdown=md, as_of=date(2024, 12, 31))
        assert old.total_liquidity == 400


def test_24m_withholds_identically_qualified_bases() -> None:
    for basis in (
        "Consolidated group excluding UK subsidiaries as of 2025-12-31",
        "Consolidated group including UK subsidiaries as of 2025-12-31",
        "Restricted subsidiary group as of 2025-12-31",
        "Acme Funding LLC as of 2025-12-31",
    ):
        markdown = _table(f"{LIQ}\nFY2025 | 325 | 275 | US$m", basis=basis) + _table(
            f"{MAT}\nFY2026 | | 210 | US$m\nFY2027 | | 90 | US$m", basis=basis
        )
        prof = extract_maturities_and_liquidity(markdown=markdown, as_of=END)
        assert (prof.coverage_24m_status, prof.coverage_24m_ratio) == ("withheld", None), basis
        assert prof.coverage_24m_gap and not prof.coverage_24m_operands


def test_24m_inherits_handoff_date_for_undated_consolidated_rows() -> None:
    basis = "Consolidated group"
    liquidity = _table(f"{LIQ}\nFY2025 | 325 | 275 | US$m", basis=basis)
    maturities = _table(f"{MAT}\nFY2026 | | 210 | US$m\nFY2027 | | 90 | US$m", basis=basis)
    prof = extract_maturities_and_liquidity(markdown=liquidity + maturities, as_of=END)
    assert (prof.coverage_24m_status, prof.coverage_24m_ratio) == ("computed", Decimal("2.00"))
    assert prof.coverage_24m_gap is None

    for mismatch in (
        liquidity.replace(basis, f"{basis} as of 2024-12-31") + maturities,
        liquidity + maturities.replace(basis, f"{basis} as of 2024-12-31", 1),
    ):
        prof = extract_maturities_and_liquidity(markdown=mismatch, as_of=END)
        assert (prof.coverage_24m_status, prof.coverage_24m_ratio) == ("withheld", None)
        assert prof.coverage_24m_gap and not prof.coverage_24m_operands


def test_recovery_bounds_units_and_fulcrum() -> None:
    md = _table("""Recovery by class
Scenario | Class | Recovery | Unit
Base | 1L | 105 | %
Base | 2L | 25 | %
Base | 3L | 75 | US$m
 | 4L | 80% |""")
    md += _table("T4E.6 Attachment and detachment\nScenario | Attach | Detach\nBase | 25 | 75")
    md += _table("T4E.6 Fulcrum class\nScenario | Fulcrum class\nBase | 2L")
    high, valid, money = extract_recovery(markdown=md).scenarios["Base"].classes
    assert high.recovery_pct is None and high.gap_reason and not high.stacked
    assert valid.recovery_pct == 25 and not valid.stacked and valid.is_fulcrum
    assert money.recovery_pct is None and money.gap_reason


def test_downside_shocks_and_aliases() -> None:
    combined = "s00 — control/s01 - mild/s02 — severe"
    for cells, base, stress in (
        (combined, "s00", "s02"),
        (combined, "s00 - control", "s02 — severe"),
        ("s00 | Control/s01 | Mild/s02 | Severe", "Control", "SEVERE"),
    ):
        control, mild, severe = cells.split("/")
        header = "Scenario ID | Name" if "|" in cells else "Scenario"
        md = _table(f"""T2DS.1 Scenarios
{header} | EBITDA decline s | Cash-interest rate increase k
{control} | 0 | 0
{mild} | 20% | 0%
{severe} | 0.10 (10%) | 0.2000 fraction; 20%
Not supplied: no downside case{" | " * (2 + header.count("|"))}""")
        metrics = _table(f"T2DS.4\nMetric | {base} | {stress} | Mild | Other\nA | 3 | 1.4 | 2 | 0")
        prof = extract_downside_stress(markdown=md + metrics)
        assert [s.scenario_id for s in prof.scenarios] == ["s00", "s01", "s02"]
        assert [s.name.lower() for s in prof.scenarios] == ["control", "mild", "severe"]
        (bar,) = prof.dumbbells
        assert (bar.base_scenario, bar.downside_scenario) == (base, stress)
        assert bar.downside_value == Decimal("1.4")
        filtered = _table(f"T2DS.4\nMetric | {base} | Notes | Other\nCover | 3 | 0 | 0")
        assert extract_downside_stress(markdown=md + filtered).dumbbells == ()
    impostor = _table("T2DS.10 Follow-up\nScenario | EBITDA decline\nOther | 99%")
    metrics = _table("T2DS.4\nMetric | Base | Downside | Other | Base\nCover | 3 | 1 | 9 | 7")
    (bar,) = extract_downside_stress(markdown=impostor + metrics).dumbbells
    assert (bar.base_value, bar.downside_scenario, bar.downside_value) == (3, "Downside", 1)


_SHOCKS = "Scenario ID | Name | EBITDA decline s | Cash-interest increase k\n"


def _downside(names: tuple[str, str, str], s1: str, s2: str, header: str) -> object:
    t1 = _table(
        f"T2DS.1 Scenarios\n{_SHOCKS}s00 | {names[0]} | 0 | 0\n"
        f"s01 | {names[1]} | {s1}\ns02 | {names[2]} | {s2}"
    )
    t4 = _table(f"T2DS.4\n{header}\nCover | 3 | 7.5 | 4.3")
    return extract_downside_stress(markdown=t1 + t4)


def test_downside_is_the_designated_scenario_not_the_summed_one() -> None:
    # S01 -30% / 7.5x would lose a unit-mixing sum to S02 -5% + 100 bps / 4.3x.
    prof = _downside(
        ("Control", "Downside", "Rate shock"),
        "-30% | 0%",
        "-5% | 100 bps",
        "Metric | s00 | s01 | s02",
    )
    (bar,) = prof.dumbbells  # type: ignore[attr-defined]
    assert (bar.downside_scenario, bar.downside_value) == ("s01", Decimal("7.5"))
    assert prof.gap_reason is None  # type: ignore[attr-defined]


def test_no_designated_downside_is_an_explicit_gap() -> None:
    prof = _downside(
        ("Control", "Cost shock", "Rate shock"),
        "-30% | 0%",
        "-5% | 100 bps",
        "Metric | s00 | s01 | s02",
    )
    assert prof.dumbbells == () and prof.gap_reason  # type: ignore[attr-defined]
    two = _downside(
        ("Control", "Downside", "Severe"), "-5% | 0", "-30% | 0", "Metric | s00 | s01 | s02"
    )
    assert two.dumbbells == () and "Several" in str(two.gap_reason)  # type: ignore[attr-defined]


def test_unreadable_shock_is_never_read_as_zero() -> None:
    prof = _downside(
        ("Control", "Cost shock", "Rate shock"),
        "Not supplied | Not supplied",
        "-5% | 100 bps",
        "Metric | s00 | s01 | s02",
    )
    assert prof.dumbbells == () and prof.gap_reason  # type: ignore[attr-defined]
    named = _downside(
        ("Control", "Downside", "Rate shock"),
        "Not supplied | Not supplied",
        "-5% | 100 bps",
        "Metric | s00 | s01 | s02",
    )
    assert [d.downside_scenario for d in named.dumbbells] == ["s01"]  # type: ignore[attr-defined]


_DHEAD = (
    "Scenario ID | Name | {des} | EBITDA decline s | Cash-interest increase k"
    " | Anchor | Category | Source | Notes"
)


def _designated(
    rows: tuple[tuple[str, str, str, str, str], ...], t4: str, des: str = "Designation"
) -> object:
    body = "".join(f"\n{sid} | {n} | {d} | {e} | {k} | a | c | s | n" for sid, n, d, e, k in rows)
    t1 = _table("T2DS.1 Scenarios\n" + _DHEAD.format(des=des) + body)
    return extract_downside_stress(markdown=t1 + _table(f"T2DS.4\n{t4}"))


_T4 = "Metric | s00 | s01 | s02 | s03\nCover | 3 | 2.5 | 1.4 | 2.0"
_STRESS_ROWS = (
    ("s00", "Unchanged control", "Control", "0", "0"),
    ("s01", "Moderate joint stress", "Sensitivity", "20%", "30%"),
    ("s02", "Adverse joint stress", "Downside", "40%", "30%"),
    ("s03", "Severe rate stress", "Sensitivity", "0%", "60%"),
)
_SHOCK_ROWS = (
    ("s00", "Unchanged", "Control", "0", "0"),
    ("s01", "Cost shock", "Sensitivity", "20%", "0%"),
    ("s02", "Rate shock", "Downside", "0%", "60%"),
    ("s03", "Joint shock", "Sensitivity", "10%", "10%"),
)


def _with(rows: tuple[tuple[str, ...], ...], **designation: str) -> tuple[tuple[str, ...], ...]:
    return tuple((r[0], r[1], designation.get(r[0], r[2]), *r[3:]) for r in rows)


def test_designation_column_picks_downside_over_stress_names() -> None:
    prof = _designated(_STRESS_ROWS, _T4, des="DESIGNATION")  # type: ignore[arg-type]
    assert prof.gap_reason is None  # type: ignore[attr-defined]
    (bar,) = prof.dumbbells  # type: ignore[attr-defined]
    assert (bar.base_scenario, bar.downside_scenario) == ("s00", "s02")
    assert (bar.base_value, bar.downside_value) == (Decimal(3), Decimal("1.4"))
    assert prof.scenarios[2].designation == "Downside"  # type: ignore[attr-defined]


def test_designation_zero_or_several_downside_is_an_explicit_gap() -> None:
    zero = _designated(_with(_SHOCK_ROWS, s02="Sensitivity"), _T4)  # type: ignore[arg-type]
    assert zero.dumbbells == ()  # type: ignore[attr-defined]
    assert "No scenario is designated Downside in T2DS.1" in str(zero.gap_reason)  # type: ignore[attr-defined]
    two = _designated(_with(_SHOCK_ROWS, s01="Downside"), _T4)  # type: ignore[arg-type]
    assert two.dumbbells == ()  # type: ignore[attr-defined]
    assert "Several scenarios are designated Downside in T2DS.1: s01, s02" in str(two.gap_reason)  # type: ignore[attr-defined]


def test_designation_without_control_is_an_explicit_gap() -> None:
    prof = _designated(_with(_SHOCK_ROWS, s00="Sensitivity"), _T4)  # type: ignore[arg-type]
    assert prof.dumbbells == ()  # type: ignore[attr-defined]
    assert "No scenario is designated Control in T2DS.1" in str(prof.gap_reason)  # type: ignore[attr-defined]


def test_designation_with_two_control_rows_is_an_explicit_gap() -> None:
    prof = _designated(_with(_SHOCK_ROWS, s01="Control"), _T4)  # type: ignore[arg-type]
    assert prof.dumbbells == ()  # type: ignore[attr-defined]
    assert "Several scenarios are designated Control in T2DS.1: s00, s01" in str(prof.gap_reason)  # type: ignore[attr-defined]


def test_designated_downside_without_a_t2ds4_column_is_an_explicit_gap() -> None:
    for t4 in ("Metric | s00 | s01 | s03\nCover | 3 | 2 | 1", "Metric | s00\nCover | 3"):
        prof = _designated(_SHOCK_ROWS, t4)  # type: ignore[arg-type]
        assert prof.dumbbells == ()  # type: ignore[attr-defined]
        reason = str(prof.gap_reason)  # type: ignore[attr-defined]
        assert "s02" in reason and "has no column in T2DS.4" in reason


def test_designation_overrides_a_downside_name_on_another_row() -> None:
    rows = (
        ("s00", "Unchanged", "Control", "0", "0"),
        ("s01", "Downside case", "Sensitivity", "20%", "0%"),
        ("s02", "Joint shock", "Downside", "40%", "30%"),
    )
    prof = _designated(rows, "Metric | s00 | s01 | s02\nCover | 3 | 2 | 1")
    (bar,) = prof.dumbbells  # type: ignore[attr-defined]
    assert (bar.downside_scenario, bar.downside_value) == ("s02", Decimal(1))
    assert prof.gap_reason is None  # type: ignore[attr-defined]


def test_designated_control_need_not_be_s00() -> None:
    rows = (
        ("s00", "Unchanged", "Sensitivity", "0", "0"),
        ("s01", "Joint shock", "Downside", "40%", "30%"),
        ("s05", "Flat", "Control", "0", "0"),
    )
    prof = _designated(rows, "Metric | s00 | s01 | s05\nCover | 9 | 1 | 3")
    (bar,) = prof.dumbbells  # type: ignore[attr-defined]
    assert (bar.base_scenario, bar.base_value) == ("s05", Decimal(3))
    assert bar.downside_scenario == "s01"


def test_legacy_table_without_designation_keeps_the_name_regex_path() -> None:
    fixture = Path(__file__).parent / "fixtures/tdg_sol_high_2026_11_13/CP-2A-T2DS.1.md"
    t1 = "### T2DS.1\n" + fixture.read_text(encoding="utf-8")
    prof = extract_downside_stress(
        markdown=t1 + _table("T2DS.4\nMetric | s00 | s01 | s02\nCover | 3 | 2 | 1")
    )
    assert prof.dumbbells == ()
    assert str(prof.gap_reason).startswith("Several scenarios are designated downside")
    assert prof.scenarios and all(getattr(s, "designation", None) is None for s in prof.scenarios)


def test_designated_row_matches_its_id_column_before_another_rows_name() -> None:
    rows = (
        ("s00", "Unchanged", "Control", "0", "0"),
        ("s05", "s03", "Downside", "40%", "0"),
        ("s03", "Joint shock", "Sensitivity", "20%", "0"),
    )
    prof = _designated(rows, "Metric | s00 | s03 | s05\nCover | 3 | 2 | 1")
    (bar,) = prof.dumbbells  # type: ignore[attr-defined]
    assert prof.gap_reason is None  # type: ignore[attr-defined]
    assert (bar.base_scenario, bar.downside_scenario) == ("s00", "s05")
    assert bar.downside_value == Decimal(1)


def test_designated_row_with_id_column_is_not_a_false_gap_when_a_name_collides() -> None:
    rows = (
        ("s00", "Unchanged", "Control", "0", "0"),
        ("s01", "s02", "Sensitivity", "20%", "0"),
        ("s02", "Joint shock", "Downside", "40%", "0"),
    )
    prof = _designated(rows, "Metric | s00 | s01 | s02\nCover | 3 | 2 | 1")
    (bar,) = prof.dumbbells  # type: ignore[attr-defined]
    assert prof.gap_reason is None  # type: ignore[attr-defined]
    assert bar.downside_scenario == "s02"
    assert bar.downside_value == Decimal(1)


def test_control_and_downside_sharing_a_scenario_id_is_an_explicit_gap() -> None:
    for control_id, downside_id in (("s01", "s01"), ("s01", "S01")):
        rows = (
            ("s00", "Other", "Sensitivity", "0", "0"),
            (control_id, "Flat", "Control", "0", "0"),
            (downside_id, "Shock", "Downside", "40%", "0"),
        )
        prof = _designated(rows, "Metric | s00 | s01\nCover | 3 | 1")
        assert prof.dumbbells == ()  # type: ignore[attr-defined]
        reason = str(prof.gap_reason)  # type: ignore[attr-defined]
        assert "Control and Downside share" in reason and "T2DS.4" in reason


def test_designated_control_without_a_t2ds4_column_is_an_explicit_gap() -> None:
    rows = (
        ("s00", "Flat", "Control", "0", "0"),
        ("s01", "Shock", "Downside", "40%", "0"),
        ("s02", "Other", "Sensitivity", "0", "0"),
        ("s03", "Another", "Sensitivity", "0", "0"),
    )
    prof = _designated(rows, "Metric | s01\nCover | 1")
    assert prof.dumbbells == ()  # type: ignore[attr-defined]
    reason = str(prof.gap_reason)  # type: ignore[attr-defined]
    assert "s00" in reason and "has no column in T2DS.4" in reason


def test_absent_t2ds4_is_an_explicit_gap_for_designated_scenarios() -> None:
    body = "".join(
        f"\n{sid} | {n} | {d} | {e} | {k} | a | c | s | n"
        for sid, n, d, e, k in (
            ("s00", "Flat", "Control", "0", "0"),
            ("s01", "Shock", "Downside", "40%", "0"),
        )
    )
    t1 = _table("T2DS.1 Scenarios\n" + _DHEAD.format(des="Designation") + body)
    prof = extract_downside_stress(markdown=t1)
    assert prof.dumbbells == ()
    assert "Scenario s00 (Control) has no column in T2DS.4" in str(prof.gap_reason)


def test_empty_designation_cells_leave_no_designated_control() -> None:
    rows = tuple((r[0], r[1], "", r[3], r[4]) for r in _SHOCK_ROWS)
    prof = _designated(rows, _T4)
    assert all(s.designation is None for s in prof.scenarios)  # type: ignore[attr-defined]
    assert "No scenario is designated Control in T2DS.1" in str(prof.gap_reason)  # type: ignore[attr-defined]
