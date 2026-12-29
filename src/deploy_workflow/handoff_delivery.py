"""Publish checked Markdown handoffs as the issuer report's delivery folder.

This is a narrow adapter, not an analytical runner or journal import. Per
`docs/rulings/2026-11-11-reader-and-issuer-report.md`, delivery selects and orders
module-written passages and adds no analysis; every number and qualification stays
exact, with citations to the model-authored handoff lines. No `report.html` is
rendered: the issuer library's pages are the report. Optional CP-MODEL publication
reuses the existing calculation and chart components through explicit source
selectors; Excel is ingestion-only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from deploy_vii.bindings import Binding, BindingMap
from deploy_vii.bindings.shipped import SHIPPED_MAPS
from deploy_vii.contracts import (
    Citation,
    Contract,
    Fact,
    Hash,
    ModuleView,
    ReportTable,
    Run,
    Source,
    Span,
    TableColumn,
    TableRow,
    View,
)
from deploy_vii.model._cells import no_negative_zero
from deploy_vii.registry import modules
from deploy_vii.report_view import FactCoord, ReportView, build, pathways
from deploy_workflow.handoff_contract import HEADINGS, LegacySignalOrigin
from deploy_workflow.model.redact import KEY_PATTERN, REPLACEMENT, Redactor
from deploy_workflow.run_scopes import PUBLIC_S1A_MODULES

__all__ = ["HEADINGS"]

SECTIONS = (
    "key-findings",
    "company-operating-model",
    "strengths-weaknesses",
    "company-profile",
    "transaction-summary",
)


class HandoffInput(Contract):
    path: str
    sha256: Hash


class ModelPeriod(Contract):
    start_date: date
    end_date: date
    balance_column: str | None


class ModelRow(Contract):
    table: str
    label: str


class DerivedRows(Contract):
    """Request to publish the grid's derived rows; the debt register is matched like anchors."""

    debt_register: str | None = None
    quarter_bridge: str | None = Field(default=None, exclude_if=lambda v: v is None)
    quarter_debt_register: str | None = Field(default=None, exclude_if=lambda v: v is None)


class ModelDelivery(Contract):
    """Explicit source selectors for the selected annual CP-1 publication method."""

    periods: dict[str, ModelPeriod] = Field(min_length=1)
    anchors: dict[str, str]
    rows: dict[str, ModelRow]
    extra_handoffs: dict[str, HandoffInput] = Field(default_factory=dict)
    forecast_exact: HandoffInput | None = None
    derived: DerivedRows | None = Field(default=None, exclude_if=lambda v: v is None)


def model_inputs(
    model: ModelDelivery, handoffs: Mapping[str, HandoffInput]
) -> dict[str, HandoffInput]:
    """The CP-MODEL builder's inputs, in their fixed order; an unknown extra role is refused."""
    if set(model.extra_handoffs) - {"quarter", "forecast"}:
        raise ValueError("model_inputs: unknown extra handoff role")
    inputs = {
        "annual": handoffs["CP-1"],
        "current_synthesis": handoffs["CP-2"],
        **model.extra_handoffs,
    }
    if model.forecast_exact is not None:
        inputs["forecast_exact"] = model.forecast_exact
    return inputs


class MarkdownRoute(Contract):
    module_id: str
    heading: str
    kind: Literal["table", "prose", "chart"]
    block_id: str
    table_header: str | None = None
    prefix: str | None = None
    label: str | None = None
    figure_id: Literal["S.1", "S.2", "S.3", "S.4", "RV.1"] | None = None
    value_columns: tuple[str, ...] = ()
    row_labels: tuple[str, ...] = ()
    orientation: Literal["period-columns", "period-rows"] = "period-columns"
    chart_unit: Literal["x", "US$m", "%"] | None = None

    @model_validator(mode="after")
    def chart_selection(self) -> MarkdownRoute:
        if self.kind == "chart":
            if (
                self.figure_id is None
                or not self.value_columns
                or self.chart_unit
                != (
                    {"S.1": "x", "S.2": "x", "S.3": "US$m", "S.4": "US$m", "RV.1": "%"}.get(
                        self.figure_id
                    )
                )
                or (
                    self.figure_id == "RV.1"
                    and any(not c.endswith("_fraction") for c in self.value_columns)
                )
                or self.prefix is not None
            ):
                raise ValueError("markdown_chart: select an explicit figure, columns and its unit")
        elif (
            self.figure_id is not None
            or self.value_columns
            or self.row_labels
            or self.chart_unit
            or self.orientation != "period-columns"
        ):
            raise ValueError("markdown_chart: numeric selectors require a chart route")
        return self


class MarkdownLayout(Contract):
    """Presentation selectors, not a replacement analytical schema or execution plan."""

    blocks: tuple[str, ...] = Field(min_length=1)
    routes: tuple[MarkdownRoute, ...] = Field(min_length=1)
    scope: str = Field(min_length=1)
    title: Annotated[str, Field(pattern=r"\S")] | None = None
    question: Annotated[str, Field(pattern=r"\S")] | None = None
    issuer_aliases: tuple[Annotated[str, Field(pattern=r"\S")], ...] = ()
    # Accepted and unused: the retired report page stated these lines above the call. Kept so
    # earlier manifests and completions still validate.
    front: tuple[MarkdownRoute, ...] = Field(default=(), exclude_if=lambda v: not v)


