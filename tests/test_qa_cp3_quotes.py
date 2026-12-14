"""Synthetic CP-3 regressions for quote attribution and actionable repair messages."""

from pathlib import Path

import pytest

from deploy_workflow.owners.cpos_launch_tables import split_cell_instructions, split_cell_issues
from deploy_workflow.prose_checks import lost_values

GAP = "Not supplied: quote identity unconfirmed"
LOAN = "Synthetic term loan"
SHEET = "Unmatched sheet label"
PEER = "Example Peer Term Loan"
NOTES = "Synthetic secured notes"
WHERE = "CP-3 `### Descriptive peer and benchmark evidence`: "
COPY = (
    "Copy Rank, ratings, Size, Size unit, Quote date and Maturity (as Mat) from Instrument data, "
    "gaps included. Copy Yield as YTM only with a YTM yield basis and DM as 3Y DM only with a "
    "3Y DM tenor. Otherwise give a reasoned gap for that quote."
)
UNKNOWN_REPAIR = (
    "For each compared listed instrument, put one Issuer row first, using its exact name as "
    "Comparator and Reference. If that row already exists, keep it and remove the Issuer row "
    "under the unknown name. Otherwise add the listed Issuer row or replace the Issuer row "
    "under the unknown name. Follow it with its Peer and Benchmark rows, each with that same "
    "Reference. "
    f"{COPY} Keep a Δ vs reference only when both rows have 3Y DM and the source wrote that "
    "difference against this instrument's confirmed 3Y DM. Otherwise write a reasoned gap. "
    "Never compute a difference or reuse one measured against an unconfirmed or other quote. "
    "Keep confirmed Peer and Benchmark quotes. List any unconfirmed quote and its written "
    "differences in an appendix table under the source's own name for it. Each Quote date must "
    "be on or before the reference instrument's Period, or be a reasoned gap."
)
DM_DIFFERENCE = "a 3Y DM difference needs written 3Y DM on both sides."
DM_ISSUE = (
    f"{DM_DIFFERENCE} Instrument data has no 3Y DM for the Issuer. "
    "Write a reasoned gap for each Δ vs reference."
)
YTM_BASIS_REPAIR = (
    "give a gap for YTM without the required quote basis "
    f"(Instrument data has no YTM for `{LOAN}`)."
)
DM_BASIS_REPAIR = (
    "give a gap for 3Y DM without the required quote basis "
    "(Instrument data has no 3Y DM for `{reference}`)."
)
ISSUER_DM_ISSUE = f"{WHERE}Reference `{LOAN}` (3 rows): {DM_ISSUE}"
LOAN_PEER_DM_ISSUE = (
    f"{WHERE}{PEER}: {DM_DIFFERENCE} "
    f"Since this row has no 3Y DM for Reference `{LOAN}`, "
    "write a reasoned gap for Δ vs reference."
)
IDENTIFY_ISSUER = "identify the Issuer reference, Peer or Benchmark."
MISSING_LOAN_ISSUER = (
    f"{WHERE}Reference `{LOAN}` (3 rows) has no Issuer row. Add its Issuer row first, "
    f"using `{LOAN}` as Comparator and Reference. {COPY}"
)


@pytest.fixture
def handoff():
    return (Path(__file__).resolve().parents[1] / "proof/handoffs/CP-3.md").read_text()


@pytest.fixture
def unconfirmed(handoff):
    lines = handoff.splitlines()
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


def test_two_unlisted_references_share_one_repair_and_list_of_17_names(unconfirmed):
    lines = unconfirmed.splitlines()
    for prefix in (f"| {LOAN} | Synthetic reference case", f"| {LOAN} | 2025"):
        index = next(i for i, line in enumerate(lines) if line.startswith(prefix))
        lines[index:index] = [
            lines[index].replace(LOAN, f"Synthetic instrument {i:02d}") for i in range(1, 15)
        ]
    for index, line in enumerate(lines):
        cells = line.split(" | ")
        if cells[1:3] in (["Issuer", LOAN], ["Peer", LOAN]):
            name = (
                "Second unmatched label" if line.startswith("| Third synthetic peer |") else SHEET
            )
            lines[index] = line.replace(f"| {LOAN} |", f"| {name} |")
    assert split_cell_issues("CP-3", "\n".join(lines)) == (
        (
            f"{WHERE}Unknown References. Instrument data lists `Synthetic instrument 01`, "
            "`Synthetic instrument 02`, `Synthetic instrument 03`, `Synthetic instrument 04`, "
            "`Synthetic instrument 05`, `Synthetic instrument 06`, `Synthetic instrument 07`, "
            "`Synthetic instrument 08`, `Synthetic instrument 09`, `Synthetic instrument 10`, "
            "`Synthetic instrument 11`, `Synthetic instrument 12`, `Synthetic instrument 13`, "
            "`Synthetic instrument 14`, `Synthetic secured notes`, `Synthetic term loan`, "
            f"`Synthetic unsecured notes`. {UNKNOWN_REPAIR}"
        ),
        f"{WHERE}Reference `{SHEET}` (3 rows) is not an instrument in Instrument data.",
        (
            f"{WHERE}Reference `Second unmatched label` (1 row) is not an instrument in "
            "Instrument data."
        ),
    )


