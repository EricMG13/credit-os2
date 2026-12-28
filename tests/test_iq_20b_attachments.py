"""Offline checks for frozen attachment examples EX-20B-01 through EX-20B-05."""

from __future__ import annotations

import io
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from rv_book_workbook import Formula, _patch, write_sheets
from test_iq_10b_e2e_controls import Wave, complete
from test_pdf_fast_detect import _make_pdf, _text_stream
from test_rv_run_text_answer_key import build

from deploy_vii.contracts import Coverage, Span
from deploy_workflow.iq import chat, files
from deploy_workflow.iq.chat import Cite, Labelled
from deploy_workflow.research import pdf_extract
from deploy_workflow.rv_run_text import omitted_cells
from proof import iq_scripted_runtime as sdk
from react_frontend import iq_tools
from tests.test_iq_tools import _add_account, _attach, _ctx, _make_deps, _session, _tool

pytest_plugins = ["test_iq_10b_e2e_controls"]

DESK_HEADERS = ("Peer 3Y DM", "Peer Basis", "DM vs Peer", "RV Signal")
OMISSION = "Not shown here: desk-only relative-value columns and every column to their right."
WITHHELD = (
    "Not shown here: this workbook extract is withheld because desk headers could not be verified."
)
CACHE_NOTE = (
    "Note: spreadsheet formula cells show stored cached values only; formulas are not recalculated."
)
UNREADABLE_PAGE = "[Page 2: unreadable — no extractable text; not treated as absent]"


def _rv_workbook(tmp_path: Path, *, verified: bool) -> bytes:
    headers = DESK_HEADERS if verified else ("Peer Level", "Group", "Difference", "Indicator")
    loans = {
        **dict(zip(("C5", "D5", "E5", "F5"), headers, strict=True)),
        "B5": "Borrower",
        "B6": "Allowed Loan",
        "C4": "Desk material above the header",
        "C6": 402.61,
        "D6": "Sector+Rtg",
        "E6": 130,
        "F6": "CHEAP",
        "G6": "Helper to the right",
    }
    return build(
        tmp_path,
        titles=("Loans", "Index & Sector RV" if verified else "Summary"),
        cells=(loans, {"B5": "Index Statistics", "B6": "Index", "C6": "Index ID", "B7": "GLOAN"}),
        formulas={"E6": Formula("C5-D5", 130)},
        comments=[("L", "C6", "Desk comment"), ("I", "B7", "Sibling sheet comment on RV Signal")],
    )


@pytest.mark.parametrize("preview", [False, True], ids=["current", "preview"])
@pytest.mark.parametrize("verified", [True, False], ids=["omit-columns", "withhold-workbook"])
def test_rv_attachment_model_reply(
    wave: Wave, tmp_path: Path, preview: bool, verified: bool
) -> None:
    raw = _rv_workbook(tmp_path, verified=verified)
    wave.start("base")
    wave.flags(preview=preview)
    assert wave.call("GET", "/iq/workspace-flags")["workspacePreview"] is preview
    sid = wave.session()
    with wave.deps.store.read() as db:
        session = chat.session(db, sid)
    stored = _attach(wave.deps.tools, session, "market.xlsx", raw)
    question = "Read the attached workbook."
    prompt = f"Use read_attached_file with these selected file IDs: {stored.id}.\n\n{question}"
    call = sdk.Call("book", "read_attached_file", {"file_id": stored.id})
    wave.scripts[prompt] = sdk.Script([sdk.TurnStart("t"), call, sdk.Idle()])
    wave.send(sid, f"/attach market.xlsx\n{question}")
    complete(wave, sid)
    text = wave.clients[0].sessions[0].answered["book"]
    if not verified:
        assert text == WITHHELD
        return
    assert all(value in text for value in ("Allowed Loan", "Index Statistics", "GLOAN", OMISSION))
    assert "Sibling sheet comment" in text
    forbidden = (
        *DESK_HEADERS,
        "402.61",
        "Sector+Rtg",
        "=130",
        "CHEAP",
        "C5-D5",
        "Desk comment",
        "Desk material above the header",
        "Helper to the right",
        CACHE_NOTE,
    )
    assert all(value not in text for value in forbidden)


