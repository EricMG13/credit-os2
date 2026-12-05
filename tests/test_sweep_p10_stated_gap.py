"""A stated gap must carry its reason (`Not supplied: <reason>`).

Oracles: docs/rulings/2026-11-11-module-presets-and-changes.md and
docs/rulings/2026-11-13-appendix-and-routing-scope.md. A reasonless gap in a numeric chart cell is
refused: the chart is not drawn and the table is named.
"""

import pytest

from deploy_workflow.credit_os import store

HEADING = "Chart data: revenue and EBITDA"
HEADERS = (
    "| Period | Revenue | EBITDA | Reporting unit | Basis and limitation |\n|---|---|---|---|---|\n"
)


def _fields(revenue_cell: str) -> dict:
    rows = (
        "| FY2023 | 100 | 50 | US$m | Reported. |\n"
        f"| FY2024 | {revenue_cell} | 60 | US$m | Reported. |\n"
    )
    text = f"## Findings\n\n### {HEADING}\n\n{HEADERS}{rows}"
    return store.reader_fields(store.sections_of(text))


@pytest.mark.parametrize("cell", ["Not supplied", "Not supplied:", "Not supplied:   "])
def test_a_gap_without_a_reason_is_refused_in_a_numeric_cell(cell):
    fields = _fields(cell)
    assert fields["charts"] == []
    assert fields["issue"] == f"{HEADING} is not in its fixed table"


def test_a_gap_with_a_reason_is_accepted_in_a_numeric_cell():
    fields = _fields("Not supplied: not disclosed")
    assert fields["issue"] is None
    assert len(fields["charts"]) == 1
