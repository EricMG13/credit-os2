"""What a refused upload workbook says and logs (S4 T9, after the T8 workbook budget).

Each probe patches the cell cap down so a tiny workbook crosses it; no OS limit is approached.
"""

from __future__ import annotations

import logging
import lzma  # noqa: F401 - the corrupt-member probe names the error it expects
import zipfile
from datetime import UTC, date, datetime
from hashlib import sha256
from io import BytesIO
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
        == "portfolio export: the workbook is read as having no sheets: WorkbookRefused"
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
    # The fixed clause, not "Preparation failed (ValueError): ..." (exception text and archive
    # member names stay in the log).
    assert issue.problem == (
        f"prepare cannot read this file as an OOXML workbook: it is over the cell limit ({CELLS})"
    )


def test_portfolio_workbook_hides_the_member_name_of_a_damaged_workbook(
    caplog: pytest.LogCaptureFixture,
):
    raw = _without_member(workbook(row_of(1)), "xl/worksheets/sheet1.xml")
    with caplog.at_level(logging.WARNING, logger=portfolio_workbook.__name__):
        found = portfolio_workbook.check(
            {"fund.xlsx": raw}, pathway="custom", declared=True, run_date=date(2026, 12, 2)
        )
    [issue] = found.workbooks[0].report.issues
    assert issue.problem == (
        "prepare cannot read this file as an OOXML workbook: it is not a readable .xlsx file"
    )
    assert "sheet1.xml" not in issue.problem
    assert "sheet1.xml" in caplog.text  # the detail is kept in the log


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


def _rewrite(raw: bytes, member: str, change: object) -> bytes:
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(raw)) as source, zipfile.ZipFile(out, "w") as target:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename == member:
                data = change(data)  # type: ignore[operator]
            target.writestr(info.filename, data)
    return out.getvalue()


def _without_member(raw: bytes, member: str) -> bytes:
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(raw)) as source, zipfile.ZipFile(out, "w") as target:
        for info in source.infolist():
            if info.filename != member:
                target.writestr(info.filename, source.read(info.filename))
    return out.getvalue()


def _corrupt_lzma_workbook() -> bytes:
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_LZMA) as target:
        target.writestr("xl/workbook.xml", "<workbook>" + "<a/>" * 500 + "</workbook>")
    raw = bytearray(out.getvalue())
    start = raw.find(b"xl/workbook.xml") + len(b"xl/workbook.xml") + 4 + 5 + 8
    for offset in range(start, start + 16):
        raw[offset] ^= 0xFF
    return bytes(raw)


def test_a_corrupt_lzma_member_is_read_as_no_sheets_with_one_warning(
    caplog: pytest.LogCaptureFixture,
):
    raw = _corrupt_lzma_workbook()
    with caplog.at_level(logging.WARNING, logger="deploy_vii.inputs.portfolio_export"):
        assert portfolio_export.workbook_sheets(raw) == ()
    [record] = caplog.records
    assert record.getMessage().endswith(": LZMAError")


def test_credit_snapshot_skips_a_pinned_workbook_with_a_corrupt_lzma_member(tmp_path: Path):
    raw = _corrupt_lzma_workbook()
    digest = sha256(raw).hexdigest()
    (tmp_path / "inputs").mkdir()
    (tmp_path / "inputs" / digest).write_bytes(raw)
    assert snap._market_sheets(tmp_path, {"rv.xlsx": {"path": "rv.xlsx", "sha256": digest}}) == ()


def _refusal(monkeypatch: pytest.MonkeyPatch, name: str, value: int, raw: bytes) -> str | None:
    monkeypatch.setattr(preparation, name, value)
    return portfolio_export.workbook_refusal(raw)


def test_each_refusal_has_its_own_clause(monkeypatch: pytest.MonkeyPatch):
    plain = workbook(row_of(3))
    cases = {
        "expanded": (("MAX_EXPANDED_BYTES", 10, plain), "is too large once expanded"),
        "text": (("MAX_TEXT_CHARS", 1, plain), "holds more text than the reader accepts"),
        "strings": (
            ("MAX_CELLS", 2, workbook(row_of(1), shared=["a", "b", "c"])),
            "holds more text than the reader accepts",
        ),
        "structure": (("MAX_ELEMENTS", 1, plain), "is too complex to read"),
        "members": (("MAX_MEMBERS", 1, plain), "is too complex to read"),
        "columns": (
            ("MAX_COLUMNS", 0, workbook(row_of(1), head="<cols><col min='1' max='1'/></cols>")),
            "is too complex to read",
        ),
        "memory": (("MAX_WORK_BYTES", 1000, plain), "is over the size budget"),
    }
    for label, (args, clause) in cases.items():
        with monkeypatch.context() as patch:
            assert _refusal(patch, *args) == clause, label


def test_a_declared_other_encoding_is_not_called_invalid_utf8():
    raw = _rewrite(
        workbook(row_of(1)),
        "xl/workbook.xml",
        lambda data: b'<?xml version="1.0" encoding="ISO-8859-1"?>' + data,
    )
    assert portfolio_export.workbook_refusal(raw) == "declares a text encoding other than UTF-8"


def test_bytes_that_are_not_utf8_say_a_part_cannot_be_parsed():
    raw = _rewrite(
        workbook(row_of(1)),
        "xl/worksheets/sheet1.xml",
        lambda data: data.replace(b">x<", b">\xff<"),
    )
    assert portfolio_export.workbook_refusal(raw) == "has a part that cannot be parsed"
