"""Attach-time lock and deterministic calculation coverage for P2-12."""

from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal, localcontext
from io import BytesIO
from sqlite3 import Connection
from zipfile import ZIP_BZIP2, ZipFile

import pytest

from deploy_vii import preparation
from deploy_workflow.iq import chat, file_classifier, files
from deploy_workflow.iq.calc_table import calculate_table
from deploy_workflow.iq.file_classifier import classify_bytes
from react_frontend import iq_chat
from tests.test_ae5_classifier_outbound_matrix_answer_key import (
    NOTE,
    _note_session,
    _row,
    _scanned_pdf,
    _scans,
    _xlsx,
)
from tests.test_ae5_classifier_outbound_matrix_answer_key import deps as _ae5_deps
from tests.test_iq_tools import _attach
from tests.test_pdf_fast_detect import _make_pdf, _text_stream

deps = _ae5_deps


def _docx(
    *, header: bool = False, upper: bool = False, extra: tuple[str, str] | tuple[()] = ()
) -> bytes:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    paragraph = "<w:p><w:r><w:t>Private side</w:t></w:r></w:p>"
    body = "" if header else paragraph
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr(
            "word/DOCUMENT.XML" if upper else "word/document.xml",
            f"<w:document {ns}><w:body>{body}</w:body></w:document>",
        )
        if header:
            header_path = "word/HEADER1.XML" if upper else "word/header1.xml"
            archive.writestr(header_path, f"<w:hdr {ns}>{paragraph}</w:hdr>")
        if extra:
            archive.writestr(*extra)
    return output.getvalue()


def _marker(*markers: str) -> file_classifier.ScanResult:
    return "marker_hit", markers


@pytest.mark.parametrize(
    ("name", "raw", "expected"),
    [
        ("memo.txt", b"mNpI and material non-public", _marker("MNPI", "MATERIAL NON-PUBLIC")),
        ("memo.md", b"Restricted - do not distribute", _marker("RESTRICTED - DO NOT DISTRIBUTE")),
        (
            "memo.txt",
            "Restricted – do not distribute".encode(),
            ("marker_hit", ("RESTRICTED – DO NOT DISTRIBUTE",)),
        ),
        ("memo.csv", b"price,period\n100,2026-09-30", ("clean", ())),
        ("memo.docx", _docx(), ("marker_hit", ("PRIVATE SIDE",))),
        ("memo.docx", _docx(header=True), ("marker_hit", ("PRIVATE SIDE",))),
        ("memo.docx", _docx(header=True, upper=True), ("marker_hit", ("PRIVATE SIDE",))),
        ("memo.docx", _docx(header=True, extra=("word/HEADER1.XML", "<x/>")), ("unreadable", ())),
        ("a.docx", _docx(header=True, extra=("word/z.xml", "")), ("marker_hit", ("PRIVATE SIDE",))),
        ("memo.xlsx", _xlsx("Terms", _row(1, "Confidential")), ("marker_hit", ("CONFIDENTIAL",))),
        ("memo.pdf", _make_pdf([_text_stream("2026"), b""]), ("partial_ocr", ())),
        ("memo.pdf", _make_pdf([b"", _text_stream("MNPI")]), ("marker_hit", ("MNPI",))),
        ("memo.pdf", b"invalid document", ("unreadable", ())),
        ("memo.xlsx", b"invalid document", ("unreadable", ())),
        ("memo.docx", b"invalid document", ("unreadable", ())),
        ("memo.txt", b"\xff", ("unreadable", ())),
    ],
)
def test_classifies_supported_formats(name: str, raw: bytes, expected: object) -> None:
    assert classify_bytes(name, raw) == expected


def test_docx_watermark_comment_and_hidden_text_are_scanned() -> None:
    raw = BytesIO()
    word = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    mc = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    with ZipFile(raw, "w") as archive:
        archive.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{word}" xmlns:mc="{mc}"><w:body><w:p>'
            "<w:del><w:r><w:delText>MNPI</w:delText></w:r></w:del>"
            "<w:moveFrom><w:r><w:delText>Material non-public</w:delText></w:r></w:moveFrom>"
            "<mc:AlternateContent><mc:Choice/><mc:Fallback>"
            "<w:r><w:t>Restricted — do not distribute</w:t></w:r>"
            "</mc:Fallback></mc:AlternateContent></w:p></w:body></w:document>",
        )
        archive.writestr(
            "word/header1.xml",
            '<v:textpath xmlns:v="urn:schemas-microsoft-com:vml" string="CONFIDENTIAL"/>',
        )
        archive.writestr(
            "word/comments.xml",
            f'<w:comments xmlns:w="{word}"><w:comment><w:p><w:r><w:t>Private side</w:t>'
            "</w:r></w:p></w:comment></w:comments>",
        )
    assert classify_bytes("memo.docx", raw.getvalue()) == _marker(
        "CONFIDENTIAL",
        "MNPI",
        "MATERIAL NON-PUBLIC",
        "RESTRICTED — DO NOT DISTRIBUTE",
        "PRIVATE SIDE",
    )


