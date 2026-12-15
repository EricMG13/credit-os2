"""Regression tests for RV book LLM redaction (`deploy_workflow.rv_run_text`)."""

from __future__ import annotations

from pathlib import Path

from deploy_workflow.model import handoff
from tests.test_rv_run_text_answer_key import build, index_cells, loans_cells, page_cells


def test_off_table_sidebar_note_on_blank_row_cannot_bridge_into_loan_screener(
    tmp_path: Path,
) -> None:
    """An off-table sidebar cell on row 15 must not bridge Index Statistics into Loan Screener."""
    cells = {**index_cells(), "T15": "Desk note outside Index Statistics"}
    page = handoff._workbook_pages(build(tmp_path, cells=(loans_cells(), cells)))[1]
    shown = page_cells(page)
    assert "T15" not in shown
    assert "Loan Screener" not in page
    assert "Peer 3Y DM" not in page
    assert "RV Signal" not in page
    assert "Not shown here: every row below row 14 (below the Index Statistics table)." in page
