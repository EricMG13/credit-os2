"""C1/C4: the launcher's chart-table reader and parser parity agree with the issuer library."""

from deploy_workflow.credit_os.handoff_fields import reader_fields, reader_problems
from deploy_workflow.credit_os.source import parse_source
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos_launch_tables import _stated_rows, parser_parity_issues

HEAD = "### Chart data: revenue and EBITDA"
HEADER = "| Period | Revenue | EBITDA | Reporting unit | Basis and limitation |"


def _chart(*rows: str) -> str:
    return "\n".join([HEAD, "", HEADER, "| --- | --- | --- | --- | --- |", *rows])


def _revenue_issues(text: str) -> tuple[str, ...]:
    table = cpos_launch.OWNER_TABLES["CP-1"][0]
    assert table.heading == HEAD.removeprefix("### ")
    return cpos_launch.chart_issues(text, table, money="US$m")


def test_an_escaped_pipe_stays_inside_its_cell():
    row = "| FY2025 | 1,200 | 300 | US$m | Adjusted \\| reported basis |"
    assert _stated_rows(_chart(row), HEAD)[-1][4] == "Adjusted | reported basis"
    assert not any("5 cells" in i for i in _revenue_issues(_chart(row)))


def test_an_edge_pipe_row_keeps_its_empty_cell_like_the_library():
    leading = _stated_rows(_chart("|| a |"), HEAD)[-1]
    trailing = _stated_rows(_chart("| a ||"), HEAD)[-1]
    assert leading == ["", "a"]
    assert trailing == ["a", ""]


def test_the_parity_check_accepts_a_byte_order_mark():
    assert parser_parity_issues("﻿# CP-1\n\n## Findings\n\nText.\n", [], []) == []


BAD_HEADING = (
    "# CP-1\n\n## Findings\n\n### Chart data: leverage; covenant headroom\n\n"
    "| A | B |\n| - | - |\n| 1 | 2 |\n"
)


def _bad_heading_sections() -> list[dict]:
    text = BAD_HEADING
    return parse_source(text)


def test_a_heading_with_a_semicolon_is_one_problem():
    assert reader_problems(_bad_heading_sections()) == [
        "Chart data: leverage; covenant headroom is not in its fixed table"
    ]


def test_parity_is_quiet_when_the_launcher_already_covers_that_heading():
    text = BAD_HEADING
    covered = ["`### Chart data: leverage; covenant headroom` is wrong"]
    assert parser_parity_issues(text, [], covered) == []
    assert parser_parity_issues(text, [], []) == [
        "Chart data: leverage; covenant headroom is not in its fixed table"
    ]


def test_reader_fields_issue_string_joins_every_problem():
    sections = [
        {"heading": "Reader summary", "level": 3, "blocks": []},
        {"heading": "Chart data: a", "level": 3, "blocks": []},
    ]
    assert reader_fields(sections)["issue"] == (
        "Reader summary is not in its two tables; Chart data: a is not in its fixed table"
    )
    assert reader_problems(sections) == [
        "Reader summary is not in its two tables",
        "Chart data: a is not in its fixed table",
    ]
