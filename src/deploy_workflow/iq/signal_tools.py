"""Read Signal stories and their entitlements for IQ's withheld tools."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from deploy_workflow.iq import signal_carry
from deploy_workflow.iq.outbound import json_value
from deploy_workflow.iq.safelog import error_frames
from deploy_workflow.iq.signal_carry import Carried, NoLongerPermitted, ToolResult
from deploy_workflow.signal import ai_ledger, store

SEARCH_TOOL = "signal_search"
ITEM_TOOL = "signal_item"
MAX_LIMIT = 20
DEFAULT_LIMIT = 8
SUMMARY_CHARS = 300
MAX_QUERY_CHARS = 400

_LOGGER = logging.getLogger(__name__)
_TOKEN = re.compile(r"[A-Za-z0-9]{2,}")


def _ts_parts(expr: str) -> tuple[str, str]:
    rest = f"substr({expr}, 21)"
    z_pos = f"instr(upper({rest}), 'Z')"
    pos = (
        f"CASE WHEN {z_pos} > 0 THEN {z_pos}"
        f" WHEN instr({rest}, '+') > 0 THEN instr({rest}, '+')"
        f" ELSE instr({rest}, '-') END"
    )
    return rest, pos


def _whole_second(expr: str) -> str:
    rest, pos = _ts_parts(expr)
    tz = f"CASE WHEN ({pos}) > 0 THEN substr({rest}, {pos}) ELSE '' END"
    return (
        f"CASE WHEN substr({expr}, 20, 1) = '.' "
        f"THEN substr({expr}, 1, 19) || ({tz}) ELSE {expr} END"
    )


def _micros(expr: str) -> str:
    rest, pos = _ts_parts(expr)
    digits = f"CASE WHEN ({pos}) > 0 THEN substr({rest}, 1, ({pos}) - 1) ELSE {rest} END"
    return (
        f"CASE WHEN substr({expr}, 20, 1) = '.' "
        f"THEN CAST(substr(({digits}) || '000000', 1, 6) AS INTEGER) ELSE 0 END"
    )


_PUBLISHED_SEC = f"datetime({_whole_second('s.published_at')})"
_PUBLISHED_US = _micros("s.published_at")
_CUTOFF_SEC = f"datetime({_whole_second('?1')})"
_CUTOFF_US = _micros("?1")
_ELIGIBLE_HEAD = (
    "SELECT s.id FROM stories s JOIN sources src ON src.id = s.source_id\n"
    "WHERE src.state = 'approved' AND src.kind NOT IN ('filing', 'market')\n"
    "  AND src.ai_permitted = 1\n"
)
_ELIGIBLE_CUTOFF = f"  AND ({_PUBLISHED_SEC}, {_PUBLISHED_US}) <= ({_CUTOFF_SEC}, {_CUTOFF_US})\n"
_ELIGIBLE_PARTS: tuple[str, ...] = (_ELIGIBLE_HEAD, _ELIGIBLE_CUTOFF)
_ELIGIBLE_IDS = "".join(_ELIGIBLE_PARTS)
_MATCH_TERM = """
  AND (s.title LIKE ? OR (
      (src.kind != 'vendor_email' OR src.shared_excerpt_permitted = 1) AND s.summary LIKE ?
  ))
