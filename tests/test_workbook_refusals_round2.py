"""What prepare, `validate-input` and the portfolio check say of a refused workbook (S4 T9, fix
round 2): prepare's own text stays byte-stable, and no exception text or archive member name
reaches the analyst."""

from __future__ import annotations

import logging
import zipfile
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from test_preparation_caps import row_of, workbook
from test_workbook_refusals import CELLS, _without_member, over_cap  # noqa: F401 - fixture

from deploy_vii import preparation
from deploy_vii.inputs.__main__ import main
from deploy_vii.inputs.portfolio import validate_portfolio_bytes
from deploy_workflow import portfolio_workbook
from tools import synthetic_portfolio_workbooks as synth

MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FIXED = "it is not a readable .xlsx file"
RUN = date(2026, 12, 2)


def _prepare(raw: bytes) -> preparation.Source:
    request = preparation.SourceRequest(source_id="s", path="fund.xlsx", media_type=MEDIA)
    return preparation.prepare_source(request, raw)


def _no_sheet2() -> bytes:
    return _without_member(workbook(row_of(1), sheets=2), "xl/worksheets/sheet2.xml")


# --- A: prepare's text is byte-stable ---------------------------------------------------------


def test_prepare_keeps_its_limitation_text_for_a_cell_capped_workbook(over_cap: bytes):  # noqa: F811
    assert _prepare(over_cap).limitation == (
        "Preparation failed (ValueError): Workbook cell count exceeds extraction limit: "
        "3 cells counted, limit 2"
    )


def test_prepare_keeps_its_limitation_text_for_other_errors():
    assert _prepare(_no_sheet2()).limitation == (
        "Preparation failed (KeyError): \"There is no item named 'xl/worksheets/sheet2.xml' "
        'in the archive"'
    )


# --- B: the two validation commands print fixed text ------------------------------------------


def _validate_input(
    kind: str, tmp_path: Path, raw: bytes, capsys: pytest.CaptureFixture[str]
) -> str:
    path = tmp_path / "fund.xlsx"
    path.write_bytes(raw)
    main(["validate-input", kind, str(path)])
    return capsys.readouterr().out


@pytest.mark.parametrize("kind", ["portfolio", "portfolio-export"])
def test_validate_input_prints_no_exception_text_for_a_damaged_workbook(
    kind: str, tmp_path: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
):
    with caplog.at_level(logging.WARNING):
        out = _validate_input(kind, tmp_path, _no_sheet2(), capsys)
    assert FIXED in out
    for leaked in ("sheet2.xml", "KeyError", "There is no item", '"', "Preparation failed"):
        assert leaked not in out, leaked
    assert "sheet2.xml" in caplog.text  # the detail goes to the log


def test_validate_input_portfolio_export_names_a_typed_refusal_by_its_clause(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    over_cap: bytes,  # noqa: F811
):
    out = _validate_input("portfolio-export", tmp_path, over_cap, capsys)
    assert f"it is over the cell limit ({CELLS})" in out
    assert "WorkbookRefused" not in out
    assert "ValueError" not in out


def test_validate_input_portfolio_hides_the_class_of_a_refused_workbook(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    over_cap: bytes,  # noqa: F811
):
    # C-S4-T9 (coordinator): the portfolio problem names the typed reason
    out = _validate_input("portfolio", tmp_path, over_cap, capsys)
    assert "it is over the cell limit (3 cells counted, limit 2)" in out
    assert "ValueError" not in out
    assert "Preparation failed" not in out


# --- C: one read, the exception it caught, the size limit -------------------------------------


def test_check_reports_an_oversize_workbook_as_over_the_size_limit(
    monkeypatch: pytest.MonkeyPatch,
):
    raw = synth.workbook_bytes(synth.clean())
    monkeypatch.setattr(preparation, "MAX_BYTES", len(raw) - 1)
    found = portfolio_workbook.check(
        {"fund.xlsx": raw}, pathway="custom", declared=True, run_date=RUN
    )
    [issue] = found.workbooks[0].report.issues
    assert issue.problem == (
        "prepare cannot read this file as an OOXML workbook: it is over the size limit for a "
        "workbook"
    )


def test_check_leaves_an_oversize_workbook_that_is_not_a_template_alone(
    monkeypatch: pytest.MonkeyPatch,
):
    raw = workbook(row_of(1), sheets=1)
    monkeypatch.setattr(preparation, "MAX_BYTES", len(raw) - 1)
    found = portfolio_workbook.check(
        {"issuer.xlsx": raw}, pathway="portfolio_decision", declared=False, run_date=RUN
    )
    assert found.workbooks == ()
    assert found.failing == ()


def test_prepare_keeps_the_byte_limit_text(monkeypatch: pytest.MonkeyPatch):
    raw = workbook(row_of(1))
    monkeypatch.setattr(preparation, "MAX_BYTES", len(raw) - 1)
    assert _prepare(raw).limitation == (
        "Preparation failed (ValueError): Source exceeds extraction byte limit"
    )
    assert preparation.Refusal.SOURCE_SIZE.value == "source size"


def test_check_does_not_run_the_validator_on_a_workbook_the_reader_refused(
    monkeypatch: pytest.MonkeyPatch,
):
    def never(*_: object, **__: object) -> None:
        raise AssertionError("the validator ran on a file the reader refused")

    monkeypatch.setattr(portfolio_workbook, "validate_portfolio_bytes", never)
    found = portfolio_workbook.check(
        {"fund.xlsx": _no_sheet2()}, pathway="custom", declared=True, run_date=RUN
    )
    [issue] = found.workbooks[0].report.issues
    assert issue.problem.endswith(FIXED)


# --- D: a damaged LZMA or BZIP2 member --------------------------------------------------------


def _damaged_member_workbook(method: int) -> bytes:
    out = BytesIO()
    with zipfile.ZipFile(out, "w", method) as target:
        target.writestr("xl/workbook.xml", "<workbook>" + "<a/>" * 500 + "</workbook>")
    raw = bytearray(out.getvalue())
    start = raw.find(b"xl/workbook.xml") + len(b"xl/workbook.xml") + 4
    for offset in range(start, start + 24):
        raw[offset] ^= 0xFF
    return bytes(raw)


@pytest.mark.parametrize("method", [zipfile.ZIP_LZMA, zipfile.ZIP_BZIP2])
def test_a_damaged_lzma_or_bzip2_member_is_an_unreadable_source_not_a_crash(method: int):
    source = _prepare(_damaged_member_workbook(method))
    assert source.status == "unreadable"
    assert source.limitation is not None
    assert source.limitation.startswith("Preparation failed (")


@pytest.mark.parametrize("method", [zipfile.ZIP_LZMA, zipfile.ZIP_BZIP2])
def test_validate_portfolio_bytes_reports_a_damaged_lzma_or_bzip2_member(method: int):
    found = validate_portfolio_bytes("fund.xlsx", _damaged_member_workbook(method))
    assert not found.ok
    assert found.issues
