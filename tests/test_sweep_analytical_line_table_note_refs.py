"""ANALYTICAL-Q-006-r2: a note-reference cell before the value columns is not a value cell."""

import pytest

from deploy_vii.contracts import Span
from deploy_vii.live.tools import ToolError
from deploy_workflow.statement_lines import line_table

HEADER = "Year ended 31 December Notes 2023 2022"


def _spans(rows: list[str]) -> dict[int, Span]:
    return {i + 1: Span(locator=f"line:{i + 1}", text=t) for i, t in enumerate(rows)}


@pytest.mark.parametrize("note", ["5,6", "12,13"])
def test_note_reference_cell_row_extracted(note: str) -> None:
    rows = [HEADER, f"Trade receivables {note} 1,234 1,100", "Total 1,234 1,100"]
    table = line_table(_spans(rows), "line:1-3", "s1")
    assert [line.line_no for line in table.lines] == [2, 3]


def test_european_decimal_in_value_column_still_refused() -> None:
    rows = [HEADER, "Trade receivables 5,6 1.234,5 1,100"]
    with pytest.raises(ToolError, match=r"line:2 of s1"):
        line_table(_spans(rows), "line:1-2", "s1")
