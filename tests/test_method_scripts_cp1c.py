"""Causal verification and property tests for CP-1C dual-EV, cross-checks, and comparability."""

from __future__ import annotations

import statistics
from datetime import date
from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from deploy_workflow import method_scripts as ms
from deploy_workflow import method_scripts_cp1c as cp1c


def _by_figure(text: str, upstream: dict[str, str] | None = None) -> dict[str, ms.Outcome]:
    return {o.figure: o for o in ms.run("CP-1C", text, upstream)}


def _doc(body: str, limitations: str = "- No limitation changes the conclusions of CP-1C.") -> str:
    return (
        "---\nissuer_name: Borrower Co\nmodule_id: CP-1C\n---\n\n"
        "## Findings\n\n"
        "### Bottom line\n**We view peers as informative.**\n\n"
        "### Key findings\n- **Multiples frame value.** Comps sit in range.\n\n"
        "### Contrary evidence and what would change the view\n"
        "Higher rates compress multiples.\n\n"
        f"### Limitations\n{limitations}\n\n"
        f"{body}"
    )


def _t48_basic() -> str:
    return (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | Mkt Cap | Date | EV | EV/EBITDA | Period | Metric Def "
        "| Comp Status | Source |\n"
        "|---|---|---|---|---|---|---|---|---|\n"
        "| Peer A | 600 | 2024-12-31 | 800 | 8.0x | 2024-12-31 | Reported | Comparable | S1 |\n"
        "| Peer B | 800 | 2024-12-31 | 1,000 | 10.0x | 2024-12-31 | Reported | Comparable | S1 |\n"
        "| Peer C | 1,000 | 2024-12-31 | 1,200 | 12.0x | 2024-12-31 | Reported | Comparable "
        "| S1 |\n\n"
    )


def _t49_basic(source: str = "Filing S2", *, tv_ebitda: str = "TV/EBITDA") -> str:
    return (
        "### T4.9 - Transaction comps\n\n"
        f"| Txn Name | Date | Type | Buyer/Seller | TV | {tv_ebitda} | Period | Metric Def "
        "| Comp Status | Source |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n"
        f"| Deal 1 | 2024-08-01 | M&A | B1/S1 | 900 | 9.0x | 2024-12-31 | Reported "
        f"| Comparable | {source} |\n"
        f"| Deal 2 | 2024-09-01 | M&A | B2/S2 | 1,100 | 11.0x | 2024-12-31 | Reported "
        f"| Comparable | {source} |\n"
        f"| Deal 3 | 2024-10-01 | M&A | B3/S3 | 1,300 | 13.0x | 2024-12-31 | Reported "
        f"| Comparable | {source} |\n\n"
    )


def _t46_dual() -> str:
    return (
        "### T4.6 - Summary statistics\n\n"
        "| Metric | Borrower Value | Peer Avg | Median | Min | Max | Q1 | Q3 | N "
        "| Borrower Position |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n"
        "| Trading EV/EBITDA (T4.8) | — | Not calculable (N=3) | 10.0x | 8.0x | 12.0x "
        "| Not calculable | Not calculable | 3 | n/a |\n"
        "| Precedent M&A EV/EBITDA (T4.9) | — | Not calculable (N=3) | 11.0x | 9.0x | 13.0x "
        "| Not calculable | Not calculable | 3 | n/a |\n\n"
    )


def _t410_dual(t49_high: str = "USD 6,500m") -> str:
    return (
        "### T4.10 - Implied enterprise value\n\n"
        "| Method | Multiple Source/Value | Borrower Metric/Period | Low | Median | High "
        "| Calc Status | Limitations |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| Public Trading EV/EBITDA (T4.8) | T4.6 | EBITDA FY2024 USD 500m "
        "| USD 4,000m | USD 5,000m | USD 6,000m | Calculated | Indicative. |\n"
        "| Precedent M&A EV/EBITDA (T4.9) | T4.6 | EBITDA FY2024 USD 500m "
        f"| USD 4,500m | USD 5,500m | {t49_high} | Calculated | Indicative. |\n\n"
    )


# 1. Dual-EV separation -------------------------------------------------------------------------


def test_blended_t410_row_is_contradicted():
    t410 = (
        "### T4.10 - Implied enterprise value\n\n"
        "| Method | Multiple Source/Value | Borrower Metric/Period | Low | Median | High |\n"
        "|---|---|---|---|---|---|\n"
        "| Blended EV/EBITDA (T4.8 + T4.9) | T4.6 | EBITDA FY2024 USD 500m "
        "| USD 4,000m | USD 5,250m | USD 6,500m |\n\n"
    )
    text = _doc(_t48_basic() + _t49_basic() + _t46_dual() + t410)
    found = _by_figure(text)
    outcome = found["Implied EV separation: Blended EV/EBITDA (T4.8 + T4.9)"]
    assert outcome.status == "contradicted"
    issues = ms.issues("CP-1C", text)
    assert any("Blended EV/EBITDA" in issue for issue in issues)


def test_blended_t46_row_is_contradicted():
    t46 = (
        "### T4.6 - Summary statistics\n\n"
        "| Metric | Borrower Value | Peer Avg | Median | Min | Max | N | Borrower Position |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| Combined Trading & Transaction EV/EBITDA | — | Not calculable | 10.5x | 8.0x | 13.0x "
        "| 6 | n/a |\n\n"
    )
    text = _doc(_t48_basic() + _t49_basic() + t46)
    found = _by_figure(text)
    outcome = found["Benchmark separation: Combined Trading & Transaction EV/EBITDA"]
    assert outcome.status == "contradicted"
    assert ms.issues("CP-1C", text)


def test_unlabelled_t410_row_contradicted_when_both_t48_and_t49_exist():
    t410 = (
        "### T4.10 - Implied enterprise value\n\n"
        "| Method | Multiple Source/Value | Borrower Metric/Period | Low | Median | High |\n"
        "|---|---|---|---|---|---|\n"
        "| EV/EBITDA | T4.6 | EBITDA FY2024 USD 500m | USD 4,000m | USD 5,000m | USD 6,000m |\n\n"
    )
    text = _doc(_t48_basic() + _t49_basic() + _t46_dual() + t410)
    found = _by_figure(text)
    assert found["Implied EV separation: EV/EBITDA"].status == "contradicted"
    assert ms.issues("CP-1C", text)


def test_separate_t48_and_t49_rows_both_agree():
    text = _doc(_t48_basic() + _t49_basic() + _t46_dual() + _t410_dual())
    assert ms.issues("CP-1C", text) == ()
    found = _by_figure(text)
    for label in ("Public Trading EV/EBITDA (T4.8)", "Precedent M&A EV/EBITDA (T4.9)"):
        for case in ("Low", "Base", "High"):
            assert found[f"Implied EV {case}: {label}"].status == "agreed"


def test_wrong_t49_implied_ev_flags_only_t49_without_collision():
    text = _doc(_t48_basic() + _t49_basic() + _t46_dual() + _t410_dual(t49_high="USD 7,000m"))
    found = _by_figure(text)
    assert found["Implied EV High: Public Trading EV/EBITDA (T4.8)"].status == "agreed"
    assert found["Implied EV High: Precedent M&A EV/EBITDA (T4.9)"].status == "disagreed"
    (issue,) = ms.issues("CP-1C", text)
    assert "Precedent M&A EV/EBITDA (T4.9)" in issue


def test_private_issuer_t49_only_with_tier2_disclosure_passes():
    t46 = (
        "### T4.6 - Summary statistics\n\n"
        "| Metric | Borrower Value | Peer Avg | Median | Min | Max | N | Borrower Position |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| Precedent M&A EV/EBITDA (T4.9) | — | Not calculable | 11.0x | 9.0x | 13.0x "
        "| 3 | n/a |\n\n"
    )
    t410 = (
        "### T4.10 - Implied enterprise value\n\n"
        "| Method | Multiple Source/Value | Borrower Metric/Period | Low | Median | High |\n"
        "|---|---|---|---|---|---|\n"
        "| Precedent M&A EV/EBITDA (T4.9) | T4.6 | EBITDA FY2024 USD 500m "
        "| USD 4,500m | USD 5,500m | USD 6,500m |\n\n"
    )
    text = _doc(
        _t49_basic(source="Reuters"),
        limitations="- Precedent M&A multiples use Tier-2 press-reported deal terms.",
    )
    text = text + t46 + t410
    assert ms.issues("CP-1C", text) == ()
    found = _by_figure(text)
    assert found["Peer Median: Precedent M&A EV/EBITDA (T4.9)"].status == "agreed"
    assert found["Implied EV Base: Precedent M&A EV/EBITDA (T4.9)"].status == "agreed"


# 2. Component EV & EV/EBITDA cross-checks -----------------------------------------------------


