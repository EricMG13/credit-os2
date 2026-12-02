"""What a refused upload workbook says and logs (S4 T9, after the T8 workbook budget).

Each probe patches the cell cap down so a tiny workbook crosses it; no OS limit is approached.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path

import pytest
from test_preparation_caps import row_of, workbook

from deploy_vii import preparation
from deploy_vii.inputs import portfolio_export
from deploy_workflow import credit_snapshot as snap
from deploy_workflow import portfolio_workbook
from deploy_workflow import reference_portfolios as rp

AT = datetime(2026, 12, 2, tzinfo=UTC)
CELLS = "3 cells counted, limit 2"


@pytest.fixture
def over_cap(monkeypatch: pytest.MonkeyPatch) -> bytes:
    monkeypatch.setattr(preparation, "MAX_CELLS", 2)
    return workbook(row_of(3))


def test_workbook_sheets_logs_one_warning_naming_the_error_class(
    over_cap: bytes, caplog: pytest.LogCaptureFixture
):
    with caplog.at_level(logging.WARNING, logger="deploy_vii.inputs.portfolio_export"):
        assert portfolio_export.workbook_sheets(over_cap) == ()  # the documented outcome: no sheets
    [record] = caplog.records
    assert record.levelno == logging.WARNING
    assert (
        record.getMessage()
        == "portfolio export: the workbook is read as having no sheets: ValueError"
    )
    assert record.exc_info is not None  # the traceback goes to the log only


def test_workbook_sheets_lets_an_unforeseen_error_through(monkeypatch: pytest.MonkeyPatch):
    def broken(raw: bytes) -> None:
        raise AttributeError("a bug, not a refused workbook")

    monkeypatch.setattr(portfolio_export, "book", broken)
    with pytest.raises(AttributeError):
        portfolio_export.workbook_sheets(b"PK")


def test_reference_portfolios_says_the_workbook_is_over_the_cell_limit(over_cap: bytes):
    with pytest.raises(rp.PortfolioFileError) as error:
        rp.read_ssga_holdings(over_cap, rp.CLO, file_name="holdings.xlsx", stored_at=AT)
    assert str(error.value) == (
        f"holdings.xlsx cannot be read as an Excel workbook: it is over the cell limit ({CELLS})."
    )


def test_reference_portfolios_says_which_upload_in_a_set_of_files(over_cap: bytes):
    with pytest.raises(rp.PortfolioFileError) as error:
        rp.read_portfolio_files({"holdings.xlsx": over_cap}, name="Analyst", stored_at=AT)
    assert str(error.value) == (
        "No holdings table was found. holdings.xlsx cannot be read as an Excel workbook: "
        f"it is over the cell limit ({CELLS})."
    )


def test_reference_portfolios_names_the_text_that_is_not_utf8_or_windows_1252():
    with pytest.raises(rp.PortfolioFileError) as error:
        rp.read_portfolio_files({"h.csv": b"Name,Weight\n\x81,1\n"}, name="Analyst", stored_at=AT)
    assert str(error.value) == (
        "h.csv cannot be read as a CSV file: its text is neither UTF-8 nor Windows-1252."
    )


def test_portfolio_workbook_says_what_was_refused(over_cap: bytes):
    # Already right at base (prepare's own limitation is passed through): pinned, not changed.
    found = portfolio_workbook.check(
        {"fund.xlsx": over_cap}, pathway="custom", declared=True, run_date=date(2026, 12, 2)
    )
    [issue] = found.workbooks[0].report.issues
    assert issue.file == "fund.xlsx"
    assert issue.problem == (
        "prepare cannot read this file as an OOXML workbook: Preparation failed (ValueError): "
        f"Workbook cell count exceeds extraction limit: {CELLS}"
    )


def test_portfolio_workbook_gives_a_fixed_sentence_when_the_validator_itself_fails(
    monkeypatch: pytest.MonkeyPatch,
):
    def refuses(*_: object, **__: object) -> None:
        raise KeyError("/srv/uploads/fund.xlsx")

    monkeypatch.setattr(portfolio_workbook, "validate_portfolio_bytes", refuses)
    report = portfolio_workbook._validate_workbook("fund.xlsx", b"x", date(2026, 12, 2))
    [issue] = report.issues
    assert issue.problem == (
        "prepare cannot read this file as an OOXML workbook: it is not a readable .xlsx file"
    )


def test_credit_snapshot_carries_the_refusal_of_an_rv_workbook_to_its_logged_skip(over_cap: bytes):
    with pytest.raises(ValueError) as error:
        snap._rv_workbook_tabs(over_cap)
    assert str(error.value) == f"the workbook is over the cell limit ({CELLS})"


def test_credit_snapshot_logs_why_a_pinned_workbook_is_skipped(
    over_cap: bytes, tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    digest = sha256(over_cap).hexdigest()
    (tmp_path / "inputs").mkdir()
    (tmp_path / "inputs" / digest).write_bytes(over_cap)
    with caplog.at_level(logging.WARNING, logger=snap.__name__):
        found = snap._market_sheets(tmp_path, {"rv.xlsx": {"path": "rv.xlsx", "sha256": digest}})
    assert found == ()
    reason = f"the workbook is over the cell limit ({CELLS})"
    assert f"it cannot be read as a sheet: {reason}" in caplog.text
    assert str(tmp_path) not in caplog.text
