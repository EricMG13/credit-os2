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
HEADER_REPAIR_TAIL = (
    "Allowed severities are Critical, Material, Minor, Scope limit. If it is another register, "
    "move it unchanged under `#### Supporting register` within `### Analytical appendix` "
    "of `## Findings`."
)
HEADER_REPAIR = (
    "If this table lists gaps, it needs exactly one `Severity` and one `Gap` column: "
    "rename a header that already means that, or add the missing column and keep the others. "
    + HEADER_REPAIR_TAIL
)
APPENDIX = "### Analytical appendix\n\n#### Supporting register"


@pytest.mark.parametrize(
    ("heading", "expected"),
    [
        (
            "## Gaps",
            (
                (
                    "CP-4 `Gaps`: table “Evidence search record | Pages or sections checked | "
                    f"Purpose”: `Severity` is missing and `Gap` is missing. {HEADER_REPAIR}"
                ),
            ),
        ),
        (
            "## Findings\n\n### Gap register",
            (
                (
                    "CP-4 `Gap register`: table “Evidence search record | Pages or sections checked"
                    f" | Purpose”: `Severity` is missing and `Gap` is missing. {HEADER_REPAIR}"
                ),
            ),
        ),
    ],
)
def test_non_gap_table_names_only_that_table(heading, expected):
    assert gap_severity_issues("CP-4", f"{heading}\n\n{GAP}\n{SEARCH}") == expected


def test_relocated_search_table_passes_prose_checks():
    original = f"{FINDINGS}## Gaps\n\n{GAP}\n{SEARCH}"
    issues = gap_severity_issues("CP-4", original)
    moved = original.removesuffix(SEARCH).replace("## Gaps", f"{APPENDIX}\n\n{SEARCH}\n## Gaps")

    assert gap_severity_issues("CP-4", moved) == ()
    assert prose_issues(moved) == ()
    assert lead_issues("CP-4", moved) == ()
    assert figure_issues(moved) == ()
    assert lost_values(original, moved, issues) == []


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        (
            GAP.replace("| Gap |", "| Gap title |"),
            (
                (
                    "CP-4 `Gaps`: table “Reference | Gap title | Severity | Impact”: "
                    f"`Gap` is missing. {HEADER_REPAIR}"
                ),
            ),
        ),
        (
            GAP.replace("| Impact |", "| Severity |"),
            (
                (
                    "CP-4 `Gaps`: table “Reference | Gap | Severity | Severity”: "
                    "`Severity` is repeated. If this table lists gaps, rename its headers to "
                    f"exactly one `Severity` and one `Gap`. {HEADER_REPAIR_TAIL}"
                ),
            ),
        ),
        (
            GAP.replace("| Gap |", "| Severity |"),
            (
                (
                    "CP-4 `Gaps`: table “Reference | Severity | Severity | Impact”: "
                    f"`Severity` is repeated and `Gap` is missing. {HEADER_REPAIR}"
                ),
            ),
        ),
    ],
)
def test_missing_and_repeated_headers_get_one_issue_per_table(table, expected):
    draft, fixed = f"## Gaps\n\n{table}", f"## Gaps\n\n{GAP}"
    issues = gap_severity_issues("CP-4", draft)
    assert issues == expected
    assert gap_severity_issues("CP-4", fixed) == ()
    assert lost_values(draft, fixed, issues) == []


def test_missing_severity_can_be_added_while_keeping_source():
    draft = "## Gaps\n\n| Gap | Source |\n| --- | --- |\n| Missing schedule | Filing |\n"
    assert gap_severity_issues("CP-4", draft) == (
        f"CP-4 `Gaps`: table “Gap | Source”: `Severity` is missing. {HEADER_REPAIR}",
    )
    fixed = draft.replace("| Gap | Source |", "| Gap | Source | Severity |").replace(
        "| --- | --- |\n| Missing schedule | Filing |",
        "| --- | --- | --- |\n| Missing schedule | Filing | Material |",
    )
    assert gap_severity_issues("CP-4", fixed) == ()


@pytest.mark.parametrize("severity", ["Severity level", "Priority"])
def test_renamed_gap_headers_can_stay_in_gaps(severity):
    table = f"| Gap title | {severity} |\n| --- | --- |\n| Missing schedule | Material |"
    draft = f"## Gaps\n\n{table}"
    issues = gap_severity_issues("CP-4", draft)
    where = f"CP-4 `Gaps`: table “Gap title | {severity}”"
    assert issues == (f"{where}: `Severity` is missing and `Gap` is missing. {HEADER_REPAIR}",)
    fixed = draft.replace(f"| Gap title | {severity} |", "| Gap | Severity |")
    assert gap_severity_issues("CP-4", fixed) == ()
    assert lost_values(draft, fixed, issues) == []


def test_repeated_headers_identify_the_physical_table():
    register = "| Event | Severity |\n| --- | --- |\n| Filing | High |\n"
    draft = f"## Gaps\n\n{GAP}\n{register}\n{register}"
    issues = gap_severity_issues("CP-4", draft)
    assert issues == (
        f"CP-4 `Gaps`: table 2 of 3 “Event | Severity”: `Gap` is missing. {HEADER_REPAIR}",
        f"CP-4 `Gaps`: table 3 of 3 “Event | Severity”: `Gap` is missing. {HEADER_REPAIR}",
    )
    moved = f"{FINDINGS}{APPENDIX}\n\n{register}\n{register}\n## Gaps\n\n{GAP}"
    assert gap_severity_issues("CP-4", moved) == ()
    assert lost_values(draft, moved, issues) == []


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
    header = 'FY2025 | Evidence for "USD 100 million"'
    previous = (
        "The gross debt was USD 100 million.\n\n"
        f"## Gaps\n\n| {header} |\n| --- | --- |\n| Statement | Total |\n"
    )
    repaired = "The debt was stated.\n\n## Gaps\n\nNone.\n"
    issues = gap_severity_issues("CP-4", previous)
    where = "CP-4 `Gaps`: table “FY2025 | Evidence for “USD 100 million””"
    assert issues == (f"{where}: `Severity` is missing and `Gap` is missing. {HEADER_REPAIR}",)
    assert lost_values(previous, repaired, issues) == [
        {
            "value": "USD 100 million",
            "previous_line": 1,
            "context": "The gross debt was USD 100 million.",
        },
    ]