@pytest.mark.parametrize("part", ["xl/drawings/drawing1.xml", "xl/DRAWINGS/drawing1.xml"])
@pytest.mark.parametrize("bad_chart", [False, True])
def test_xlsx_header_footer_and_text_box_are_scanned(part: str, bad_chart: bool) -> None:
    raw = BytesIO()
    with ZipFile(BytesIO(_xlsx("Terms", _row(1, "Public")))) as base, ZipFile(raw, "w") as out:
        for name in base.namelist():
            content = base.read(name)
            if name == "xl/worksheets/sheet1.xml":
                content = content.replace(
                    b"</worksheet>",
                    b"<headerFooter><evenFooter>MNPI</evenFooter></headerFooter></worksheet>",
                )
            out.writestr(name, content)
        out.writestr(
            part,
            '<a:p xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            "<a:r><a:t>Confi</a:t></a:r><a:r><a:t>dential</a:t></a:r></a:p>",
        )
        if bad_chart:
            out.writestr("xl/charts/chart1.xml", "<")
    assert classify_bytes("memo.xlsx", raw.getvalue()) == ("marker_hit", ("CONFIDENTIAL", "MNPI"))


def test_xlsx_readers_refuse_bzip2_members() -> None:
    raw = BytesIO()
    with ZipFile(BytesIO(_xlsx("Terms", _row(1, "Public")))) as base, ZipFile(raw, "w") as out:
        for name in base.namelist():
            out.writestr(name, base.read(name))
        out.writestr("xl/drawings/drawing1.xml", "<drawing/>", compress_type=ZIP_BZIP2)
    assert classify_bytes("memo.xlsx", raw.getvalue()) == ("unreadable", ())
    with pytest.raises(ValueError, match="Workbook text is unreadable"):
        files.extract_workbook_text(raw.getvalue())