class DeliveryRequest(Contract):
    run: Run
    handoffs: dict[str, HandoffInput]
    model: ModelDelivery | None = None
    forecast: bool = Field(default=False, exclude_if=lambda v: not v)
    # Written only when true, so a forecast delivery made before the history record existed
    # re-derives byte for byte from its request.
    history: bool = Field(default=False, exclude_if=lambda v: not v)
    layout: MarkdownLayout | None = None
    # CP-8's comparison pack (`deploy_workflow.changes`), published unchanged as `changes.json`.
    changes: HandoffInput | None = Field(default=None, exclude_if=lambda v: v is None)
    # Why CP-8 was planned and not produced (`changes: not produced — <reason>`); absent otherwise.
    changes_note: str | None = Field(default=None, exclude_if=lambda v: v is None)
    module_execution: (
        dict[str, Literal["host-session", "retained-response-replay", "synthetic", "live-provider"]]
        | None
    ) = Field(default=None, exclude_if=lambda v: v is None)
    module_compaction: dict[str, int | None] = Field(
        default_factory=dict, exclude_if=lambda v: not v
    )
    # Who wrote each delivered handoff (`handoff_writers`), named in the delivery's scope.
    module_writer: dict[str, str] = Field(default_factory=dict, exclude_if=lambda v: not v)
    signal_authority_schema: str | None = Field(default=None, exclude_if=lambda v: v is None)
    signal_authority: dict[str, Any] | None = Field(default=None, exclude_if=lambda v: v is None)
    legacy_signal_origins: dict[str, LegacySignalOrigin] = Field(
        default_factory=dict, exclude_if=lambda v: not v
    )


SOURCE_NUMBER = re.compile(
    r"(?:-?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?"
    r"|\((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?\))"
)


def source_decimal(lexeme: str) -> Decimal:
    """A SOURCE_NUMBER spelling as its exact Decimal; a bracketed or signed zero is zero."""
    return no_negative_zero(Decimal(lexeme.replace(",", "").replace("(", "-").replace(")", "")))


def is_gap(token: str) -> bool:
    """Whether a copied table cell is an explicit gap (blank, dash or an authored not-supplied)."""
    return token in {"", "—", "Insufficient Information", "Not reconstructed"} or token.startswith(
        ("Not supplied", "Not calculable")
    )