def test_ev_identity_exact_in_t48_and_via_cpdr_tdr6():
    t48 = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | Mkt Cap | Debt | Cash | EV | EV/EBITDA | Period | Currency | Scale "
        "| Comp Status |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n"
        "| Peer A | 600 | 300 | 100 | 800 | 8.0x | 2024-12-31 | USD | m | Comparable |\n\n"
    )
    found = _by_figure(_doc(t48))
    assert found["EV identity: Peer A"].status == "agreed"
    assert ms.issues("CP-1C", _doc(t48)) == ()

    t48_no_dc = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | Mkt Cap | EV | EV/EBITDA | Period | Currency | Scale | Comp Status |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| Peer A | 600 | 800 | 8.0x | 2024-12-31 | USD | m | Comparable |\n\n"
    )
    cpdr = (
        "### TDR.6 Located peer figures\n\n"
        "| peer_id.operand | amount | unit | currency | period_end | evidence_id | locator "
        "| quote |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| peer_a.debt | 300 | millions | USD | 2024-12-31 | ev-1 | p1 | Debt 300 |\n"
        "| peer_a.cash | 100 | millions | USD | 2024-12-31 | ev-1 | p1 | Cash 100 |\n"
        "| peer_a.ebitda | 100 | millions | USD | 2024-12-31 | ev-1 | p1 | EBITDA 100 |\n\n"
    )
    upstream = {"CP-DR": cpdr}
    found_up = _by_figure(_doc(t48_no_dc), upstream=upstream)
    assert found_up["EV identity: Peer A"].status == "agreed"
    assert found_up["EV/EBITDA cross-check: Peer A"].status == "agreed"
    assert ms.issues("CP-1C", _doc(t48_no_dc), upstream=upstream) == ()


def test_ev_identity_mismatch_beyond_slack_is_disagreed():
    t48 = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | Mkt Cap | Debt | Cash | EV | EV/EBITDA | Period | Currency | Scale "
        "| Comp Status |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n"
        "| Peer A | 600 | 300 | 100 | 850 | 8.5x | 2024-12-31 | USD | m | Comparable |\n\n"
    )
    found = _by_figure(_doc(t48))
    assert found["EV identity: Peer A"].status == "disagreed"
    (issue,) = ms.issues("CP-1C", _doc(t48))
    assert "Peer A" in issue
    assert "Enterprise Value = Market Cap + Total Debt - Cash" in issue


def test_missing_cash_or_debt_is_not_coerced_to_zero():
    t48 = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | Mkt Cap | Debt | Cash | EV | EV/EBITDA | Period | Currency | Scale "
        "| Comp Status |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n"
        "| Peer A | 600 | 300 | Not supplied: cash omitted | 800 | 8.0x | 2024-12-31 | USD | m "
        "| Comparable |\n"
        "| Peer B | 600 | — | 100 | 800 | 8.0x | 2024-12-31 | USD | m | Comparable |\n\n"
    )
    assert ms.issues("CP-1C", _doc(t48)) == ()


def test_ev_ebitda_crosscheck_agree_mismatch_nonpositive_and_missing():
    base = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | Mkt Cap | EV | EV/EBITDA | EBITDA | Period | Currency | Scale "
        "| Comp Status |\n"
        "|---|---|---|---|---|---|---|---|---|\n"
    )
    ok = base + "| Peer A | 600 | 800 | 8.0x | 100 | 2024-12-31 | USD | m | Comparable |\n\n"
    assert _by_figure(_doc(ok))["EV/EBITDA cross-check: Peer A"].status == "agreed"
    assert ms.issues("CP-1C", _doc(ok)) == ()

    bad = base + "| Peer A | 600 | 800 | 9.5x | 100 | 2024-12-31 | USD | m | Comparable |\n\n"
    assert _by_figure(_doc(bad))["EV/EBITDA cross-check: Peer A"].status == "disagreed"
    assert ms.issues("CP-1C", _doc(bad))

    neg = base + "| Peer A | 600 | 800 | 8.0x | -20 | 2024-12-31 | USD | m | Comparable |\n\n"
    neg_out = _by_figure(_doc(neg))["EV/EBITDA cross-check: Peer A"]
    assert neg_out.status == "disagreed"
    assert neg_out.recomputed_label == "Not Calculable"

    gap = (
        base
        + "| Peer A | 600 | 800 | 8.0x | Not supplied | 2024-12-31 | USD | m | Comparable |\n\n"
    )
    assert ms.issues("CP-1C", _doc(gap)) == ()


# 3. Comparability & Tier-2 disclosure ----------------------------------------------------------


def test_ifrs16_vs_us_gaap_contradicted_when_unqualified_comparable():
    t42 = (
        "### T4.2 - Metric alignment register\n\n"
        "| Metric | Borrower Value/Period | Peer Entity | Peer Value/Period | AP1-AP11 "
        "| Comparability Status | Limitation Notes |\n"
        "|---|---|---|---|---|---|---|\n"
        "| Net Leverage | 4.0x / FY2024 | Peer A | 4.2x / FY2024 "
        "| IFRS 16 vs US GAAP | {status} | Lease accounting differs. |\n\n"
    )
    bad = _doc(t42.format(status="Comparable"))
    assert _by_figure(bad)["Comparability (accounting): Peer A"].status == "contradicted"
    assert ms.issues("CP-1C", bad)

    limited = _doc(t42.format(status="Comparable with Limitations"))
    assert ms.issues("CP-1C", limited) == ()

    t45 = (
        "### T4.5 - Credit metrics\n\n"
        "| Entity | Total Leverage | Period | Currency | Metric Def | Comp Status |\n"
        "|---|---|---|---|---|---|\n"
        "| Borrower Co (borrower) | 4.0x | 2024-12-31 | USD | IFRS 16 | Comparable |\n"
        "| Peer A | 4.2x | 2024-12-31 | USD | Reported | Comparable |\n\n"
    )
    cpdr_tdr5 = (
        "### TDR.5 Provisional alignment observations\n\n"
        "| peer_id.dimension | observation | evidence_id | locator |\n"
        "|---|---|---|---|\n"
        "| peer_a.definition | Peer A reports under US GAAP (ASC 842); borrower is IFRS 16. "
        "| ev-1 | p2 |\n\n"
    )
    assert (
        _by_figure(_doc(t45), upstream={"CP-DR": cpdr_tdr5})[
            "Comparability (accounting): Peer A"
        ].status
        == "contradicted"
    )


def test_adjusted_vs_reported_ebitda_contradicted_when_unqualified_comparable():
    t48_mismatch = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | Period | Metric Def | Comp Status |\n"
        "|---|---|---|---|---|---|\n"
        "| Borrower Co (borrower) | 1,000 | 10.0x | 2024-12-31 | Adjusted EBITDA | Comparable |\n"
        "| Peer A | 800 | 8.0x | 2024-12-31 | Reported EBITDA | Comparable |\n\n"
    )
    found = _by_figure(_doc(t48_mismatch))
    assert found["Comparability (EBITDA basis): Peer A"].status == "contradicted"
    assert ms.issues("CP-1C", _doc(t48_mismatch))

    t48_same = t48_mismatch.replace("| Reported EBITDA |", "| Adjusted EBITDA |")
    assert ms.issues("CP-1C", _doc(t48_same)) == ()


def test_period_lag_over_six_months_vs_cp1_ltm_end():
    cp1 = (
        "### Period\n\n"
        "| Period | Start | End |\n"
        "|---|---|---|\n"
        "| FY2024 | 2024-01-01 | 2024-12-31 |\n\n"
    )
    t45 = (
        "### T4.5 - Credit metrics\n\n"
        "| Entity | Total Leverage | Period | Comp Status |\n"
        "|---|---|---|---|\n"
        "| Peer A | 4.2x | {period} | {status} |\n\n"
    )
    lagged = _doc(t45.format(period="2024-03-31", status="Comparable"))
    assert (
        _by_figure(lagged, upstream={"CP-1": cp1})["Comparability (period lag): Peer A"].status
        == "contradicted"
    )
    assert ms.issues("CP-1C", lagged, upstream={"CP-1": cp1})

    exact_six = _doc(t45.format(period="2024-06-30", status="Comparable"))
    assert ms.issues("CP-1C", exact_six, upstream={"CP-1": cp1}) == ()

    limited = _doc(t45.format(period="2024-03-31", status="Comparable with Limitations"))
    assert ms.issues("CP-1C", limited, upstream={"CP-1": cp1}) == ()


def test_tier2_press_reported_t49_disclosure():
    cpdr_tier2 = (
        "### TDR.7 Precedent M&A\n\n"
        "| txn_id | target | acquirer | date | deal_ev | multiple_metric | multiple_value "
        "| basis_note | source_type | trust_tier | evidence_id | locator | quote |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
        "| d1 | Deal 1 | B1 | 2024-08-01 | 900 | EV/EBITDA | 9.0x | LTM | press | tier2_open "
        "| ev-2 | p1 | Deal 1 at 9.0x |\n\n"
    )
    missing = _doc(_t49_basic(source="Reuters"))
    found = _by_figure(missing, upstream={"CP-DR": cpdr_tier2})
    assert found["Tier-2 precedent source disclosure"].status == "contradicted"
    assert ms.issues("CP-1C", missing, upstream={"CP-DR": cpdr_tier2})

    in_limitations = _doc(
        _t49_basic(source="Reuters"),
        limitations="- T4.9 precedent multiples rely on Tier-2 press-reported sources.",
    )
    assert ms.issues("CP-1C", in_limitations, upstream={"CP-DR": cpdr_tier2}) == ()

    t410_disclosed = (
        "### T4.10 - Implied enterprise value\n\n"
        "| Method | Multiple Source/Value | Borrower Metric/Period | Low | Median | High "
        "| Limitations |\n"
        "|---|---|---|---|---|---|---|\n"
        "| Precedent M&A EV/EBITDA (T4.9) | T4.6 | EBITDA FY2024 USD 500m "
        "| Not supplied | Not supplied | Not supplied "
        "| Press-reported Tier-2 precedent sources. |\n\n"
    )
    in_t410 = _doc(_t49_basic(source="Bloomberg") + t410_disclosed)
    assert ms.issues("CP-1C", in_t410) == ()


