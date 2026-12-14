"""Period chart tables with no body rows, and a malformed liquidity header beside net debt."""

import json
from pathlib import Path

import pytest

from deploy_workflow.owners.cpos_launch_tables import (
    NET_DEBT,
    OwnerTable,
    _chart_header,
    _net_debt_issues,
    chart_issues,
    coverage_instructions,
    coverage_issues,
    market_yield_issues,
    rate_grid_issues,
    split_cell_instructions,
    split_cell_issues,
)

LEVERAGE = OwnerTable("Chart data: leverage", ("Total debt / EBITDA", "Net debt / EBITDA"), "x")
NET_DEBT_TABLE = (
    "### Net debt data\n\n"
    "| Period | Gross debt | Cash | Net debt | Reporting unit | Basis and limitation |\n"
    "| --- | --- | --- | --- | --- | --- |\n"
    "| FY2024 | 100 | 20 | 80 | US$m | b |\n\n"
)


def test_period_table_with_header_and_no_rows_is_refused():
    header = _chart_header(LEVERAGE)
    text = (
        "### Chart data: leverage\n\n"
        f"| {' | '.join(header)} |\n"
        f"| {' | '.join('---' for _ in header)} |\n"
    )
    assert chart_issues(text, LEVERAGE, money="US$m") == (
        "`### Chart data: leverage` needs at least one row.",
    )


def test_net_debt_check_ignores_a_one_cell_liquidity_header():
    text = (
        NET_DEBT_TABLE
        + "### Chart data: liquidity\n\n| Period |\n| --- |\n| FY2024 | 20 | 5 | US$m | b |\n"
    )
    assert NET_DEBT.heading == "Net debt data"
    assert _net_debt_issues(text) == ()


def test_plain_number_is_ungrouped_or_grouped_in_threes():
    from deploy_workflow.owners.cpos_launch_tables import PLAIN_NUMBER

    for good in ("7", "-7", "1,234", "12,345,678", "-1,234.5", "0.25"):
        assert PLAIN_NUMBER.fullmatch(good), good
    for bad in ("1,5", "12,34,5", "1,2345", ",123", "1,234,56"):
        assert PLAIN_NUMBER.fullmatch(bad) is None, bad


@pytest.fixture
def market_handoff() -> str:
    return (Path(__file__).resolve().parents[1] / "proof/handoffs/CP-3D.md").read_text()


@pytest.mark.parametrize(
    ("before", "after", "message"),
    (
        ("Yield basis: YTM. Synthetic", "Yield basis: YTW. Synthetic", "one yield basis"),
        ("| % | Yield basis:", "| bp | Yield basis:", "use %"),
        ("| 2025-03-31 | Last trade | %", "| 2025-05-01 | Last trade | %", "on or before"),
        ("| 2025-03-31 | Last trade | Dated", "| 2025-03-30 | Last trade | Dated", "dated T3E.1"),
        (
            "| 2025-03-31 | Last trade | Dated",
            "| 2025-03-31 assigned | Last trade | Dated",
            "dated T3E.1",
        ),
        ("Yield basis: YTM. Synthetic", "Yield basis: DM. Synthetic", "name the yield basis"),
        ("| 7.0100 |", "| 7.01 |", "copy one exact labelled yield"),
        ("| YTM 7.0100% |", "| YTM 7.0100%; YTM 7.0110% |", "copy one exact labelled yield"),
        ("| YTM 7.0100% |", "| Not YTM 7.0100% |", "copy one exact labelled yield"),
    ),
)
def test_market_yield_points_need_one_unit_basis_and_actual_date(
    market_handoff, before, after, message
):
    assert market_yield_issues(market_handoff, "2025-04-30") == ()
    assert before in market_handoff
    assert any(
        message in issue
        for issue in market_yield_issues(market_handoff.replace(before, after, 1), "2025-04-30")
    )


def test_market_yield_uses_the_registered_trade_date_without_inventing_a_time(market_handoff):
    derived = market_handoff.replace(
        "| 2025-03-31 | Last trade | Dated",
        "| 2025-03-31T16:00:00-04:00 | Last trade | Dated",
        1,
    )
    assert market_yield_issues(derived, "2025-04-30") == ()
    before_trade = market_yield_issues(derived, "2025-03-30")
    assert len(before_trade) == 2 and all(
        "on or before 2025-03-30" in item for item in before_trade
    )


@pytest.fixture
def legal_handoff() -> str:
    return (Path(__file__).resolve().parents[1] / "proof/handoffs/CP-4.md").read_text()


