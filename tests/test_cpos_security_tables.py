"""Pinned CP-3 data acceptance, using the offline publication fixture."""

from pathlib import Path

import pytest

from deploy_workflow.owners.cpos_launch_tables import (
    coverage_instructions,
    coverage_issues,
    split_cell_instructions,
    split_cell_issues,
)


@pytest.fixture
def handoff() -> str:
    return (Path(__file__).resolve().parents[1] / "proof/handoffs/CP-3.md").read_text()


def test_security_contract_accepts_separate_coupon_margin_and_native_sizes(handoff):
    assert coverage_instructions("CP-3").startswith("Coverage data contract R07 v1.")
    assert split_cell_instructions("CP-3").startswith("Split cell contract R07 v1.")
    assert coverage_issues("CP-3", handoff, money="US$m") == ()
    assert split_cell_issues("CP-3", handoff) == ()
    assert split_cell_issues("CP-3", handoff, as_of="2025-04-30") == ()
    assert any(
        "assessment date 2025-04-29" in issue
        for issue in split_cell_issues("CP-3", handoff, as_of="2025-04-29")
    )


@pytest.mark.parametrize(
    ("before", "after", "message"),
    [
        ("7.0100 | % | Synthetic filing", "7.01 | % | Synthetic filing", "copy Instrument data"),
        ("850 | EUR million | Synthetic filing", "850 | US$m | Synthetic filing", "EUR million"),
        ("2025-04-30 | B (high) | text", "2025-04-30 | B | text", "copy Instrument data"),
        ("7.0100 | % | Synthetic filing", "7.0100 | bp | Synthetic filing", "Unit as `%`"),
        (
            "7.0100 | % | Synthetic filing, lines 2, 5–6",
            "7.0100 | % | Unmatched sheet, line 10",
            "copy Instrument data",
        ),
        (
            "price (Synthetic term loan) | 2025-04-30",
            "price (Synthetic term loan) | 2025-03-31",
            "copy Instrument data",
        ),
    ],
)
def test_coverage_copies_the_values_units_and_period(handoff, before, after, message):
    assert before in handoff
    issues = coverage_issues("CP-3", handoff.replace(before, after, 1), money="US$m")
    assert any(message in issue for issue in issues)


@pytest.mark.parametrize(
    ("before", "after", "message"),
    [
        ("99.25 | Bid |", "99.25/99.50 | Bid |", "Price needs one plain number"),
        ("99.25 | Bid |", "99.25 | Not supplied: no basis |", "Price needs its quoted price basis"),
        (
            "| 260 | 3Y |",
            "| 260 | 4Y |",
            (
                "give a gap for 3Y DM without the required quote basis "
                "(Instrument data has no 3Y DM for `Synthetic term loan`)."
            ),
        ),
        (
            "| 6.08 | YTM | 260",
            "| 6.08 | YTW | 260",
            (
                "give a gap for YTM without the required quote basis "
                "(Instrument data has no YTM for `Synthetic term loan`)."
            ),
        ),
        ("| +17 |", "| +-17 |", "one plain number"),
        ("| +17 |", "| 17 bp |", "one plain number"),
        ("| USD million | 93.80", "| GBP | 93.80", "ISO currency and scale"),
        ("| Ba3 | B+ |", "| Ba3/Ba2 | B+ |", "one agency rating"),
        ("| Rating (DBRS) |", "| Rating (Fitch) |", "exact typed header"),
        ("| Rating (DBRS) |", "| Rating (Moody’s) |", "exact typed header"),
        (
            "| 260 | Not supplied: reference observation",
            "| 250 | Not supplied: reference observation",
            "3Y DM must match Instrument data",
        ),
        (
            "| First lien; recovery not quantified | Neutral | Secondary quote only |",
            "| First lien; recovery not quantified | Buy | Secondary quote only |",
            "copy its decisions",
        ),
        ("| 2025-03-31 | Ba3 | B+", "| 2025-05-01 | Ba3 | B+", "after Period"),
        ("| 2030-06-30 | 550 |", "| 2020-06-30 | 550 |", "after maturity"),
        (
            "| 243 | +17 |",
            "| Not supplied: DM not quoted | +17 |",
            "for Reference `Synthetic term loan`",
        ),
    ],
)
def test_security_split_refuses_packed_unbound_or_incompatible_values(
    handoff, before, after, message
):
    assert before in handoff
    issues = split_cell_issues("CP-3", handoff.replace(before, after, 1))
    assert any(message in issue for issue in issues)


def test_comparables_keep_the_reference_first_and_benchmark_last(handoff):
    lines = handoff.splitlines()
    a = next(
        i for i, line in enumerate(lines) if line.startswith("| Synthetic term loan | Issuer |")
    )
    b = next(i for i, line in enumerate(lines) if line.startswith("| EUR Loan Index | Benchmark |"))
    lines[a], lines[b] = lines[b], lines[a]
    assert any("Issuer first" in issue for issue in split_cell_issues("CP-3", "\n".join(lines)))


def test_unassessed_tables_carry_one_explicit_gap_row_each(handoff):
    sections = handoff.split("\n### ")
    names = ("Instrument data", "Descriptive peer and benchmark evidence")
    gap = "Not supplied: instrument identity unresolved"
    for at, section in enumerate(sections):
        lines = section.splitlines()
        if lines[0] not in names:
            continue
        columns = lines[2].strip("| ").split(" | ")
        instrument = lines[0] == names[0]
        row = {
            "Instrument": "No instrument assessed",
            "Comparator": "No comparable assessed",
            "Period": "2025-04-30",
            "Basis": "Identity review in T3.6",
            "Source": "Identity review in T3.6",
        }
        written = "| " + " | ".join(row.get(column, gap) for column in columns) + " |"
        assert instrument == ("Period" in columns)
        sections[at] = "\n".join([*lines[:4], written, ""])
    unassessed = "\n### ".join(sections)
    assert split_cell_issues("CP-3", unassessed, as_of="2025-04-30") == ()
    quoted = unassessed.replace(gap, "99.25", 1)
    assert any(
        "sole row with reasoned gaps" in issue for issue in split_cell_issues("CP-3", quoted)
    )