def physical_lines(text: str) -> list[str]:
    """The text's lines split on newlines only (`\\r\\n` and a lone `\\r` count as one), so a
    "line N" citation is the line a reader opens; `str.splitlines()` also splits on U+2028,
    U+2029, form feed, vertical tab, U+0085 and the separators U+001C to U+001E."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not lines[-1]:
        lines.pop()
    return lines


def plain(text: str) -> str:
    """Remove the supported inline emphasis only; never parse/reformat figures."""
    return re.sub(r"\*\*([^*]+)\*\*|`([^`]+)`", lambda m: m[1] or m[2], text).strip()


HEADING_LINE = re.compile(r"(#{1,6})(?:[ \t]+(.*?))?[ \t]*")


def heading_of(line: str) -> tuple[int, str] | None:
    """Level and text of an ATX heading; `#1 risk` and seven or more hashes are prose."""
    found = HEADING_LINE.fullmatch(line)
    return None if found is None else (len(found[1]), found[2] or "")


FENCE = re.compile(r"[ \t]*(?:`{3,}|~{3,})")


def comment_opener(line: str) -> int | None:
    """Index of the `<!--` that is still open at the end of `line`, else None: the first `<!--`
    after the last `-->`, anywhere in the line (a later nested one is inside the comment). Inline
    code spans are blanked first, as Markdown reads `<!--` inside them literally."""
    if "<!--" not in line:
        return None
    plain_text = re.sub(r"(`+).+?\1", lambda m: "x" * len(m[0]), line)
    closed = plain_text.rfind("-->")
    opener = plain_text.find("<!--", 0 if closed < 0 else closed + 3)
    return None if opener < 0 else opener


def refuse_structural_tail(tail: str, number: int, name: str) -> None:
    """Refuse the text after a closing `-->` when it would open a table row, heading, fence or
    setext underline mid-line; complete inline comments in it are removed first."""
    text = re.sub(r"<!--.*?-->", "", tail).strip()
    if text and (
        text.startswith("|")
        or heading_of(text)
        or FENCE.match(text)
        or re.fullmatch(r"=+|-+", text)
    ):
        raise ValueError(
            f"{name}: line {number}: the text after --> would read as a table row, heading, "
            "fence or underline; put it on its own line"
        )


CODE_OR_COMMENT = re.compile(r"(`+).+?\1|<!--.*?-->")


def _strip_inline(line: str, number: int, name: str) -> str:
    """Remove complete inline HTML comments outside inline code spans; refuse structural tails."""
    first_tail: str | None = None
    out: list[str] = []
    pos = 0
    for match in CODE_OR_COMMENT.finditer(line):
        if match[0][0] == "`":
            continue
        out.append(line[pos : match.start()])
        pos = match.end()
        if first_tail is None:
            first_tail = line[pos:]
    if first_tail is None:
        return line
    out.append(line[pos:])
    if not out[0].strip():
        refuse_structural_tail(first_tail, number, name)
    return "".join(out)


def hide_comments(lines: list[str], name: str, *, strip_inline: bool = True) -> list[str]:
    """The lines with each HTML comment blanked through its `-->`, as Markdown viewers hide it,
    so no table or prose inside it is published; fenced text and inline code spans are left as
    written. A comment may open anywhere in a line; text before `<!--` (blank when only spaces)
    and text after `-->` (up to a later `<!--`) are kept. Line numbers are unchanged. Unclosed
    comments and structural tails after `-->` are refused."""
    shown, fenced, opened = [], False, 0
    for number, line in enumerate(lines, 1):
        if opened:  # Inside a comment: hidden through its `-->`, and another may open after it.
            _, closed, rest = line.partition("-->")
            if not closed:
                shown.append("")
                continue
            if strip_inline:
                rest = _strip_inline(rest, number, name)
            start = comment_opener(rest)
            opened = number if start is not None else 0
            kept = rest if start is None else rest[:start]
            refuse_structural_tail(kept, number, name)
            shown.append(kept if kept.strip() else "")
            continue
        found = heading_of(line)
        fenced = fenced and not (found and found[0] == 2)  # A fence ends at a section.
        if FENCE.match(line) or fenced:
            fenced = fenced ^ bool(FENCE.match(line))
            shown.append(line)
            continue
        active = _strip_inline(line, number, name) if strip_inline else line
        start = comment_opener(active)
        if start is None:
            shown.append(active if active.strip() or not line.strip() else "")
        else:
            opened = number
            shown.append(active[:start] if active[:start].strip() else "")
    if opened:
        raise ValueError(f"{name}: the HTML comment opened on line {opened} is never closed by -->")
    return shown


def hide_fenced(lines: list[str]) -> list[str]:
    """The lines with each fenced code block, fence lines included, blanked, so no table or
    heading inside one is read as such. A fence ends at the next section heading, as in
    `hide_comments`. Line numbers are unchanged."""
    shown, fenced = [], False
    for line in lines:
        found = heading_of(line)
        fenced = fenced and not (found and found[0] == 2)
        toggled = FENCE.match(line) is not None
        if toggled:
            fenced = not fenced
        shown.append("" if fenced or toggled else line)
    return shown


def names_issuer(text: str, names: tuple[str, ...]) -> bool:
    """Whether any non-blank name occurs in `text` as whole words, ignoring case and spacing.

    `Ford` is not in `Stanford` and the alias `AB` is not in `lab`: a name must not touch a
    letter or digit on either side.
    """
    haystack = " ".join(text.split()).casefold()
    return any(
        re.search(rf"(?<![^\W_]){re.escape(wanted)}(?![^\W_])", haystack) is not None
        for name in names
        if (wanted := " ".join(name.split()).casefold())
    )


def section(
    lines: list[str], title: str, levels: tuple[int, ...] = (2, 3)
) -> list[tuple[int, str]]:
    headings = tuple("#" * level + f" {title}" for level in levels)
    matches = [i for i, line in enumerate(lines) if line in headings]
    if len(matches) != 1:
        raise ValueError(f"Expected one Markdown section: {title}")
    start = matches[0]
    level = len(lines[start]) - len(lines[start].lstrip("#"))
    boundaries = tuple("#" * size + " " for size in range(1, level + 1))
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith(boundaries)),
        len(lines),
    )
    return [(i + 1, lines[i]) for i in range(start + 1, end)]


TABLE_ROW = re.compile(r" {0,3}(\|.*?)\s*")
# Excel-illegal whitespace is retained for the writer's localized gap when the caller opts in.
_CELL_PADDING = re.compile(r"\A[^\S\x0b\x0c\x1c-\x1f]+|[^\S\x0b\x0c\x1c-\x1f]+\Z")


def table_row(text: str) -> str | None:
    """The row text of a line that starts with '|' after at most three spaces (four is code),
    without trailing whitespace; None for any other line."""
    found = TABLE_ROW.fullmatch(text)
    return None if found is None else found[1]


_CELL_SEPARATOR = re.compile(r"(?<!\\)\|")


def table_cells(line: int, text: str, *, preserve_controls: bool = False) -> list[str]:
    """The cells of one pipe-table row; a row without its closing pipe is refused."""
    if not text.endswith("|"):
        raise ValueError(f"Markdown table rows require both boundary pipes: line {line}")
    return [
        (_CELL_PADDING.sub("", cell) if preserve_controls else cell.strip()).replace(r"\|", "|")
        for cell in _CELL_SEPARATOR.split(text[1:-1])
    ]


_ESCAPES = {
    **{i: f"\\x{i:02x}" for i in (*range(32), *range(127, 160))},
    **str.maketrans(
        {
            "\\": r"\\",
            '"': '\\"',
            "\n": r"\n",
            "\r": r"\r",
            "\t": r"\t",
            "\u2028": r"\u2028",
            "\u2029": r"\u2029",
        }
    ),
}


def _preview(text: str, limit: int = 80, *, reverse: bool = False) -> str:
    """Clip from the far end, counting whole escaped characters and the ellipsis."""
    parts: list[str] = []
    size = 0
    for char in reversed(text) if reverse else text:
        escaped = char.translate(_ESCAPES)
        if size + len(escaped) > limit:
            while size > limit - 3:
                size -= len(parts.pop())
            parts.append("...")
            break
        parts.append(escaped)
        size += len(escaped)
    return "".join(reversed(parts) if reverse else parts)


_REDACTOR = Redactor()


_PIPE_SEP = re.compile(r"\\?\|")
_PIPE_PROBE_WINDOW = 128
_LOOKBEHIND_PREFIX = 10  # Longest lookbehind in KEY_PATTERN is \UXXXXXXXX (10 chars).
_OVERLAP_BACKTRACK = 32  # Covers any KEY_PATTERN prefix before '_' or '-' across a pipe.


def _collapse_pipes(text: str) -> tuple[str, list[int], list[int]]:
    """Strip ``|`` and ``\\|`` separators while mapping collapsed offsets back to ``text``."""
    chunks: list[str] = []
    orig_index: list[int] = []
    pipe_boundaries: list[int] = []
    spans = [match.span() for match in _PIPE_SEP.finditer(text)]
    spans.append((len(text), len(text)))
    pos = 0
    total = 0
    for start, end in spans:
        if start > pos:
            if pos > 0:
                pipe_boundaries.append(total)
            chunks.append(text[pos:start])
            orig_index.extend(range(pos, start))
            total += start - pos
        pos = end
    return "".join(chunks), orig_index, pipe_boundaries


def _match_key_at(collapsed: str, start: int) -> int | None:
    """Match ``KEY_PATTERN`` at ``start`` with geometric window growth (O(match))."""
    window = _PIPE_PROBE_WINDOW
    remaining = len(collapsed) - start
    while True:
        chunk = collapsed[start : start + window]
        match = KEY_PATTERN.match(chunk)
        if match is None:
            return None
        if match.end() < len(chunk) or window >= remaining:
            return start + match.end()
        window *= 2


def _can_cross_boundary(collapsed: str, pos: int, max_end: int) -> bool:
    """True if a match at ``pos`` can extend past ``max_end``."""
    return pos >= max_end or (
        max_end < len(collapsed)
        and collapsed[max_end] in ("_", "-")
        and max_end - pos <= _OVERLAP_BACKTRACK
    )


def _merge_orig_spans(
    collapsed_spans: list[tuple[int, int]], orig_index: list[int]
) -> list[tuple[int, int]]:
    """Merge overlapping collapsed spans and project them onto original string indices."""
    merged: list[tuple[int, int]] = []
    for cs, ce in sorted(collapsed_spans):
        if merged and cs < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], ce))
        elif ce > cs:
            merged.append((cs, ce))
    return [(orig_index[cs], orig_index[ce - 1] + 1) for cs, ce in merged]


def _pipe_split_spans(text: str) -> list[tuple[int, int]]:
    """Original ``(start, end)`` spans of ``KEY_PATTERN`` matches, including across pipes."""
    collapsed, orig_index, pipe_boundaries = _collapse_pipes(text)
    if not collapsed:
        return []

    collapsed_spans: list[tuple[int, int]] = []
    for match in KEY_PATTERN.finditer(collapsed):
        cs, ce = match.span()
        orig_start = orig_index[cs]
        prefix_len = min(orig_start, _LOOKBEHIND_PREFIX)
        if KEY_PATTERN.match(
            text[orig_start - prefix_len : orig_start] + collapsed[cs:ce], prefix_len
        ):
            collapsed_spans.append((cs, ce))

    max_end = 0
    for k in pipe_boundaries:
        if not _can_cross_boundary(collapsed, k, max_end):
            continue
        end = _match_key_at(collapsed, k)
        if end is not None:
            collapsed_spans.append((k, end))
            max_end = max(max_end, end)

    return _merge_orig_spans(collapsed_spans, orig_index)


def _redact_row(text: str) -> str:
    """Redact credentials (including pipe-split tokens) while preserving cell pipes."""
    if "|" not in text:
        return _REDACTOR.text(text)
    spans = _pipe_split_spans(text)
    if not spans:
        return _REDACTOR.text(text)
    out: list[str] = []
    pos = 0
    for start, end in spans:
        out.append(text[pos:start])
        out.append(
            "|".join(REPLACEMENT if part else "" for part in _CELL_SEPARATOR.split(text[start:end]))
        )
        pos = end
    out.append(text[pos:])
    return _REDACTOR.text("".join(out))


def _boundary_index(text: str, expected: int, actual: int) -> int:
    if actual > expected and expected:
        for number, match in enumerate(_CELL_SEPARATOR.finditer(text[1:-1]), 1):
            if number == expected:
                return match.start() + 1
    return len(text) - 1


def _boundary(text: str, expected: int, actual: int) -> str:
    stripped = text.lstrip(" ")
    leading = len(text) - len(stripped)
    col = leading + _boundary_index(stripped, expected, actual) + 1
    text = _redact_row(stripped)
    index = _boundary_index(text, expected, actual)
    left_limit = 41 if index < len(text) - 1 else 79
    left = _preview(text[max(0, index - left_limit - 1) : index], left_limit, reverse=True)
    right = _preview(text[index + 1 : index + 81], 79 - len(left))
    return f' at col {col} ("{left}|{right}")'


def header_fault(
    head_line: int,
    head_text: str,
    headers: list[str],
    separator: list[str],
    sep_text: str | None = None,
) -> str:
    """The refusal for a header and separator row that do not make a table; "" when they do."""
    dashes = all(re.fullmatch(r":?-{3,}:?", c) for c in separator)
    if len(headers) >= 2 and len(separator) == len(headers) and dashes:
        return ""
    fault = (
        f"the header has {len(headers)} cells and the separator row has {len(separator)}"
        if dashes or len(separator) != len(headers)
        else "the second row is not made of --- cells"
    )
    preview = _preview(_redact_row(head_text))
    message = f'Invalid Markdown table header at line {head_line}: {fault} ("{preview}")'
    if len(headers) != len(separator) and sep_text is not None:
        return message + _boundary(sep_text, len(headers), len(separator))
    if sep_text is None and 0 < len(separator) < len(headers):
        return message + _boundary(head_text, len(separator), len(headers))
    return message


def row_fault(line: int, values: list[str], headers: list[str], raw: str | None = None) -> str:
    """The refusal for a body row whose cell count differs from its header; "" when it fits."""
    if len(values) == len(headers):
        return ""
    message = (
        f"Markdown table row does not match its header at line {line}: "
        f"the row has {len(values)} cells and the header has {len(headers)}"
    )
    return message if raw is None else message + _boundary(raw, len(headers), len(values))


def table(
    rows: list[tuple[int, str]], *, preserve_controls: bool = False
) -> tuple[list[str], list[tuple[int, str, list[str]]]]:
    """Read the first contiguous pipe table, optionally keeping illegal whitespace in its body."""
    selected = []
    for line, line_text in rows:
        text = table_row(line_text)
        if text is not None:
            selected.append((line, line_text.rstrip()))
        elif selected:
            break

    if len(selected) < 3:
        where = f": the table starts at line {selected[0][0]}" if selected else ""
        raise ValueError(f"Expected a populated Markdown table{where}")
    head_line, head_text = selected[0]
    head_text = head_text.lstrip(" ")
    headers = table_cells(head_line, head_text)
    separator = table_cells(selected[1][0], selected[1][1].lstrip(" "))
    if fault := header_fault(head_line, head_text, headers, separator, selected[1][1]):
        raise ValueError(fault)
    body = [(line, text.lstrip(" ")) for line, text in selected[2:]]
    result = [
        (line, raw, table_cells(line, raw, preserve_controls=preserve_controls))
        for line, raw in body
    ]
    for (_, physical), (line, _, values) in zip(selected[2:], result, strict=True):
        if fault := row_fault(line, values, headers, physical):
            raise ValueError(fault)
        if not values[0]:
            raise ValueError(
                f"Markdown table row does not match its header at line {line}: "
                "its first cell is empty"
            )
    return headers, result


def table_faults(text: str) -> tuple[str, ...]:
    """Every malformed pipe table in a handoff, each fault once, in the adapter's wording: a row
    without its boundary pipes, a header whose cell count or dashes do not match its separator
    row (with `BLANK_SPLITS` after it when its second row is not separator-like), and each body
    row whose cell count differs from its header. `table` stops at the first fault of one table;
    this scans the whole text so one review can name them all. A table inside a fenced code
    block or an HTML comment is not one, and a run of fewer than two pipe lines is not a table.
    Nothing is repaired. An unclosed HTML comment gives no faults here: the adapter refuses it."""
    try:
        lines = hide_fenced(hide_comments(physical_lines(text), "handoff"))
    except ValueError:
        return ()
    faults: list[str] = []
    group: list[tuple[int, str]] = []
    for number, line in enumerate([*lines, ""], 1):
        row = table_row(line)
        if row is not None:
            group.append((number, line.rstrip()))
            continue
        if len(group) >= 2:
            faults += _group_faults(group)
        group = []
    return tuple(faults)


# Kept matched with `credit_os.source.SEPARATOR_LIKE`; only equivalent to the plain pattern
# under `fullmatch`.
_SEPARATOR_LIKE = re.compile(r"\|(?=[^-]*-)[\s:|-]*")
BLANK_SPLITS = (
    " (a blank line splits a table: remove it, or give these rows their own header and separator)"
)


def _separator_like(row: str) -> bool:
    return _SEPARATOR_LIKE.fullmatch(row.lstrip(" ")) is not None


def _group_faults(group: list[tuple[int, str]]) -> list[str]:
    """The faults of one run of pipe lines, in line order: its header and separator, then each
    body row. A run whose second line is not separator-like and that has a line without its
    closing pipe is prose (`|x| rose`), not a table: no fault. A header whose second line is
    not made of --- cells says why that may be (rows split from their table by a blank line), but
    only when that second line is not separator-like. In a run whose first separator-like line
    is at index 2 or later, the lines before the header (the one above it) are prose."""
    if not _separator_like(group[1][1]):
        group = group[
            next((k - 1 for k in range(2, len(group)) if _separator_like(group[k][1])), 0) :
        ]
    if not _separator_like(group[1][1]) and not all(row.endswith("|") for _, row in group):
        return []
    cells: list[list[str] | None] = []
    faults: list[tuple[int, str]] = []
    for line, row in group:
        try:
            cells.append(table_cells(line, row.lstrip(" ")))
        except ValueError as error:
            cells.append(None)
            faults.append((line, str(error)))
    headers, separator = cells[0], cells[1]
    if headers is None or separator is None:
        return [fault for _, fault in faults]
    if fault := header_fault(group[0][0], group[0][1].lstrip(" "), headers, separator, group[1][1]):
        split = "not made of ---" in fault and not _separator_like(group[1][1])
        hint = BLANK_SPLITS if split else ""
        faults.append((group[0][0], fault + hint))
    faults += [
        (line, fault)
        for (line, raw), values in zip(group[2:], cells[2:], strict=True)
        if values is not None and (fault := row_fault(line, values, headers, raw))
    ]
    return [fault for _, fault in sorted(faults, key=lambda item: item[0])]


def _map_cp1a(shown: list[str], add: Callable[..., None]) -> None:
    headers, rows = table(section(shown, "Company, business and revenue model"))

    # Live handoffs may prefix these labels with stable evidence-row IDs.
    # Normalize only selection; add() retains the literal label and source line.
    def business_label(row: tuple[int, str, list[str]]) -> str:
        return re.sub(r"^C\d+\s+", "", plain(row[2][0]))

    company_rows = [r for r in rows if business_label(r) == "Company description"]
    if len(company_rows) != 1:
        raise ValueError("CP-1A: expected the company-description row")
    add("company_description", "Company", headers, company_rows, company=True)
    mix_names = {
        "Product mix",
        "Revenue-channel estimate",
        "Aftermarket margin/stability characterization",
        "End markets / concentration",
    }
    add(
        "revenue_business_mix",
        "Revenue and business mix",
        headers,
        [r for r in rows if business_label(r) in mix_names],
    )
    add(
        "operating_model",
        "Operating model",
        headers,
        [r for r in rows if business_label(r) not in mix_names | {"Company description"}],
    )
    for heading, table_id, prose in (
        ("Ownership and control", "ownership_register", False),
        ("Transaction and capital allocation summary", "transaction_summary", True),
        ("Timeline and governance behavior (absorbed CP-2C)", "events_timeline", True),
    ):
        headers, rows = table(section(shown, heading))
        add(table_id, heading, headers, rows, prose=prose)


def _map_cp2(
    shown: list[str],
    prose_rows: Callable[[str, str, str], None],
    add: Callable[..., None],
) -> list[str]:
    for prefix, table_id, title in (
        ("**Assessment —", "cp2.key_findings", "Fundamental assessment"),
        ("**Thesis —", "cp2.thesis", "Thesis"),
    ):
        prose_rows(prefix, table_id, title)
    ranked = section(shown, "Ranked strengths, weaknesses and key risks")
    direction = ""
    groups: dict[str, list[tuple[int, str, list[str]]]] = {"Strengths": [], "Weaknesses": []}
    for i, line in ranked:
        if line in {"**Strengths**", "**Weaknesses**"}:
            direction = plain(line)
        elif re.match(r"\d+\. ", line) and direction:
            groups[direction].append((i, line, [direction, re.sub(r"^\d+\. ", "", line)]))
    for name, rows in groups.items():
        if not rows:
            raise ValueError(f"CP-2: missing ranked {name}")
        add(f"cp2.{name.lower()}", name, ["Item", "Text"], rows)
    # The shipped CP-2 bindings hold strengths and weaknesses only; the rated key-risk line
    # is kept literally among the module's limitations rather than dropped.
    return [plain(line) for _, line in ranked if line.startswith("**Key risks")]


def mapped_module(module_id: str, raw: bytes) -> tuple[ModuleView, Source]:
    """Map this handoff revision's named sections without reinterpreting analysis."""
    text = raw.decode("utf-8")
    lines = physical_lines(text)
    if tuple(line[3:] for line in lines if line.startswith("## ")) != HEADINGS:
        raise ValueError(f"{module_id}: the six handoff headings are required once, in order")
    shown = hide_fenced(hide_comments(lines, module_id))  # sections and tables read as shown
    sha = hashlib.sha256(raw).hexdigest()
    source_id = module_id + "-handoff"
    source = Source(
        source_id=source_id,
        name=f"{module_id} model-authored Markdown handoff",
        status="ready",
        sha256=sha,
        media_type="text/markdown",
        extractor="literal-markdown-lines",
        extraction_status="complete",
        spans=tuple(
            Span(locator=f"line {i}", text=line) for i, line in enumerate(lines, 1) if line.strip()
        ),
        limitation="Model-authored analytical handoff, not a new issuer source or runtime receipt.",
    )
    facts: list[Fact] = []
    tables: list[ReportTable] = []
    key_risks: list[str] = []

    def add(  # noqa: PLR0913 - pre-existing signature (6 arguments at base)
        table_id: str,
        title: str,
        headers: list[str],
        rows: list[tuple[int, str, list[str]]],
        *,
        prose: bool = False,
        company: bool = False,
    ) -> None:
        columns = ["Content"] if prose else headers[1:]
        layouts = []
        for n, (line, _, values) in enumerate(rows):
            row_id = "company" if company else f"r{n}"
            label = plain(values[0])
            content = (
                ["; ".join(f"{plain(k)}: {plain(v)}" for k, v in zip(headers, values, strict=True))]
                if prose
                else values[1:]
            )
            ids = []
            for c, value in enumerate(content):
                cell_text = plain(value)
                fact_id = f"{table_id}.{row_id}.c{c}"
                ids.append(fact_id)
                facts.append(
                    Fact(
                        fact_id=fact_id,
                        label=label,
                        table_id=table_id,
                        row_id=row_id,
                        field=f"c{c}",
                        text=cell_text or None,
                        status="known" if cell_text else "missing",
                        limitation=None
                        if cell_text
                        else "Original handoff cell is blank; not zero",
                        value_class="source",
                        basis=(
                            "Literal content of the model-authored handoff; "
                            "no new analysis or arithmetic."
                        ),
                        citations=(
                            Citation(
                                source_id=source_id,
                                source_sha256=sha,
                                locator=f"line {line}",
                                quote=lines[line - 1],
                            ),
                        ),
                    )
                )
            layouts.append(TableRow(row_id=row_id, label=label, fact_ids=tuple(ids)))
        tables.append(
            ReportTable(
                table_id=table_id,
                title=title,
                columns=tuple(
                    TableColumn(field=f"c{c}", label=plain(name)) for c, name in enumerate(columns)
                ),
                rows=tuple(layouts),
                row_header=plain(headers[0]),
            )
        )

    def prose_rows(prefix: str, table_id: str, title: str) -> None:
        found = [(i, line) for i, line in enumerate(shown, 1) if line.startswith(prefix)]
        if len(found) != 1:
            raise ValueError(f"{module_id}: expected one {prefix}")
        i, line = found[0]
        add(table_id, title, ["Item", "Text"], [(i, line, [title, line])])

    if module_id == "CP-1":
        headers, rows = table(section(shown, "T4.10 — Source-supported dashboard"))
        add(
            "evidence-trace",
            "Historical dashboard — USD millions; qualifications retained",
            headers,
            rows,
        )
        gap_id = "T4.12"
    elif module_id == "CP-1A":
        _map_cp1a(shown, add)
        gap_id = "gaps_ledger"
    else:
        key_risks = _map_cp2(shown, prose_rows, add)
        gap_id = "T2.12"
    headers, gaps = table(section(shown, "Gaps"))
    add(gap_id, "Gaps and restrictions from the handoff", headers, gaps)
    descriptor = next(m for m in modules() if m.module_id == module_id)
    return ModuleView(
        module_id=module_id,
        title=descriptor.title,
        aliases=descriptor.aliases,
        status="candidate",
        artifact_sha256=sha,
        facts=tuple(facts),
        tables=tuple(tables),
        limitations=(
            source.limitation or "",
            *tuple(plain("; ".join(values)) for _, _, values in gaps),
            *key_risks,
        ),
    ), source


