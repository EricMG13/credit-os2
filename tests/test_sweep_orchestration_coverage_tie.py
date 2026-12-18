"""CP-1's Coverage data is tied to the same handoff's own Period table and tables (Q-009).

Expected values are read off the handoff's own tables (proof/handoffs/CP-1.md), not produced by
the code under test. The handoff text is edited in memory only."""

from pathlib import Path

import pytest

from deploy_workflow.owners.cpos_launch_tables import coverage_issues

HANDOFF = Path(__file__).resolve().parents[1] / "proof" / "handoffs" / "CP-1.md"
TEXT = HANDOFF.read_text()
BASE_COVERAGE = set(coverage_issues("CP-1", TEXT, money="US$m"))

# (name, before, after, field named in the issue)
CASES = [
    (
        "fiscal year end",
        "| fiscal year end | FY2023 | 2023-09-30 |",
        "| fiscal year end | FY2023 | 2023-12-31 |",
        "fiscal year end",
    ),
    ("revenue", "| revenue | FY2023 | 2100 |", "| revenue | FY2023 | 2000 |", "revenue"),
    (
        "EBITDA reported",
        "| EBITDA reported | FY2023 | 400 |",
        "| EBITDA reported | FY2023 | 401 |",
        "EBITDA reported",
    ),
    ("cash", "| cash | FY2023 | 300 |", "| cash | FY2023 | 30 |", "cash"),
    ("net debt", "| net debt | FY2023 | 1200 |", "| net debt | FY2023 | 1100 |", "net debt"),
    (
        "total debt",
        "| total debt | FY2023 | 1500 |",
        "| total debt | FY2023 | 1400 |",
        "total debt",
    ),
    ("FCF", "| FCF | FY2023 | 170 |", "| FCF | FY2023 | 171 |", "FCF"),
]


def test_unmodified_handoff_gains_no_issue() -> None:
    assert set(coverage_issues("CP-1", TEXT, money="US$m")) == BASE_COVERAGE


@pytest.mark.parametrize(("name", "before", "after", "field"), CASES, ids=[c[0] for c in CASES])
def test_contradicting_coverage_value_is_refused(
    name: str, before: str, after: str, field: str
) -> None:
    assert before in TEXT
    edited = TEXT.replace(before, after, 1)
    new_cov = [i for i in coverage_issues("CP-1", edited, money="US$m") if i not in BASE_COVERAGE]
    assert any(field in i and "FY2023" in i for i in new_cov), (name, new_cov)


def test_gap_in_a_tied_field_stays_allowed() -> None:
    edited = TEXT.replace(
        "| cash | FY2023 | 300 |", "| cash | FY2023 | Not supplied: not stated |", 1
    ).replace(
        "| fiscal year end | FY2023 | 2023-09-30 |",
        "| fiscal year end | FY2023 | Not supplied: not stated |",
        1,
    )
    new = [i for i in coverage_issues("CP-1", edited, money="US$m") if i not in BASE_COVERAGE]
    assert not [i for i in new if "tie" in i or "must equal" in i], new


def test_ratio_and_sign_are_not_tied() -> None:
    for before, after in [
        ("| gross leverage | FY2023 | 3.75 |", "| gross leverage | FY2023 | 3.76 |"),
        ("| capex | FY2023 | 80 |", "| capex | FY2023 | -80 |"),
    ]:
        edited = TEXT.replace(before, after, 1)
        new = [i for i in coverage_issues("CP-1", edited, money="US$m") if i not in BASE_COVERAGE]
        assert not [i for i in new if "must equal" in i], new
