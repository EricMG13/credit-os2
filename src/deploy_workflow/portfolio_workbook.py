"""The portfolio workbook in a CP-OS run (ruling 2026-11-15-full-assessment-portfolio-workbook).

The full and deep credit assessments and the portfolio decision collect the fund's workbook: its
mandate, exposures and compliance limits in the layout of the portfolio template
(`deploy_vii.inputs.portfolio`). It reaches the modules as an ordinary source, as every uploaded
file does. This module finds it among the run's sources by its sheets, runs the template's checks
on it against the run's as-of date (`validate_portfolio_bytes`), and words what CP-0, CP-3 and
CP-6 are told and what the launcher prints. The fund's own export (mandate, constraints and
exposure report CSVs and a holdings workbook, `deploy_vii.inputs.portfolio_export`) is found by its
headers and checked with the holdings as the authority. A workbook that fails a check is not
refused: it stays
a source, and the three modules are told each finding, so no figure that does not reconcile can
become a live constraint or exposure (the CP-6A method's own rule: "mismatched or stale rows create
a gap and cannot become a live constraint or exposure"). It computes nothing a module owns.
"""

from __future__ import annotations

import logging
import lzma
import re
import zlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, LargeZipFile

from deploy_vii.inputs.portfolio import SHEETS, Issue, validate_portfolio_bytes
from deploy_vii.inputs.portfolio_export import (
    ExportReport,
    recognise,
    refusal_reason,
    validate_export,
)
from deploy_vii.inputs.rv_quotes import ValidationReport
from deploy_vii.preparation import require_size, xlsx_content

# The pathways whose run start page asks for the workbook (owner, 2026-11-15: "yes, wire in the
# portfolio workbook."). Elsewhere a workbook is an ordinary source and nothing here applies. The
# deep credit assessment runs CP-0, CP-3 and CP-6 as the full one does, so it asks too (ruling
# 2026-11-15-pathway-tiers-and-caps). A custom run is sent each module's request as Deep sends it,
# so CP-0, CP-3 and CP-6 are told of the workbook there too (owner, 2026-11-26).
PATHWAYS = frozenset({"credit_snapshot", "deep_credit_assessment", "portfolio_decision", "custom"})
TOLD = ("CP-0", "CP-3", "CP-6")
# A source is a portfolio workbook when at least two of the template's required sheets are named in
# it, so one misnamed sheet is still found (and reported by the checks).
SIGNATURE = tuple(sheet.name for sheet in SHEETS if not sheet.optional)
SIGNATURE_LEAST = 2
LISTED_AT_MOST = 40  # findings listed in an instruction; the rest are counted
COMMAND = "uv run deploy-vii validate-input portfolio <file> --as-of <the run's as-of date>"
EXPORT_COMMAND = (
    "uv run deploy-vii validate-input portfolio-export <files> --as-of <the run's as-of date>"
)
_LAYOUT = (
    "the layout of the portfolio template (its sheets " + ", ".join(SIGNATURE[:-1]) + " and "
    f"{SIGNATURE[-1]})"
)


@dataclass(frozen=True)
class Workbook:
    """A template workbook (`source` is its name) or the fund's export (`source` names its files,
    `report` is an `ExportReport`). `unread`: an `.xlsx` whose sheet names cannot be read, so
    nothing says it is a portfolio workbook; its report is the reading failure."""

    source: str
    report: ValidationReport
    unread: bool = False

    @property
    def export(self) -> bool:
        return isinstance(self.report, ExportReport)


@dataclass(frozen=True)
class PortfolioCheck:
    """`collected`: the pathway asks for the workbook and the launcher looked for it.
    `declared`: the run's context says one was chosen (attachments.portfolio_workbook)."""

    collected: bool
    declared: bool
    workbooks: tuple[Workbook, ...] = ()

    @property
    def failing(self) -> tuple[Workbook, ...]:
        return tuple(book for book in self.workbooks if not book.report.ok)


NOT_COLLECTED = PortfolioCheck(collected=False, declared=False)


_XLSX_ERRORS = (
    ValueError,
    UnicodeError,
    OSError,
    BadZipFile,
    LargeZipFile,
    zlib.error,
    lzma.LZMAError,
    EOFError,
    RuntimeError,
    ET.ParseError,
    KeyError,
    IndexError,
    TypeError,
    NotImplementedError,
)


