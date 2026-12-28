"""ANALYTICAL-Q-006-r3: the note-reference exemption counts cells, not tokens, and every other
cell is still checked against all unreadable forms."""

import pytest

from deploy_vii.contracts import Span
from deploy_vii.live.tools import ToolError
from deploy_workflow.statement_lines import line_table

NOTES = "Year ended 31 December Notes 2023 2022"
PLAIN = "Year ended 31 December 2023 2022"


def _spans(rows: list[str]) -> dict[int, Span]:
    return {i + 1: Span(locator=f"line:{i + 1}", text=t) for i, t in enumerate(rows)}


@pytest.mark.parametrize(
    ("header", "row"),
    [
        (NOTES, "Operating loss $ ( 50) $ 1,100"),
        (NOTES, "Revenue $ 12,5 $ 1,100"),
        (NOTES, "Loss ( £1,234) 1,100"),
        (NOTES, "Operating loss ( 50) 1,100"),
        (NOTES, "Revenue 5,6 $ ( 50) $ 1,100"),
        (NOTES, "Revenue 5,6 ( £1,234) 1,100"),
        (NOTES, "Revenue 5,6 1,234- 1,100"),
        (NOTES, "Revenue 5,6 12,5 1,100"),
        (NOTES, "Revenue 123,4 1,234 1,100"),
        (PLAIN, "Operating loss ( 50) 1,100"),
        (PLAIN, "Loss ( £1,234) 1,100"),
        (PLAIN, "Loss (£ 1,234) 1,100"),
    ],
)
def test_unreadable_cell_refused(header: str, row: str) -> None:
    with pytest.raises(ToolError, match=r"line:2 of s1"):
        line_table(_spans([header, row]), "line:1-2", "s1")


@pytest.mark.parametrize(
    "row",
    [
        "Revenue 5,6 1,234 1,100",
        "Revenue 12,13 1,234 1,100",
        "Revenue 5 1,234 1,100",
        "Revenue 5,6 $ 1,234 $ 1,100",
        "Gain 5,6 $ (45) $ (46)",
        "Revenue 5,6 (1,234) 1,100",
    ],
)
def test_note_reference_accepted(row: str) -> None:
    table = line_table(_spans([NOTES, row]), "line:1-2", "s1")
    assert [line.line_no for line in table.lines] == [2]
    assert table.omitted == ()


def test_probe_equivalent() -> None:
    rows = [NOTES, "Trade receivables 5,6 1,234 1,100", "Total 1,234 1,100"]
    table = line_table(_spans(rows), "line:1-3", "s1")
    assert [line.line_no for line in table.lines] == [2, 3]
