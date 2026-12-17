"""Read the desk's RV book for IQ's withheld row tool."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Literal

from deploy_workflow import rv_book
from deploy_workflow.iq.outbound import json_value
from deploy_workflow.iq.safelog import error_frames
from deploy_workflow.iq.signal_carry import ToolResult
from deploy_workflow.market_file import MarketFileError

ROWS_TOOL = "rv_book_rows"
DESK_COLUMNS = ("Peer 3Y DM", "Peer Basis", "DM vs Peer", "RV Signal")
MAX_ROWS = 200

_LOGGER = logging.getLogger(__name__)


class ToolRefused(Exception):
    def __init__(self, code: Literal["bad_ask", "rv_unavailable"]) -> None:
        super().__init__(code)
        self.code = code


def _require_time(now: datetime) -> None:
    if type(now) is not datetime:
        raise ValueError("now must be a timezone-aware datetime")
    try:
        offset = now.utcoffset()
    except (ValueError, OverflowError, TypeError):
        offset = None
    if offset is None:
        raise ValueError("now must be a timezone-aware datetime")


def _read(book: Path, now: datetime) -> rv_book.RvBookRead:
    try:
        return rv_book.read_rv_book(book, read_at=now)
    except MarketFileError as error:
        error_frames(_LOGGER, "RV book read", error)
    raise ToolRefused("rv_unavailable") from None


def _line(row: rv_book.RvRow) -> str:
    values = {
        name: str(cell.value)
        for name, cell in row.values.items()
        if cell.supplied and name not in DESK_COLUMNS
    }
    return json.dumps(
        {"line": row.line, "tab": row.tab, "values": values},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def handle_rows(book: Path, arguments: object, *, now: datetime) -> ToolResult:
    """Return a bounded, private view of supplied row values in workbook order."""
    _require_time(now)
    if type(arguments) is not dict or any(type(key) is not str for key in arguments):
        raise ToolRefused("bad_ask")
    if arguments.keys() != {"tab"} or not isinstance(book, Path):
        raise ToolRefused("bad_ask")
    name = arguments["tab"]
    if type(name) is not str or not json_value(name):
        raise ToolRefused("bad_ask")
    read = _read(book, now)
    try:
        rows = read.tab(name).rows
    except KeyError:
        rows = None
    if rows is None:
        raise ToolRefused("bad_ask")
    lines = [_line(row) for row in rows[:MAX_ROWS]]
    lines.append(f"rows {len(lines)} of {len(rows)}")
    return ToolResult("private", "\n".join(lines), (), "host")