def test_formula_text_distinguishes_cached_from_missing(tmp_path: Path) -> None:
    path = write_sheets(
        tmp_path / "cash.xlsx", {"Cash": [["USD m"], [20], [30], [40], [120.5], ["=SUM(A2:A4)"]]}
    )
    _patch(path, {1: {"A5": Formula("SUM(A2:A4)", 120.5)}})
    text = files.extract_workbook_text(path.read_bytes())
    assert "120.5" in text and "[cached value unavailable]" in text
    assert text.count(CACHE_NOTE) == 1
    assert "SUM(A2:A4)" not in text


@pytest.fixture
def three_page_pdf() -> bytes:
    return _make_pdf([_text_stream("Leverage 4.2x"), b"", _text_stream("Maturity 2029")])


def test_pdf_attachment_preserves_pages_and_file_citation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, three_page_pdf: bytes
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    actor = _add_account(deps.accounts, "Analyst", "a@example.test")
    session = _session(deps, actor.id)
    stored = _attach(deps, session, "filing.pdf", three_page_pdf)
    result = _tool(deps, "read_attached_file").run(
        {"file_id": stored.id}, _ctx(account_id=actor.id, session_id=session.id)
    )
    assert result == Labelled(
        f"[Page 1]\nLeverage 4.2x\n\n{UNREADABLE_PAGE}\n\n[Page 3]\nMaturity 2029",
        "public",
        (Cite("filing.pdf", None, None, stored.id),),
    )


def test_pdf_page_decode_error_keeps_later_pages(three_page_pdf: bytes) -> None:
    writer = PdfWriter(clone_from=io.BytesIO(three_page_pdf))
    stream = DecodedStreamObject()
    stream.set_data(b"invalid stream")
    stream[NameObject("/Filter")] = NameObject("/UnknownFixtureFilter")
    writer.pages[1][NameObject("/Contents")] = writer._add_object(stream)
    buffer = io.BytesIO()
    writer.write(buffer)
    raw = buffer.getvalue()

    result = pdf_extract.extract_pdf_pages(raw)
    assert isinstance(result, pdf_extract.PdfPagesResult)
    assert [(page.page_number, page.status) for page in result.pages] == [
        (1, "ok"),
        (2, "error"),
        (3, "ok"),
    ]
    assert f"{UNREADABLE_PAGE}\n\n[Page 3]\nMaturity 2029" in files.extract_pdf_text(raw)