def test_h1_ebitda_basis_and_compound_gaap_ifrs_classification():
    for label in (
        "IFRS 16 Adjusted EBITDA",
        "US GAAP Adjusted EBITDA",
        "Non-GAAP Adjusted EBITDA",
    ):
        assert cp1c._ebitda_basis(label, allow_bare=True) == "adjusted"
        assert cp1c._ebitda_basis(label, allow_bare=False) == "adjusted"
    assert cp1c._ebitda_basis("IFRS 16", allow_bare=True) is None
    assert cp1c._ebitda_basis("US GAAP", allow_bare=True) is None
    for label in (
        "GAAP EBITDA",
        "US GAAP EBITDA",
        "U.S. GAAP EBITDA",
        "IFRS EBITDA",
        "IFRS 16 EBITDA",
        "Reported EBITDA",
        "Unadjusted EBITDA",
    ):
        assert cp1c._ebitda_basis(label, allow_bare=True) == "reported"
        assert cp1c._ebitda_basis(label, allow_bare=False) == "reported"

    t48 = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | Period | Metric Def | Comp Status |\n"
        "|---|---|---|---|---|---|\n"
        "| Borrower Co (borrower) | 1,000 | 10.0x | 2024-12-31 "
        "| IFRS 16 Adjusted EBITDA | Comparable |\n"
        "| Peer A | 800 | 8.0x | 2024-12-31 | Non-GAAP Adjusted EBITDA | Comparable |\n\n"
    )
    assert ms.issues("CP-1C", _doc(t48)) == ()


def test_h2_cp1_period_end_on_live_fixtures_and_ltm_preference():
    fixtures = sorted(Path("tests/fixtures/live_2026_11_15").glob("*.md"))
    assert len(fixtures) >= 3
    for path in fixtures:
        end = cp1c._cp1_period_end(path.read_text(encoding="utf-8"))
        assert isinstance(end, date)
        assert end == date(2024, 9, 30)

    cp1_t42 = (
        "### T4.2 Entity period key\n\n"
        "| Entity Name | Accounting Basis |\n|---|---|\n| Co | US GAAP |\n\n"
        "| Period | Start | End |\n|---|---|---|\n"
        "| LTM Q3 2024 | 2023-10-01 | 2024-09-30 |\n"
        "| FY2025E | 2025-01-01 | 2025-12-31 |\n\n"
    )
    assert cp1c._cp1_period_end(cp1_t42) == date(2024, 9, 30)


def test_h3_parse_period_end_fiscal_quarters_halves_and_9m():
    assert cp1c._parse_period_end("Q1 FY2024") == date(2024, 3, 31)
    assert cp1c._parse_period_end("Q3 FY2024") == date(2024, 9, 30)
    assert cp1c._parse_period_end("Q3 FY24") == date(2024, 9, 30)
    assert cp1c._parse_period_end("H1 FY2024") == date(2024, 6, 30)
    assert cp1c._parse_period_end("9M FY2024") == date(2024, 9, 30)
    assert cp1c._parse_period_end("FY2024") == date(2024, 12, 31)


def test_m4_canonical_six_column_t42_catches_lag_and_tdr5_mismatch():
    t42 = (
        "### T4.2 - Metric alignment register\n\n"
        "| Metric | Borrower Value/Period | Peer Entity/Value/Period | AP1-AP11 "
        "| Comparability Status | Limitation Notes |\n"
        "|---|---|---|---|---|---|\n"
        "| Net Leverage | 4.0x / 2024-12-31 | Peer A / 4.2x / 2024-03-31 "
        "| Lease basis | Comparable | Aligned except noted. |\n\n"
    )
    cpdr_tdr5 = (
        "### TDR.5 Provisional alignment observations\n\n"
        "| peer_id.dimension | observation | evidence_id | locator |\n"
        "|---|---|---|---|\n"
        "| peer_a.definition | Peer A reports under US GAAP; borrower is IFRS 16. | ev-1 | p2 |\n\n"
    )
    found = _by_figure(_doc(t42), upstream={"CP-DR": cpdr_tdr5})
    assert found["Comparability (accounting): Peer A"].status == "contradicted"
    assert found["Comparability (period lag): Peer A"].status == "contradicted"
    assert len(ms.issues("CP-1C", _doc(t42), upstream={"CP-DR": cpdr_tdr5})) == 2


def test_m5_tier2_ignores_txn_name_and_honors_table_id_and_numbered_limitations():
    t49_virgin = (
        "### T4.9 - Transaction comps\n\n"
        "| Txn Name | Date | Type | Buyer/Seller | TV | TV/EBITDA | Period | Metric Def "
        "| Comp Status | Source |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n"
        "| Virgin Media / O2 | 2021-06-01 | M&A | Liberty / Telefonica | 31,400 | 10.5x "
        "| 2024-12-31 | Reported | Comparable | SEC Form 10-K |\n\n"
    )
    assert ms.issues("CP-1C", _doc(t49_virgin)) == ()

    t49_tagged = (
        "### Precedent Deals\n\n"
        "<!-- table-id: cp1c.T4.9 -->\n\n"
        "| Txn Name | Date | Type | Buyer/Seller | TV | TV/EBITDA | Period | Metric Def "
        "| Comp Status | Source |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n"
        "| Deal 1 | 2024-08-01 | M&A | B1/S1 | 900 | 9.0x | 2024-12-31 | Reported "
        "| Comparable | Tier-2 press-reported (Reuters) |\n\n"
    )
    assert ms.issues("CP-1C", _doc(t49_tagged)) == ()

    numbered_lim = _doc(_t49_basic(source="Reuters")).replace(
        "### Limitations\n- No limitation changes the conclusions of CP-1C.",
        "### 8. Limitations\n- Precedent deals use Tier-2 press-reported multiples.",
    )
    assert ms.issues("CP-1C", numbered_lim) == ()


def test_m6_cross_table_units_require_non_none_scale():
    t48 = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | Period | Currency | Comp Status |\n"
        "|---|---|---|---|---|---|\n"
        "| Peer A | 8 | 8.0x | 2024-12-31 | USD | Comparable |\n\n"
    )
    t43 = (
        "### T4.3 - Issuer & peer EBITDA\n\n"
        "| Entity | EBITDA | Period | Currency | Comp Status |\n"
        "|---|---|---|---|---|\n"
        "| Peer A | 100 | 2024-12-31 | USD | Comparable |\n\n"
    )
    assert ms.issues("CP-1C", _doc(t48 + t43)) == ()


def test_m7_dotted_us_gaap_triggers_accounting_contradiction():
    t48 = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | Period | Metric Def | Comp Status |\n"
        "|---|---|---|---|---|---|\n"
        "| Borrower Co (borrower) | 1,000 | 10.0x | 2024-12-31 | IFRS 16 | Comparable |\n"
        "| Peer A | 800 | 8.0x | 2024-12-31 | U.S. GAAP | Comparable |\n\n"
    )
    found = _by_figure(_doc(t48))
    assert found["Comparability (accounting): Peer A"].status == "contradicted"
    assert ms.issues("CP-1C", _doc(t48))


def test_l8_base_metric_strips_unparenthesized_register_tag():
    t46 = (
        "### T4.6 - Summary statistics\n\n"
        "| Metric | Borrower Value | Peer Avg | Median | Min | Max | N | Borrower Position |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| T4.8 EV/EBITDA | — | Not calculable (N=3) | 99.0x | 8.0x | 12.0x | 3 | n/a |\n\n"
    )
    found = _by_figure(_doc(_t48_basic() + t46))
    assert found["Peer Median: T4.8 EV/EBITDA"].status == "disagreed"
    assert ms.issues("CP-1C", _doc(_t48_basic() + t46))


def test_l9_ev_multiple_exact_four_corner_slack_for_negative_ev():
    t48 = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | EBITDA | Period | Currency | Scale | Comp Status |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| Peer A | -100 | -10.55x | 10 | 2024-12-31 | USD | m | Comparable |\n\n"
    )
    found = _by_figure(_doc(t48))
    assert found["EV/EBITDA cross-check: Peer A"].status == "agreed"
    assert ms.issues("CP-1C", _doc(t48)) == ()