def _refused(error: Exception) -> str:
    """A fixed sentence for what the workbook was refused for; never the exception's own text,
    which can carry a member name or a path."""
    reason = refusal_reason(error)
    return f"it {reason}" if reason else "it is not a readable .xlsx file"


_LOG = logging.getLogger(__name__)
_UNREAD = "prepare cannot read this file as an OOXML workbook: "


def _unreadable(name: str, error: Exception) -> ValidationReport:
    """The one finding for a workbook the reader failed on: a fixed sentence from `error` (see
    `_refused`). The exception goes to the log, with its traceback."""
    _LOG.warning(
        "portfolio workbook %s: the reader refused the file: %s",
        name,
        type(error).__name__,
        exc_info=error,
    )
    issue = Issue(
        file=name,
        sheet="Mandate",
        cell="A1",
        problem=f"{_UNREAD}{_refused(error)}",
        fix="save the file as an Excel Workbook (.xlsx) and validate again",
    )
    return ValidationReport(ok=False, rows=0, issues=(issue,))


def _validate_workbook(name: str, raw: bytes, run_date: date) -> ValidationReport:
    try:
        return validate_portfolio_bytes(name, raw, run_date=run_date)
    except _XLSX_ERRORS as error:
        return _unreadable(name, error)


def _read_sheets(raw: bytes, *, sized: bool = True) -> tuple[str, ...] | Exception:
    """The sheet names of an OOXML workbook, or the error the reader failed on. `sized=False`
    leaves the size limit to the caller."""
    try:
        if sized:
            require_size(raw)
        coverage = xlsx_content(raw).coverage
    except _XLSX_ERRORS as error:
        return error
    return tuple(unquote(item.locator.removeprefix("sheet:")) for item in coverage)


def sheet_names(raw: bytes) -> tuple[str, ...]:
    """The sheet names of an OOXML workbook, or () when it cannot be read as one."""
    sheets = _read_sheets(raw)
    return () if isinstance(sheets, Exception) else sheets


def is_portfolio_workbook(raw: bytes) -> bool:
    return len(set(sheet_names(raw)) & set(SIGNATURE)) >= SIGNATURE_LEAST


def check(
    files: Mapping[str, bytes], *, pathway: str, declared: bool, run_date: date
) -> PortfolioCheck:
    """Find and check the portfolio workbooks and the portfolio export among `files` (source
    name -> bytes; the run's `.xlsx` and `.csv` sources)."""
    if pathway not in PATHWAYS:
        return PortfolioCheck(collected=False, declared=declared)
    templates: dict[str, bytes] = {}
    corrupt: dict[str, Exception] = {}
    unread: set[str] = set()
    for name, raw in sorted(files.items()):
        if not name.lower().endswith(".xlsx"):
            continue
        sheets = _read_sheets(raw, sized=False)
        if isinstance(sheets, Exception):
            corrupt[name] = sheets
            unread.add(name)
        elif len(set(sheets) & set(SIGNATURE)) >= SIGNATURE_LEAST:
            # The size limit applies to a portfolio workbook only: any other `.xlsx` is not ours
            # to report on, however large.
            try:
                require_size(raw)
            except _XLSX_ERRORS as error:
                corrupt[name] = error
            else:
                templates[name] = raw
    # A file the reader failed on is reported from that error: the validator reads it through the
    # same `xlsx_content` and would fail on it again.
    reports = {name: _validate_workbook(name, raw, run_date) for name, raw in templates.items()}
    reports |= {name: _unreadable(name, error) for name, error in corrupt.items()}
    found = [Workbook(name, reports[name], name in unread) for name in sorted(reports)]
    handled = set(templates) | set(corrupt)
    rest = {name: raw for name, raw in files.items() if name not in handled}
    roles = recognise(rest)
    if roles:
        report = validate_export({name: rest[name] for name in roles}, run_date=run_date)
        found.append(Workbook(", ".join(report.sources), report))
    return PortfolioCheck(collected=True, declared=declared, workbooks=tuple(found))


