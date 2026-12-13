"""Synthetic CP-3 regressions for quote attribution and actionable repair messages."""

from pathlib import Path

import pytest

from deploy_workflow.owners.cpos_launch_tables import split_cell_instructions, split_cell_issues

GAP = "Not supplied: quote identity unconfirmed"
LOAN = "Synthetic term loan"
SHEET = "Unmatched sheet label"


@pytest.fixture
def unconfirmed():
    text = (Path(__file__).resolve().parents[1] / "proof/handoffs/CP-3.md").read_text()
    lines = text.splitlines()
    instrument = next(i for i, line in enumerate(lines) if line.startswith(f"| {LOAN} | 2025"))
    cells = lines[instrument].split(" | ")
    cells[9:15] = [GAP] * 6
    cells[17:21] = [GAP] * 4
    lines[instrument] = " | ".join(cells)
    peer = next(i for i, line in enumerate(lines) if line.startswith("| Example Peer Term Loan |"))
    lines[peer + 1 : peer + 2] = [
        lines[peer].replace("Example Peer Term Loan", "Second synthetic peer"),
        lines[peer].replace("Example Peer Term Loan", "Third synthetic peer"),
    ]
    return "\n".join(lines)


def test_unlisted_reference_is_reported_once_with_all_listed_names(unconfirmed):
    before, heading, remainder = unconfirmed.partition(
        "### Descriptive peer and benchmark evidence\n"
    )
    peers, next_heading, after = remainder.partition("\n### Coverage data")
    unlisted = (
        before + heading + peers.replace(f"| {LOAN} |", f"| {SHEET} |") + next_heading + after
    )
    issues = split_cell_issues("CP-3", unlisted)
    (issue,) = issues
    assert f"Reference `{SHEET}`" in issue
    assert "4 rows" in issue
    assert "is not an instrument in Instrument data" in issue
    assert all(
        f"`{name}`" in issue
        for name in (LOAN, "Synthetic secured notes", "Synthetic unsecured notes")
    )
    assert "Comparator and Reference" in issue and "copy" in issue and "gaps included" in issue


def test_listed_reference_gets_the_cells_and_one_issuer_dm_issue(unconfirmed):
    issues = split_cell_issues("CP-3", unconfirmed)
    for field, expected in (("Moody's", GAP), ("S&P", GAP), ("Quote date", GAP), ("Fitch", GAP)):
        assert any(
            f"copy the reference instrument's {field}" in i and f"`{expected}`" in i for i in issues
        )
    for field in ("YTM", "3Y DM"):
        assert any(
            f"gap for {field} without the required quote basis" in i
            and f"Instrument data has no {field} for `{LOAN}`" in i
            for i in issues
        )
    (difference,) = [i for i in issues if "needs written 3Y DM" in i]
    assert f"Reference `{LOAN}`" in difference and "3 rows" in difference
    assert "Issuer" in difference and "reasoned gap" in difference


def test_peer_without_dm_gets_its_own_difference_issue(unconfirmed):
    issues = split_cell_issues("CP-3", unconfirmed.replace("| 243 | +17 |", f"| {GAP} | +17 |", 1))
    (peer_issue,) = [i for i in issues if "Example Peer Term Loan: a 3Y DM difference" in i]
    assert "this row has no 3Y DM" in peer_issue and "reasoned gap" in peer_issue
    assert any(f"Reference `{LOAN}`" in i and "3 rows" in i for i in issues)


def test_copied_gaps_pass(unconfirmed):
    lines = unconfirmed.splitlines()
    issuer = next(i for i, line in enumerate(lines) if line.startswith(f"| {LOAN} | Issuer |"))
    cells = lines[issuer].split(" | ")
    for idx in (4, 5, 6, 10, 11, 13):
        cells[idx] = GAP
    lines[issuer] = " | ".join(cells)
    assert split_cell_issues("CP-3", "\n".join(lines).replace("| +17 |", f"| {GAP} |")) == ()


def test_listed_reference_without_an_issuer_row(unconfirmed):
    no_issuer = "\n".join(
        line for line in unconfirmed.splitlines() if not line.startswith(f"| {LOAN} | Issuer |")
    )
    (issue,) = split_cell_issues("CP-3", no_issuer)
    assert f"Reference `{LOAN}`" in issue and "has no Issuer row" in issue
    assert "3 rows" in issue


def test_instructions_keep_base_and_explain_unconfirmed_quotes():
    instructions = split_cell_instructions("CP-3")
    original_sentences = (
        (
            "In Findings write one `### Instrument data` table headed `| Instrument | Period | "
            "Rank | Coupon | Margin | Margin index | Maturity | Size | Size unit | Price | "
            "Price basis | Yield | Yield basis | DM | DM tenor | Spread | Spread basis | "
            "Quote date | Moody's | S&P | Fitch | Fundamental | RV | Structural | Bucket | "
            "Rationale | Basis |`."
        ),
        (
            "One row per identified issuer instrument, using the exact T3.6 name "
            "and its five decision cells."
        ),
        "Period is the assessment date.",
        "Coupon and Yield are in %, Margin, DM and Spread in bp, Price in points.",
        (
            "Write the contractual margin index, price basis, yield basis (YTM, YTW or stated "
            "basis), DM tenor, spread basis and quote date in their own cells."
        ),
        "No midpoint or quote attribution from an unconfirmed identity.",
        (
            "Keep native size with currency and scale (500 with USD million); "
            "no par/carrying substitution."
        ),
        "Append Rating (Agency) columns after Basis for other agencies.",
        "Keep source and qualifications in Basis.",
        (
            "Write one `### Descriptive peer and benchmark evidence` table headed `| Comparator | "
            "Kind | Reference | Rank | Moody's | S&P | Fitch | Mat | Size | Size unit | YTM | "
            "3Y DM | Δ vs reference | Quote date | Source |`."
        ),
        (
            "For each compared instrument group, name its Reference and give its Issuer row first, "
            "then Peer and Benchmark rows."
        ),
        "Keep YTM in %, 3Y DM and its written difference in bp.",
        "A contractual margin or other DM tenor is not 3Y DM.",
        (
            "Keep the written difference, its sign and basis, never created; "
            "a positive one needs no `+`."
        ),
        "Never pool aggregates into individual peers.",
        "Use `Not supplied: <reason>` for unstated values.",
        (
            "If a table has no assessable rows, use one row named No instrument assessed or "
            "No comparable assessed, with reasons as gaps except for the assessment Period and "
            "the Basis or Source."
        ),
    )
    for sentence in original_sentences:
        assert sentence in instructions
    for rule in (
        "exact name in Instrument data for both Comparator and Reference",
        "Rank, ratings, Size, Size unit, Quote date and Maturity (as Mat), gaps included",
        "only when its yield basis is YTM or its DM tenor is 3Y, respectively",
        "quoted fields as gaps in both tables",
        "Peers and benchmarks keep their own quotes",
        "each Δ vs reference is a gap",
        "unconfirmed quotes and their differences in an appendix table under the sheet's own names",
    ):
        assert rule in instructions