def test_r2_adjusted_ebitda_with_parenthetical_accounting_basis():
    for label in (
        "Adjusted EBITDA (IFRS 16)",
        "Adjusted EBITDA (IFRS)",
        "Adjusted EBITDA (GAAP)",
        "Adjusted EBITDA (US GAAP)",
        "Adj. EBITDA (IFRS 16)",
        "Adj EBITDA (GAAP)",
        "Adjusted  EBITDA (IFRS 16)",
        "Non-GAAP Adjusted EBITDA (IFRS 16)",
    ):
        assert cp1c._ebitda_basis(label, allow_bare=True) == "adjusted"
        assert cp1c._ebitda_basis(label, allow_bare=False) == "adjusted"

    for label in (
        "EBITDA (IFRS 16)",
        "EBITDA (IFRS)",
        "EBITDA (GAAP)",
        "EBITDA (US GAAP)",
        "EBITDA (U.S. GAAP)",
        "EBITDA (Reported)",
        "GAAP EBITDA",
        "IFRS 16 EBITDA",
        "Reported EBITDA",
    ):
        assert cp1c._ebitda_basis(label, allow_bare=True) == "reported"
        assert cp1c._ebitda_basis(label, allow_bare=False) == "reported"

    for label in (
        "Adjusted EBITDA vs Reported EBITDA",
        "Adjusted EBITDA vs GAAP EBITDA",
        "Adjusted EBITDA (IFRS 16) vs EBITDA (IFRS 16)",
    ):
        assert cp1c._ebitda_basis(label, allow_bare=True) == "both"
        assert cp1c._ebitda_basis(label, allow_bare=False) == "both"

    for label in (
        "Adjusted EBITDA (IFRS 16)",
        "Adjusted EBITDA (IFRS)",
        "Adjusted EBITDA (GAAP)",
        "Adjusted EBITDA (US GAAP)",
        "Adj. EBITDA (IFRS 16)",
    ):
        t48 = (
            "### T4.8 - Public trading comps\n\n"
            "| Entity | EV | EV/EBITDA | Period | Metric Def | Comp Status |\n"
            "|---|---|---|---|---|---|\n"
            f"| Borrower Co (borrower) | 1,000 | 10.0x | 2024-12-31 | {label} | Comparable |\n"
            f"| Peer A | 800 | 8.0x | 2024-12-31 | {label} | Comparable |\n\n"
        )
        assert ms.issues("CP-1C", _doc(t48)) == ()


def test_r2_accounting_basis_ignores_non_us_gaap():
    for label in (
        "Non-U.S. GAAP",
        "Non-US GAAP",
        "Non U.S. GAAP",
        "Non  US GAAP",
        "Non-U.S. GAAP Adjusted EBITDA",
    ):
        assert cp1c._accounting_basis(label) is None

    for label in ("U.S. GAAP", "US GAAP", "(U.S. GAAP)", "ASC 842"):
        assert cp1c._accounting_basis(label) == "us_gaap"

    assert cp1c._accounting_basis("IFRS 16 vs Non-U.S. GAAP") == "ifrs"

    t48 = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | Period | Metric Def | Comp Status |\n"
        "|---|---|---|---|---|---|\n"
        "| Borrower Co (borrower) | 1,000 | 10.0x | 2024-12-31 "
        "| IFRS 16 Adjusted EBITDA | Comparable |\n"
        "| Peer A | 800 | 8.0x | 2024-12-31 "
        "| IFRS 16 Non-U.S. GAAP Adjusted EBITDA | Comparable |\n\n"
    )
    assert ms.issues("CP-1C", _doc(t48)) == ()


def test_r2_parenthesized_negative_multiple_parsed_and_cross_checked():
    tables = ms._loaded(cp1c.PEER_STATISTICS).tables
    op = cp1c._parse_operand("(10.55x)", "2024-12-31", tables, is_multiple=True)
    assert op is not None
    assert op.value == -10.55
    assert op.dp == 2

    op_times = cp1c._parse_operand("(10.55×)", "2024-12-31", tables, is_multiple=True)
    assert op_times is not None
    assert op_times.value == -10.55
    assert op_times.dp == 2

    t48_ok = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | EBITDA | Period | Currency | Scale | Comp Status |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| Peer A | -100 | (10.55x) | 10 | 2024-12-31 | USD | m | Comparable |\n\n"
    )
    found_ok = _by_figure(_doc(t48_ok))
    assert found_ok["EV/EBITDA cross-check: Peer A"].status == "agreed"
    assert ms.issues("CP-1C", _doc(t48_ok)) == ()

    t48_bad = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | EBITDA | Period | Currency | Scale | Comp Status |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| Peer A | -100 | (25.00x) | 10 | 2024-12-31 | USD | m | Comparable |\n\n"
    )
    found_bad = _by_figure(_doc(t48_bad))
    assert found_bad["EV/EBITDA cross-check: Peer A"].status == "disagreed"
    assert ms.issues("CP-1C", _doc(t48_bad))


# 4. Hypothesis property-based tests ------------------------------------------------------------


@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    amounts=st.tuples(
        st.integers(min_value=100, max_value=500_000),
        st.integers(min_value=0, max_value=500_000),
        st.integers(min_value=0, max_value=300_000),
    ),
    dps=st.tuples(
        st.sampled_from([1, 2]),
        st.sampled_from([1, 2]),
        st.sampled_from([1, 2]),
        st.sampled_from([1, 2]),
    ),
    sign=st.sampled_from([-1, 1]),
    delta_i=st.integers(min_value=50, max_value=500_000),
)
def test_property_ev_identity_accepts_exact_and_flags_perturbed(
    amounts: tuple[int, int, int],
    dps: tuple[int, int, int, int],
    sign: int,
    delta_i: int,
):
    mkt_i, debt_i, cash_i = amounts
    dp_m, dp_d, dp_c, dp_e = dps
    mkt = mkt_i / 10**dp_m
    debt = debt_i / 10**dp_d
    cash = cash_i / 10**dp_c
    exact_ev = mkt + debt - cash
    delta = delta_i / 100.0

    def tbl(ev_cell: str) -> str:
        return (
            "### T4.8 - Public trading comps\n\n"
            "| Entity | Mkt Cap | Debt | Cash | EV | Period | Currency | Scale "
            "| Comp Status |\n"
            "|---|---|---|---|---|---|---|---|---|\n"
            f"| Peer A | {mkt:.{dp_m}f} | {debt:.{dp_d}f} | {cash:.{dp_c}f} | {ev_cell} "
            "| 2024-12-31 | USD | m | Comparable |\n\n"
        )

    assert ms.issues("CP-1C", _doc(tbl(f"{exact_ev:.{dp_e}f}"))) == ()

    bad_ev = exact_ev + sign * delta
    found = _by_figure(_doc(tbl(f"{bad_ev:.{dp_e}f}")))
    assert found["EV identity: Peer A"].status == "disagreed"


@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    multiples=st.lists(
        st.integers(min_value=20, max_value=300).map(lambda n: round(n / 10.0, 1)),
        min_size=4,
        max_size=8,
    ),
    ebitda=st.integers(min_value=10, max_value=5_000),
)
def test_property_quantile_and_implied_ev_monotonicity(multiples: list[float], ebitda: int):
    loaded = ms._loaded(cp1c.PEER_STATISTICS)
    peers_payload = [
        {"name": f"Peer {i}", "value": f"{m:.1f}", "comparability": "Comparable"}
        for i, m in enumerate(multiples)
    ]
    res = loaded.script.compute(
        {"metric": "EV/EBITDA", "peers": peers_payload, "borrower_metric": float(ebitda)}
    )
    stats = res["statistics_including_outliers"]
    assert stats["minimum"] <= stats["q1"] <= stats["median"] <= stats["q3"] <= stats["maximum"]
    ev_out = res["implied_ev"]
    assert ev_out["low"] <= ev_out["median"] <= ev_out["high"]

    t48_rows = "\n".join(f"| Peer {i} | {m:.1f}x | Comparable |" for i, m in enumerate(multiples))
    avg_cell = (
        f"{statistics.fmean(multiples):.6f}x"
        if len(multiples) >= 5
        else f"Not calculable (N={len(multiples)})"
    )
    t46_row = (
        f"| Trading EV/EBITDA (T4.8) | — | {avg_cell} | {stats['median']:.6f}x "
        f"| {stats['minimum']:.1f}x | {stats['maximum']:.1f}x | {stats['q1']:.6f}x "
        f"| {stats['q3']:.6f}x | {len(multiples)} | n/a |"
    )
    t410_row = (
        f"| Public Trading EV/EBITDA (T4.8) | T4.6 | EBITDA FY2024 USD {ebitda}m "
        f"| USD {ev_out['low']:.6f}m | USD {ev_out['median']:.6f}m | USD {ev_out['high']:.6f}m |"
    )
    text = _doc(
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV/EBITDA | Comp Status |\n|---|---|---|\n"
        f"{t48_rows}\n\n"
        "### T4.6 - Summary statistics\n\n"
        "| Metric | Borrower Value | Peer Avg | Median | Min | Max | Q1 | Q3 | N "
        "| Borrower Position |\n|---|---|---|---|---|---|---|---|---|---|\n"
        f"{t46_row}\n\n"
        "### T4.10 - Implied enterprise value\n\n"
        "| Method | Multiple Source/Value | Borrower Metric/Period | Low | Median | High |\n"
        "|---|---|---|---|---|---|\n"
        f"{t410_row}\n\n"
    )
    assert ms.issues("CP-1C", text) == ()