def test_legal_coverage_copies_signed_headroom_and_never_uses_a_floor_as_room(legal_handoff: str):
    assert coverage_issues("CP-4", legal_handoff, money="US$m") == ()
    signed = legal_handoff.replace("0.6x | Passes at or above", "-0.6x | Passes at or above")
    assert any("`-0.6`" in issue for issue in coverage_issues("CP-4", signed, money="US$m"))
    signed = signed.replace("| 0.6 | x |", "| -0.6 | x |")
    assert coverage_issues("CP-4", signed, money="US$m") == ()
    no_headroom = legal_handoff.replace(
        "0.6x | Passes at or above", "Not supplied: no current x | Passes at or above"
    )
    no_headroom = no_headroom.replace("| 0.6 | x |", "| Not supplied: no current x | x |")
    assert coverage_issues("CP-4", no_headroom, money="US$m") == ()
    invented = legal_handoff.replace(
        "Not supplied: legal EBITDA and current debt basket usage unavailable", "250"
    )
    assert any(
        "Remaining Capacity summary" in issue
        for issue in coverage_issues("CP-4", invented, money="US$m")
    )


def test_legal_coverage_keeps_stated_zero_room_and_typed_blockers(legal_handoff: str):
    text = legal_handoff.replace(
        "Not supplied: legal EBITDA and current debt basket usage unavailable", "0"
    )
    text = text.replace(
        "| Debt | General debt basket |",
        "| Total | debt basket capacity | Verified entirety | Same group | Fully used "
        "| 250 US$m | 0 US$m | Current | Ledger p.2 |\n"
        "| Debt | General debt basket |",
    )
    text = text.replace("Not supplied: current payment status is not evidenced", "No")
    text = text.replace("Not supplied: the tested secured leverage is not certified", "Yes")
    assert coverage_issues("CP-4", text, money="US$m") == ()
    invalid = text.replace("| Yes | yes/no |", "| probable | yes/no |")
    assert any("write Yes, No" in issue for issue in coverage_issues("CP-4", invalid, money="US$m"))


@pytest.mark.parametrize(
    ("before", "after", "message"),
    (
        ("250 USD million", "USD 250 or 10%", "give Floor"),
        ("250 USD million", "250 ZZZ million", "give Floor"),
        ("10% | Secured leverage", "0.10 | Secured leverage", "give Share of EBITDA"),
        (
            "| General debt basket | Grower",
            "| Unnamed basket | Grower",
            "use this basket's own `Basket / Test` label as T4C.5 states it",
        ),
    ),
)
def test_legal_basket_split_preserves_the_named_cells(legal_handoff, before, after, message):
    assert split_cell_instructions("CP-4").startswith("Split cell contract R07 v1.")
    assert split_cell_issues("CP-4", legal_handoff) == ()
    assert any(
        message in issue
        for issue in split_cell_issues("CP-4", legal_handoff.replace(before, after))
    )


def test_legal_basket_names_cannot_repeat_under_markdown_emphasis(legal_handoff):
    row = "| General debt basket | Grower | 250 USD million | 10% |"
    original = next(line for line in legal_handoff.splitlines() if line.startswith(row))
    duplicate = original.replace("General debt basket", "**General debt basket**")
    actual = split_cell_issues("CP-4", legal_handoff.replace(original, original + "\n" + duplicate))
    assert any("each basket a distinct name" in issue for issue in actual)


@pytest.fixture
def recovery_handoff() -> str:
    return (Path(__file__).resolve().parents[1] / "proof/handoffs/CP-4C.md").read_text()


def test_recovery_coverage_requires_exact_class_values_and_scenario_fulcrums(recovery_handoff):
    assert coverage_instructions("CP-4C").startswith("Coverage data contract R07 v1.")
    assert coverage_issues("CP-4C", recovery_handoff, money="US$m") == ()
    changed = recovery_handoff.replace("| 0.00 | % | Chart data", "| 0 | % | Chart data")
    changed = changed.replace(
        "| Senior secured term loan | text | T4E.6", "| Senior unsecured notes | text | T4E.6"
    )
    issues = coverage_issues("CP-4C", changed, money="US$m")
    assert any("copy the written value `0.00`" in issue for issue in issues)
    assert any("copy the written value `Senior secured term loan`" in issue for issue in issues)