"""
_SEARCH_ORDER = f" ORDER BY {_PUBLISHED_SEC} DESC, {_PUBLISHED_US} DESC, s.id DESC LIMIT ?"


class ToolRefused(Exception):
    def __init__(self, code: Literal["bad_ask", "not_found", "rv_unavailable"]) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Item:
    story_id: int
    title: str
    summary: str
    link: str
    source: str
    carried: Carried


def _cutoff(now: datetime) -> str:
    if type(now) is not datetime or now.tzinfo is None:
        raise ValueError("now must be a timezone-aware datetime")
    try:
        cutoff = now.astimezone(UTC).isoformat() if now.utcoffset() is not None else None
    except (ValueError, OverflowError, TypeError):
        cutoff = None
    if cutoff is None:
        raise ValueError("now must be a timezone-aware datetime")
    return cutoff


def _item(row: sqlite3.Row, store_id: str) -> Item:
    sid, kind, url, excerpt_allowed, ai_epoch, excerpt_epoch = ai_ledger.story_policy_fields(row)
    vendor = kind == store.VENDOR_EMAIL
    summary = "" if vendor and not excerpt_allowed else row["summary"][:SUMMARY_CHARS]
    link = "" if vendor else row["link"]
    used_excerpt = vendor and bool(summary.strip())
    record = Carried(sid, kind, url, used_excerpt, ai_epoch, excerpt_epoch, store_id)
    return Item(row["id"], row["title"], summary, link, row["source"], record)


def _read(root: Path, suffix: str, parameters: tuple[str | int, ...]) -> tuple[Item, ...]:
    if not isinstance(root, Path):
        raise ToolRefused("bad_ask")
    try:
        with closing(signal_carry.open_signal_ro(root)) as db:
            db.execute("BEGIN")
            try:
                store_id = ai_ledger.store_id(db)
                ids = [row[0] for row in db.execute(_ELIGIBLE_IDS + suffix, parameters)]
                rows = ai_ledger.live_story_rows(db, ids)
                return tuple(
                    _item(rows[sid], store_id) for sid in ids if ai_ledger.row_ai_ok(rows.get(sid))
                )
            finally:
                db.rollback()
    except NoLongerPermitted as error:
        # The opener already reports operational failures through the safe logger.
        confirmed = error.confirmed
    except (sqlite3.Error, TypeError, ValueError) as error:
        # ValueError includes StoreError and malformed stored entitlement fields.
        error_frames(_LOGGER, "Signal story read", error)
        confirmed = False
    raise NoLongerPermitted(confirmed=confirmed)


def search(root: Path, query: str, *, limit: int, now: datetime) -> tuple[Item, ...]:
    """Read the newest matching, permitted stories at the supplied time."""
    cutoff = _cutoff(now)
    if type(query) is not str or not 1 <= len(query) <= MAX_QUERY_CHARS or not json_value(query):
        raise ToolRefused("bad_ask")
    if type(limit) is not int or not 1 <= limit <= MAX_LIMIT:
        raise ToolRefused("bad_ask")
    tokens = _TOKEN.findall(query)[:6]
    if not tokens:
        raise ToolRefused("bad_ask")
    matches = tuple(f"%{token}%" for token in tokens for _ in range(2))
    return _read(root, _MATCH_TERM * len(tokens) + _SEARCH_ORDER, (cutoff, *matches, limit))


def item(root: Path, story_id: int, *, now: datetime) -> Item:
    """Read a single story using the same permission and time rules as search."""
    cutoff = _cutoff(now)
    if type(story_id) is not int or not -(2**63) <= story_id < 2**63:
        raise ToolRefused("bad_ask")
    items = _read(root, " AND s.id = ?", (cutoff, story_id))
    if not items:
        raise ToolRefused("not_found")
    return items[0]


def _payload(found: Item) -> dict[str, str | int]:
    return {
        "link": found.link,
        "source": found.source,
        "story_id": found.story_id,
        "summary": found.summary,
        "title": found.title,
    }


def handle_search(root: Path, arguments: object, *, now: datetime) -> ToolResult:
    if type(arguments) is not dict or any(type(key) is not str for key in arguments):
        raise ToolRefused("bad_ask")
    if arguments.keys() not in ({"query"}, {"query", "limit"}):
        raise ToolRefused("bad_ask")
    items = search(root, arguments["query"], limit=arguments.get("limit", DEFAULT_LIMIT), now=now)
    text = json.dumps(
        [_payload(found) for found in items],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return ToolResult("private", text, tuple(found.carried for found in items), "host")


def handle_item(root: Path, arguments: object, *, now: datetime) -> ToolResult:
    if type(arguments) is not dict or any(type(key) is not str for key in arguments):
        raise ToolRefused("bad_ask")
    if arguments.keys() != {"story_id"}:
        raise ToolRefused("bad_ask")
    found = item(root, arguments["story_id"], now=now)
    text = json.dumps(_payload(found), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return ToolResult("private", text, (found.carried,), "host")