# 5. Confidence-review regressions & mutation hardening ----------------------------------------


def test_tdr6_embedded_scale_and_currency_conflict_skips_operand():
    t48_bn = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | Period | Currency | Scale | Comp Status |\n"
        "|---|---|---|---|---|---|---|\n"
        "| Peer A | 800 | 8.0x | 2024-12-31 | USD | bn | Comparable |\n\n"
    )
    cpdr_scale_conflict = (
        "### TDR.6 Located peer figures\n\n"
        "| peer_id.operand | amount | unit | currency | period_end | evidence_id | locator "
        "| quote |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| peer_a.ebitda | 100 million | billions | USD | 2024-12-31 | ev-1 | p1 "
        "| EBITDA 100 million |\n\n"
    )
    out_bn = _by_figure(_doc(t48_bn), upstream={"CP-DR": cpdr_scale_conflict})
    assert "EV/EBITDA cross-check: Peer A" not in out_bn

    t48_m = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | Period | Currency | Scale | Comp Status |\n"
        "|---|---|---|---|---|---|---|\n"
        "| Peer A | 100 | 9.5x | 2024-12-31 | USD | m | Comparable |\n\n"
    )
    cpdr_bn_conflict = (
        "### TDR.6 Located peer figures\n\n"
        "| peer_id.operand | amount | unit | currency | period_end | evidence_id | locator "
        "| quote |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| peer_a.ebitda | 0.1 billion | millions | USD | 2024-12-31 | ev-1 | p1 "
        "| EBITDA 0.1 billion |\n\n"
    )
    out_m = _by_figure(_doc(t48_m), upstream={"CP-DR": cpdr_bn_conflict})
    assert "EV/EBITDA cross-check: Peer A" not in out_m

    cpdr_ccy_conflict = (
        "### TDR.6 Located peer figures\n\n"
        "| peer_id.operand | amount | unit | currency | period_end | evidence_id | locator "
        "| quote |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| peer_a.ebitda | EUR 100 | millions | USD | 2024-12-31 | ev-1 | p1 | EBITDA 100 |\n\n"
    )
    t48_usd_m = t48_m.replace("| 100 | 9.5x |", "| 800 | 8.0x |")
    assert "EV/EBITDA cross-check: Peer A" not in _by_figure(
        _doc(t48_usd_m), upstream={"CP-DR": cpdr_ccy_conflict}
    )

    cpdr_embedded_only = (
        "### TDR.6 Located peer figures\n\n"
        "| peer_id.operand | amount | unit | currency | period_end | evidence_id | locator "
        "| quote |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| peer_a.ebitda | EUR 100 million | — | — | 2024-12-31 | ev-1 | p1 "
        "| EBITDA EUR 100 million |\n\n"
    )
    t48_eur_m = t48_usd_m.replace("| USD | m |", "| EUR | m |")
    assert (
        _by_figure(_doc(t48_eur_m), upstream={"CP-DR": cpdr_embedded_only})[
            "EV/EBITDA cross-check: Peer A"
        ].status
        == "agreed"
    )


def test_ev_rev_and_tv_rev_shorthand_normalization():
    t48 = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV/Rev (x) | Comp Status |\n|---|---|---|\n"
        "| Peer A | 2.0x | Comparable |\n"
        "| Peer B | 3.0x | Comparable |\n"
        "| Peer C | 4.0x | Comparable |\n\n"
    )
    t49 = (
        "### T4.9 - Transaction comps\n\n"
        "| Txn Name | TV/Rev (x) | Comp Status |\n|---|---|---|\n"
        "| Deal 1 | 2.5x | Comparable |\n"
        "| Deal 2 | 3.5x | Comparable |\n"
        "| Deal 3 | 4.5x | Comparable |\n\n"
    )
    t46 = (
        "### T4.6 - Summary statistics\n\n"
        "| Metric | Borrower Value | Peer Avg | Median | Min | Max | Q1 | Q3 | N |\n"
        "|---|---|---|---|---|---|---|---|---|\n"
        "| Public Trading EV/Revenue (T4.8) | — | Not calculable (N=3) | 3.0x | 2.0x | 4.0x "
        "| Not calculable | Not calculable | 3 |\n"
        "| Precedent M&A TV/Revenue (T4.9) | — | Not calculable (N=3) | 3.5x | 2.5x | 4.5x "
        "| Not calculable | Not calculable | 3 |\n\n"
    )
    t410 = (
        "### T4.10 - Implied enterprise value\n\n"
        "| Method | Multiple Source/Value | Borrower Metric/Period | Low | Median | High |\n"
        "|---|---|---|---|---|---|\n"
        "| Public Trading EV/Revenue (T4.8) | T4.6 | Revenue FY2024 USD 100m "
        "| USD 200m | USD 300m | USD 400m |\n"
        "| Precedent M&A TV/Revenue (T4.9) | T4.6 | Revenue FY2024 USD 100m "
        "| USD 250m | USD 350m | USD 450m |\n\n"
    )
    outcomes = ms.run("CP-1C", _doc(t48 + t49 + t46 + t410))
    assert not any(o.status == "not checked" for o in outcomes), outcomes
    assert ms.issues("CP-1C", _doc(t48 + t49 + t46 + t410)) == ()
    by_fig = {o.figure: o for o in outcomes}
    assert by_fig["Peer Median: Public Trading EV/Revenue (T4.8)"].status == "agreed"
    assert by_fig["Peer Median: Precedent M&A TV/Revenue (T4.9)"].status == "agreed"
    assert by_fig["Implied EV Base: Public Trading EV/Revenue (T4.8)"].status == "agreed"
    assert by_fig["Implied EV Base: Precedent M&A TV/Revenue (T4.9)"].status == "agreed"


def test_benchmark_source_negated_and_combined_qualifier_not_blended():
    t46 = (
        "### T4.6 - Summary statistics\n\n"
        "| Metric | Borrower Value | Peer Avg | Median | Min | Max | N |\n"
        "|---|---|---|---|---|---|---|\n"
        "| EV/EBITDA - Combined (T4.8) | — | Not calculable (N=3) | 10.0x | 8.0x | 12.0x | 3 |\n\n"
    )
    t410 = (
        "### T4.10 - Implied enterprise value\n\n"
        "| Method | Multiple Source/Value | Borrower Metric/Period | Low | Median | High |\n"
        "|---|---|---|---|---|---|\n"
        "| Public Trading EV/EBITDA (T4.8) | T4.8 (not blended with precedent M&A) "
        "| EBITDA FY2024 USD 500m | USD 4,000m | USD 5,000m | USD 6,000m |\n\n"
    )
    outcomes = ms.run("CP-1C", _doc(_t48_basic() + _t49_basic() + t46 + t410))
    assert not any(o.status == "contradicted" for o in outcomes), outcomes

    for blended_label in (
        "Blended Trading & Transaction EV/EBITDA",
        "T4.8 + T4.9",
        "Combined trading and precedent EV/EBITDA",
        "Mixed comps",
    ):
        assert cp1c._benchmark_source(blended_label) == "blended", blended_label
    assert cp1c._benchmark_source("EV/EBITDA - Combined (T4.8)") == "T4.8"
    assert cp1c._benchmark_source("T4.8 (not blended with precedent M&A)") == "T4.8"
    assert cp1c._benchmark_source("T4.8 excluding precedent M&A") == "T4.8"


def test_cross_table_borrower_basis_fallback_catches_t42_t45_t49():
    t48 = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | Period | Metric Def | Comp Status |\n"
        "|---|---|---|---|---|---|\n"
        "| Borrower Co (borrower) | 1,000 | 10.0x | 2024-12-31 "
        "| IFRS 16 Adjusted EBITDA | Comparable |\n\n"
    )
    t42 = (
        "### T4.2 - Metric alignment register\n\n"
        "| Metric | Borrower Value/Period | Peer Entity | Peer Value/Period | AP1-AP11 "
        "| Comparability Status | Limitation Notes |\n"
        "|---|---|---|---|---|---|---|\n"
        "| Net Leverage | 4.0x / 2024-12-31 | Peer A | 4.2x / 2024-12-31 "
        "| US GAAP Reported EBITDA | Comparable | None |\n\n"
    )
    t45 = (
        "### T4.5 - Credit metrics\n\n"
        "| Entity | Total Leverage | Period | Metric Def | Comp Status |\n"
        "|---|---|---|---|---|\n"
        "| Peer B | 4.5x | 2024-12-31 | US GAAP Reported EBITDA | Comparable |\n\n"
    )
    t49 = (
        "### T4.9 - Transaction comps\n\n"
        "| Txn Name | TV | TV/EBITDA | Period | Metric Def | Comp Status | Source |\n"
        "|---|---|---|---|---|---|---|\n"
        "| Deal 1 | 900 | 9.0x | 2024-12-31 | US GAAP Reported EBITDA | Comparable | SEC 8-K |\n\n"
    )
    found = _by_figure(_doc(t48 + t42 + t45 + t49))
    for peer in ("Peer A", "Peer B", "Deal 1"):
        assert found[f"Comparability (accounting): {peer}"].status == "contradicted", peer
        assert found[f"Comparability (EBITDA basis): {peer}"].status == "contradicted", peer


