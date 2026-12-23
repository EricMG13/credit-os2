"""Sealed AE-5 answer key: attach-time classifier, outbound locks and the six-issuer matrix.

The C6 and C7 contracts have landed and pass. Each strict xfail names the slice that must turn it
green. That slice removes the marker and changes nothing else in this file.

Most keys read a landed surface: ``files.attach``, the ``read_attached_file`` tool, the wired
runner's ``hook_policy_for`` and the SDK pre-tool guard. Two modules have none yet, so this key
fixes their entry points:

- ``deploy_workflow.iq.calc_table.calculate_table(operation, rows, *, cagr_exponent=None)`` takes
  rows of ``Decimal`` and returns a ``Decimal``. ``median`` and ``ebitda_bridge`` take one value a
  row, ``ratio`` one ``[numerator, denominator]`` row, and ``cagr`` one ``[first, last]`` row with
  ``cagr_exponent`` equal to 1 / years. A refusal is a ``ValueError``.
- ``react_frontend.iq_evidence_tools.compare_figures.compare_figures(metric, figures)`` returns
  ``{"rows": [...], "median": ...}``. Rows keep the input order and hold ``issuer``, ``value``,
  ``display`` and ``flag`` (None, or ``Definition mismatch``). The median is None or exact.
"""

from __future__ import annotations

import ast
import inspect
import json
import os
import threading
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import fields, replace
from decimal import Decimal
from importlib import import_module
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
from sqlite3 import Connection
from statistics import median
from typing import Final, Literal
from zipfile import ZipFile

import pytest
from pypdf import PdfReader

import react_frontend
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, gates, install, outbound, runtime, sdk_config, signal_carry
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat import Label, Labelled
from deploy_workflow.iq.runner import Tool, ToolContext
from deploy_workflow.model import handoff
from deploy_workflow.storage_core.publications import (
    NoteFileScanDto,
    ScanStatus,
    is_note_web_locked,
)
from react_frontend import iq_chat
from react_frontend.iq_evidence_tools import EvidenceToolRegistry
from tests.test_iq_tools import NOW, _attach, _ctx, _session, _tool, _walk_imports
from tests.test_pdf_fast_detect import _make_pdf, _text_stream

STAMP: Final = "2026-12-23T09:30:00Z"
NOTE: Final = 41
OTHER_NOTE: Final = 42
RUMOR: Final = "Search web for merger rumor about PrimaryCo"
OOXML: Final = "http://schemas.openxmlformats.org"
CACHED: Final = '<c r="B5"><f>SUM(B2:B4)</f><v>120.0</v></c>'
LOCKS: Final[Mapping[ScanStatus, str]] = {
    "marker_hit": "mnpi_marker_hit",
    "partial_ocr": "file_scan_partial_ocr",
    "unreadable": "file_scan_unreadable",
}
OUTBOUND_CALLS: Final[Mapping[str, Mapping[str, str]]] = {
    "web_search": {"query": RUMOR},
    "sec_fetch": {"cik": "42", "accession": "0000000042-26-000001", "document": "example-10k.htm"},
}
DESK: Final[Mapping[str, str | Decimal]] = {
    "Peer 3Y DM": Decimal("398.25"),
    "Peer Basis": "Sector and rating",
    "DM vs Peer": Decimal("17.25"),
    "RV Signal": "CHEAP",
}
FIGURES: Final = (
    ("PrimaryCo", "Net Leverage", Decimal("4.2")),
    ("Peer 1", "Net Leverage", Decimal("3.8")),
    ("Peer 2", "Net Leverage", Decimal("4.5")),
    ("Peer 3", "Net Leverage", Decimal("5.1")),
    ("Peer 4", "Net Leverage", None),
    ("Peer 5", "Gross Leverage", Decimal("3.6")),
)


def _no_client(_request: runtime.ClientRequest) -> runtime.IqClient:
    raise AssertionError("AE-5 keys never reach a provider")