def test_listed_reference_gets_the_cells_and_one_issuer_dm_issue(unconfirmed):
    assert split_cell_issues("CP-3", unconfirmed) == (
        f"{WHERE}{LOAN}: Moody's must match Instrument data.",
        f"{WHERE}{LOAN}: S&P must match Instrument data.",
        f"{WHERE}{LOAN}: Fitch must match Instrument data.",
        f"{WHERE}{LOAN}: Quote date must match Instrument data.",
        f"{WHERE}{LOAN}: {YTM_BASIS_REPAIR}",
        f"{WHERE}{LOAN}: {DM_BASIS_REPAIR.format(reference=LOAN)}",
        ISSUER_DM_ISSUE,
    )


def test_yield_without_ytm_basis_explains_the_required_match(handoff):
    draft = handoff.replace("| 6.08 | YTM |", "| 6.08 | YTW |", 1).replace(
        "| 6.08 | 260 |", "| 6.15 | 260 |", 1
    )
    assert split_cell_issues("CP-3", draft) == (f"{WHERE}{LOAN}: {YTM_BASIS_REPAIR}",)


def test_peer_without_dm_gets_its_own_difference_issue(unconfirmed):
    draft = unconfirmed.replace("| 243 | +17 |", f"| {GAP} | +17 |", 1)
    repaired = _copy_gaps(draft, differences=False)
    assert split_cell_issues("CP-3", repaired) == (
        LOAN_PEER_DM_ISSUE,
        ISSUER_DM_ISSUE,
    )


def _copy_gaps(text, *, differences=True):
    lines = text.splitlines()
    issuer = next(i for i, line in enumerate(lines) if line.startswith(f"| {LOAN} | Issuer |"))
    cells = lines[issuer].split(" | ")
    for idx in (4, 5, 6, 10, 11, 13):
        cells[idx] = GAP
    lines[issuer] = " | ".join(cells)
    result = "\n".join(lines)
    return result.replace("| +17 |", f"| {GAP} |") if differences else result


def test_copied_gaps_pass(unconfirmed):
    assert split_cell_issues("CP-3", _copy_gaps(unconfirmed)) == ()


def test_missing_issuer_and_other_row_faults_are_reported_in_one_pass(unconfirmed):
    no_issuer = "\n".join(
        line for line in unconfirmed.splitlines() if not line.startswith(f"| {LOAN} | Issuer |")
    )
    draft = no_issuer.replace("| 243 | +17 | 2025-03-31 |", f"| {GAP} | +17 | 2025-05-01 |", 1)
    assert split_cell_issues("CP-3", draft) == (
        LOAN_PEER_DM_ISSUE,
        f"{WHERE}{PEER}: Quote date is after the reference assessment Period.",
        MISSING_LOAN_ISSUER,
        ISSUER_DM_ISSUE,
    )
    issuer = next(
        line for line in unconfirmed.splitlines() if line.startswith(f"| {LOAN} | Issuer |")
    )
    repaired = draft.replace(f"| {PEER} |", f"{issuer}\n| {PEER} |", 1).replace(
        "| 2025-05-01 |", "| 2025-03-31 |", 1
    )
    assert split_cell_issues("CP-3", _copy_gaps(repaired)) == ()