def test_comparability_scanner_false_positives_and_bare_gaap():
    as_rep = "Adjusted EBITDA (as reported in 10-K)"
    assert cp1c._ebitda_basis(as_rep, allow_bare=True) == "adjusted"
    assert cp1c._ebitda_basis(as_rep, allow_bare=False) == "adjusted"

    assert cp1c._accounting_basis("Non-IFRS EBITDA") is None
    assert cp1c._accounting_basis("Pre-IFRS 16") is None
    assert cp1c._accounting_basis("GAAP") == "us_gaap"
    for non_us in ("Non-GAAP", "Non-U.S. GAAP", "UK GAAP", "Local GAAP"):
        assert cp1c._accounting_basis(non_us) is None, non_us

    t48_calc_status = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | Period | Calculation Status | Notes | Comp Status |\n"
        "|---|---|---|---|---|---|---|\n"
        "| Borrower Co (borrower) | 1,000 | 10.0x | 2024-12-31 | Reported "
        "| Adjusted EBITDA (as reported in 10-K) | Comparable |\n"
        "| Peer A | 800 | 8.0x | 2024-12-31 | Reported | Adjusted EBITDA | Comparable |\n\n"
    )
    assert ms.issues("CP-1C", _doc(t48_calc_status)) == ()

    t48_bare_gaap = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | Period | Metric Def | Comp Status |\n"
        "|---|---|---|---|---|---|\n"
        "| Borrower Co (borrower) | 1,000 | 10.0x | 2024-12-31 | IFRS 16 | Comparable |\n"
        "| Peer A | 800 | 8.0x | 2024-12-31 | GAAP | Comparable |\n"
        "| Peer B | 800 | 8.0x | 2024-12-31 | Non-IFRS EBITDA | Comparable |\n"
        "| Peer C | 800 | 8.0x | 2024-12-31 | Local GAAP | Comparable |\n\n"
    )
    found = _by_figure(_doc(t48_bare_gaap))
    assert found["Comparability (accounting): Peer A"].status == "contradicted"
    assert "Comparability (accounting): Peer B" not in found
    assert "Comparability (accounting): Peer C" not in found


def test_cp1_period_end_skips_forecast_rows_when_no_ltm_row():
    cp1 = (
        "### Period\n\n"
        "| Period | Start | End |\n"
        "|---|---|---|\n"
        "| FY2024 | 2024-01-01 | 2024-12-31 |\n"
        "| FY2025E | 2025-01-01 | 2025-12-31 |\n\n"
    )
    assert cp1c._cp1_period_end(cp1) == date(2024, 12, 31)

    t45_ok = (
        "### T4.5 - Credit metrics\n\n"
        "| Entity | Total Leverage | Period | Comp Status |\n|---|---|---|---|\n"
        "| Peer A | 4.2x | FY2024 | Comparable |\n\n"
    )
    assert ms.issues("CP-1C", _doc(t45_ok), upstream={"CP-1": cp1}) == ()

    t45_lag = t45_ok.replace("| FY2024 |", "| 2024-03-31 |")
    assert (
        _by_figure(_doc(t45_lag), upstream={"CP-1": cp1})[
            "Comparability (period lag): Peer A"
        ].status
        == "contradicted"
    )


def test_ev_crosschecks_fallback_anchor_and_t49_enterprise_value_lookup():
    t48_dc_only = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | Debt | Cash | EV/EBITDA | Period | Currency | Scale | Comp Status |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| Peer A | 300 | 100 | 8.0x | 2024-12-31 | USD | m | Comparable |\n\n"
    )
    cpdr = (
        "### TDR.6 Located peer figures\n\n"
        "| peer_id.operand | amount | unit | currency | period_end | evidence_id | locator "
        "| quote |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| peer_a.enterprise_value | 900 | millions | USD | 2024-12-31 | ev-1 | p1 | EV 900 |\n"
        "| peer_a.market_cap | 600 | millions | USD | 2024-12-31 | ev-1 | p1 | Mkt 600 |\n"
        "| peer_a.ebitda | 100 | millions | USD | 2024-12-31 | ev-1 | p1 | EBITDA 100 |\n\n"
    )
    found_t48 = _by_figure(_doc(t48_dc_only), upstream={"CP-DR": cpdr})
    assert found_t48["EV identity: Peer A"].status == "disagreed"
    assert found_t48["EV/EBITDA cross-check: Peer A"].status == "disagreed"

    t49_dc_only = (
        "### T4.9 - Transaction comps\n\n"
        "| Txn Name | Debt | Cash | TV/EBITDA | Period | Currency | Scale | Comp Status "
        "| Source |\n"
        "|---|---|---|---|---|---|---|---|---|\n"
        "| Peer A | 300 | 100 | 8.0x | 2024-12-31 | USD | m | Comparable | SEC 8-K |\n\n"
    )
    found_t49 = _by_figure(_doc(t49_dc_only), upstream={"CP-DR": cpdr})
    assert found_t49["EV identity: Peer A"].status == "disagreed"
    assert found_t49["TV/EBITDA cross-check: Peer A"].status == "disagreed"


def test_tier2_disclosure_only_triggers_for_deals_used_in_t49_and_flexible_tdr7_tables():
    t49_primary_only = (
        "### T4.9 - Transaction comps\n\n"
        "| Txn Name | Date | Type | Buyer/Seller | TV | TV/EBITDA | Period | Metric Def "
        "| Comp Status | Source |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n"
        "| PrimaryTarget (SEC 8-K) | 2024-08-01 | M&A | B1/S1 | 900 | 9.0x | 2024-12-31 "
        "| Reported | Comparable | SEC 8-K |\n\n"
    )
    cpdr_mixed = (
        "### TDR.7 Precedent M&A\n\n"
        "| txn_id | target | acquirer | date | deal_ev | multiple_metric | multiple_value "
        "| trust_tier | evidence_id | locator | quote |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|\n"
        "| d1 | PrimaryTarget | B1 | 2024-08-01 | 900 | EV/EBITDA | 9.0x | tier1_primary "
        "| ev-1 | p1 | PrimaryTarget at 9.0x |\n"
        "| d2 | RumorExcluded | B2 | 2024-09-01 | 500 | EV/EBITDA | 12.0x | tier2_open "
        "| ev-2 | p1 | RumorExcluded at 12.0x |\n\n"
    )
    assert ms.issues("CP-1C", _doc(t49_primary_only), upstream={"CP-DR": cpdr_mixed}) == ()

    t49_targetco = t49_primary_only.replace("PrimaryTarget (SEC 8-K)", "TargetCo").replace(
        "SEC 8-K", "Filing"
    )
    cpdr_nonleading_heading = (
        "### Precedent M&A Transactions (TDR.7)\n\n"
        "| txn_id | target | acquirer | date | deal_ev | multiple_metric | multiple_value "
        "| trust_tier | evidence_id | locator | quote |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|\n"
        "| d1 | TargetCo | B1 | 2024-08-01 | 900 | EV/EBITDA | 9.0x | tier2_open "
        "| ev-1 | p1 | TargetCo at 9.0x |\n\n"
    )
    up = {"CP-DR": cpdr_nonleading_heading}
    found_nonleading = _by_figure(_doc(t49_targetco), upstream=up)
    assert found_nonleading["Tier-2 precedent source disclosure"].status == "contradicted"

    cpdr_nodot_tag = (
        "### Precedent Deals\n"
        "<!-- table-id: cpdr.TDR7 -->\n\n"
        "| txn_id | target | trust_tier |\n|---|---|---|\n"
        "| d1 | TargetCo | tier2_open |\n\n"
    )
    assert (
        _by_figure(_doc(t49_targetco), upstream={"CP-DR": cpdr_nodot_tag})[
            "Tier-2 precedent source disclosure"
        ].status
        == "contradicted"
    )


def test_lags_over_six_months_boundary_cases():
    assert cp1c._lags_over_six_months(date(2024, 6, 29), date(2024, 12, 30)) is True
    assert cp1c._lags_over_six_months(date(2024, 6, 30), date(2024, 12, 30)) is False
    assert cp1c._lags_over_six_months(date(2024, 8, 31), date(2025, 2, 28)) is False
    assert cp1c._lags_over_six_months(date(2024, 8, 30), date(2025, 2, 28)) is False
    assert cp1c._lags_over_six_months(date(2024, 7, 31), date(2025, 2, 28)) is True
    assert cp1c._lags_over_six_months(date(2025, 6, 30), date(2024, 12, 31)) is False


