"""Frozen row, label, and refusal examples for the withheld RV book tool."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

import pytest
from rv_book_workbook import V4_LOANS_HEADERS, v4_book

from deploy_workflow import rv_book
from deploy_workflow.iq import rv_tools, signal_tools

NOW = datetime(2026, 3, 2, 12, tzinfo=UTC)


def _book(tmp_path: Path) -> Path:
    # One Loans row in the two-sheet layout expected by the real reader.
    columns = {
        "Company",
        "Borrower Name",
        "Bloomberg ID",
        "FIGI",
        "Ranking",
        "Moody's Rating",
        "S&P Rating",
        "Currency",
        "Bid",
        "Maturity",
        "Loan Name",
        "Sponsor",
        "Peer 3Y DM",
        "Peer Basis",
        "DM vs Peer (bp)",
        "RV Signal",
    }
    return v4_book(
        tmp_path / "book.xlsx",
        count=1,
        drop=tuple(name for name in V4_LOANS_HEADERS if name not in columns),
        edits={
            1: {
                "Company": "Example P",
                "Borrower Name": "Example P Holdco",
                "Loan Name": "Example P TL B",
                "Sponsor": "Example Q",
                "Currency": "EUR",
                "S&P Rating": "B",
                "Peer 3Y DM": 410,
                "Peer Basis": "Sector",
                "DM vs Peer (bp)": 15,
                "RV Signal": "Cheap",
            }
        },
    )


def test_rv_rows_are_private_and_leave_out_the_desk_columns(tmp_path: Path) -> None:
    path = _book(tmp_path)
    (row,) = rv_book.read_rv_book(path, read_at=NOW).tab("Loans").rows
    assert str(row.values["Peer 3Y DM"].value) == "410"
    assert row.values["Peer Basis"].value == "Sector"
    assert str(row.values["DM vs Peer"].value) == "15"
    assert row.values["RV Signal"].value == "Cheap"

    result = rv_tools.handle_rows(path, {"tab": "Loans"}, now=NOW)
    assert (result.label, result.sources, result.origin) == ("private", (), "host")
    assert result.text.splitlines() == [
        (
            '{"line":6,"tab":"Loans","values":{"Bid":"98.25","Bloomberg":"BL99001",'
            '"Borrower Name":"Example P Holdco","Company":"Example P","Currency":"EUR",'
            '"FIGI":"BBG0SYNTH001","Loan Name":"Example P TL B","Maturity":"2031-11-15",'
            '"Ranking":"1L Gtd Sr. Secd","Rating":"B2 / B","Sponsor":"Example Q"}}'
        ),
        "rows 1 of 1",
    ]
    excluded_fields = ("Peer 3Y DM", "Peer Basis", "DM vs Peer", "RV Signal")
    for excluded in (*excluded_fields, "410", "Sector", "Cheap"):
        assert excluded not in result.text


@pytest.mark.parametrize(
    ("arguments", "code"), [({}, "bad_ask"), ({"tab": "Loans"}, "rv_unavailable")]
)
def test_rv_refusals_use_the_signal_tool_exception(
    tmp_path: Path, arguments: object, code: str
) -> None:
    with pytest.raises(signal_tools.ToolRefused) as refused:
        rv_tools.handle_rows(tmp_path / "missing.xlsx", arguments, now=NOW)
    assert refused.value.code == code


def test_rv_arguments_read_time_and_refusals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    path = _book(tmp_path)
    real_read = rv_book.read_rv_book
    calls: list[datetime] = []

    def read(book: str | Path, *, read_at: datetime) -> rv_book.RvBookRead:
        calls.append(read_at)
        return real_read(book, read_at=read_at)

    monkeypatch.setattr(rv_book, "read_rv_book", read)
    for arguments in (None, {}, {"tab": "Loans", "extra": 0}, {"tab": "\ud800"}):
        with pytest.raises(rv_tools.ToolRefused, match="^bad_ask$"):
            rv_tools.handle_rows(path, arguments, now=NOW)
    with pytest.raises(ValueError):
        rv_tools.handle_rows(path, {"tab": "Loans"}, now=NOW.replace(tzinfo=None))
    assert calls == []
    assert rv_tools.handle_rows(path, {"tab": "Loans"}, now=NOW).text.endswith("rows 1 of 1")
    assert calls == [NOW]
    with pytest.raises(rv_tools.ToolRefused, match="^bad_ask$") as unknown:
        rv_tools.handle_rows(path, {"tab": "Example Q"}, now=NOW)
    assert unknown.value.__context__ is None

    invalid = tmp_path / "invalid.xlsx"
    invalid.write_bytes(b"Example Q is not a workbook")
    with caplog.at_level(logging.ERROR), pytest.raises(rv_tools.ToolRefused) as failure:
        rv_tools.handle_rows(invalid, {"tab": "Loans"}, now=NOW)
    assert (str(failure.value), failure.value.args) == ("rv_unavailable", ("rv_unavailable",))
    assert failure.value.__cause__ is None and failure.value.__context__ is None
    assert str(invalid) not in caplog.text and "Example Q" not in caplog.text