def test_recovery_coverage_keeps_a_range_and_a_documented_no_fulcrum(recovery_handoff):
    text = recovery_handoff.replace(
        "| Base | Senior secured term loan | Senior unsecured notes | Senior unsecured notes |",
        "| Base | Senior secured term loan | Senior unsecured notes | No fulcrum |",
    )
    text = text.replace("| Senior unsecured notes | text | T4E.6", "| No fulcrum | text | T4E.6")
    text = text.replace(
        "| Downside | No class is whole | Senior secured term loan | Senior secured term loan |",
        "| Downside EV range | No class is whole | Senior secured term loan | Term loan to notes |",
    )
    text = text.replace(
        "fulcrum class (Downside) | 2025-04-30 | Senior secured term loan",
        "fulcrum class (Downside EV range) | 2025-04-30 | Term loan to notes",
    )
    assert coverage_issues("CP-4C", text, money="US$m") == ()


def test_recovery_coverage_requires_gaps_after_the_documented_no_distress_gate(recovery_handoff):
    conflicting = recovery_handoff.replace("| Triggered |", "| Not met in reviewed evidence |")
    assert any(
        "inactive distress gate" in issue
        for issue in coverage_issues("CP-4C", conflicting, money="US$m")
    )
    fixture = Path(__file__).resolve().parents[1] / (
        "web/src/pages/connected/report/leads/fixtures/cp4c_tdg_replay.md"
    )
    text = fixture.read_text().replace(
        "### Confidence inputs",
        "### Coverage data\n\n"
        "| Field | Period | Value | Unit | Basis |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| recovery (Not assessed) | 2024-09-30 | Not supplied: distress gate not met | % | "
        "Chart data: recovery by class |\n"
        "| fulcrum class (Not assessed) | 2024-09-30 | "
        "Not supplied: no marginal value allocation | text | T4E.6 |\n\n### Confidence inputs",
    )
    assert coverage_issues("CP-4C", text, money="US$m") == ()
    invented = text.replace("Not supplied: distress gate not met | %", "0 | %")
    assert coverage_issues("CP-4C", invented, money="US$m")


def test_forward_credit_coverage_preserves_cases_and_binds_the_first_two_forecast_years():
    proof = Path(__file__).resolve().parents[1] / "proof/handoffs/CP-2G.md"
    text = proof.read_text()
    assert coverage_instructions("CP-2G").startswith("Coverage data contract R07 v1.")
    assert coverage_issues("CP-2G", text, money="US$m") == ()
    wrong = text.replace("| FY2027E |", "| FY2028E |")
    (issue,) = coverage_issues("CP-2G", wrong, money="US$m")
    assert "first two forecast periods: FY2026E and FY2027E" in issue
    wrong = text.replace("| interest cover (Downside) |", "| interest cover (Upside) |")
    assert any("unknown field" in issue for issue in coverage_issues("CP-2G", wrong, money="US$m"))


def test_forward_credit_coverage_without_a_horizon_requires_fields_with_explicit_gaps():
    text = (
        "## Findings\n\n### Coverage data\n\n"
        "| Field | Period | Value | Unit | Basis |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| net leverage (Base) | Not supplied | Not supplied: no forecast | x | Modules absent. |\n"
        "| interest cover (Base) | Not supplied | Not supplied: no forecast | x | No basis. |\n"
        "| net leverage (Downside) | Not supplied | Not supplied: no forecast | x | No shock. |\n"
        "| interest cover (Downside) | Not supplied | Not supplied: no forecast | x | No shock. |\n"
    )
    assert coverage_issues("CP-2G", text, money=None) == ()
    changed = text.replace("Not supplied: no forecast", "0", 1)
    (issue,) = coverage_issues("CP-2G", changed, money=None)
    assert "without a dated horizon" in issue


def test_liquidity_coverage_distinguishes_zero_runway_from_an_unassessed_horizon():
    text = (
        "## Findings\n\n### Coverage data\n\n"
        "| Field | Period | Value | Unit | Basis |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| runway in months | FY2026 | 0.0 | months | Opening resources at minimum cash. |\n"
        "| FCF / debt | FY2026 | -3.125 | % | Written FCF and gross debt. |\n"
        "| cash conversion | FY2026 | 6.50 | % | Written FCF over EBITDA. |\n"
    )
    assert coverage_instructions("CP-2D").startswith("Coverage data contract R07 v1.")
    assert coverage_issues("CP-2D", text, money=None) == ()
    bad = text.replace("0.0 | months", "-1 | months")
    assert any("nonnegative months" in issue for issue in coverage_issues("CP-2D", bad, money=None))
    gap = text.replace("0.0 | months", "Not supplied: no breach in 36 months | months")
    assert coverage_issues("CP-2D", gap, money=None) == ()