def prepare(manifest: Path) -> tuple[View, ReportView, dict[str, bytes]]:
    request = DeliveryRequest.model_validate_json(manifest.read_bytes())
    if set(request.handoffs) != {"CP-1", "CP-1A", "CP-2"}:
        raise ValueError("This adapter requires CP-1, CP-1A and CP-2 handoffs")
    if (
        request.run.pathway != "credit_snapshot"
        or request.run.requested_modules != PUBLIC_S1A_MODULES
        or request.run.case_kind != "public"
    ):
        raise ValueError("This adapter supports only the public five-section snapshot")
    module_views = []
    sources = []
    copies = {}
    for module_id, spec in request.handoffs.items():
        raw = (manifest.parent / spec.path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != spec.sha256:
            raise ValueError(f"Changed handoff: {module_id}")
        if not names_issuer(raw.decode(), (request.run.issuer_name,)):
            raise ValueError(f"Issuer name is not established in {module_id}")
        module, source = mapped_module(module_id, raw)
        module_views.append(module)
        sources.append(source)
        copies[f"{module_id}.md"] = raw
    if request.model is None:
        module_views.append(
            ModuleView(
                module_id="CP-MODEL",
                title="Model publication",
                aliases=(),
                status="blocked",
                limitations=(
                    (
                        "CP-MODEL HTML/chart/calculation-JSON publication has not run. "
                        "This narrative snapshot does not replace it."
                    ),
                ),
            )
        )
        maps = SHIPPED_MAPS
    else:
        from deploy_workflow.model_handoff_delivery import build_model

        inputs = model_inputs(request.model, request.handoffs)
        raw_inputs = {
            key: (manifest.parent / spec.path).read_bytes() for key, spec in inputs.items()
        }
        publication = build_model(request.run, inputs, raw_inputs, request.model)
        module_views.append(publication.module)
        sources.extend(publication.sources)
        copies.update(publication.files)
        maps = tuple(m for m in SHIPPED_MAPS if m.module_id != "CP-MODEL") + (
            BindingMap(
                module_id="CP-MODEL",
                entries=tuple(
                    Binding(
                        fact_coord=FactCoord(module_id="CP-MODEL", table_id=t.table_id),
                        block_id="evidence",
                        cell_slot="model-" + t.table_id,
                        unit_class="text",
                    )
                    for t in publication.module.tables
                ),
            ),
        )
    view = View(
        run=request.run, mode="candidate", modules=tuple(module_views), sources=tuple(sources)
    )
    preset = next(p for p in pathways() if p.id == "credit_snapshot")
    pathway = preset.model_copy(
        update={"blocks": SECTIONS, "requested_modules": PUBLIC_S1A_MODULES}
    )
    report = build(view, pathway, maps)
    if any(block.state not in {"populated", "collapsed"} for block in report.blocks):
        raise ValueError("The five requested sections must contain actual handoff content")
    return view, report, copies


def with_receipt(files: dict[str, bytes], record: dict[str, object]) -> dict[str, bytes]:
    """Return `files` plus the `delivery.json` receipt: `record` then each file's SHA-256."""
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}
    return {
        **files,
        "delivery.json": (json.dumps({**record, "files": hashes}, indent=2) + "\n").encode(),
    }


