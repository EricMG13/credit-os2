"""ANALYTICAL-Q-006: `line_table` refuses value forms the extractor silently omits."""

import pytest

from deploy_vii.contracts import Span
from deploy_vii.live.tools import ToolError
from deploy_workflow.statement_lines import line_table

HEADER = "Year ended 31 December 2023 2022"


def _spans(rows: list[str], start: int = 1) -> dict[int, Span]:
    return {start + i: Span(locator=f"line:{start + i}", text=t) for i, t in enumerate(rows)}


@pytest.mark.parametrize(
    "row",
    [
        "Operating loss (£1,234) (£567)",
        "Operating loss ($1,234) ($567)",
        "Gain (€5) (€6)",
        "Dividends ( 50) ( 60)",
        "Interest 1,234- 1,100-",
        "Tax 1.234,5 2.000,0",
    ],
)
def test_unreadable_form_refused_naming_line(row: str) -> None:
    spans = _spans([HEADER, "Revenue 1,234 1,100", row, "Total 1,234 1,100"])
    with pytest.raises(ToolError, match=r"line:3 of s1"):
        line_table(spans, "line:1-4", "s1")


@pytest.mark.parametrize(
    "row",
    [
        "Revenue 1,234 1,100",
        "Net loss (1,234) (567)",
        "Gain $ (45) $ (46)",
        "Finance cost £(10) £(20)",
        "Revenue (1) 1,234 1,100",
        "Revenue (note 3) 1,234 1,100",
    ],
)
def test_ordinary_rows_still_extracted(row: str) -> None:
    table = line_table(_spans([HEADER, row]), "line:1-2", "s1")
    assert [line.line_no for line in table.lines] == [2]


def test_edgar_split_parenthesis_still_refused() -> None:
    with pytest.raises(ToolError, match=r"line:2 of s1"):
        line_table(_spans([HEADER, "Net debt (1,234 ) (567 )"]), "line:1-2", "s1")


def test_omitted_line_numbers_rebased() -> None:
    # A percent row is a candidate the extractor omits (and is not a refused form); the range
    # starts at line 10, so the row at the 3rd position of the range is line 12.
    rows = [HEADER, "Revenue 1,234 1,100", "Margin 12.5% 11.0%", "Total 1,234 1,100"]
    table = line_table(_spans(rows, start=10), "line:10-13", "s1")
    assert [line.line_no for line in table.lines] == [11, 13]
    assert all(10 <= o.line_no <= 13 for o in table.omitted)
    assert [o.line_no for o in table.omitted] == [12]