def test_refinancing_coverage_requires_the_written_currency_and_lme_likelihood():
    text = (
        "## Findings\n\n### Coverage data\n\n"
        "| Field | Period | Value | Unit | Basis |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| maturities in the next 24 months | 2025-04-30 | 250.00 | EURm | Due by 2027-04-30. |\n"
        "| maturities over liquidity | 2025-04-30 | 1.25 | x | 250 over 200. |\n"
        "| LME likelihood | 2025-04-30 | Increasing | text | Judgment in T3D.6. |\n"
    )
    assert coverage_issues("CP-3C", text, money="EURm") == ()
    wrong = text.replace("250.00 | EURm", "-250.00 | EURm")
    assert any("nonnegative" in issue for issue in coverage_issues("CP-3C", wrong, money="EURm"))
    wrong = text.replace("250.00 | EURm", "250.00 | US$m")
    assert any("Unit as `EURm`" in issue for issue in coverage_issues("CP-3C", wrong, money="EURm"))


PATHS = (
    "## Findings\n\n### Refinancing paths\n\n"
    "| Path | Feasibility | Likelihood |\n"
    "| --- | --- | --- |\n"
    "| Consensual refinancing | High | Medium |\n"
    "| Amend & Extend | Medium | Not assessed |\n"
)


def test_refinancing_paths_keep_the_two_assessments_independent():
    assert split_cell_instructions("CP-3C").startswith("Split cell contract R07 v1.")
    assert split_cell_issues("CP-3C", PATHS) == ()


@pytest.mark.parametrize(
    ("changed", "complaint"),
    [
        (PATHS.replace("High | Medium", "High / Medium | Medium"), "Feasibility must be"),
        (PATHS.replace("| High | Medium |", "| High | Increasing |"), "Likelihood must be"),
        (PATHS.replace("Amend & Extend", "consensual  refinancing"), "repeats a path"),
        (PATHS.replace("Amend & Extend", "**Consensual refinancing**"), "repeats a path"),
        (PATHS.replace("Amend & Extend", ""), "name the path"),
        (PATHS.replace("Amend & Extend", "No path assessed"), "sole unassessed row"),
        (PATHS.replace("| Feasibility | Likelihood |", "| Assessment | Likelihood |"), "headed"),
        (
            PATHS.replace("### Refinancing paths", "```md\n### Refinancing paths") + "```\n",
            "heading",
        ),
    ],
)
def test_refinancing_split_cells_refuse_ambiguous_input(changed, complaint):
    assert any(complaint in issue for issue in split_cell_issues("CP-3C", changed))


def test_scorecard_coverage_keeps_levels_and_unscored_evidence_separate():
    proof = Path(__file__).resolve().parents[1] / "proof/handoffs/CP-2.md"
    text = proof.read_text()
    assert coverage_issues("CP-2", text, money=None) == ()
    changed = text.replace("Leverage | 2025-04-30 | 4", "Leverage | 2025-04-30 | 1")
    assert any(
        "written T2.13 level `4`" in issue for issue in coverage_issues("CP-2", changed, money=None)
    )
    unscored = text.replace(
        "| Scale | 3 | Filing p.1; synthetic record |",
        "| Scale | Not scored | No comparable turnover. |",
    )
    assert any(
        "has no written level" in issue for issue in coverage_issues("CP-2", unscored, money=None)
    )
    unscored = unscored.replace(
        "Scale | 2025-04-30 | 3", "Scale | 2025-04-30 | Not supplied: no comparable turnover"
    )
    assert coverage_issues("CP-2", unscored, money=None) == ()


def test_downside_coverage_copies_known_cells_and_requires_every_case():
    proof = Path(__file__).resolve().parents[1] / "proof/handoffs/CP-2A.md"
    text = proof.read_text()
    assert coverage_issues("CP-2A", text, money=None) == ()
    changed = text.replace(
        "Cost shock) | LTM to 2025-03-31 | 2.00", "Cost shock) | LTM to 2025-03-31 | 2.01"
    )
    assert any(
        "copy the T2DS.4 amount `2.00`" in issue
        for issue in coverage_issues("CP-2A", changed, money=None)
    )
    changed = text.replace("| Not supplied: net debt is missing | x |", "| 0 | x |")
    assert any(
        "written T2DS.4 gap" in issue for issue in coverage_issues("CP-2A", changed, money=None)
    )
    changed = text.replace(
        "| Not supplied: net debt is missing | x |", "| Not supplied: no EBITDA | x |"
    )
    assert any(
        "written T2DS.4 gap" in issue for issue in coverage_issues("CP-2A", changed, money=None)
    )
    changed = text.replace("FCF / debt (Cost and rate shock)", "FCF / debt (Another shock)")
    assert any(
        "needs FCF / debt (Cost and rate shock)" in issue
        for issue in coverage_issues("CP-2A", changed, money=None)
    )