def test_missing_issuer_does_not_hide_difference_on_a_row_with_an_invalid_kind(unconfirmed):
    draft = (
        "\n".join(
            line
            for line in _copy_gaps(unconfirmed).splitlines()
            if not line.startswith(f"| {LOAN} | Issuer |")
        )
        .replace(f"| {PEER} | Peer | {LOAN}", f"| {PEER} | Unclassified | {LOAN}", 1)
        .replace(f"| 243 | {GAP} |", f"| {GAP} | +17 |", 1)
    )
    assert split_cell_issues("CP-3", draft) == (
        f"{WHERE}{PEER}: identify the Issuer reference, Peer or Benchmark.",
        LOAN_PEER_DM_ISSUE,
        MISSING_LOAN_ISSUER,
        f"{WHERE}Reference `{LOAN}` (1 row): {DM_ISSUE}",
    )


@pytest.fixture
def repaired_reference(handoff):
    return handoff.replace(
        "7.0100 | YTM | Not supplied: no three-year discount margin for the fixed-rate note | "
        "Not supplied: no three-year discount margin for the fixed-rate note",
        "7.0100 | YTM | 275 | 3Y",
        1,
    ).replace(
        "\n### Coverage data",
        f"| {NOTES} | Issuer | {NOTES} | First lien | Ba3 | B+ | "
        "Not supplied: no Fitch rating in the source | 2030-06-30 | 550 | USD million | "
        "7.0100 | 275 | Not supplied: reference observation | 2025-03-31 | "
        "Synthetic filing, line 2 |\n"
        f"| Second synthetic peer | Peer | {NOTES} | First lien | B1 | B+ | "
        "Not supplied: no Fitch rating in the source | 2031-12-31 | 525 | EUR million | "
        "5.91 | 243 | Not supplied: difference against an unconfirmed quote | 2025-03-31 | "
        "Synthetic filing, line 9 |\n"
        f"| Third synthetic peer | Peer | {NOTES} | First lien | B1 | B+ | "
        "Not supplied: no Fitch rating in the source | 2032-12-31 | 500 | EUR million | "
        "5.95 | 248 | Not supplied: no written difference | "
        "Not supplied: quote date after Period | Synthetic filing, line 10 |\n\n"
        "### Coverage data",
        1,
    )


@pytest.mark.parametrize("issuer_dm", [None, "211"], ids=["no-issuer", "unconfirmed-issuer"])
def test_unknown_reference_repairs_group_difference_and_date(repaired_reference, issuer_dm):
    lines = repaired_reference.splitlines()
    issuer = next(idx for idx, line in enumerate(lines) if line.startswith(f"| {NOTES} | Issuer |"))
    lines[issuer + 1] = (
        lines[issuer + 1]
        .replace(f"| Peer | {NOTES} |", f"| Peer | {SHEET} |")
        .replace("| 243 | Not supplied: difference against an unconfirmed quote |", "| 243 | +32 |")
    )
    lines[issuer + 2] = (
        lines[issuer + 2]
        .replace(f"| Peer | {NOTES} |", f"| Peer | {SHEET} |")
        .replace("| Not supplied: quote date after Period |", "| 2025-05-01 |")
    )
    if issuer_dm is None:
        del lines[issuer]
        count = 2
    else:
        lines[issuer] = lines[issuer].replace(NOTES, SHEET).replace("| 275 |", f"| {issuer_dm} |")
        count = 3
    assert split_cell_issues("CP-3", "\n".join(lines)) == (
        (
            f"{WHERE}Unknown References. Instrument data lists `{NOTES}`, `{LOAN}`, "
            f"`Synthetic unsecured notes`. {UNKNOWN_REPAIR}"
        ),
        f"{WHERE}Reference `{SHEET}` ({count} rows) is not an instrument in Instrument data.",
    )


def test_repaired_reference_passes_with_confirmed_differences_in_the_same_table(repaired_reference):
    assert "| 243 | +17 | 2025-03-31 |" in repaired_reference
    assert "| 270 | -10 | 2025-03-31 |" in repaired_reference
    assert split_cell_issues("CP-3", repaired_reference) == ()


def test_listed_reference_reports_identity_and_late_date_on_a_misnamed_issuer(handoff):
    lines = handoff.splitlines()
    late = "2025-05-01"
    idx = next(i for i, line in enumerate(lines) if line.startswith(f"| {LOAN} | Issuer |"))
    issuer = lines.pop(idx)
    lines.insert(
        idx + 1,
        issuer.replace(f"| {LOAN} | Issuer", "| Abbreviated name | Issuer")
        .replace("| First lien |", "| Unsecured |")
        .replace("| 6.08 |", "| 6.15 |")
        .replace("| 2025-03-31 |", f"| {late} |"),
    )
    draft = "\n".join(lines)
    label = f"{WHERE}Abbreviated name: "
    issues = split_cell_issues("CP-3", draft)
    assert issues == (
        f"{label}{IDENTIFY_ISSUER}",
        f"{label}Quote date is after the reference assessment Period.",
    )
    assert split_cell_issues("CP-3", handoff) == ()