def _none_text(found: PortfolioCheck, module: str) -> str:
    if module == "CP-3" or (module == "CP-0" and not found.declared):
        return ""
    head = (
        "Portfolio workbook: the run's settings declare one (source `context`, "
        "attachments.portfolio_workbook is true), but no source is a workbook in "
        f"{_LAYOUT} or the fund's portfolio export, so none was checked. "
        if found.declared
        else "Portfolio workbook: none was supplied for this run. The run's settings declare "
        "none (source `context`, attachments.portfolio_workbook is false), and no source is a "
        f"workbook in {_LAYOUT} or the fund's portfolio export. "
    )
    tail = (
        "Record the declared workbook under `## Gaps` as a missing source.\n\n"
        if module == "CP-0"
        else "State in `### Portfolio posture`, in plain words, that the fund's mandate and "
        "limits were not supplied, so the exact portfolio constraint is not established and "
        "sizing within the fund's limits is not tested.\n\n"
    )
    return (
        head + "Take the fund's mandate, exposures and compliance limits as not supplied: do not "
        "assume a limit, an exposure or headroom. " + tail
    )


def printable(text: str) -> str:
    """Cell text a finding quotes, on one line: a line break or other control character in a
    cell is escaped, as `Issue.render` escapes it, so it cannot start a line of the instructions."""
    return "".join(
        char if char.isprintable() else char.encode("unicode_escape").decode("ascii")
        for char in text
    )


_A1 = re.compile(r"[A-Z]+[0-9]+(?::[A-Z]+[0-9]+)?")


def finding_text(issue: Issue, *, export: bool = False) -> str:
    """One finding on one line: a workbook's sheet and cell, or an export's file, part and row,
    then what is wrong. An export finding always names its file, whatever its cell looks like."""
    if not export and _A1.fullmatch(issue.cell):
        return printable(f"{issue.sheet}!{issue.cell}: {issue.problem}")
    return printable(f"{issue.file}, {issue.sheet}, {issue.cell}: {issue.problem}")


def count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _result(book: Workbook) -> str:
    if book.report.ok:
        return f"{'The export' if book.export else f'`{book.source}`'} passes every check.\n"
    issues = book.report.issues
    lines = [f"- {finding_text(issue, export=book.export)}" for issue in issues[:LISTED_AT_MOST]]
    if len(issues) > LISTED_AT_MOST:
        lines.append(f"- and {len(issues) - LISTED_AT_MOST} more findings, not listed here.")
    what = "The export" if book.export else f"`{book.source}`"
    where = "file, part and row" if book.export else "sheet and cell"
    return (
        f"{what} fails {count(len(issues), 'check')}, listed below as {where}, then what is "
        "wrong. A figure a finding names does not reconcile: it is not a live constraint or "
        "exposure. Do not rest portfolio fit, sizing or a binding constraint on it; carry it as a "
        "gap with the difference stated. Figures no finding names may be read, with the "
        "limitation that the workbook failed its checks.\n" + "\n".join(lines) + "\n"
    )


# What each module does with a workbook that fails a check, and (CP-0 only) with one that passes.
_DUTY = {
    "CP-0": "Record the workbook and its check result in your source register, and each failing "
    "figure under `## Gaps`.",
    "CP-3": "Your portfolio-fit phase reads it as the method says; record each figure that does "
    "not reconcile under `## Gaps`.",
    "CP-6": "State in `### Portfolio posture`, in plain words and without cell references, which "
    "totals or values do not reconcile and that the posture does not rest on them.",
}
_PASSED = {"CP-0": "Record the workbook and its check result in your source register."}


def _template_text(book: Workbook, as_of: date) -> str:
    return (
        f"Portfolio workbook: source `{book.source}` is a workbook in {_LAYOUT}: the fund's "
        "mandate, exposures and compliance limits. Before this call the launcher checked it "
        "against the template: its sheets and columns, its values and units, the sums and "
        f"shares that must reconcile, and its dates against the run's as-of date {as_of}. Its "
        "figures are the fund's own statement and are not otherwise reviewed: match its fund, "
        "measurement basis and as-of date to this run before use, as the method says.\n"
    )