def test_blocked_scorecard_can_expose_only_explicit_gaps():
    proof = Path(__file__).resolve().parents[1] / "proof/handoffs/CP-2.md"
    text = "---\nmodule_status: Blocked\n---\n" + proof.read_text()
    assert any(
        "has no written level" in issue for issue in coverage_issues("CP-2", text, money=None)
    )
    for level in ("2", "3", "4"):
        text = text.replace(f"| {level} | level |", "| Not supplied: no assessment | level |")
    assert coverage_issues("CP-2", text, money=None) == ()


def test_downside_coverage_reads_row_oriented_metrics_with_exact_signed_units():
    text = (
        "## Findings\n\n### T2DS.1 Scenarios\n\n| Case | EBITDA decline |\n"
        "| --- | --- |\n| s01 Repricing | 0.1 |\n\n"
        "### T2DS.4 Stressed metrics\n\n"
        "| Case | Net leverage | EBITDA / net cash interest | FCF / debt, fraction |\n"
        "| --- | --- | --- | --- |\n| s01 | 0.00x | 2.570x | -0.00450 |\n\n"
        "### Coverage data\n\n| Field | Period | Value | Unit | Basis |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| stressed net leverage (s01 Repricing) | FY2026 | 0.00 | x | T2DS.4 |\n"
        "| interest cover (s01 Repricing) | FY2026 | 2.570 | x | T2DS.4 |\n"
        "| FCF / debt (s01 Repricing) | FY2026 | -0.00450 | fraction | T2DS.4 |\n"
    )
    assert coverage_issues("CP-2A", text, money=None) == ()
    changed = text.replace("-0.00450 | fraction", "-0.45 | %")
    assert any(
        "amount `-0.00450` in `fraction`" in issue
        for issue in coverage_issues("CP-2A", changed, money=None)
    )
    stated_percent = changed.replace("FCF / debt, fraction", "FCF / debt (%)")
    stated_percent = stated_percent.replace("| -0.00450 |", "| -0.45% |")
    assert coverage_issues("CP-2A", stated_percent, money=None) == ()


def test_downside_case_identifier_takes_precedence_over_another_cases_name():
    text = (
        "## Findings\n\n### T2DS.1 Scenarios\n\n| Scenario ID | Name |\n"
        "| --- | --- |\n| s01 | Repricing |\n| s02 | s01 |\n\n"
        "### T2DS.4 Stressed metrics\n\n| Metric | s01 | s02 |\n"
        "| --- | --- | --- |\n| Net leverage (x) | 2.00 | 3.00 |\n\n"
        "### Coverage data\n\n| Field | Period | Value | Unit | Basis |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| stressed net leverage (Repricing) | FY2026 | 2.00 | x | T2DS.4 |\n"
        "| interest cover (Repricing) | FY2026 | Not supplied: no cover | x | T2DS.4 |\n"
        "| FCF / debt (Repricing) | FY2026 | Not supplied: no FCF | fraction | T2DS.4 |\n"
        "| stressed net leverage (s01) | FY2026 | 3.00 | x | T2DS.4 |\n"
        "| interest cover (s01) | FY2026 | Not supplied: no cover | x | T2DS.4 |\n"
        "| FCF / debt (s01) | FY2026 | Not supplied: no FCF | fraction | T2DS.4 |\n"
    )
    assert coverage_issues("CP-2A", text, money=None) == ()
    wrong = text.replace("(Repricing) | FY2026 | 2.00", "(Repricing) | FY2026 | 3.00")
    assert any("amount `2.00`" in issue for issue in coverage_issues("CP-2A", wrong, money=None))