def test_refused_instrument_date_is_not_supplied_as_a_comparator_value(handoff):
    draft = handoff.replace("| 2025-03-31 | B1 | B+", "| 31 March 2025 | B1 | B+", 1)
    instrument = f"CP-3 `### Instrument data`: {LOAN}: "
    assert split_cell_issues("CP-3", draft) == (
        f"{instrument}Quote date needs an ISO date or a reasoned gap.",
        f"{WHERE}{LOAN}: Quote date must match Instrument data.",
    )
    assert split_cell_issues("CP-3", handoff) == ()


def test_misnamed_issuer_above_its_correct_twin_reports_identity(handoff):
    issuer = next(line for line in handoff.splitlines() if line.startswith(f"| {LOAN} | Issuer |"))
    misnamed = issuer.replace(f"| {LOAN} | Issuer", "| Abbreviated name | Issuer")
    draft = handoff.replace(issuer, f"{misnamed}\n{issuer}", 1)
    assert split_cell_issues("CP-3", draft) == (f"{WHERE}Abbreviated name: {IDENTIFY_ISSUER}",)
    assert split_cell_issues("CP-3", draft.replace(f"{misnamed}\n", "", 1)) == ()


def test_loan_group_repointed_to_notes_gets_identity_refusal(handoff):
    confirmed = handoff.replace(
        "| YTM | Not supplied: no three-year discount margin for the fixed-rate note | "
        "Not supplied: no three-year discount margin for the fixed-rate note |",
        "| YTM | 275 | 3Y |",
        1,
    )
    assert split_cell_issues("CP-3", confirmed) == ()
    draft = confirmed
    for kind in ("Issuer", "Peer", "Benchmark"):
        draft = draft.replace(f"| {kind} | {LOAN} |", f"| {kind} | {NOTES} |")
    assert "| 6.08 | 260 |" in draft
    assert "| 5.91 | 243 | +17 |" in draft
    assert split_cell_issues("CP-3", draft) == (f"{WHERE}{LOAN}: {IDENTIFY_ISSUER}",)


@pytest.mark.parametrize("dm", ["260 / 270", "260 bp"])
def test_refused_instrument_dm_gets_only_cell_issues(handoff, dm):
    draft = handoff.replace("| 260 | 3Y |", f"| {dm} | 3Y |", 1)
    instrument = f"CP-3 `### Instrument data`: {LOAN}: "
    assert split_cell_issues("CP-3", draft) == (
        f"{instrument}DM needs one plain number or a reasoned gap.",
        f"{WHERE}{LOAN}: 3Y DM must match Instrument data.",
    )
    repaired = (
        draft.replace(f"| {dm} | 3Y |", f"| {GAP} | 3Y |", 1)
        .replace("| 6.08 | 260 |", f"| 6.08 | {GAP} |", 1)
        .replace("| +17 |", f"| {GAP} |", 1)
        .replace("| -10 |", f"| {GAP} |", 1)
    )
    assert split_cell_issues("CP-3", repaired) == ()


@pytest.mark.parametrize("dm", ["243 / 250", "243 bp"])
def test_refused_peer_dm_gets_only_the_plain_number_issue(handoff, dm):
    draft = handoff.replace("| 243 | +17 |", f"| {dm} | +17 |", 1)
    assert split_cell_issues("CP-3", draft) == (
        f"{WHERE}{PEER}: 3Y DM needs one plain number or a reasoned gap.",
    )


@pytest.fixture
def mixed_quotes(unconfirmed):
    text = _copy_gaps(unconfirmed).replace(
        "7.0100 | YTM | Not supplied: no three-year discount margin for the fixed-rate note | "
        "Not supplied: no three-year discount margin for the fixed-rate note",
        "7.0100 | YTM | 275 | 3Y",
        1,
    )
    return text.replace(
        "\n### Coverage data",
        f"| {NOTES} | Issuer | {NOTES} | First lien | Ba3 | B+ | "
        "Not supplied: no Fitch rating in the source | 2030-06-30 | 550 | USD million | "
        "7.0100 | 275 | Not supplied: reference observation | 2025-03-31 | "
        "Synthetic filing, line 2 |\n"
        f"| {PEER} | Peer | {NOTES} | First lien | B1 | B+ | "
        "Not supplied: no Fitch rating in the source | 2031-12-31 | 525 | EUR million | "
        "5.91 | 243 | +32 | 2025-03-31 | Synthetic filing, line 7 |\n\n"
        "### Coverage data",
        1,
    )


