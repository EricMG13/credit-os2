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


def test_sidebar_on_header_row_and_blank_row_cannot_widen_table_into_loan_screener(
    tmp_path: Path,
) -> None:
    """A sidebar column separated by a blank gap on row 6 must not widen `last_col`."""
    cells = {**index_cells(), "T6": "Legend", "T15": "Note"}
    page = handoff._workbook_pages(build(tmp_path, cells=(loans_cells(), cells)))[1]
    shown = page_cells(page)
    assert "T15" not in shown
    assert "Loan Screener" not in page
    assert "Peer 3Y DM" not in page
    assert "RV Signal" not in page
    assert "Not shown here: every row below row 14 (below the Index Statistics table)." in page


def test_whitespace_only_cell_on_blank_row_cannot_bridge_into_loan_screener(
    tmp_path: Path,
) -> None:
    """A whitespace-only cell on row 15 must not bridge Index Statistics into Loan Screener."""
    cells = {**index_cells(), "B15": " "}
    page = handoff._workbook_pages(build(tmp_path, cells=(loans_cells(), cells)))[1]
    shown = page_cells(page)
    assert "B15" not in shown
    assert "Loan Screener" not in page
    assert "Peer 3Y DM" not in page
    assert "RV Signal" not in page
    assert "Not shown here: every row below row 14 (below the Index Statistics table)." in page