def test_rating_coverage_distinguishes_current_issuer_and_instrument_evidence():
    proof = Path(__file__).resolve().parents[1] / "proof/handoffs/CP-2H.md"
    text = proof.read_text()
    assert coverage_instructions("CP-2H").startswith("Coverage data contract R07 v1.")
    assert coverage_issues("CP-2H", text, money=None) == ()
    earlier = text.replace("| 2025-04-30 | B2 | text |", "| 2025-04-30 | B3 | text |")
    assert any("cell `B2`" in issue for issue in coverage_issues("CP-2H", earlier, money=None))
    dated = text.replace("| Not supplied: observation date only | date |", "| 2025-03-31 | date |")
    assert any(
        "undated or absent" in issue for issue in coverage_issues("CP-2H", dated, money=None)
    )
    guessed = text.replace(
        "| Not supplied: no instrument trigger in notches | notches |", "| 0 | notches |"
    )
    assert any(
        "undated or absent" in issue for issue in coverage_issues("CP-2H", guessed, money=None)
    )
    wrong = text.replace(
        "| Not supplied: observation date only | date |", "| Not supplied: no rating | date |"
    )
    assert any(
        "stated gap reason" in issue for issue in coverage_issues("CP-2H", wrong, money=None)
    )


def test_rating_coverage_reads_the_alternate_register_and_keeps_current_status_qualifiers():
    proof = Path(__file__).resolve().parents[1] / "proof/handoffs/CP-2H.md"
    text = proof.read_text().replace("### T2R.2 - Criteria", "### Criteria")
    text = text.replace("### T2R.1 - Rating register", "### T2R.2 - Agency rating register")
    text = text.replace("Issuer/instrument", "Instrument").replace("Effective date", "Rating date")
    text = text.replace("| Current | 1 |", "| Current; replaces a historical action | 1 |")
    assert coverage_issues("CP-2H", text, money=None) == ()


@pytest.fixture
def rate_handoff() -> str:
    return (Path(__file__).resolve().parents[1] / "proof/handoffs/CP-2E.md").read_text()


@pytest.mark.parametrize(
    ("before", "after", "message"),
    (
        ("| USD 5.00m |", "| USD 8.00m |", "same currency and scale"),
        ("| USD 5.00m |", "| EUR 5.00m |", "same currency and scale"),
        ("| USD 5.00m |", "| USD 5.00k |", "same currency and scale"),
        ("| USD 5.00m |", "| 5.00 |", "same currency and scale"),
        ("| USD 5.00m |", "| USD 0.00m |", "same currency and scale"),
        ("| USD 5.00m |", "| USD -5.00m |", "same currency and scale"),
        ("### T2F.5 - Rate sensitivity", "### Unlinked rate sensitivity", "readable T2F.5"),
        ("| 200 bp |", "| +100 bps |", "write one 100 bp row"),
        ("| Rate shock |", "| Step |", "supply rows with Rate shock"),
    ),
)
def test_rate_grid_copies_the_net_shock_once_with_its_unit(rate_handoff, before, after, message):
    assert rate_grid_issues(rate_handoff) == ()
    assert before in rate_handoff
    [issue] = rate_grid_issues(rate_handoff.replace(before, after, 1))
    assert message in issue


def test_rate_grid_distinguishes_an_outflow_zero_and_a_gap(rate_handoff):
    copies = (
        rate_handoff.replace("| USD 5m |", "| (USD 5m) |"),
        rate_handoff.replace("| USD 5m |", "| USD -5m |"),
        rate_handoff.replace("| USD 5m |", "| USD 0m |").replace("| USD 5.00m |", "| USD 0.00m |"),
        rate_handoff.replace("| USD 5m |", "| Not supplied: sensitivity unavailable |").replace(
            "| USD 5.00m |", "| Not supplied: sensitivity unavailable |"
        ),
    )
    assert all(rate_grid_issues(copy) == () for copy in copies)


def test_rate_grid_preserves_an_archived_handoff_and_rejects_duplicated_aliases(rate_handoff):
    repo = Path(__file__).resolve().parents[1]
    archived = repo / "web/src/pages/connected/report/leads/fixtures/cp2e_tdg_replay.md"
    assert rate_grid_issues(archived.read_text()) == ()
    grid = rate_handoff.split("### Interest rate shock", 1)[1].split("### Currency shock", 1)[0]
    duplicate = rate_handoff.replace(
        "### Currency shock", f"### T2F.3 Interest rate shock{grid}### Currency shock", 1
    )
    [issue] = rate_grid_issues(duplicate)
    assert "write one interest-rate shock table" in issue


