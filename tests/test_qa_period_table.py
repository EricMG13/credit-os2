"""The CP-1 Period table contract, exercised on a synthetic handoff."""

import pytest
from test_capital_structure_contract import build, issues, values

from deploy_workflow.owners.cpos_launch_tables import coverage_issues

HEADING = "### Period table\n\n"
HEADER = "| Period | Start | End |"
OTHER_TABLE = f"{HEADER}\n| --- | --- | --- |\n| FY2025 | 2024-10-01 | 2025-09-30 |\n\n"
AFTER_PARAGRAPH = "These figures are from the cash flow statement.\n\n"
PREFIX = "CP-1 `### Coverage data`: "
MISSING = f"{PREFIX}write one Period table in `## Findings` headed exactly `{HEADER}`."


def _handoff(period: str = "FY2024") -> str:
    rows = values(shares={})
    return build({period: rows}, facilities=None)


@pytest.mark.parametrize("heading", ["### Periods\n\n", AFTER_PARAGRAPH])
def test_period_header_is_enough(heading):
    assert issues(_handoff().replace(HEADING, heading)) == ()


def test_wrong_latest_period_is_refused_using_the_alternate_heading():
    text = _handoff("FY2023").replace(HEADING, "### Periods\n\n")
    assert issues(text) == (
        PREFIX + "write the capital-structure rows under the Period with the Period table's latest "
        "End date `2024-09-30`, not `FY2023`.",
    )


def test_two_unheaded_period_tables_are_ambiguous():
    text = _handoff().replace(HEADING, AFTER_PARAGRAPH + OTHER_TABLE)
    assert issues(text) == (
        (
            f"{PREFIX}found multiple Period tables in `## Findings` headed `{HEADER}`. "
            "Keep only one Period table."
        ),
    )


def test_preferred_heading_wins_over_another_table():
    assert issues(_handoff().replace(HEADING, OTHER_TABLE + HEADING)) == ()


@pytest.mark.parametrize(
    "replacement",
    [
        "",
        f"### Other\n\n```markdown\n{OTHER_TABLE}```\n\n",
        f"~~~markdown\n## Findings\n\n{OTHER_TABLE}~~~\n\n",
        f"<!--\n{OTHER_TABLE}-->\n\n",
        f"```markdown\n## Note\n```\n\n<!--\n{OTHER_TABLE}-->\n\n",
        f"````\n```markdown\n{OTHER_TABLE}```\n````\n\n",
        OTHER_TABLE.replace("2024-10-01", "unknown"),
        OTHER_TABLE.replace("| --- | --- | --- |\n", ""),
    ],
    ids=[
        "missing",
        "fenced",
        "tilde fence",
        "commented",
        "comment after fenced heading",
        "nested fence",
        "undated start",
        "no separator",
    ],
)
def test_missing_period_table_quotes_the_instruction(replacement):
    text = _handoff()
    start = text.index(HEADING)
    end = text.index("### Coverage data")
    assert issues(text[:start] + replacement + text[end:]) == (MISSING,)


def test_period_table_outside_findings_does_not_count():
    text = _handoff()
    start = text.index(HEADING)
    end = text.index("### Coverage data")
    assert issues(text[:start] + text[end:] + "\n" + OTHER_TABLE) == (MISSING,)


def test_unclosed_comment_after_gaps_preserves_coverage_issues():
    text = _handoff("FY2023") + "\n<!-- scratch\n"
    assert issues(text) == (
        PREFIX + "write the capital-structure rows under the Period with the Period table's latest "
        "End date `2024-09-30`, not `FY2023`.",
    )


def test_header_found_period_must_match_coverage_end_date():
    text = _handoff().replace(HEADING, AFTER_PARAGRAPH)
    text = text.replace(
        "| FY2024 | 2023-10-01 | 2024-09-30 |", "| FY2024 | 2023-10-01 | 2024-09-29 |"
    )
    assert issues(text) == (
        PREFIX + "`FY2024` period end date must equal the Period table's `2024-09-29`.",
    )


def test_undated_row_does_not_supply_the_latest_period():
    text = _handoff("FY2023").replace(HEADING, "### Periods\n\n")
    text = text.replace(
        "| FY2024 | 2023-10-01 | 2024-09-30 |", "| FY2024 | 2023-10-01 | 20240930 |"
    )
    assert issues(text) == ()


def test_old_contract_keeps_its_issues_for_the_same_answer():
    text = _handoff().replace(HEADING, "### Periods\n\n")
    text = text.replace(
        "| FY2024 | 2023-10-01 | 2024-09-30 |", "| FY2024 | 2023-10-01 | 2024-09-29 |"
    )
    expected = (
        "row 35 (`enterprise value`, `FY2024`): unknown field `enterprise value`.",
        "row 36 (`enterprise value basis`, `FY2024`): unknown field `enterprise value basis`.",
        "row 37 (`enterprise value date`, `FY2024`): unknown field `enterprise value date`.",
        "row 38 (`equity value`, `FY2024`): unknown field `equity value`.",
        "row 39 (`equity value basis`, `FY2024`): unknown field `equity value basis`.",
    )
    assert coverage_issues("CP-1", text, money="US$m", capital_structure=False) == tuple(
        PREFIX + issue for issue in expected
    )
