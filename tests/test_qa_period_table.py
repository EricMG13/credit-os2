"""The CP-1 Period table contract, exercised on a synthetic handoff."""

import pytest
from test_capital_structure_contract import build, issues, values

from deploy_workflow.owners.cpos_launch_tables import coverage_issues

HEADING = "### Period table\n\n"
HEADER = "| Period | Start | End |"
PADDED_HEADER = "| Period | Start      | End        |"
OTHER_TABLE = f"{HEADER}\n| --- | --- | --- |\n| FY2025 | 2024-10-01 | 2025-09-30 |\n\n"
AFTER_PARAGRAPH = "These figures are from the cash flow statement.\n\n"
PREFIX = "CP-1 `### Coverage data`: "
MISSING = f"{PREFIX}write one Period table in `## Findings` headed exactly `{HEADER}`."

UNDATED = f"{PREFIX}write the End dates in the Period table as `YYYY-MM-DD`."


def _handoff(period: str = "FY2024") -> str:
    rows = values(shares={})
    return build({period: rows}, facilities=None)


@pytest.mark.parametrize("heading", ["### Periods\n\n", AFTER_PARAGRAPH])
def test_period_header_is_enough(heading):
    assert issues(_handoff().replace(HEADING, heading)) == ()


@pytest.mark.parametrize("header", ["|Period|Start|End|", PADDED_HEADER], ids=["compact", "padded"])
def test_header_search_compares_cells(header):
    text = _handoff().replace(HEADING, "### Periods\n\n").replace(HEADER, header, 1)
    assert issues(text) == ()


def test_wrong_latest_period_is_refused_using_the_alternate_heading():
    text = _handoff("FY2023").replace(HEADING, "### Periods\n\n")
    assert issues(text) == (
        PREFIX + "write the capital-structure rows under the Period with the Period table's latest "
        "End date `2024-09-30`, not `FY2023`.",
    )


@pytest.mark.parametrize("second_header", [HEADER, PADDED_HEADER], ids=["standard", "padded"])
def test_two_unheaded_period_tables_are_ambiguous(second_header):
    before, after = _handoff().split(HEADING, 1)
    text = before + AFTER_PARAGRAPH + OTHER_TABLE + after.replace(HEADER, second_header, 1)
    assert issues(text) == (
        (
            f"{PREFIX}found multiple Period tables in `## Findings` headed `{HEADER}`. "
            "Keep only one Period table."
        ),
    )


def test_bare_separator_does_not_make_a_second_period_table():
    text = _handoff().replace(HEADING, f"{AFTER_PARAGRAPH}{HEADER}\n---\n\n")
    assert issues(text) == ()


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
        OTHER_TABLE.replace("| --- | --- | --- |\n", ""),
    ],
    ids=[
        "missing",
        "fenced",
        "tilde fence",
        "commented",
        "comment after fenced heading",
        "nested fence",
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


@pytest.mark.parametrize("heading", [HEADING, "### Periods\n\n"], ids=["named", "header search"])
def test_unclosed_comment_after_gaps_preserves_coverage_issues(heading):
    text = _handoff("FY2023").replace(HEADING, heading)
    text = text.replace("## Next module", "<!-- scratch\n\n## Next module", 1)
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


def test_non_iso_start_does_not_hide_the_latest_end_date():
    text = _handoff("FY2023").replace(HEADING, "### Periods\n\n")
    text = text.replace(
        "| FY2024 | 2023-10-01 | 2024-09-30 |", "| FY2024 | Oct 2023 | 2024-09-30 |"
    )
    assert issues(text) == (
        PREFIX + "write the capital-structure rows under the Period with the Period table's latest "
        "End date `2024-09-30`, not `FY2023`.",
    )


def test_undated_row_does_not_supply_the_latest_period():
    text = _handoff("FY2023").replace(HEADING, "### Periods\n\n")
    text = text.replace(
        "| FY2024 | 2023-10-01 | 2024-09-30 |", "| FY2024 | 2023-10-01 | 20240930 |"
    )
    assert issues(text) == ()


@pytest.mark.parametrize("heading", [HEADING, "### Periods\n\n"], ids=["named", "header search"])
def test_table_without_iso_end_dates_names_the_date_format(heading):
    text = _handoff().replace(HEADING, heading)
    for year in ("2023", "2024"):
        text = text.replace(f"-10-01 | {year}-09-30 |", f"-10-01 | 30 Sep {year} |")
    assert issues(text) == (UNDATED,)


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
