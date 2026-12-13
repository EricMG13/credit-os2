"""Literal repair messages for handoffs with gap tables."""

import pytest

from deploy_workflow.prose_checks import (
    figure_issues,
    gap_severity_issues,
    lead_issues,
    lost_values,
    prose_issues,
)

FINDINGS = (
    "## Findings\n\n"
    "### Bottom line\n\n"
    "Lead: Coverage is incomplete\n"
    "Coverage is incomplete.\n\n"
    "### Limitations\n\n"
    "Lead: No additional limitations\n"
    "There are no additional limitations.\n\n"
)
GAP = (
    "| Reference | Gap | Severity | Impact |\n"
    "| --- | --- | --- | --- |\n"
    "| Filing | Missing schedule | Material | Timing is uncertain |\n"
)
SEARCH = (
    "| Evidence search record | Pages or sections checked | Purpose |\n"
    "| --- | --- | --- |\n"
    "| Filing | Notes | Locate the schedule |\n"
)


@pytest.mark.parametrize(
    ("heading", "expected"),
    [
        (
            "## Gaps",
            (
                (
                    "CP-4 `Gaps`: table “Evidence search record | Pages or sections checked | "
                    "Purpose”: this section holds gap tables only. Move this table unchanged under "
                    "a `###` heading in the analytical appendix of `## Findings`, leaving the gap "
                    "table as it is."
                ),
            ),
        ),
        (
            "## Findings\n\n### Gap register",
            (
                (
                    "CP-4 `Gap register`: table “Evidence search record | Pages or sections "
                    "checked | Purpose”: this section holds gap tables only. Move this table "
                    "unchanged under a `###` heading in the analytical appendix of `## Findings`, "
                    "leaving the gap table as it is."
                ),
            ),
        ),
    ],
)
def test_non_gap_table_names_only_that_table(heading, expected):
    assert gap_severity_issues("CP-4", f"{heading}\n\n{GAP}\n{SEARCH}") == expected


def test_relocated_search_table_passes_prose_checks():
    original = f"{FINDINGS}## Gaps\n\n{GAP}\n{SEARCH}"
    moved = original.removesuffix(SEARCH).replace(
        "## Gaps", f"### Analytical appendix — complete canonical registers\n\n{SEARCH}\n## Gaps"
    )

    assert gap_severity_issues("CP-4", moved) == ()
    assert prose_issues(moved) == ()
    assert lead_issues("CP-4", moved) == ()
    assert figure_issues(moved) == ()


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        (
            GAP.replace("| Gap |", "| Gap title |"),
            (
                (
                    "CP-4 `Gaps`: table “Reference | Gap title | Severity | Impact”: write exactly "
                    "one column headed `Severity` and one headed `Gap`. `Gap` is missing."
                ),
            ),
        ),
        (
            GAP.replace("| Impact |", "| Severity |"),
            (
                (
                    "CP-4 `Gaps`: table “Reference | Gap | Severity | Severity”: write exactly one "
                    "column headed `Severity` and one headed `Gap`. `Severity` is repeated."
                ),
            ),
        ),
        (
            GAP.replace("| Gap |", "| Severity |"),
            (
                (
                    "CP-4 `Gaps`: table “Reference | Severity | Severity | Impact”: write exactly "
                    "one column headed `Severity` and one headed `Gap`. `Severity` is repeated "
                    "and `Gap` is missing."
                ),
            ),
        ),
    ],
)
def test_missing_and_repeated_headers_get_one_issue_per_table(table, expected):
    assert gap_severity_issues("CP-4", f"## Gaps\n\n{table}") == expected


def test_two_valid_gap_tables_pass():
    second = GAP.replace("Filing", "Release").replace("Material", "Minor")
    assert gap_severity_issues("CP-4", f"## Gaps\n\n{GAP}\n{second}") == ()


def test_row_issues_name_the_table_when_there_is_more_than_one():
    faulty = "| Gap | Severity |\n| --- | --- |\n| Missing schedule |\n| | Urgent |\n"
    assert gap_severity_issues("CP-4", f"## Gaps\n\n{GAP}\n{faulty}") == (
        "CP-4 `Gaps`: table “Gap | Severity”, row 1: use 2 cells.",
        (
            "CP-4 `Gaps`: table “Gap | Severity”, row 2: Severity must be one of "
            "Critical, Material, Minor, Scope limit."
        ),
        (
            "CP-4 `Gaps`: table “Gap | Severity”, row 2: write a non-empty gap title in the "
            "`Gap` cell."
        ),
    )


def test_single_table_empty_title_names_the_gap_cell():
    faulty = GAP.replace("Missing schedule", "")
    assert gap_severity_issues("CP-4", f"## Gaps\n\n{faulty}") == (
        "CP-4 `Gaps`: row 1: write a non-empty gap title in the `Gap` cell.",
    )


def test_table_name_does_not_excuse_dropping_a_figure_in_a_retry():
    previous = (
        "The gross debt was USD 100 million.\n\n"
        "## Gaps\n\n| FY2025 | USD 100 million |\n| --- | --- |\n| Statement | Total |\n"
    )
    repaired = "The debt was stated.\n\n## Gaps\n\nNone.\n"
    issues = gap_severity_issues("CP-4", previous)
    assert lost_values(previous, repaired, issues) == [
        {
            "value": "USD 100 million",
            "previous_line": 1,
            "context": "The gross debt was USD 100 million.",
        },
    ]