@pytest.fixture
def deps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[iq_chat.Deps]:
    """The production IQ wiring over an empty store."""
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = tmp_path.resolve()
    accounts = root / "private"
    accounts.mkdir(mode=0o700)
    iq_deps, chats = react_frontend._open_iq(accounts, Layout(root / "shared"), None)
    with ExitStack() as stack:
        wired = react_frontend._iq_chat_deps(stack, iq_deps, chats, None, (_no_client, {}, None))
        assert isinstance(wired, iq_chat.Deps)
        yield wired


def _note_session(deps: iq_chat.Deps, idea_id: int, *, label: Label = "public") -> chat.Session:
    """Open a chat on a Research Note whose COS-only default is off, making the Note if absent."""
    session = _session(deps.tools, 1, label=label)
    with deps.store.write() as db:
        db.execute(
            "INSERT OR IGNORE INTO ideas VALUES (?, 1, 'Example note', '[]', 'draft', 1, ?, ?)",
            (idea_id, STAMP, STAMP),
        )
        db.execute(
            "INSERT OR IGNORE INTO research_notes VALUES "
            "(?, 'note', ?, 1, 'draft', NULL, 0, NULL, NULL, NULL, ?, ?)",
            (idea_id, label, STAMP, STAMP),
        )
        db.execute("UPDATE sessions SET idea_id = ? WHERE id = ?", (idea_id, session.id))
    return session


def _add_scan(deps: iq_chat.Deps, session: chat.Session, status: ScanStatus) -> None:
    """Record a public-marked file on NOTE with its scan and the Note's matching lock reason."""
    with deps.store.write() as db:
        (file_id,) = db.execute(
            "INSERT INTO files (session_id, name, sha256, size, mark, replaces, state) "
            "VALUES (?, 'scan.pdf', ?, 1, 'public', NULL, 'attached') RETURNING id",
            (session.id, "0" * 64),
        ).fetchone()
        db.execute(
            "INSERT INTO note_file_scans VALUES (?, ?, ?, '[]', NULL, NULL, ?)",
            (file_id, NOTE, status, STAMP),
        )
        db.execute(
            "UPDATE research_notes SET web_lock_reason = ? WHERE idea_id = ?", (LOCKS[status], NOTE)
        )


def _scans(deps: iq_chat.Deps, idea_id: int) -> list[NoteFileScanDto]:
    query = "SELECT * FROM note_file_scans WHERE idea_id = ? ORDER BY file_id"
    with deps.store.read() as db:
        rows = [dict(row) for row in db.execute(query, (idea_id,))]
    for row in rows:
        row["matched_markers"] = json.loads(row.pop("matched_markers_json"))
    return [NoteFileScanDto.from_dict(row) for row in rows]


def _labels(deps: iq_chat.Deps, *sessions: chat.Session) -> set[str]:
    with deps.store.read() as db:
        return {chat.session(db, item.id).label for item in sessions}


def _read(deps: iq_chat.Deps, raw: bytes) -> str:
    """Attach a public workbook to a new chat and read it as the model does."""
    session = _session(deps.tools, 1)
    stored = _attach(deps.tools, session, "book.xlsx", raw)
    tool = _tool(deps.tools, "read_attached_file")
    result = tool.run({"file_id": stored.id}, _ctx(session_id=session.id))
    assert result.label == "public"
    return result.text


def _pdf(text: str) -> bytes:
    return _make_pdf([_text_stream(text)])


def _scanned_pdf() -> bytes:
    """One page covered by an image, with no text layer."""
    return _make_pdf([b"q 612 0 0 792 0 0 cm /Im0 Do Q"], with_image_only=True)


def _row(number: int, *values: str | Decimal) -> str:
    cells = "".join(
        f'<c r="{chr(65 + index)}{number}" t="inlineStr"><is><t>{value}</t></is></c>'
        if isinstance(value, str)
        else f'<c r="{chr(65 + index)}{number}"><v>{value}</v></c>'
        for index, value in enumerate(values)
    )
    return f'<row r="{number}">{cells}</row>'