def test_forward_credit_coverage_refuses_a_ratio_the_calculation_contradicts():
    text = (Path(__file__).resolve().parents[1] / "proof/handoffs/CP-2G.md").read_text()
    # By hand, base FY2026: EBITDA 1050 x 0.30 = 315; interest 36, tax and working capital 105,
    # capex 42, so cash flow 132; debt 550, cash 100 + 132 - 20 - 50 = 162; net debt 388, over
    # 315 = 1.2317..., so 1.23 and nothing else at two places.
    row = "| net leverage (Base) | FY2026E | 1.23 | x |"
    (issue,) = coverage_issues(
        "CP-2G", text.replace(row, row.replace("1.23", "9.99")), money="US$m"
    )
    assert "`net leverage (Base)`" in issue and "FY2026E" in issue
    assert "REFERENCE" in issue and "write `1.23`" in issue
    for stated in ("1.24", "-1.23", "1.2", "1", "1.230", "1.2318", "0"):
        changed = text.replace(row, row.replace("1.23", stated))
        assert coverage_issues("CP-2G", changed, money="US$m"), stated
    for stated in ("1.232", "1.2317", "Not supplied: not assessed"):
        changed = text.replace(row, row.replace("1.23", stated))
        assert coverage_issues("CP-2G", changed, money="US$m") == (), stated
    # FY+2 downside cover, 270.816 / 34.65 = 7.8158...: the second year is bound too.
    row = "| interest cover (Downside) | FY2027E | 7.82 | x |"
    changed = text.replace(row, row.replace("7.82", "10.26"))
    (issue,) = coverage_issues("CP-2G", changed, money="US$m")
    assert "DOWNSIDE" in issue and "write `7.82`" in issue


def _ratio_handoff(values: dict[str, str], *, cash: str = "0", **changes: object) -> str:
    """A synthetic CP-2G block, flat for three years. Base by hand, FY2026: EBITDA 1000 x 0.225 =
    225, interest 2000 x 0.1 = 200, so cover is exactly 1.125; cash flow 25, so with no opening
    cash net debt is 1975 and net leverage 8.777...; FY2027 closing cash 50, net leverage 8.666...
    """

    def driver(value: str) -> dict[str, object]:
        return {
            "values": [value] * 3,
            "category": "Analyst Interpretation",
            "rationale": "Synthetic.",
            "limitation": None,
        }

    base = {
        "revenue": "1000",
        "ebitda": "225",
        "interest": "200",
        "taxes": "0",
        "wc": "0",
        "capex": "0",
        "fcf": "25",
        "debt": "2000",
        "cash": cash,
        "undrawn": "0",
    }
    drivers = {
        "revenue_growth": "0",
        "ebitda_margin": "0.225",
        "capex_pct_revenue": "0",
        "tax_wc_pct_revenue": "0",
        "interest_rate": "0.1",
        "dividends": "0",
        "debt_repayment": "0",
    }
    block = {
        "schema_version": "cpos-forecast-inputs/1",
        "base": {k: {"amount": v, "reason": None} for k, v in base.items()},
        "base_drivers": {k: driver(v) for k, v in drivers.items()},
        "downside_shock": None,
        "years": [
            {"year": y, "start": f"{y}-01-01", "end": f"{y}-12-31"} for y in (2026, 2027, 2028)
        ],
        "scope_limits": ["Synthetic."],
        **{
            k: ({"ebitda_margin": driver(v)} if k == "downside_drivers" else v)
            for k, v in changes.items()
        },
    }
    rows = "".join(
        f"| {field} ({case}) | {period} | "
        f"{values.get(f'{field} ({case}) {period}', 'Not supplied: not assessed')} | x | S. |\n"
        for period in ("FY2026E", "FY2027E")
        for case in ("Base", "Downside")
        for field in ("net leverage", "interest cover")
    )
    return (
        "## Findings\n\n### Forecast inputs (machine-readable)\n\n"
        f"```json\n{json.dumps(block)}\n```\n\n### Coverage data\n\n"
        "| Field | Period | Value | Unit | Basis |\n| --- | --- | --- | --- | --- |\n" + rows
    )


def _ratio_issues(values: dict[str, str], **block: object) -> tuple[str, ...]:
    return coverage_issues("CP-2G", _ratio_handoff(values, **block), money=None)


def test_forward_credit_coverage_rounds_half_up_at_two_places_or_more():
    key = "interest cover (Base) FY2026E"
    assert _ratio_issues({key: "1.13"}) == ()
    assert _ratio_issues({key: "1.125"}) == ()
    assert _ratio_issues({key: "1.12"})  # half even would give this
    assert _ratio_issues({key: "1.1"})
    assert _ratio_issues({"net leverage (Base) FY2026E": "8.78"}) == ()
    assert _ratio_issues({"net leverage (Base) FY2027E": "8.67"}) == ()
    assert _ratio_issues({"net leverage (Base) FY2027E": "8.78"})