def delivery_files(manifest: Path) -> dict[str, bytes]:
    """Build the exact publication bytes without writing or executing analysis."""
    request = DeliveryRequest.model_validate_json(manifest.read_bytes())
    if request.layout is not None:
        from deploy_workflow.markdown_delivery import markdown_files

        return markdown_files(request, manifest.parent)
    view, report, copies = prepare(manifest)
    has_model = "model.html" in copies
    files = {
        **copies,
        "view.json": view.__pydantic_serializer__.to_json(view, indent=2),
        "report-view.json": report.__pydantic_serializer__.to_json(report, indent=2),
    }
    record: dict[str, object] = {
        "kind": "manual_handoff_delivery",
        "scope": (*SECTIONS, "HTML Model", "charts", "calculation JSON") if has_model else SECTIONS,
        "analytical_runtime_executed": False,
        "cp_model_published": has_model,
    }
    if request.signal_authority_schema is not None:
        record["signal_authority_schema"] = request.signal_authority_schema
    if request.signal_authority is not None:
        record["signal_authority"] = request.signal_authority
    return with_receipt(files, record)


def verify_files(destination: Path, expected: dict[str, bytes]) -> Path:
    """Check an exact flat publication, including its receipt, without repairing it; return the
    receipt's path."""
    if {p.name for p in destination.iterdir()} != set(expected):
        raise ValueError("delivery_files: publication file set differs")
    for name, raw in expected.items():
        if (destination / name).read_bytes() != raw:
            raise ValueError(f"delivery_changed: {name}")
    return destination / "delivery.json"