def test_pdf_page_and_character_caps_only_truncate_new_opt_in(
    three_page_pdf: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    capped = pdf_extract.extract_pdf_pages(three_page_pdf, max_pages=2)
    assert isinstance(capped, pdf_extract.PdfPagesResult)
    assert capped.page_count == 3 and capped.truncated
    assert [page.page_number for page in capped.pages] == [1, 2]
    legacy = pdf_extract.extract_pdf_text(three_page_pdf, max_pages=2)
    assert isinstance(legacy, pdf_extract.PdfExtractRefused)
    chars = pdf_extract.extract_pdf_pages(three_page_pdf, max_chars=9)
    assert chars == pdf_extract.PdfPagesResult(
        (pdf_extract.PdfPageEntry(1, "Leverage ", "ok"),), 3, True
    )
    monkeypatch.setattr(pdf_extract, "extract_pdf_pages", lambda _raw: capped)
    assert files.extract_pdf_text(three_page_pdf).endswith("PDF extract truncated.")


def test_pdf_refusals_are_not_sent_as_attachment_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.encrypt("fixture-password")
    encrypted = io.BytesIO()
    writer.write(encrypted)
    deps = _make_deps(tmp_path, monkeypatch)
    actor = _add_account(deps.accounts, "Analyst", "a@example.test")
    session = _session(deps, actor.id)
    tool = _tool(deps, "read_attached_file")
    ctx = _ctx(account_id=actor.id, session_id=session.id)
    for name, raw in (
        ("broken.pdf", b"%PDF-1.7\nprivate source bytes"),
        ("encrypted.pdf", encrypted.getvalue()),
    ):
        assert isinstance(pdf_extract.extract_pdf_pages(raw), pdf_extract.PdfExtractRefused)
        stored = _attach(deps, session, name, raw)
        assert tool.run({"file_id": stored.id}, ctx) == Labelled(iq_tools.NO_TEXT, "public")


def test_pdf_page_api_leaves_parser_unloaded_in_the_parent(
    tmp_path: Path, three_page_pdf: bytes
) -> None:
    path = tmp_path / "isolation.pdf"
    path.write_bytes(three_page_pdf)
    script = """
import sys
from pathlib import Path
from deploy_workflow.research.pdf_extract import PdfPagesResult, extract_pdf_pages

result = extract_pdf_pages(Path(sys.argv[1]).read_bytes())
assert isinstance(result, PdfPagesResult), result
assert result.pages[1].status == 'unreadable'
assert not any(name.split('.')[0] == 'pypdf' for name in sys.modules)
"""
    subprocess.run([sys.executable, "-c", script, str(path)], check=True, timeout=40)


@pytest.mark.parametrize("title", ["Loans", "Loans (2)", "Desk Copy"])
@pytest.mark.parametrize("complete_headers", [True, False])
def test_strict_rv_checks_all_desk_headers_and_cross_sheet_caches(
    tmp_path, title, complete_headers
):
    first = "Peer\t  3Y  DM" if complete_headers else "Peer Level"
    build(
        tmp_path,
        titles=(title, "Summary"),
        cells=(
            {
                "B5": "Borrower",
                "B6": "Allowed Loan",
                "C5": first,
                "D5": "Peer Basis",
                "E5": "DM vs Peer",
                "F5": "RV Signal",
                "C6": 402.61,
            },
            {
                "A1": f"='{title}'!$C$6",
                "A2": "=A1",
                "A3": "Safe summary",
                "A4": 10,
                "A5": f"=SUM('{title}'!C6:B5)",
            },
        ),
        comments=[("I", "A1", "Cached desk formula comment")],
    )
    path = tmp_path / "rv_v4_min.xlsx"
    _patch(
        path,
        {
            2: {
                "A1": Formula(f"'{title}'!$C$6", 402.61),
                "A2": Formula("A1", 402.61),
                "A5": Formula(f"SUM('{title}'!C6:B5)", 402.61),
            }
        },
    )
    text = files.extract_workbook_text(path.read_bytes())
    assert "402.61" not in text
    if complete_headers:
        assert "Allowed Loan" in text and "Safe summary" in text
        assert "Cached desk formula comment" not in text and CACHE_NOTE not in text
    else:
        assert text == WITHHELD


@pytest.mark.parametrize("formula_type", ["array", "dataTable"])
def test_rv_formula_caches_and_spilled_desk_values(tmp_path, formula_type):
    secrets = {f"C{i}": 402.61 for i in range(6, 9)}
    loans = dict(zip(("C5", "D5", "E5", "F5"), DESK_HEADERS, strict=True)) | secrets
    summary = {
        "A1": "=Loans!C6:C8",
        "A2": 402.61,
        "A3": 402.61,
        "B2": "=A2",
        "A4": 777.5,
        "B4": "=SUM(A4:A4)",
        "B5": "=SUM(A4:A4)",
    }
    build(
        tmp_path,
        titles=("Loans", "Summary"),
        cells=(loans, summary),
        comments=[("I", "A3", "Spilled desk value")],
    )
    path = tmp_path / "rv_v4_min.xlsx"
    _patch(
        path,
        {
            2: {
                "A1": Formula("Loans!C6:C8", 402.61),
                "B2": Formula("A2", 402.61),
                "B4": Formula("SUM(A4:A4)", 777.5),
            }
        },
    )
    part = "xl/worksheets/sheet2.xml"
    with zipfile.ZipFile(path) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as target:
        for name, raw in parts.items():
            if name == part:
                expr = "Loans!C6:C8" if formula_type == "array" else ""
                raw = raw.replace(
                    b"<f>Loans!C6:C8</f>", f'<f t="{formula_type}" ref="A1:A3">{expr}</f>'.encode()
                )
            target.writestr(name, raw)
    text = files.extract_workbook_text(path.read_bytes())
    assert "402.61" not in text and "Spilled desk value" not in text
    assert "B4 cache=777.5" in text and "B5 cache=[cached value unavailable]" in text
    assert CACHE_NOTE in text
    assert "Not shown here:" in text.split("Sheet Summary", 1)[1]


def test_rv_sheets_whose_names_differ_by_a_space_keep_every_formula(tmp_path):
    path = write_sheets(
        tmp_path / "rv.xlsx",
        {
            "Loans": [
                ["Borrower", *DESK_HEADERS],
                ["Allowed Loan", 402.61, "Sector", 130, "CHEAP"],
            ],
            "Summary": [[402.61, 402.61, 777.5]],
            "Summary ": [[402.61, 777.5, 402.61]],
        },
    )
    _patch(
        path,
        {
            2: {
                "A1": Formula("Loans!B2", 402.61),
                "B1": Formula("'Summary '!A1", 402.61),
                "C1": Formula("'Summary '!B1", 777.5),
            },
            3: {"A1": Formula("Loans!B2", 402.61), "C1": Formula("Summary!A1", 402.61)},
        },
    )
    text = files.extract_workbook_text(path.read_bytes())
    assert "402.61" not in text
    assert "Allowed Loan" in text and "C1 cache=777.5" in text


def test_rv_formula_caches_with_case_colliding_sheet_names_are_withheld():
    coverage = [
        Coverage(locator=f"sheet:{name}", status="retained")
        for name in ("Loans", "Summary", "SUMMARY", "Reader")
    ]
    spans = [
        Span(locator=f"sheet:Loans!{column}1", text=header)
        for column, header in zip("BCDE", DESK_HEADERS, strict=True)
    ] + [
        Span(locator="sheet:Summary!B1", text="402.61", formula="<f>Loans!B2</f>"),
        Span(locator="sheet:SUMMARY!B1", text="777.5"),
        Span(locator="sheet:Reader!A1", text="402.61", formula="<f>SUMMARY!B1</f>"),
    ]
    omissions = omitted_cells(coverage, spans, strict_iq=True)
    assert omissions["sheet:Summary"].leaves_out("B1")
    assert omissions["sheet:Reader"].leaves_out("A1")


def test_iq_pdf_attachment_loads_parser_in_child(tmp_path, three_page_pdf):
    path = tmp_path / "attachment.pdf"
    path.write_bytes(three_page_pdf)
    # deploy_vii/preparation.py:29 imports pypdf at module scope outside P2-W2.
    # Check the actual IQ dispatch starts the isolated worker and adds no parent imports.
    script = r"""
import os
import subprocess
import sys
from pathlib import Path
from react_frontend import iq_tools

child = '''
import os
import sys
from deploy_workflow.research import pdf_extract
assert os.getpid() != int(sys.argv[1])
assert 'pypdf' not in sys.modules
status = pdf_extract._worker_main(sys.argv[2:])
assert 'pypdf' in sys.modules
raise SystemExit(status)
'''
run = subprocess.run
launched = []

def observe(argv, **kwargs):
    assert argv[:3] == [sys.executable, '-m', 'deploy_workflow.research.pdf_extract']
    assert '--preserve-pages' in argv
    result = run([argv[0], '-c', child, str(os.getpid()), *argv[3:]], **kwargs)
    launched.append(result.returncode)
    return result

def parser_modules():
    return {name for name in sys.modules if name.partition('.')[0] == 'pypdf'}

before = parser_modules()
subprocess.run = observe
text = iq_tools._extract_attached_text('.pdf', Path(sys.argv[1]).read_bytes())
assert launched == [0]
assert '[Page 1]\nLeverage 4.2x' in text and 'Page 2: unreadable' in text
assert parser_modules() == before
"""
    subprocess.run([sys.executable, "-c", script, str(path)], check=True, timeout=40)