def test_confirmed_quotes_and_differences_pass_alongside_an_unconfirmed_group(mixed_quotes):
    assert "| 7.0100 | 275 |" in mixed_quotes
    assert "| 5.91 | 243 | +32 |" in mixed_quotes
    assert split_cell_issues("CP-3", mixed_quotes) == ()
    draft = mixed_quotes.replace(f"| Peer | {NOTES} |", "| Peer | Secured notes |", 1)
    issues = split_cell_issues("CP-3", draft)
    assert issues == (
        (
            f"{WHERE}Unknown References. Instrument data lists `{NOTES}`, `{LOAN}`, "
            f"`Synthetic unsecured notes`. {UNKNOWN_REPAIR}"
        ),
        f"{WHERE}Reference `Secured notes` (1 row) is not an instrument in Instrument data.",
    )
    assert lost_values(draft, mixed_quotes, issues) == []


def test_peer_under_two_references_gets_an_issue_naming_only_the_affected_reference(mixed_quotes):
    draft = mixed_quotes.replace("| 243 | +32 |", f"| {GAP} | +32 |", 1)
    assert split_cell_issues("CP-3", draft) == (
        (
            f"{WHERE}{PEER}: a 3Y DM difference needs written 3Y DM on both sides. "
            f"Since this row has no 3Y DM for Reference `{NOTES}`, "
            "write a reasoned gap for Δ vs reference."
        ),
    )


def test_other_dm_tenor_cannot_supply_3y_dm_or_a_difference(mixed_quotes):
    draft = mixed_quotes.replace("| 275 | 3Y |", "| 275 | 4Y |", 1)
    assert split_cell_issues("CP-3", draft) == (
        f"{WHERE}{NOTES}: {DM_BASIS_REPAIR.format(reference=NOTES)}",
        f"{WHERE}Reference `{NOTES}` (1 row): {DM_ISSUE}",
    )


def test_unknown_reference_when_no_instrument_was_assessed(handoff):
    start = handoff.index(f"| {NOTES} | 2025")
    end = handoff.index("\n\n### Descriptive peer", start)
    placeholder = " | ".join(
        ["| No instrument assessed", "2025-04-30", *([GAP] * 24), "Synthetic filing", GAP + " |"]
    )
    draft = handoff[:start] + placeholder + handoff[end:]
    assert split_cell_issues("CP-3", draft) == (
        (
            f"{WHERE}Instrument data lists no assessed instruments. Use the sole row "
            "`No comparable assessed` with reasoned gaps except for Comparator and Source."
        ),
        f"{WHERE}Reference `{LOAN}` (3 rows) is not an instrument in Instrument data.",
    )


def test_unreadable_instrument_table_is_not_evidence_of_no_assessed_instrument(handoff):
    draft = handoff.replace("| Instrument | Period |", "| Wrong header | Period |", 1)
    assert split_cell_issues("CP-3", draft) == (
        "CP-3 `### Instrument data`: write the exact typed header and at least one row.",
        f"{WHERE}Write a valid Instrument data table before assigning References.",
        f"{WHERE}Reference `{LOAN}` (3 rows) is not an instrument in Instrument data.",
    )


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
    assert (
        "then Peer and Benchmark rows. "
        "Use the exact Instrument data name as Reference, and as Comparator on the Issuer row. "
        "The Issuer row copies that instrument's Rank, ratings, Size, Size unit, Quote date and "
        "Maturity (as Mat), gaps included; it copies Yield as YTM only when the yield basis is "
        "YTM, and DM as 3Y DM only when the DM tenor is 3Y, and otherwise holds a reasoned gap. "
        "Δ vs reference needs a 3Y DM on both rows and is otherwise a reasoned gap. A quote not "
        "confirmed as a listed instrument's fills none of that instrument's cells in either table: "
        "say so in the gap's reason, and list the quote and its written differences in an appendix "
        "table under the source's own name for it. Confirmed quotes, and the peers' and "
        "benchmarks' own, stay. Keep YTM in %, 3Y DM and its written difference in bp."
    ) in instructions