@pytest.mark.parametrize("limit", ["MAX_MEMBERS", "MAX_EXPANDED_BYTES"])
def test_xlsx_readers_enforce_archive_caps(limit: str, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _xlsx("Terms", _row(1, "Public"))
    monkeypatch.setattr(file_classifier, limit, 1)
    assert classify_bytes("memo.xlsx", raw) == ("unreadable", ())
    with pytest.raises(ValueError, match="Workbook text is unreadable"):
        files.extract_workbook_text(raw)


@pytest.mark.parametrize("error", [OverflowError, ValueError])
@pytest.mark.parametrize("earlier_blank_page", [False, True])
def test_pdf_image_check_errors_are_unreadable(
    error: type[Exception], earlier_blank_page: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failed_image_check(*_args: object) -> int:
        raise error("simulated PDF image error")

    monkeypatch.setattr(preparation, "_largest_image", failed_image_check)
    page_contents = [b""] if earlier_blank_page else []
    page_contents.append(_text_stream("Public"))
    assert classify_bytes("memo.pdf", _make_pdf(page_contents)) == ("unreadable", ())


def _lock_reason(deps: iq_chat.Deps) -> str | None:
    with deps.store.read() as db:
        reason: str | None = db.execute(
            "SELECT web_lock_reason FROM research_notes WHERE idea_id = ?", (NOTE,)
        ).fetchone()[0]
        return reason


def test_replacement_recomputes_the_note_lock_after_scanning_outside_the_write(
    deps: iq_chat.Deps, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, sibling = _note_session(deps, NOTE), _note_session(deps, NOTE)
    real_write = deps.store.write
    writing = False

    @contextmanager
    def write() -> Iterator[Connection]:
        nonlocal writing
        with real_write() as db:
            writing = True
            try:
                yield db
            finally:
                writing = False

    def scan(name: str, raw: bytes) -> file_classifier.ScanResult:
        assert not writing
        return classify_bytes(name, raw)

    monkeypatch.setattr(deps.store, "write", write)
    monkeypatch.setattr(file_classifier, "classify_bytes", scan)
    first = _attach(deps.tools, session, "scan.pdf", _scanned_pdf())
    assert _lock_reason(deps) == "file_scan_partial_ocr"
    _attach(deps.tools, session, "scan.txt", b"Public report", replaces=first.id)
    assert _lock_reason(deps) is None
    second = _attach(deps.tools, sibling, "memo.txt", b"Confidential")
    assert _lock_reason(deps) == "mnpi_marker_hit"
    _attach(deps.tools, sibling, "memo.txt", b"Public terms", replaces=second.id)
    assert _lock_reason(deps) == "mnpi_marker_hit"
    statuses = [scan.scan_status for scan in _scans(deps, NOTE)]
    assert statuses == ["partial_ocr", "clean", "marker_hit", "clean"]


@pytest.mark.parametrize("lock", ["admin_review", "mnpi_marker_hit"])
@pytest.mark.parametrize("replace", [False, True])
def test_clean_file_preserves_note_lock(deps: iq_chat.Deps, lock: str, replace: bool) -> None:
    session = _note_session(deps, NOTE)
    replaces = _attach(deps.tools, session, "scan.pdf", _scanned_pdf()).id if replace else None
    if replaces is not None:
        assert _lock_reason(deps) == "file_scan_partial_ocr"
    with deps.store.write() as db:
        db.execute("UPDATE research_notes SET web_lock_reason = ? WHERE idea_id = ?", (lock, NOTE))
    _attach(deps.tools, session, "memo.txt", b"Public terms", replaces=replaces)
    assert _lock_reason(deps) == lock


def test_failed_attach_rolls_back_the_scan_and_note_lock(
    deps: iq_chat.Deps, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _note_session(deps, NOTE)

    def fail_advance(db: Connection, _session: chat.Session, _size: int) -> int:
        assert db.execute("SELECT scan_status FROM note_file_scans").fetchone()[0] == "marker_hit"
        raise RuntimeError("simulated write failure")

    monkeypatch.setattr(chat, "_advance_turn", fail_advance)
    with pytest.raises(RuntimeError, match="simulated write failure"):
        _attach(deps.tools, session, "memo.txt", b"Confidential")
    assert _scans(deps, NOTE) == []
    assert _lock_reason(deps) is None
    with deps.store.read() as db:
        assert files.files_of(db, session.id) == ()


@pytest.mark.parametrize(
    ("operation", "rows", "expected"),
    [
        ("sum", [["1.1", 2], [3, "4.05"]], "10.15"),
        ("diff", [["-1.5", "0.5"]], "-2"),
        ("spread_per_turn", [["420", "4.2"]], "100"),
        ("pct_change", [[80, 100]], "25"),
        ("weighted_avg", [[100, 1], [200, 3]], "175"),
        ("ltm", [[10], [20], [30], [40]], "100"),
    ],
)
def test_registered_operations(
    operation: str, rows: list[list[Decimal | int | str]], expected: str
) -> None:
    assert calculate_table(operation, rows) == Decimal(expected)


@pytest.mark.parametrize(
    ("operation", "rows"),
    [
        ("sum", []),
        ("sum", [[0] * 51]),
        ("sum", [[0] * 50] * 201),
        ("sum", [[0], [0, 0]]),
        ("median", [["NaN"]]),
        ("median", [["Infinity"]]),
        ("median", [["9" * 39]]),
        ("ratio", [[1, 0]]),
        ("pct_change", [[0, 1]]),
        ("cagr", [[100, 121]]),
        ("weighted_avg", [[1, 0], [2, 0]]),
        ("ltm", [[1], [2], [3]]),
    ],
)
def test_refuses_invalid_inputs(operation: str, rows: list[list[Decimal | int | str]]) -> None:
    with pytest.raises(ValueError):
        calculate_table(operation, rows)


def test_precision_and_operation_budget_are_independent_of_the_caller_context() -> None:
    with localcontext() as caller:
        caller.prec = 2
        assert calculate_table("ratio", [[2, 3]]) == Decimal(
            "0.66666666666666666666666666666666666667"
        )
        assert calculate_table("sum", [[1] * 50] * 200) == Decimal(10_000)
        with pytest.raises(ValueError):
            calculate_table("cagr", [[1, 1]], cagr_exponent="100.00000000000000000001")


def test_even_median_rounds_only_after_averaging() -> None:
    largest = Decimal("9" * 38)
    assert calculate_table("median", [[largest], [largest]]) == largest


@pytest.mark.parametrize("exponent", [-1, 0])
def test_cagr_refuses_zero_ending_value_with_nonpositive_exponent(exponent: int) -> None:
    with pytest.raises(ValueError):
        calculate_table("cagr", [[1, 0]], cagr_exponent=exponent)
