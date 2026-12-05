"""rv_quotes refuses a percent-formatted level cell (S10-2-3)."""

import io

from openpyxl import Workbook

from deploy_vii.inputs.rv_quotes import COLUMNS, validate_rv_bytes

ROW = {
    "provider": "Dealer A",
    "as_of": "2026-10-30",
    "issuer": "Example Issuer",
    "facility_id": "TLB-2030",
    "instrument": "Term Loan B due 2030",
    "quote_kind": "observed",
    "price": "",
    "currency": "USD",
}


def workbook(yield_cell: object, code: str | None = None) -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "rv_quotes"
    sheet.append(list(COLUMNS))
    sheet.append([yield_cell if name == "yield_pct" else ROW.get(name) for name in COLUMNS])
    for cell in sheet[2]:
        if isinstance(cell.value, str):
            cell.number_format = "@"
    if code is not None:
        sheet.cell(2, COLUMNS.index("yield_pct") + 1).number_format = code
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_plain_number_is_accepted() -> None:
    assert validate_rv_bytes("quotes.xlsx", workbook(8.5)).ok


def test_typed_percent_text_is_refused() -> None:
    assert not validate_rv_bytes("quotes.xlsx", workbook("8.5%")).ok


def test_percent_formatted_cell_is_refused() -> None:
    result = validate_rv_bytes("quotes.xlsx", workbook(0.085, "0.00%"))
    assert not result.ok
    assert [i.cell for i in result.issues] == ["H2"]
    assert "percentage" in result.issues[0].problem


def test_validate_input_rv_prints_a_fixed_sentence_for_a_workbook_prepare_cannot_read(
    tmp_path, capsys, caplog
):
    import logging
    import zipfile

    source = io.BytesIO(workbook("4.5"))
    damaged = io.BytesIO()
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(damaged, "w") as zout:
        for item in zin.infolist():
            if item.filename != "xl/worksheets/sheet1.xml":
                zout.writestr(item, zin.read(item.filename))
    path = tmp_path / "rv.xlsx"
    path.write_bytes(damaged.getvalue())
    from deploy_vii.inputs.__main__ import main

    with caplog.at_level(logging.WARNING):
        main(["validate-input", "rv", str(path)])
    out = capsys.readouterr().out
    assert "it is not a readable .xlsx file" in out
    for leaked in ("sheet1.xml", "KeyError", "There is no item", "Preparation failed"):
        assert leaked not in out, leaked
    assert "sheet1.xml" in caplog.text


def test_damaged_member_oserror_prints_a_fixed_sentence_and_logs_the_detail(monkeypatch, caplog):
    import logging

    from deploy_vii.inputs import rv_quotes

    def boom(request, raw):
        raise OSError("Invalid data stream")

    monkeypatch.setattr(rv_quotes, "prepare_source", boom)
    with caplog.at_level(logging.WARNING):
        result = validate_rv_bytes("rv.xlsx", b"x")
    problem = result.issues[0].problem
    assert problem.endswith("it is not a readable .xlsx file")
    assert "OSError" not in problem
    assert "Invalid data stream" not in problem
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


# C-S4-T9 (coordinator): the RV problem names the typed reason, never the exception.
PREFIX = "prepare cannot read this file as an OOXML workbook: "
FIXED = PREFIX + "it is not a readable .xlsx file"
LEAKS = (
    "Preparation failed",
    "ValueError",
    "WorkbookRefused",
    "BadZipFile",
    "KeyError",
    "LZMAError",
    "sheet1.xml",
    "xl/workbook.xml",
    "There is no item",
    "Workbook cell count",
)


def _validate_in_process(tmp_path, capsys, raw: bytes) -> str:
    from deploy_vii.inputs.__main__ import main

    path = tmp_path / "rv.xlsx"
    path.write_bytes(raw)
    main(["validate-input", "rv", str(path)])
    return capsys.readouterr().out


def _problem_line(out: str) -> str:
    [line] = [line for line in out.splitlines() if PREFIX in line]
    return line[line.index(PREFIX) :].split(" — fix:")[0]


def _three_cell_workbook() -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "rv_quotes"
    sheet["A1"], sheet["B1"], sheet["C1"] = "a", "b", "c"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_validate_input_rv_names_the_cell_limit(tmp_path, capsys, monkeypatch):
    from deploy_vii import preparation

    monkeypatch.setattr(preparation, "MAX_CELLS", 2)
    out = _validate_in_process(tmp_path, capsys, _three_cell_workbook())
    assert _problem_line(out) == PREFIX + "it is over the cell limit (3 cells counted, limit 2)"
    for leaked in LEAKS:
        assert leaked not in out, leaked


def test_validate_input_rv_names_the_size_limit(tmp_path, capsys, monkeypatch):
    from deploy_vii import preparation
    from deploy_vii.inputs import rv_quotes

    raw = _three_cell_workbook()
    monkeypatch.setattr(preparation, "MAX_BYTES", len(raw) - 1)
    monkeypatch.setattr(rv_quotes, "MAX_BYTES", len(raw) - 1)
    out = _validate_in_process(tmp_path, capsys, raw)
    assert _problem_line(out) == PREFIX + "it is over the size limit for a workbook"
    for leaked in LEAKS:
        assert leaked not in out, leaked


def test_validate_input_rv_member_missing_is_the_fixed_sentence(tmp_path, capsys):
    import zipfile

    damaged = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(workbook("4.5"))) as zin,
        zipfile.ZipFile(damaged, "w") as zout,
    ):
        for item in zin.infolist():
            if item.filename != "xl/worksheets/sheet1.xml":
                zout.writestr(item, zin.read(item.filename))
    out = _validate_in_process(tmp_path, capsys, damaged.getvalue())
    assert _problem_line(out) == FIXED
    for leaked in LEAKS:
        assert leaked not in out, leaked


def test_validate_input_rv_corrupt_lzma_member_is_the_fixed_sentence(tmp_path, capsys):
    import zipfile

    out_zip = io.BytesIO()
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_LZMA) as target:
        target.writestr("xl/workbook.xml", "<workbook>" + "<a/>" * 500 + "</workbook>")
    raw = bytearray(out_zip.getvalue())
    start = raw.find(b"xl/workbook.xml") + len(b"xl/workbook.xml") + 4 + 5 + 8
    for offset in range(start, start + 16):
        raw[offset] ^= 0xFF
    out = _validate_in_process(tmp_path, capsys, bytes(raw))
    assert _problem_line(out) == FIXED
    for leaked in LEAKS:
        assert leaked not in out, leaked
