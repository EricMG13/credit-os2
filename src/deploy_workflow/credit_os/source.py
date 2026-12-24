"""Reading retained files: bounded bytes, Markdown handoffs parsed into sections, dates.

Part of the library's store (`credit_os.store`, which re-exports every name here).
"""

import datetime
import errno
import hashlib
import json
import math
import os
import re
import stat
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Never

from deploy_vii.markdown_comments import open_comment_scan

HANDOFF_NAME = re.compile(r"CP-[A-Z0-9]+")
MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_PROJECTION_AUTHORITY = frozenset({"document_coverage", "grounding_review", "grounding_claims"})
_FRONT_FIELD = re.compile(r"^([\w-]+):")


def valid_date(text: str) -> bool:
    """A real YYYY-MM-DD calendar date (not merely that shape)."""
    try:
        return bool(ISO_DATE.fullmatch(text)) and bool(datetime.date.fromisoformat(text))
    except ValueError:
        return False


def display_date(iso: Any) -> Any:
    """`31 December 2024` for a valid YYYY-MM-DD calendar date; any other text unchanged."""
    if not isinstance(iso, str) or not ISO_DATE.fullmatch(iso):
        return iso
    try:
        day = datetime.date.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def physical_lines(text: str) -> list[str]:
    """The text's lines split on newlines only (`\\r\\n` and a lone `\\r` count as one), as
    delivery's `physical_lines` does, so a "line N" citation is the line a reader opens."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not lines[-1]:
        lines.pop()
    return lines


EQUITY_HEADERS = [
    "Reported equity movement",
    "Common shares (individual)",
    "Common stock par",
    "APIC",
    "Accumulated deficit",
    "Accumulated other comprehensive loss",
    "Treasury shares (individual)",
    "Treasury stock value",
    "Noncontrolling interests",
    "Total",
]


def equity_block(lines: list[str], i: int) -> tuple[dict[str, Any], int]:
    """The retained equity statement at `lines[i]` (the ```text fence): a delimited
    transcription, not prose. Its explicitly supplied column order governs this table."""
    start = i + 1
    rows = []
    i += 1
    while i < len(lines) and lines[i] != "```":
        label, values = lines[i].split(":", 1)
        row = [label] + [c.strip() for c in values.split("|")]
        if len(row) != len(EQUITY_HEADERS):
            raise ValueError(f"Malformed equity transcription at {i + 1}")
        rows.append({"line": i + 1, "cells": row})
        i += 1
    if i == len(lines):
        raise ValueError("Unclosed equity transcription")
    block = {
        "type": "table",
        "line": start,
        "headers": list(EQUITY_HEADERS),
        "rows": rows,
        "financial": True,
    }
    return block, i + 1


# The launcher's acceptance check reads a table row the same way
# (`deploy_workflow.handoff_delivery.TABLE_ROW`): up to three leading spaces, trailing whitespace
# dropped. Matched here rather than imported: this module is stdlib-only and the delivery module
# pulls in the engine's contracts and pydantic.
TABLE_ROW = re.compile(r" {0,3}(\|.*?)\s*")
SEPARATOR_ROW = re.compile(r"\|[\s:|\-]+\|")
# Only equivalent to `\|[\s:|-]*-[\s:|-]*` under `fullmatch`; the lookahead keeps it linear.
SEPARATOR_LIKE = re.compile(r"\|(?=[^-]*-)[\s:|-]*")
SEPARATOR_CELL = re.compile(r":?-+:?")
TABLE_ID_TAG = re.compile(r"^\s*<!--\s*table-id\s*:\s*([\w.:-]+?)\s*-->\s*$", re.IGNORECASE)
# A match always ends on `|`; group 1 is the (possibly empty) backslash run before it.
_PIPE_ESCAPE = re.compile(r"(?<!\\)(\\*)\|")
_UNESCAPED_TRAILING_PIPE = re.compile(r"(?<!\\)(?:\\\\)*\|\Z")


def table_row(line: str) -> str | None:
    """The row text of a line that opens with `|` after at most three spaces, else None."""
    found = TABLE_ROW.fullmatch(line)
    return None if found is None else found[1]


def source_table_cells(value: str) -> list[str]:
    """Cells of one row: one unescaped boundary pipe is dropped each side, so `||` is an
    empty cell, and odd/even backslash runs before `|` split or unescape cleanly."""
    inner = value.strip().removeprefix("|")
    cells: list[str] = []
    parts: list[str] = []
    pos = 0
    # Repeated cell values share one string. Interned strings are released when unreferenced on
    # the pinned Python (pyproject: >=3.13,<3.14); on 3.12 they would be immortal.
    for match in _PIPE_ESCAPE.finditer(inner):
        parts.append(inner[pos : match.start()])
        slashes = len(match[1])
        parts.append("\\" * (slashes // 2))
        pos = match.end()
        if slashes % 2:
            parts.append("|")
        elif pos == len(inner):
            break
        else:
            cells.append(sys.intern("".join(parts).strip()))
            parts.clear()
    parts.append(inner[pos:])
    cells.append(sys.intern("".join(parts).strip()))
    return cells


def table_block(lines: list[str], i: int) -> tuple[dict[str, Any], int]:
    """The pipe table whose header is `lines[i]`; a malformed separator or row isolates into a
    `tableError` block over the contiguous pipe rows instead of collapsing the handoff."""
    start_idx = i
    start = i + 1
    headers = source_table_cells(lines[i])
    divider = table_row(lines[i + 1]) or ""
    sep_cells = source_table_cells(divider)
    end = i + 2
    body_rows: list[tuple[int, str]] = []
    while end < len(lines) and (text := table_row(lines[end])) is not None:
        body_rows.append((end, text))
        end += 1
    raw = "\n".join(lines[start_idx:end])
    if _UNESCAPED_TRAILING_PIPE.search(divider) is None or not all(
        SEPARATOR_CELL.fullmatch(c) for c in sep_cells
    ):
        return {
            "type": "tableError",
            "line": start,
            "message": f"Malformed table separator at line {start + 1}",
            "raw": raw,
        }, end
    rows = []
    for row_idx, text in body_rows:
        row = source_table_cells(text)
        if len(row) != len(headers):
            return {
                "type": "tableError",
                "line": start,
                "message": f"Malformed table at line {row_idx + 1}",
                "raw": raw,
            }, end
        rows.append({"line": row_idx + 1, "cells": row})
    return {"type": "table", "line": start, "headers": headers, "rows": rows}, end


def _fence_close(lines: list[str], i: int) -> int | None:
    """Closing line index for a ``` fence at `lines[i]`, or None when unclosed."""
    heads = (n for n in range(i + 1, len(lines)) if lines[n].startswith(("## ", "### ")))
    stop = next(heads, len(lines))
    close = next((n for n in range(i + 1, len(lines)) if lines[n].rstrip() == "```"), None)
    if close is not None and close > stop:
        fences = [n for n in range(i + 1, len(lines)) if lines[n].startswith("```")]
        inside = [n for n in fences if n < close]
        after = [n for n in fences if n > close]
        if inside or len(after) % 2:
            return None
    return close


def text_block(lines: list[str], i: int) -> tuple[dict[str, Any], int]:
    """The paragraph starting at `lines[i]`, up to a blank line or the next structure.
    A line opening with three backticks starts a fenced block: one block up to its closing
    fence, blank lines and structure markers inside it kept. A fence closes only before the next
    `## ` or `### ` heading line, unless a closing fence follows the heading and the later fence
    lines pair up and none has an info string (a heading-looking line inside code); otherwise it
    is unclosed and is a paragraph. A fence line ends the paragraph before it."""
    start = i + 1
    if lines[i].startswith("```") and (close := _fence_close(lines, i)) is not None:
        return {
            "type": "text",
            "line": start,
            "end": close + 1,
            "text": "\n".join(lines[i : close + 1]),
        }, close + 1
    parts = [lines[i]]
    i += 1
    while (
        i < len(lines)
        and lines[i].strip()
        and not lines[i].startswith(("#", "- ", "<!-- table-id:", "```"))
        and table_row(lines[i]) is None
        and not re.match(r"\d+\. ", lines[i])
    ):
        parts.append(lines[i])
        i += 1
    return {"type": "text", "line": start, "end": i, "text": "\n".join(parts)}, i


def _clean_after_comments(line: str, text: str, *, keep_blank: bool = False) -> str:
    if text != line and text.lstrip().startswith("#"):
        text = text.strip()
    return text if text.strip() or (keep_blank and not line.strip()) else ""


def _strip_comments_and_table_ids(
    lines: list[str], start: int
) -> tuple[list[str], dict[int, str], tuple[int, int] | None]:
    """Strip HTML comments outside fenced code blocks and capture `table-id` tags by line.

    The third value is the 1-based line and 0-based column of the `<!--` of a comment never closed
    by `-->`, else None: every line after it is blank in the result, and the caller keeps the tail
    as a flagged block."""
    cleaned = list(lines)
    table_ids: dict[int, str] = {}
    i, opened, opener = start, False, (0, 0)
    while i < len(lines):
        line = lines[i]
        if opened:
            end = line.find("-->")
            text = ""
            if end >= 0:
                text, found = open_comment_scan(line[end + 3 :])
                opened = found is not None
                opener = (i + 1, end + 3 + (found or 0))
            cleaned[i] = _clean_after_comments(line, text)
            i += 1
            continue
        if line.startswith("```") and (close := _fence_close(lines, i)) is not None:
            i = close + 1
            continue
        if match := TABLE_ID_TAG.fullmatch(line):
            table_ids[i] = match[1]
            cleaned[i] = ""
            i += 1
            continue
        text, found = open_comment_scan(line)
        opened, opener = found is not None, (i + 1, found or 0)
        cleaned[i] = _clean_after_comments(line, text, keep_blank=True)
        i += 1
    return cleaned, table_ids, opener if opened else None


def unclosed_comment_message(line: int) -> str:
    """The one place the unclosed-comment fault message is written."""
    return f"An HTML comment opened at line {line} is never closed by -->"


def is_unclosed_comment_fault(block: dict[str, Any]) -> bool:
    """Whether a parsed block is the fault block `_unclosed_comment_block` builds."""
    return block.get("type") == "tableError" and block.get("message") == unclosed_comment_message(
        block.get("line", 0)
    )


def _unclosed_comment_block(raw_lines: list[str], opener: tuple[int, int]) -> dict[str, Any]:
    """The text from an unclosed `<!--` to the end of the file as a `tableError` block, the
    reported-fault block the Evidence page and trace drawer already draw."""
    line, column = opener
    tail = raw_lines[line - 1 :]
    tail[0] = tail[0][column:]
    return {
        "type": "tableError",
        "line": line,
        "message": unclosed_comment_message(line),
        "raw": "\n".join(tail),
    }


def _next_block(lines: list[str], i: int, heading: str) -> tuple[dict[str, Any], int]:
    """Parse one block inside a section starting at `lines[i]`."""
    line = lines[i]
    if line == "```text" and heading.startswith("T4.4 —"):
        return equity_block(lines, i)
    if (
        table_row(line) is not None
        and i + 1 < len(lines)
        and (divider := table_row(lines[i + 1])) is not None
        and (SEPARATOR_ROW.fullmatch(divider) or SEPARATOR_LIKE.fullmatch(divider))
    ):
        return table_block(lines, i)
    return text_block(lines, i)


def _front_matter_span(lines: list[str]) -> tuple[int, int] | None:
    first = next((n for n, line in enumerate(lines) if line.strip()), None)
    if first is None or lines[first] != "---":
        return None
    close = next((n for n in range(first + 1, len(lines)) if lines[n] == "---"), len(lines))
    return first, close


def _leading_front_matter(
    raw_lines: list[str],
) -> tuple[dict[str, Any] | None, int]:
    """Extract leading YAML front matter if closed, else `(None, 0)`."""
    span = _front_matter_span(raw_lines)
    if span is None or span[1] == len(raw_lines):
        return None, 0
    first, close = span
    # Keep line positions while excluding the raw assessment operands from the report view.
    front_lines = _public_front_matter(raw_lines[first + 1 : close])
    section: dict[str, Any] = {
        "heading": "Front matter",
        "level": 2,
        "line": first + 1,
        "blocks": [],
    }
    visible = [n for n, line in enumerate(front_lines) if line.strip()]
    if visible:
        start, end = visible[0], visible[-1] + 1
        section["blocks"].append(
            {
                "type": "text",
                "line": first + start + 2,
                "end": first + end + 1,
                "text": "\n".join(front_lines[start:end]),
            }
        )
    return section, close + 1


def _public_front_matter(lines: list[str]) -> list[str]:
    visible = []
    private = False
    for line in lines:
        if field := _FRONT_FIELD.match(line):
            private = field[1] in _PROJECTION_AUTHORITY
        elif line.split(":", 1)[0].strip() in _PROJECTION_AUTHORITY:
            private = True
        visible.append("" if private else line)
    return visible


def parse_source(text: str) -> list[dict[str, Any]]:
    """Keep every nonblank body line in one typed block with its source locator."""
    raw_lines = physical_lines(text)
    sections: list[dict[str, Any]] = []
    front, i = _leading_front_matter(raw_lines)
    if front is not None:
        sections.append(front)
    # a stray body line after the front-matter marker is not front matter: it raises
    current: dict[str, Any] | None = None
    lines, table_ids, unclosed = _strip_comments_and_table_ids(raw_lines, i)
    pending_id: str | None = None
    saw_heading = False
    while i < len(lines):
        if i in table_ids:
            pending_id, saw_heading = table_ids[i], False
            i += 1
            continue
        line = lines[i]
        heading = re.match(r"^(#{1,6}) (.+)$", line)
        if heading:
            current = {"heading": heading[2], "level": len(heading[1]), "line": i + 1, "blocks": []}
            sections.append(current)
            if pending_id is not None:
                pending_id = None if saw_heading else pending_id
                saw_heading = not saw_heading
            i += 1
        elif not line.strip():
            i += 1
        elif current is None:
            raise ValueError("Body before first heading")
        else:
            block, i = _next_block(lines, i, current["heading"])
            if block["type"] == "table" and pending_id is not None:
                block["tableId"] = pending_id
            pending_id, saw_heading = None, False
            current["blocks"].append(block)
    if unclosed is not None:
        if current is None:
            raise ValueError("Body before first heading")
        current["blocks"].append(_unclosed_comment_block(raw_lines, unclosed))
    return sections


# The one size limit for a delivered or uploaded file in this language. The Go server states the
# same 64 MiB as `maxFileBytes` (model.go); change the two together.
MODEL_FILE_LIMIT = 64 * 1024 * 1024
CHUNK = 1024 * 1024


class UnreadableFile(OSError):
    """A path that is not a plain, bounded file: absent is OSError; this is everything else."""


def regular_chunks(
    path: str | Path, follow: bool = True, limit: int = MODEL_FILE_LIMIT
) -> Iterator[bytes]:
    """The bytes of a regular file of at most `limit` bytes, in chunks.

    The kind and size are read from the open descriptor, so a path swapped for a FIFO after a
    check is still refused; the open never blocks on a FIFO.
    """
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    if not follow:
        flags |= getattr(os, "O_NOFOLLOW", 0)
        if Path(path).is_symlink():
            raise UnreadableFile("a link")
    try:
        descriptor = os.open(path, flags)
    except ValueError as error:  # An embedded NUL.
        raise UnreadableFile("an invalid path") from error
    except OSError as error:
        if not follow and error.errno == errno.ELOOP:
            raise UnreadableFile("a link") from error
        raise
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise UnreadableFile("not a regular file")
        if info.st_size > limit:
            raise UnreadableFile("over the size limit")
        handle = os.fdopen(descriptor, "rb")
    except BaseException:
        os.close(descriptor)
        raise
    with handle:
        total = 0
        while chunk := handle.read(CHUNK):
            total += len(chunk)
            if total > limit:
                raise UnreadableFile("over the size limit")
            yield chunk


def sha256(path: Path, *, follow: bool = False) -> str:
    digest = hashlib.sha256()
    for chunk in regular_chunks(path, follow=follow):
        digest.update(chunk)
    return digest.hexdigest()


def _refuse_non_finite(token: str) -> Never:
    raise ValueError(f"non-finite number {token} is not accepted")


def _finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        _refuse_non_finite(token)
    return value


def strict_loads(text: str | bytes) -> Any:
    """Reject non-finite literals and overflowing exponents so callers can name the bad file."""
    return json.loads(text, parse_constant=_refuse_non_finite, parse_float=_finite_float)


def describe(error: BaseException) -> str:
    """An error as its type and a short reason; never the repr, which can hold file bytes.

    An OSError's text holds the absolute path it failed on and the reason reaches the browser, so
    it is named by its kind alone; this module's own UnreadableFile reasons hold no path."""
    if isinstance(error, UnicodeDecodeError):
        return f"UnicodeDecodeError: {error.reason}"
    if isinstance(error, OSError) and not isinstance(error, UnreadableFile):
        return type(error).__name__
    return f"{type(error).__name__}: {str(error)[:80]}"


def sections_of(text: str) -> list[dict[str, Any]]:
    """parse_source, typed as a list of section dicts."""
    sections: list[dict[str, Any]] = parse_source(text)
    return sections


def _public_unstructured(text: str) -> str:
    """Keep fallback body and locators without exposing private front matter."""
    lines = physical_lines(text)
    span = _front_matter_span(lines)
    if span is None:
        return text
    start, end = span
    front = lines[start + 1 : end]
    visible = _public_front_matter(front)
    if visible == front:
        return text
    lines[start + 1 : end] = visible
    return "\n".join(lines) + ("\n" if text.endswith(("\n", "\r")) else "")


def structured(raw: bytes, strict: bool) -> tuple[list[dict[str, Any]], str | None]:
    """Typed blocks. In the app a handoff the parser refuses stays readable as one flagged block.

    A UTF-8 byte-order mark, which Windows editors often write, is not part of the first heading.
    """
    try:
        return sections_of(raw.decode("utf-8-sig")), None
    except ValueError as error:
        if strict:
            raise
        text = _public_unstructured(raw.decode("utf-8-sig", "replace"))
        block = {"type": "text", "line": 1, "end": text.count("\n") + 1, "text": text}
        return [{"heading": "Unstructured handoff", "level": 1, "line": 1, "blocks": [block]}], str(
            error
        )


def text_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) else None