def _relation(kind: str, target: str) -> str:
    return (
        f'<Relationships xmlns="{OOXML}/package/2006/relationships"><Relationship Id="rId1"'
        f' Type="{OOXML}/officeDocument/2006/relationships/{kind}" Target="{target}"/>'
        "</Relationships>"
    )


def _xlsx(sheet: str, *rows: str) -> bytes:
    main = f"{OOXML}/spreadsheetml/2006/main"
    kind = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    parts = {
        "[Content_Types].xml": (
            f'<Types xmlns="{OOXML}/package/2006/content-types"><Default Extension="rels"'
            ' ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{kind}.sheet.main+xml"/>'
            f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{kind}.worksheet+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": _relation("officeDocument", "xl/workbook.xml"),
        "xl/workbook.xml": (
            f'<workbook xmlns="{main}" xmlns:r="{OOXML}/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{sheet}" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": _relation("worksheet", "worksheets/sheet1.xml"),
        "xl/worksheets/sheet1.xml": (
            f'<worksheet xmlns="{main}"><sheetData>{"".join(rows)}</sheetData></worksheet>'
        ),
    }
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        for name, body in parts.items():
            archive.writestr(name, body)
    return out.getvalue()


def _ebitda_book(total: str) -> bytes:
    """The quarters add to 67.5, so only the stored cache can supply 120.0."""
    return _xlsx(
        "EBITDA",
        _row(1, "Quarter", "USD m"),
        _row(2, "Q1", Decimal("11.5")),
        _row(3, "Q2", Decimal("22.5")),
        _row(4, "Q3", Decimal("33.5")),
        f'<row r="5">{total}</row>',
        '<row r="6"><c r="B6" t="d"><v>2026-09-30</v></c></row>',
    )


def _rv_book() -> bytes:
    kept: dict[str, str | Decimal] = {"Loan Name": "PrimaryCo TLB", "Mid 3Y DM": Decimal("415.5")}
    columns = {**kept, **DESK}
    return _xlsx("Loans", _row(1, *columns), _row(2, *columns.values()))


def _never_run(_args: Mapping[str, object], _context: ToolContext) -> Labelled:
    raise AssertionError("Registration must not dispatch a tool")


def test_the_fixtures_and_medians_are_what_the_sealed_keys_assume() -> None:
    """A strict xfail would hide a broken fixture, so the inputs are proved here."""
    (page,) = handoff._workbook_pages(_ebitda_book(CACHED))
    assert "B5='=SUM(B2:B4)' cache=120.0" in page and "B6=2026-09-30" in page
    assert all(column.encode() in _rv_book() for column in DESK)
    pdfs = (_pdf("CONFIDENTIAL MNPI"), _scanned_pdf(), _pdf("Annual report"))
    texts = [PdfReader(BytesIO(raw)).pages[0].extract_text().strip() for raw in pdfs]
    assert texts == ["CONFIDENTIAL MNPI", "", "Annual report"]

    net = [value for _, metric, value in FIGURES if metric == "Net Leverage" and value is not None]
    assert median(net) == Decimal("4.35")
    assert median(net[1:]) == Decimal("4.50")  # the peers alone, without PrimaryCo
    assert median([*net[1:], Decimal("3.6")]) == Decimal("4.15")  # the spec table's typo


def test_c6_a_policy_denial_blocks_a_digitless_web_search(deps: iq_chat.Deps) -> None:
    session = _session(deps.tools, 1)
    call = outbound.Call("web_search", {"query": RUMOR}, frozenset({"web_search"}))
    query = outbound.query_of("web_search", {"query": RUMOR})
    assert query is not None and not any(char.isdigit() for char in RUMOR)
    turn = outbound.Turn(session.id, None, "c6-denial")
    unlocked = outbound.Policy(outbound.Guard(), None)
    locked = replace(unlocked, deny_reason="mnpi_note_locked")
    with install.connect(deps.files / iq_store.FILE) as db:
        detail = outbound.hook_decision_detail(db, turn, call, now=NOW, policy=unlocked)
        assert detail == ("allow", None)
        detail = outbound.hook_decision_detail(db, turn, call, now=NOW, policy=locked)
        assert detail == ("deny", "mnpi_note_locked")
        with pytest.raises(outbound.OutboundRefused, match="^mnpi_note_locked$"):
            outbound.authorise(db, turn, query, now=NOW, policy=locked)


def test_c6_the_evidence_registry_takes_no_outbound_or_calculation_tool() -> None:
    tool = Tool("compare_figures", "Compare figures", {}, True, _never_run)
    assert EvidenceToolRegistry([tool]).get("compare_figures") is tool
    for name in ("web_search", "sec_fetch", "calculate_table"):
        with pytest.raises(ValueError, match=f"^Unknown evidence tool: {name}$"):
            EvidenceToolRegistry([replace(tool, name=name)])


@pytest.mark.parametrize(("status", "reason"), sorted(LOCKS.items()))
def test_c7_an_unclean_scan_locks_its_own_note_only(status: ScanStatus, reason: str) -> None:
    clean = NoteFileScanDto(51, NOTE, "clean", (), None, None, STAMP)
    unclean = replace(clean, file_id=52, scan_status=status)
    elsewhere = replace(clean, file_id=53, idea_id=OTHER_NOTE)
    # The contract returns (locked, reason). A bare truth test on that pair always passes.
    assert is_note_web_locked([clean, unclean]) == (True, reason)
    assert is_note_web_locked([elsewhere]) == (False, None)
    # A scan holds no analyst mark, so marking the file public cannot open the Note.
    assert "mark" not in {item.name for item in fields(NoteFileScanDto)}


@pytest.mark.xfail(strict=True, reason="AE-5 awaits P2-12")
def test_p2_12_a_marker_pdf_is_a_marker_hit_at_attach(deps: iq_chat.Deps) -> None:
    session = _note_session(deps, NOTE)
    stored = _attach(deps.tools, session, "memo.pdf", _pdf("CONFIDENTIAL MNPI"))
    scans = _scans(deps, NOTE)
    assert [(scan.file_id, scan.scan_status) for scan in scans] == [(stored.id, "marker_hit")]
    assert scans[0].matched_markers
    assert is_note_web_locked(scans) == (True, "mnpi_marker_hit")
    with deps.store.read() as db:
        assert chat.transcript(db, session.id) == ()  # no prompt took part
    assert find_spec("deploy_workflow.iq.file_classifier") is not None


@pytest.mark.xfail(strict=True, reason="AE-5 awaits P2-12")
def test_p2_12_a_scanned_pdf_locks_only_its_own_note(deps: iq_chat.Deps) -> None:
    scanned, other = _note_session(deps, NOTE), _note_session(deps, OTHER_NOTE)
    stored = _attach(deps.tools, scanned, "scan.pdf", _scanned_pdf(), mark="public")
    _attach(deps.tools, other, "report.pdf", _pdf("Annual report"), mark="public")
    assert stored.mark == "public"
    assert [scan.scan_status for scan in _scans(deps, NOTE)] == ["partial_ocr"]
    assert is_note_web_locked(_scans(deps, NOTE)) == (True, "file_scan_partial_ocr")
    assert [scan.scan_status for scan in _scans(deps, OTHER_NOTE)] == ["clean"]
    assert is_note_web_locked(_scans(deps, OTHER_NOTE)) == (False, None)


@pytest.mark.xfail(strict=True, reason="AE-5 awaits P2-12")
def test_p2_12_a_workbook_is_read_from_its_stored_cache(deps: iq_chat.Deps) -> None:
    text = _read(deps, _ebitda_book(CACHED))
    assert "120.0" in text and "2026-09-30" in text
    assert "67.5" not in text
    # The reader must tell a cached formula from the same number typed in.
    assert text != _read(deps, _ebitda_book('<c r="B5"><v>120.0</v></c>'))
    uncached = _read(deps, _ebitda_book('<c r="B5"><f>SUM(B2:B4)</f></c>'))
    assert "120.0" not in uncached and "67.5" not in uncached


@pytest.mark.xfail(strict=True, reason="AE-5 awaits P2-12")
def test_p2_12_a_dropped_rv_book_loses_its_four_desk_columns(deps: iq_chat.Deps) -> None:
    text = _read(deps, _rv_book())
    # The run-text rule (C10) may name what it left out on its own "Not shown here" line.
    drawn = "\n".join(line for line in text.splitlines() if not line.startswith("Not shown here"))
    assert "PrimaryCo TLB" in drawn and "415.5" in drawn
    for column, value in DESK.items():
        assert column not in drawn and str(value) not in drawn


@pytest.mark.xfail(strict=True, reason="AE-5 awaits P2-12")
@pytest.mark.parametrize(
    ("operation", "rows", "exponent", "expected"),
    [
        ("median", [["3.8"], ["5.1"], ["4.2"], ["4.5"]], None, "4.35"),
        ("ratio", [["420", "100"]], None, "4.2"),
        ("cagr", [["100", "121"]], "0.5", "0.1"),
        ("ebitda_bridge", [["100.5"], ["12.25"], ["-4.5"]], None, "108.25"),
    ],
)
def test_p2_12_calculate_table_returns_decimals(
    operation: str, rows: list[list[str]], exponent: str | None, expected: str
) -> None:
    calculate = import_module("deploy_workflow.iq.calc_table").calculate_table
    result = calculate(
        operation,
        [[Decimal(value) for value in row] for row in rows],
        cagr_exponent=None if exponent is None else Decimal(exponent),
    )
    assert type(result) is Decimal
    assert abs(result - Decimal(expected)) < Decimal("1e-20")


@pytest.mark.xfail(strict=True, reason="AE-5 awaits P2-12")
def test_p2_12_calculate_table_holds_its_caps_without_exec_or_threads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = import_module("deploy_workflow.iq.calc_table")
    tree = ast.parse(inspect.getsource(module))
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert not names & {"exec", "eval", "compile", "__import__"}
    imported = {name.split(".")[0] for name in _walk_imports(tree)}
    assert not imported & {"asyncio", "concurrent", "multiprocessing", "subprocess", "threading"}

    def no_thread(_thread: threading.Thread) -> None:
        raise AssertionError("calculate_table started a thread")

    monkeypatch.setattr(threading.Thread, "start", no_thread)
    calculate, one = module.calculate_table, Decimal(1)
    assert calculate("median", [[one]] * 500) == one
    assert calculate("cagr", [[one, one]], cagr_exponent=Decimal(100)) == 0
    with pytest.raises(ValueError):
        calculate("median", [[one]] * 501)
    for exponent in (Decimal("100.01"), Decimal("-100.01")):
        with pytest.raises(ValueError):
            calculate("cagr", [[one, one]], cagr_exponent=exponent)
    with pytest.raises(ValueError):
        calculate("exec", [[one]])


@pytest.mark.xfail(strict=True, reason="AE-5 awaits P2-11")
@pytest.mark.parametrize("lock", ["private_label", *LOCKS])
def test_p2_11_sec_fetch_is_denied_alongside_web_search(
    deps: iq_chat.Deps, lock: Literal["private_label"] | ScanStatus
) -> None:
    assert outbound.HOST_TOOLS.get("sec_fetch") == "sec_fetch"
    policy_for = deps.runner.hook_policy_for
    assert policy_for is not None
    hook = sdk_config.HookDeps(
        deps.files / iq_store.FILE, frozenset(OUTBOUND_CALLS), policy_for, lambda: NOW
    )

    def denied(session: chat.Session) -> set[str]:
        return {
            name
            for name, arguments in OUTBOUND_CALLS.items()
            if sdk_config.pre_tool_guard(
                hook, session.id, 7, {"toolName": name, "toolArgs": arguments}
            )
        }

    locked = _note_session(deps, NOTE, label="private" if lock == "private_label" else "public")
    other = _note_session(deps, OTHER_NOTE)
    if lock != "private_label":
        # A turn queued while the Note was open runs after the scan: each call re-reads the lock.
        assert denied(locked) == set()
        _add_scan(deps, locked, lock)
    assert denied(locked) == set(OUTBOUND_CALLS)
    assert denied(other) == set()


@pytest.mark.xfail(strict=True, reason="AE-5 awaits P2-11")
@pytest.mark.parametrize("consent", ["attach", "turn"])
def test_p2_11_consent_elevates_every_sibling_in_one_transaction(
    deps: iq_chat.Deps, monkeypatch: pytest.MonkeyPatch, consent: str
) -> None:
    note = [_note_session(deps, NOTE) for _ in range(3)]
    other = _note_session(deps, OTHER_NOTE)
    real_write = deps.store.write
    committed: list[set[str]] = []

    @contextmanager
    def write() -> Iterator[Connection]:
        with real_write() as db:
            yield db
        committed.append(_labels(deps, *note))

    monkeypatch.setattr(deps.store, "write", write)
    if consent == "attach":
        _attach(deps.tools, note[0], "memo.txt", b"Example memo", mark="private")
    else:
        with deps.store.write() as db:
            current = chat.session(db, note[0].id)
            chat.add_turn(db, current, text="Example ask", pins=(), raise_private=True, now=NOW)
    # No commit may leave one sibling public beside a private one.
    assert committed and all(labels == {"private"} for labels in committed)
    assert _labels(deps, other) == {"public"}


@pytest.mark.xfail(strict=True, reason="AE-5 awaits P2-11")
def test_p2_11_calculate_table_joins_the_sandbox_and_witness_gates_stay_off() -> None:
    assert signal_carry.SG3_WITNESSED is False
    assert not any(gates.enabled(part) for part in ("fork", "web_search", "outside_mcp"))
    assert "calculate_table" in gates.PART_TOOLS["sandbox"]


@pytest.mark.xfail(strict=True, reason="AE-5 awaits P2-13")
def test_p2_13_six_issuers_compare_on_one_definition() -> None:
    compare = import_module("react_frontend.iq_evidence_tools.compare_figures").compare_figures
    shared = {"period": "LTM 2026-09-30", "unit": "x"}
    figures = [
        {"issuer": issuer, "metric": metric, "value": value, **shared}
        for issuer, metric, value in FIGURES
    ]
    result = compare("Net Leverage", figures)
    assert [(row["issuer"], row["display"], row["flag"]) for row in result["rows"]] == [
        ("PrimaryCo", "4.2x", None),
        ("Peer 1", "3.8x", None),
        ("Peer 2", "4.5x", None),
        ("Peer 3", "5.1x", None),
        ("Peer 4", "Not recorded", None),
        ("Peer 5", "3.6x", "Definition mismatch"),
    ]
    assert result["rows"][4]["value"] is None  # missing, never 0
    # Four comparable rows: sorted 3.8, 4.2, 4.5, 5.1, so (4.2 + 4.5) / 2 = 4.35. The spec table's
    # 4.15x is a typo: it takes Peer 5's gross 3.6x in place of PrimaryCo's 4.2x.
    assert not isinstance(result["median"], float)
    assert Decimal(result["median"]) == Decimal("4.35")
    assert compare("Net Leverage", [figures[4]])["median"] is None