def test_forward_credit_coverage_keeps_the_sign_of_a_net_cash_position():
    # Opening cash 2225 closes FY2026 at 2250: net debt -250 over 225 is -1.111...
    key = "net leverage (Base) FY2026E"
    assert _ratio_issues({key: "-1.11"}, cash="2225") == ()
    assert _ratio_issues({key: "1.11"}, cash="2225")


def test_forward_credit_downside_is_the_publishers_downside_case():
    # Downside drivers: margin 0.18 gives EBITDA 180, cover 0.90. A further 20% shock over
    # them gives EBITDA 144 and, with the rate unchanged, cover 0.72.
    key = "interest cover (Downside) FY2026E"
    shock = {"ebitda_decline": "0.2", "rate_increase": "0"}
    both = {"downside_drivers": "0.18", "downside_shock": shock}
    assert _ratio_issues({key: "0.72"}, **both) == ()
    (issue,) = _ratio_issues({key: "0.90"}, **both)
    assert "case DOWNSIDE)" in issue and "write `0.72`" in issue
    assert _ratio_issues({key: "0.90"}, downside_drivers="0.18") == ()
    # The shock over the base drivers: EBITDA 180, cover 0.90.
    assert _ratio_issues({key: "0.90"}, downside_shock=shock) == ()
    (issue,) = _ratio_issues({key: "1.13"})
    assert "no downside case" in issue and "Not supplied: <reason>" in issue


def test_forward_credit_coverage_never_states_a_ratio_the_calculation_lacks():
    # Opening cash -100 leaves FY2026 closing cash at -75: the publisher withholds net leverage.
    key = "net leverage (Base) FY2026E"
    for stated in ("0.00", "9.22"):
        (issue,) = _ratio_issues({key: stated}, cash="-100")
        assert "cash is negative before funding" in issue and "Not supplied:" in issue
    assert _ratio_issues({}, cash="-100") == ()
    # A block no calculation can read supports no stated ratio, and gaps stay valid.
    broken = _ratio_handoff({key: "8.78"}).replace('"scope_limits"', '"other"')
    (issue,) = coverage_issues("CP-2G", broken, money=None)
    assert "no forecast can be calculated" in issue
    gaps = _ratio_handoff({}).replace('"scope_limits"', '"other"')
    assert coverage_issues("CP-2G", gaps, money=None) == ()


def test_forward_credit_instructions_name_the_downside_case_and_the_rounding():
    text = coverage_instructions("CP-2G")
    assert "DOWNSIDE_DRIVERS" in text and "REFERENCE" in text
    assert "half up to two decimal places" in text


@pytest.mark.parametrize("chart", ["+0.6x", "0.6x"])
@pytest.mark.parametrize("cell", ["+0.6", "0.6"])
def test_legal_coverage_accepts_a_signed_copy_of_a_positive_headroom(
    legal_handoff: str, chart: str, cell: str
):
    text = legal_handoff.replace("0.6x | Passes at or above", f"{chart} | Passes at or above")
    text = text.replace("| 0.6 | x |", f"| {cell} | x |")
    assert coverage_issues("CP-4", text, money="US$m") == ()


@pytest.mark.parametrize(
    ("chart", "cell"),
    [("+0.6x", "-0.6"), ("-0.6x", "+0.6"), ("-0.6x", "0.6"), ("+0.6x", "++0.6"),
     ("+0.6x", "+-0.6"), ("-0.6x", "+-0.6"), ("+0.6x", "+0.7"), ("+0.6x", "+")],
)  # fmt: skip
def test_legal_coverage_never_changes_a_headroom_sign(legal_handoff: str, chart: str, cell: str):
    text = legal_handoff.replace("0.6x | Passes at or above", f"{chart} | Passes at or above")
    text = text.replace("| 0.6 | x |", f"| {cell} | x |")
    assert coverage_issues("CP-4", text, money="US$m")


def test_capital_structure_rule_lets_the_checker_state_enterprise_value_and_money_unit():  # O-9
    from deploy_workflow.owners.cpos_launch_tables import CAPITAL_STRUCTURE_RULE as rule

    flat = " ".join(rule.split())
    assert "add no enterprise value row unless a source states it" not in flat
    assert "the debt stack still gets no enterprise value row unless a source states it" in flat
    assert "write `Not supplied: <reason>` here when none does" in flat
    assert "US$m or the money unit" not in flat
    assert flat.count("the stated money unit in millions") == 2