def _export_text(book: Workbook, as_of: date) -> str:
    report = book.report
    assert isinstance(report, ExportReport)
    roles = "; ".join(f"`{name}` ({role})" for name, role in report.files)
    lines = [
        (
            f"Portfolio export: sources {roles} are the fund's own export of its mandate, "
            "constraints, exposure report and holdings. The holdings are the authority. Before "
            "this call the launcher recomputed from them the par, the market value at mid "
            "((bid + ask) / 2 x par / 100), the counts, the issuer, sector and second-lien shares "
            "and the par-weighted averages, and checked every figure the exposure report, the "
            "constraints and the mandate state against them and against their own totals, and the "
            f"dates against the run's as-of date {as_of}. Where a stated figure and the holdings "
            "disagree, the stated figure is a claim that does not reconcile; the holdings' figure "
            "is Python's recomputation from the fund's own rows, not otherwise reviewed."
        ),
    ]
    if report.recomputed:
        lines.append("What the holdings give:")
        lines += [f"- {printable(line)}" for line in report.recomputed]
    if report.table:
        lines.append("Headline figures, stated against the holdings:")
        lines += [
            f"- {printable(name)}: stated {printable(stated)}; holdings {held}"
            + (f"; difference {gap}" if gap else "")
            for name, stated, held, gap in report.table
        ]
    if report.notes:
        lines.append("Read, and not a defect:")
        lines += [f"- {printable(note)}" for note in report.notes]
    return "\n".join(lines) + "\n"


def _unread_text(book: Workbook) -> str:
    return (
        f"Source `{book.source}` cannot be read as an .xlsx workbook, so the launcher does not "
        "know whether it is a portfolio workbook and has checked nothing in it.\n"
        f"{_result(book)}Take no fund mandate, exposure or compliance limit from it; record it "
        "under `## Gaps`.\n"
    )


def instructions(found: PortfolioCheck, module: str, as_of: date) -> str:
    """What `module` is told about the portfolio workbook; "" when nothing applies."""
    if not found.collected or module not in TOLD:
        return ""
    if not found.workbooks:
        return _none_text(found, module)
    books = tuple(book for book in found.workbooks if not book.unread)
    unread = "".join(_unread_text(book) for book in found.workbooks if book.unread)
    if not books:
        return unread + "\n"
    lead = ""
    if len(books) > 1:
        lead += (
            "Portfolio sources: more than one portfolio workbook or export is among the "
            "sources. Establish which one is the fund this run's decision is for.\n"
        )
    if not found.declared:
        lead += (
            "The run's settings do not declare a portfolio workbook (source `context`, "
            "attachments.portfolio_workbook is false): the analyst did not choose it, so use it "
            "only once its fund, measurement basis and as-of date are matched to this run.\n"
        )
    body = "".join(
        (_export_text if book.export else _template_text)(book, as_of) + _result(book)
        for book in books
    )
    failing = any(not book.report.ok for book in books)
    duty = _DUTY[module] if failing else _PASSED.get(module, "")
    return lead + body + (duty + "\n" if duty else "") + unread + "\n"


def readiness_lines(found: PortfolioCheck) -> tuple[str, ...]:
    """The launcher's `Portfolio:` lines; () for a pathway that does not collect the workbook."""
    if not found.collected:
        return ()
    if not found.workbooks:
        if found.declared:
            return (
                (
                    "Portfolio: declared, but no source is a portfolio workbook or export; "
                    "CP-0 and CP-6 are told it is missing"
                ),
            )
        return ("Portfolio: none supplied; CP-6 states the fund's limits as not supplied",)
    lines: list[str] = []
    for book in found.workbooks:
        lines.append(f"Portfolio: {book.source}: {book.report.lines()[-1]}")
        lines += [f"Portfolio:   {line}" for line in book.report.lines()[:-1]]
    if found.failing:
        lines.append(
            "Portfolio: CP-0, CP-3 and CP-6 are told each finding; no figure a finding names may "
            "be used as a live constraint or exposure. Check a corrected workbook with: "
            f"{EXPORT_COMMAND if any(b.export for b in found.failing) else COMMAND}"
        )
    if not found.declared:
        lines.append("Portfolio: not declared in the context; the modules are told so")
    return tuple(lines)