def test_unlabelled_pooled_t46_and_t410_rejected_when_both_t48_and_t49_hold_metric():
    t46_pooled = (
        "### T4.6 - Summary statistics\n\n"
        "| Metric | Borrower Value | Peer Avg | Median | Min | Max | N |\n"
        "|---|---|---|---|---|---|---|\n"
        "| EV/EBITDA | — | 10.5x | 10.5x | 8.0x | 13.0x | 6 |\n\n"
    )
    t410_unlabelled = (
        "### T4.10 - Implied enterprise value\n\n"
        "| Method | Multiple Source/Value | Borrower Metric/Period | Low | Median | High |\n"
        "|---|---|---|---|---|---|\n"
        "| EV/EBITDA | T4.6 | EBITDA FY2024 USD 500m | USD 4,000m | USD 5,250m | USD 6,500m |\n\n"
    )
    text = _doc(_t48_basic() + _t49_basic() + t46_pooled + t410_unlabelled)
    found = _by_figure(text)
    assert found["Benchmark separation: EV/EBITDA"].status == "contradicted"
    assert found["Implied EV separation: EV/EBITDA"].status == "contradicted"
    assert "Implied EV Base: EV/EBITDA" not in found
    issues = ms.issues("CP-1C", text)
    assert any("T4.6 states EV/EBITDA" in i and "Both T4.8" in i for i in issues), issues
    assert any("T4.10 states EV/EBITDA" in i and "T4.8" in i for i in issues), issues

    # Cross-metric EV/Revenue <-> TV/Revenue pooling is also rejected.
    t48_rev = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/Rev | Period | Comp Status |\n"
        "|---|---|---|---|---|\n"
        "| Peer A | 800 | 2.0x | 2024-12-31 | Comparable |\n"
        "| Peer B | 1,000 | 3.0x | 2024-12-31 | Comparable |\n"
        "| Peer C | 1,200 | 4.0x | 2024-12-31 | Comparable |\n\n"
    )
    t49_rev = (
        "### T4.9 - Transaction comps\n\n"
        "| Txn Name | TV | TV/Revenue | Period | Comp Status | Source |\n"
        "|---|---|---|---|---|---|\n"
        "| Deal 1 | 900 | 2.5x | 2024-12-31 | Comparable | S2 |\n"
        "| Deal 2 | 1,100 | 3.5x | 2024-12-31 | Comparable | S2 |\n"
        "| Deal 3 | 1,300 | 4.5x | 2024-12-31 | Comparable | S2 |\n\n"
    )
    t46_rev = (
        "### T4.6 - Summary statistics\n\n"
        "| Metric | Borrower Value | Peer Avg | Median | Min | Max | N |\n"
        "|---|---|---|---|---|---|---|\n"
        "| EV/Revenue | — | 3.25x | 3.25x | 2.0x | 4.5x | 6 |\n\n"
    )
    t410_rev = (
        "### T4.10 - Implied enterprise value\n\n"
        "| Method | Multiple Source/Value | Borrower Metric/Period | Low | Median | High |\n"
        "|---|---|---|---|---|---|\n"
        "| EV/Revenue | T4.6 | Revenue FY2024 USD 100m | USD 200m | USD 325m | USD 450m |\n\n"
    )
    rev_found = _by_figure(_doc(t48_rev + t49_rev + t46_rev + t410_rev))
    assert rev_found["Benchmark separation: EV/Revenue"].status == "contradicted"
    assert rev_found["Implied EV separation: EV/Revenue"].status == "contradicted"

    # Single-table (only T4.8, or T4.8 + empty/none T4.9 placeholder) remains valid.
    t46_single = (
        "### T4.6 - Summary statistics\n\n"
        "| Metric | Borrower Value | Peer Avg | Median | Min | Max | N |\n"
        "|---|---|---|---|---|---|---|\n"
        "| EV/EBITDA | — | Not calculable | 10.0x | 8.0x | 12.0x | 3 |\n\n"
    )
    t410_single = (
        "### T4.10 - Implied enterprise value\n\n"
        "| Method | Multiple Source/Value | Borrower Metric/Period | Low | Median | High |\n"
        "|---|---|---|---|---|---|\n"
        "| EV/EBITDA | T4.6 | EBITDA FY2024 USD 500m | USD 4,000m | USD 5,000m | USD 6,000m |\n\n"
    )
    assert ms.issues("CP-1C", _doc(_t48_basic() + t46_single + t410_single)) == ()
    t49_none = (
        "### T4.9 - Transaction comps\n\n"
        "| Txn Name | TV | TV/EBITDA | Period | Comp Status | Source |\n"
        "|---|---|---|---|---|---|\n"
        "| none | — | — | — | Not Comparable | None |\n\n"
    )
    doc_t48_with_none_t49 = _doc(_t48_basic() + t49_none + t46_single + t410_single)
    assert _by_figure(doc_t48_with_none_t49)["Peer Median: EV/EBITDA"].status == "agreed"
    assert ms.issues("CP-1C", doc_t48_with_none_t49) == ()

    doc_t48_with_none_t49_bad = _doc(
        _t48_basic() + t49_none + t46_single.replace("10.0x", "99.0x") + t410_single
    )
    assert _by_figure(doc_t48_with_none_t49_bad)["Peer Median: EV/EBITDA"].status == "disagreed"
    assert any("Peer Median: EV/EBITDA" in i for i in ms.issues("CP-1C", doc_t48_with_none_t49_bad))

    # Symmetric case: empty/none T4.8 placeholder + populated T4.9.
    t48_none = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | EV | EV/EBITDA | Period | Comp Status |\n"
        "|---|---|---|---|---|\n"
        "| none | — | — | — | Not Comparable |\n\n"
    )
    t46_t49_single = (
        "### T4.6 - Summary statistics\n\n"
        "| Metric | Borrower Value | Peer Avg | Median | Min | Max | N |\n"
        "|---|---|---|---|---|---|---|\n"
        "| EV/EBITDA | — | Not calculable | 11.0x | 9.0x | 13.0x | 3 |\n\n"
    )
    t410_t49_single = (
        "### T4.10 - Implied enterprise value\n\n"
        "| Method | Multiple Source/Value | Borrower Metric/Period | Low | Median | High |\n"
        "|---|---|---|---|---|---|\n"
        "| EV/EBITDA | T4.6 | EBITDA FY2024 USD 500m | USD 4,500m | USD 5,500m | USD 6,500m |\n\n"
    )
    doc_t49_with_none_t48 = _doc(t48_none + _t49_basic() + t46_t49_single + t410_t49_single)
    assert _by_figure(doc_t49_with_none_t48)["Peer Median: EV/EBITDA"].status == "agreed"
    assert ms.issues("CP-1C", doc_t49_with_none_t48) == ()

    doc_t49_with_none_t48_bad = _doc(
        t48_none + _t49_basic() + t46_t49_single.replace("11.0x", "99.0x") + t410_t49_single
    )
    assert _by_figure(doc_t49_with_none_t48_bad)["Peer Median: EV/EBITDA"].status == "disagreed"
    assert any("Peer Median: EV/EBITDA" in i for i in ms.issues("CP-1C", doc_t49_with_none_t48_bad))


def test_col_index_matches_unit_suffixed_headers_without_false_positives():
    assert cp1c._col_index(["Entity", "Mkt Cap Date"], ("mkt cap",)) is None
    assert cp1c._col_index(["Entity", "Mkt Cap Date", "Mkt Cap (USD m)"], ("mkt cap",)) == 2

    hdr = (
        "| Entity | Mkt Cap (USD m) | Debt (USD m) | Cash (USD m) | EV (USD m) "
        "| EBITDA (USD m) | EV/EBITDA (x) | Period | Comp Status |\n"
        "|---|---|---|---|---|---|---|---|---|\n"
    )
    t48_bad = (
        "### T4.8 - Public trading comps\n\n"
        + hdr
        + "| Peer A | 600 | 300 | 100 | 850 | 100 | 9.5x | 2024-12-31 | Comparable |\n\n"
    )
    found = _by_figure(_doc(t48_bad))
    assert found["EV identity: Peer A"].status == "disagreed"
    assert found["EV/EBITDA cross-check: Peer A"].status == "disagreed"

    t48_ok = (
        "### T4.8 - Public trading comps\n\n"
        + hdr
        + "| Peer A | 600 | 300 | 100 | 800 | 100 | 8.0x | 2024-12-31 | Comparable |\n\n"
    )
    found_ok = _by_figure(_doc(t48_ok))
    assert found_ok["EV identity: Peer A"].status == "agreed"
    assert found_ok["EV/EBITDA cross-check: Peer A"].status == "agreed"
    assert ms.issues("CP-1C", _doc(t48_ok)) == ()