def verify_delivery(manifest: Path, destination: Path) -> Path:
    """Reconstruct and compare every requested file, including the completion record."""
    return verify_files(destination, delivery_files(manifest))


def comparison_files(
    run: Run,
    response: bytes,
    inputs: dict[str, str],
    *,
    signal_authority_schema: str | None = None,
    signal_authority: Mapping[str, object] | None = None,
) -> dict[str, bytes]:
    """Publish the checked CP-8 answer; input hashes retain prior/current lineage."""
    response_sha = hashlib.sha256(response).hexdigest()
    from deploy_vii.report_view import _refs_by_fact, _slot
    from deploy_workflow.model_handoff_delivery import literal_tables

    source, facts, tables, _ = literal_tables("CP-8", response, response_sha)
    titles: dict[str | None, str] = {
        "Bundle": "Selected prior and current publications",
        "Dimension": "Eight requested comparison dimensions",
        "Section": "All five narrative sections",
        "Restriction": "Continuing limitations",
    }
    tables = [t.model_copy(update={"title": titles.get(t.row_header, t.title)}) for t in tables]
    comparisons = [t for t in tables if t.row_header == "Dimension"]
    if (
        len(comparisons) != 1
        or len(comparisons[0].rows) != 8
        or {row.label for row in comparisons[0].rows}
        != {
            "Values",
            "Periods",
            "Assumptions",
            "Conclusions",
            "Sources",
            "Limitations",
            "Output scope",
            "Presentation",
        }
    ):
        raise ValueError(
            "cp8_dimensions: one comparison table, its first column headed `Dimension`, must "
            "have exactly eight rows labelled Values, Periods, Assumptions, Conclusions, "
            "Sources, Limitations, Output scope, Presentation"
        )
    if len(comparisons[0].columns) < 2 or any(
        f.status != "known" for f in facts if f.table_id == comparisons[0].table_id
    ):
        raise ValueError("cp8_dimensions: explain both sides, including explicit absence or gaps")
    module = ModuleView(
        module_id="CP-8",
        title="Run deliverable comparison",
        aliases=(),
        status="candidate",
        artifact_sha256=response_sha,
        facts=tuple(facts),
        tables=tuple(tables),
        limitations=(
            (
                "Checked deliverable comparison, not investment-decision calibration "
                "or fresh issuer underwriting."
            ),
        ),
    )
    view = View(
        run=run,
        mode="candidate",
        modules=(module,),
        sources=(source,),
        analytical_qualification="partial",
        native_host_qualification="unrun",
    )
    pathway = next(p for p in pathways() if p.id == run.pathway).model_copy(
        update={
            "title": "Run deliverable comparison",
            "question": "What changed between the prior and current deliverables?",
            "requested_modules": ("CP-8",),
            "blocks": ("what-changed",),
        }
    )
    entries = tuple(
        Binding(
            fact_coord=FactCoord(module_id="CP-8", table_id=t.table_id),
            block_id="what-changed" if t == comparisons[0] else "evidence",
            cell_slot=t.table_id,
            unit_class="text",
        )
        for t in tables
    )
    report = build(view, pathway, (BindingMap(module_id="CP-8", entries=entries),))
    primary = _slot(
        next(e for e in entries if e.block_id == "what-changed"),
        module,
        _refs_by_fact(report.index),
    )
    report = ReportView.model_validate_json(
        report.model_copy(
            update={
                "blocks": tuple(
                    b.model_copy(
                        update={
                            "kind": "dense",
                            "lines": (),
                            "rows": primary.rows,
                            "columns": primary.columns,
                            "row_header": primary.row_header,
                            "title": "Changes across the eight requested dimensions",
                            "owner": "CP-8",
                            "full_analysis_route": "CP-8",
                            "width": "full",
                        }
                    )
                    for b in report.blocks
                )
            }
        ).model_dump_json()
    )
    if any(b.state not in {"populated", "collapsed"} for b in report.blocks):
        raise ValueError("cp8_delivery: comparison must contain actual checked content")
    scope = (
        "Comparison of the explicitly selected prior and current delivery bundles. "
        "Latest local publication does not imply current issuer evidence. "
        "No decision history, returns, new issuer analysis or Excel output. "
        "Limitations and exact source bindings remain in the CP-8 handoff."
    )
    files = {
        "CP-8.md": response,
        "view.json": view.__pydantic_serializer__.to_json(view, indent=2),
        "report-view.json": report.__pydantic_serializer__.to_json(report, indent=2),
        "comparison-inputs.json": (json.dumps(inputs, sort_keys=True, indent=2) + "\n").encode(),
    }
    receipt: dict[str, object] = {
        "kind": "checked_deliverable_comparison",
        "scope": scope,
        "analytical_runtime_executed": False,
    }
    if signal_authority_schema is not None:
        receipt["signal_authority_schema"] = signal_authority_schema
    if signal_authority is not None:
        receipt["signal_authority"] = signal_authority
    return with_receipt(files, receipt)


def deliver(manifest: Path, destination: Path) -> Path:
    """Write a new publication. A forecast (CP-2G's, or CP-1's layer-1 block) is refused where
    `delivery_files` would still re-derive it for an earlier delivery
    (`cpos_forecast.require_stated_scale`)."""
    request = DeliveryRequest.model_validate_json(manifest.read_bytes())
    files = delivery_files(manifest)
    if request.forecast:
        from deploy_workflow.owners.cpos_forecast import require_stated_scale

        source = "CP-2G" if "CP-2G" in request.handoffs else "CP-1"
        require_stated_scale(files["CP-1.md"], files[f"{source}.md"], source)
    destination.mkdir(parents=True, exist_ok=False)
    for name, raw in files.items():
        (destination / name).write_bytes(raw)
    return destination / "delivery.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        print(f"delivery_files: the output folder already exists: {args.output}", file=sys.stderr)
        raise SystemExit(2)
    print(deliver(args.manifest, args.output))


if __name__ == "__main__":
    main()
