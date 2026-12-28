"""Answer key for `run_secured_leverage`: the Secured lev figure carries its source.
(K5c amendment 2.)

K5c amendment 2 2026-12-02 (source line): a result with a `line` also carries the CP-1 output id and
the handoff sha256 the page builds its evidence link from. The workspace is hand-built; the expected
dicts are literals from the Northbridge CP-1 handoff (gap rows at lines 192 and 210).
"""

from __future__ import annotations

from typing import Any

from deploy_workflow.owners.cpos_launch_tables import COVERAGE_COLUMNS, COVERAGE_HEADING
from react_frontend.library_cards import run_secured_leverage

RUN_KEY = "run-1"
GAP = "Not supplied: debt stack gives cumulative leverage by instrument"
REASON = "debt stack gives cumulative leverage by instrument"
SOURCE = {"output": "cp1", "sha256": "s1"}


def _row(period: str, value: str, line: int) -> dict[str, Any]:
    cells = ["secured leverage", period, value, "x", "Debt stack table"]
    return {"cells": cells, "line": line}


def _workspace(*rows: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    table = {"type": "table", "headers": list(COVERAGE_COLUMNS), "rows": list(rows)}
    sections = [{"heading": COVERAGE_HEADING, "level": 3, "blocks": [table]}]
    workspace = {
        "outputs": {"cp1": {"id": "cp1", "module": "CP-1", "sha256": "s1"}},
        "handoffs": {"s1": sections},
    }
    record = {"modules": {"CP-1": {"default": "cp1", "outputs": ["cp1"]}}}
    return workspace, record


def test_northbridge_gap_carries_line_and_source() -> None:
    workspace, record = _workspace(_row("FY2023", GAP, 192), _row("FY2024", GAP, 210))
    assert run_secured_leverage(workspace, record, RUN_KEY) == {
        "key": "secured_leverage",
        "period": "FY2024",
        "unit": "x",
        "gap": REASON,
        "line": 210,
        "source": SOURCE,
    }


def test_supplied_value_carries_its_line_and_source() -> None:
    workspace, record = _workspace(_row("FY2023", "4.10", 192), _row("FY2024", "3.50", 210))
    assert run_secured_leverage(workspace, record, RUN_KEY) == {
        "key": "secured_leverage",
        "value": "3.50",
        "unit": "x",
        "period": "FY2024",
        "line": 210,
        "prior": {"value": "4.10", "period": "FY2023"},
        "change": "-0.60",
        "source": SOURCE,
    }


def test_gap_without_a_period_carries_no_line_and_no_source() -> None:
    workspace, record = _workspace(_row("FY2024", "3.50", 192), _row("FY2024", "3.40", 210))
    assert run_secured_leverage(workspace, record, RUN_KEY) == {
        "key": "secured_leverage",
        "period": None,
        "unit": "x",
        "gap": "two rows for FY2024",
    }