def test_comparability_ignores_ap_criterion_labels_and_non_ebitda_adj_metrics():
    t42 = (
        "### T4.2 - Metric alignment register\n\n"
        "| Metric | Borrower Value/Period | Peer Entity | Peer Value/Period | AP1-AP11 "
        "| Comparability Status | Limitation Notes |\n"
        "|---|---|---|---|---|---|---|\n"
        "| Net Leverage | 4.0x / 2024-12-31 | Peer A | 4.2x / 2024-12-31 "
        "| AP5 (IFRS/US GAAP): both IFRS 16 | Comparable | Aligned |\n"
        "| Net Leverage | 4.0x / 2024-12-31 | Peer B | 4.3x / 2024-12-31 "
        "| AP7 (reported vs adjusted): both Adjusted EBITDA | Comparable | Aligned |\n\n"
    )
    assert ms.issues("CP-1C", _doc(t42)) == ()

    t42_real_mismatch = t42.replace(
        "| AP5 (IFRS/US GAAP): both IFRS 16 |",
        "| AP5 (IFRS/US GAAP): borrower IFRS 16 vs peer US GAAP |",
    ).replace(
        "| AP7 (reported vs adjusted): both Adjusted EBITDA |",
        "| AP7 (reported vs adjusted): borrower Reported EBITDA vs peer Adjusted EBITDA |",
    )
    found = _by_figure(_doc(t42_real_mismatch))
    assert found["Comparability (accounting): Peer A"].status == "contradicted"
    assert found["Comparability (EBITDA basis): Peer B"].status == "contradicted"

    t45 = (
        "### T4.5 - Credit metrics\n\n"
        "| Entity | Total Leverage | Period | Metric Def | Comp Status |\n"
        "|---|---|---|---|---|\n"
        "| Borrower Co (borrower) | 4.0x | 2024-12-31 | Reported EBITDA | Comparable |\n"
        "| Peer A | 4.2x | 2024-12-31 | Reported EBITDA; Adj Int Coverage aligned "
        "| Comparable |\n\n"
    )
    assert ms.issues("CP-1C", _doc(t45)) == ()
    assert cp1c._ebitda_basis("Reported EBITDA; Adj Int Coverage aligned", allow_bare=True) == (
        "reported"
    )
    assert cp1c._ebitda_basis("Adjusted EBITDA", allow_bare=True) == "adjusted"
    assert cp1c._ebitda_basis("Reported EBITDA (borrower Adjusted)", allow_bare=True) == "both"
    assert cp1c._ebitda_basis("Adjusted vs Reported EBITDA", allow_bare=True) == "both"


def test_em_dash_and_en_dash_pool_labels_normalize_and_check_t46_t410():
    t48 = (
        "### T4.8 - Public trading comps\n\n"
        "| Entity | Mkt Cap | Date | EV | EV/Revenue | EV/EBITDA | Period | Metric Def "
        "| Comp Status | Source |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n"
        "| Peer A | 600 | 2024-12-31 | 800 | 1.6x | 8.0x | 2024-12-31 | Reported "
        "| Comparable | S1 |\n"
        "| Peer B | 800 | 2024-12-31 | 1,000 | 2.0x | 10.0x | 2024-12-31 | Reported "
        "| Comparable | S1 |\n"
        "| Peer C | 1,000 | 2024-12-31 | 1,200 | 2.4x | 12.0x | 2024-12-31 | Reported "
        "| Comparable | S1 |\n\n"
    )
    t46 = (
        "### T4.6 - Summary statistics\n\n"
        "| Metric | Borrower Value | Peer Avg | Median | Min | Max | Q1 | Q3 | N "
        "| Borrower Position |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n"
        "| EV/EBITDA — Public Trading | — | Not calculable (N=3) | 10.0x | 8.0x | 12.0x "
        "| Not calculable | Not calculable | 3 | n/a |\n"
        "| EV/Revenue — Public Trading | — | Not calculable (N=3) | 2.0x | 1.6x | 2.4x "
        "| Not calculable | Not calculable | 3 | n/a |\n"
        "| TV/EBITDA — Precedent M&A | — | Not calculable (N=3) | 11.0x | 9.0x | 13.0x "
        "| Not calculable | Not calculable | 3 | n/a |\n\n"
    )
    t410 = (
        "### T4.10 - Implied enterprise value\n\n"
        "| Method | Multiple Source/Value | Borrower Metric/Period | Low | Median | High "
        "| Calc Status | Limitations |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| EV/EBITDA — Public Trading | T4.6 | EBITDA FY2024 USD 500m "
        "| USD 4,000m | USD 5,000m | USD 6,000m | Calculated | Indicative. |\n"
        "| TV/EBITDA — Precedent M&A | T4.6 | EBITDA FY2024 USD 500m "
        "| USD 4,500m | USD 5,500m | USD 6,500m | Calculated | Indicative. |\n\n"
    )
    doc = _doc(t48 + _t49_basic() + t46 + t410)
    found = _by_figure(doc)
    for row_label in (
        "EV/EBITDA — Public Trading",
        "EV/Revenue — Public Trading",
        "TV/EBITDA — Precedent M&A",
    ):
        for stat in ("Median", "Min", "Max"):
            assert found[f"Peer {stat}: {row_label}"].status == "agreed"
    for row_label in ("EV/EBITDA — Public Trading", "TV/EBITDA — Precedent M&A"):
        for case in ("Low", "Base", "High"):
            assert found[f"Implied EV {case}: {row_label}"].status == "agreed"
    assert ms.issues("CP-1C", doc) == ()

    # En-dash (–) pool separator works identically across T4.6 and T4.10.
    doc_en = _doc(t48 + _t49_basic() + t46.replace("—", "–") + t410.replace("—", "–"))
    found_en = _by_figure(doc_en)
    for stat in ("Median", "Min", "Max"):
        assert found_en[f"Peer {stat}: EV/EBITDA – Public Trading"].status == "agreed"
    for case in ("Low", "Base", "High"):
        assert found_en[f"Implied EV {case}: EV/EBITDA – Public Trading"].status == "agreed"
    assert ms.issues("CP-1C", doc_en) == ()

    # Corrupting TV/EBITDA — Precedent M&A median to 99.0x disagrees and surfaces in issues().
    doc_bad = _doc(t48 + _t49_basic() + t46.replace("| 11.0x |", "| 99.0x |") + t410)
    assert _by_figure(doc_bad)["Peer Median: TV/EBITDA — Precedent M&A"].status == "disagreed"
    assert any("Peer Median: TV/EBITDA — Precedent M&A" in i for i in ms.issues("CP-1C", doc_bad))

    # Subset qualifiers and non-pool qualifiers like Combined remain intact.
    assert (
        cp1c._base_metric("EV/EBITDA — Public Trading (ex-outliers)") == "ev/ebitda (ex outliers)"
    )
    assert (
        cp1c._base_metric("EV/EBITDA – Public Trading (ex-outliers)") == "ev/ebitda (ex outliers)"
    )
    assert cp1c._base_metric("EV/EBITDA — Combined (T4.8)") == "ev/ebitda combined"
    assert cp1c._base_metric("EV/Rev—Public Trading") == "ev/revenue"
    assert cp1c._base_metric("EV/Rev–Public Trading") == "ev/revenue"
    t410_ex = t410.replace(
        "| EV/EBITDA — Public Trading |",
        "| EV/EBITDA — Public Trading (ex-outliers) |",
    )
    doc_ex = _doc(t48 + _t49_basic() + t46 + t410_ex)
    ex_outcome = _by_figure(doc_ex)["Implied EV High: EV/EBITDA — Public Trading (ex-outliers)"]
    assert ex_outcome.status == "not checked"
    assert ms.issues("CP-1C", doc_ex) == ()


def test_private_borrower_not_calculable_row_does_not_poison_t46_unit():
    for borrower_cell in ("Not calculable: EV absent", "Not applicable", "N/A"):
        t48 = (
            "### T4.8 - Public trading comps\n\n"
            "| Entity | Mkt Cap | Date | EV | EV/EBITDA | Period | Metric Def "
            "| Comp Status | Source |\n"
            "|---|---|---|---|---|---|---|---|---|\n"
            f"| Borrower Co (borrower) | Not applicable | 2024-12-31 | Not calculable: private "
            f"| {borrower_cell} | 2024-12-31 | Reported | Comparable | S1 |\n"
            "| Peer A | 600 | 2024-12-31 | 800 | 8.0x | 2024-12-31 | Reported | Comparable "
            "| S1 |\n"
            "| Peer B | 800 | 2024-12-31 | 1,000 | 10.0x | 2024-12-31 | Reported | Comparable "
            "| S1 |\n"
            "| Peer C | 880 | 2024-12-31 | 1,100 | 11.0x | 2024-12-31 | Reported | Comparable "
            "| S1 |\n\n"
        )
        t46 = (
            "### T4.6 - Summary statistics\n\n"
            "| Metric | Borrower Value | Peer Avg | Median | Min | Max | Q1 | Q3 | N "
            "| Borrower Position |\n"
            "|---|---|---|---|---|---|---|---|---|---|\n"
            f"| EV/EBITDA — Public Trading | {borrower_cell} | Not calculable (N=3) "
            "| 10.00x | 8.00x | 11.00x | Not calculable | Not calculable | 3 | n/a |\n\n"
        )
        doc = _doc(t48 + t46)
        found = _by_figure(doc)
        for stat in ("Median", "Min", "Max"):
            assert found[f"Peer {stat}: EV/EBITDA — Public Trading"].status == "agreed"
        assert ms.issues("CP-1C", doc) == ()

        doc_bad = _doc(t48 + t46.replace("| 10.00x |", "| 99.00x |"))
        assert _by_figure(doc_bad)["Peer Median: EV/EBITDA — Public Trading"].status == "disagreed"
        assert any(
            "Peer Median: EV/EBITDA — Public Trading" in i for i in ms.issues("CP-1C", doc_bad)
        )
