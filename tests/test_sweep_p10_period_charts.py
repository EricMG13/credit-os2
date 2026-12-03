"""A Period chart table states plain amounts or gaps, in one unit across its stated rows.

Oracles: AGENTS.md (preserve units and currency) and
docs/rulings/2026-11-16-reporting-currency-from-sources.md (one money unit per money table). A
table failing that is refused as the fixed tables are: no chart, the table named.
"""

import pytest

from deploy_workflow.credit_os import store

HEAD = "| Period | Cash | Undrawn committed facilities | Reporting unit | Basis and limitation |\n"
HEAD += "|---|---|---|---|---|\n"
GAP = "Not supplied: not disclosed"


def _fields(heading: str, rows: list[str]) -> dict:
    text = f"## Findings\n\n### {heading}\n\n{HEAD}" + "\n".join(rows) + "\n"
    return store.reader_fields(store.sections_of(text))


@pytest.mark.parametrize("heading", ["Chart data: liquidity", "Chart data: leverage"])
@pytest.mark.parametrize(
    "rows",
    [
        ["| FY2023 | 100 | 50 | US$m | S. |", "| FY2024 | 120 | 40 | GBPm | S. |"],
        ["| FY2023 | 3.1 | 2.5 | x | S. |", "| FY2024 | 3.0 | 2.4 | US$m | S. |"],
        ["| FY2023 | lots | 50 | US$m | S. |", "| FY2024 | 90 | soon | US$m | S. |"],
        ["| FY2023 | 1,0 | 50 | US$m | S. |", "| FY2024 | 90 | 40 | US$m | S. |"],
    ],
)
def test_mixed_units_or_non_amount_cells_are_refused(heading, rows):
    fields = _fields(heading, rows)
    assert fields["charts"] == []
    assert fields["issue"] == f"{heading} is not in its fixed table"


def test_one_unit_with_a_stated_gap_is_drawn_in_that_unit():
    rows = [f"| FY2023 | 100 | {GAP} | US$m | S. |", "| FY2024 | 120 | 40 | US$m | S. |"]
    fields = _fields("Chart data: liquidity", rows)
    assert fields["issue"] is None
    assert [c["unit"] for c in fields["charts"]] == ["US$m"]


def test_a_gap_row_may_carry_another_unit_than_the_stated_rows():
    rows = [f"| FY2023 | {GAP} | {GAP} | x | S. |", "| FY2024 | 120 | 40 | US$m | S. |"]
    fields = _fields("Chart data: liquidity", rows)
    assert fields["issue"] is None
    assert [c["unit"] for c in fields["charts"]] == ["US$m"]


def test_an_all_gap_period_table_is_drawn_as_before():
    rows = [f"| FY2023 | {GAP} | {GAP} | US$m | S. |"]
    fields = _fields("Chart data: liquidity", rows)
    assert fields["issue"] is None
    assert len(fields["charts"]) == 1
