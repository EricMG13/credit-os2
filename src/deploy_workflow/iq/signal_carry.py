"""Carry Signal entitlements with IQ content and verify them before model use."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final, Literal

from deploy_workflow.iq.outbound import Label, is_session_id
from deploy_workflow.iq.safelog import error_frames
from deploy_workflow.signal import ai_ledger

CAUSE = "a source is no longer permitted"
HOLDER_KINDS = ("session", "message", "memory", "subagent", "draft")
WITHHELD_TOOLS: Final = frozenset({"signal_search", "signal_item", "rv_book_rows"})
SG3_WITNESSED: Final = False

_LOGGER = logging.getLogger(__name__)
_STORE_ID = re.compile(r"[0-9a-f]{16}")
_SURROGATE = re.compile(r"[\ud800-\udfff]")


class InvalidSourceTypeError(TypeError, ValueError):
    """A TypeError for a non-Carried source that stays a ValueError for existing callers."""


def _require_store_id(value: object) -> None:
    if type(value) is not str or _STORE_ID.fullmatch(value) is None:
        raise ValueError("invalid Signal store identity")


def _sqlite_int(value: object) -> bool:
    return type(value) is int and -(2**63) <= value < 2**63


def _sqlite_text(value: object) -> bool:
    return type(value) is str and _SURROGATE.search(value) is None


@dataclass(frozen=True)
class Holder:
    kind: str
    id: int | str

    def __post_init__(self) -> None:
        if type(self.kind) is not str or self.kind not in HOLDER_KINDS:
            raise ValueError("invalid Signal holder")
        valid = is_session_id(self.id) if self.kind == "session" else _sqlite_int(self.id)
        if not valid:
            raise ValueError("invalid Signal holder")


def _key(holder: Holder) -> str:
    """The text a holder is stored and looked up by: a session's id, or an integer's digits."""
    return holder.id if type(holder.id) is str else str(holder.id)


@dataclass(frozen=True)
class Carried:
    source_id: int
    source_kind: str
    source_url: str
    used_excerpt: bool
    ai_epoch: int
    excerpt_epoch: int
    store_id: str

    def __post_init__(self) -> None:
        _require_store_id(self.store_id)
        if not (
            _sqlite_int(self.source_id)
            and _sqlite_text(self.source_kind)
            and _sqlite_text(self.source_url)
            and type(self.used_excerpt) is bool
            and _sqlite_int(self.ai_epoch)
            and _sqlite_int(self.excerpt_epoch)
        ):
            raise ValueError("invalid Signal source record")

    def admitted(self) -> ai_ledger.AdmittedSource:
        return ai_ledger.AdmittedSource(
            self.source_id,
            self.source_kind,
            self.source_url,
            self.used_excerpt,
            self.ai_epoch,
            self.excerpt_epoch,
        )


def from_admitted(source: ai_ledger.AdmittedSource, store_id: str) -> Carried:
    if not isinstance(source, ai_ledger.AdmittedSource):
        raise TypeError("invalid Signal source record")
    return Carried(
        source.source_id,
        source.source_kind,
        source.source_url,
        source.used_excerpt,
        source.ai_epoch,
        source.excerpt_epoch,
        store_id,
    )


@dataclass(frozen=True)
class ToolResult:
    label: Label
    text: str
    sources: tuple[Carried, ...]
    origin: Literal["host", "sandbox"]


class NoLongerPermitted(Exception):
    def __init__(self, *, confirmed: bool) -> None:
        super().__init__(CAUSE)
        self.confirmed = confirmed


# Skip duplicates before the append-only table's replacement guard sees an insert.
_INSERT = """
INSERT INTO signal_carry (
    holder_kind, holder_id, source_id, source_kind, source_url, used_excerpt,
    ai_epoch, excerpt_epoch, store_id, at
)
WITH incoming (
    holder_kind, holder_id, source_id, source_kind, source_url, used_excerpt,
    ai_epoch, excerpt_epoch, store_id, at
) AS (VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?))
SELECT incoming.* FROM incoming
WHERE NOT EXISTS (
    SELECT 1 FROM signal_carry AS existing
    WHERE (existing.holder_kind, existing.holder_id, existing.store_id, existing.source_id,
           existing.source_kind, existing.source_url, existing.used_excerpt,
           existing.ai_epoch, existing.excerpt_epoch)
        = (incoming.holder_kind, incoming.holder_id, incoming.store_id, incoming.source_id,
           incoming.source_kind, incoming.source_url, incoming.used_excerpt,
           incoming.ai_epoch, incoming.excerpt_epoch)
)
"""


def _rows(holder: Holder, sources: Iterable[Carried], at: str) -> Iterator[tuple[str | int, ...]]:
    for source in sources:
        yield (
            holder.kind,
            _key(holder),
            source.source_id,
            source.source_kind,
            source.source_url,
            int(source.used_excerpt),
            source.ai_epoch,
            source.excerpt_epoch,
            source.store_id,
            at,
        )


def carry(
    db: sqlite3.Connection, holder: Holder, sources: Iterable[Carried], *, now: datetime
) -> None:
    """Append newly carried records in the caller's transaction."""
    db.executemany(_INSERT, _rows(holder, sources, now.isoformat()))


def carried(db: sqlite3.Connection, holders: Iterable[Holder]) -> tuple[Carried, ...]:
    """Return distinct records in insertion order across the selected holders."""
    keys = [(holder.kind, _key(holder)) for holder in holders]
    if not keys:
        return ()
    rows = db.execute(
        """
        SELECT source_id, source_kind, source_url, used_excerpt, ai_epoch, excerpt_epoch, store_id
        FROM signal_carry
        WHERE (holder_kind, holder_id) IN (
            SELECT json_extract(value, '$[0]'), json_extract(value, '$[1]') FROM json_each(?)
        )
        ORDER BY rowid
        """,
        (json.dumps(keys),),
    )
    return tuple(
        dict.fromkeys(Carried(row[0], row[1], row[2], bool(row[3]), *row[4:]) for row in rows)
    )


def copy(db: sqlite3.Connection, source: Holder, target: Holder, *, now: datetime) -> int:
    """Copy a holder's records in the caller's transaction and count new rows."""
    records = carried(db, (source,))
    return db.executemany(_INSERT, _rows(target, records, now.isoformat())).rowcount


def open_signal_ro(root: Path) -> sqlite3.Connection:
    """Open the current Signal store without creating a missing database."""
    path = (root / "signal" / "signal.db").absolute()
    try:
        path.stat()
    except FileNotFoundError:
        raise NoLongerPermitted(confirmed=False) from None
    except OSError as error:
        error_frames(_LOGGER, "Signal store stat", error)
        raise NoLongerPermitted(confirmed=False) from None
    db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def check(signal_db: sqlite3.Connection, sources: Sequence[Carried]) -> None:
    """Verify every source and its store identity against one Signal snapshot."""
    if not sources:
        return
    by_store: dict[str, list[ai_ledger.AdmittedSource]] = {}
    for source in sources:
        if not isinstance(source, Carried):
            raise InvalidSourceTypeError("invalid Signal source record")
        store_id = source.store_id
        _require_store_id(store_id)
        by_store.setdefault(store_id, []).append(source.admitted())
    signal_db.execute("BEGIN")
    try:
        for expected, records in by_store.items():
            ai_ledger.verify_sources(signal_db, expected, tuple(records))
    except ai_ledger.SourceRevoked as error:
        raise NoLongerPermitted(confirmed=True) from error
    finally:
        signal_db.execute("ROLLBACK")


@dataclass(frozen=True)
class Release:
    """Signal permits release."""


@dataclass(frozen=True)
class Withhold:
    cause: str
    confirmed: bool


def before_send(root: Path, sources: Sequence[Carried]) -> None:
    """Refuse a send if the current Signal store cannot vouch for its sources."""
    if not sources:
        return
    try:
        with closing(open_signal_ro(root)) as signal_db:
            check(signal_db, sources)
    except sqlite3.Error as error:
        error_frames(_LOGGER, "Signal permission check", error)
        raise NoLongerPermitted(confirmed=False) from None


def before_release(root: Path, sources: Sequence[Carried]) -> Release | Withhold:
    """Check the complete set of sources before handing off a tool result."""
    try:
        before_send(root, sources)
    except NoLongerPermitted as error:
        return Withhold(CAUSE, error.confirmed)
    return Release()


def close(
    db: sqlite3.Connection, session_id: str, message_id: int | None, *, now: datetime
) -> None:
    """Record the first close in the caller's transaction."""
    if not is_session_id(session_id) or (message_id is not None and not _sqlite_int(message_id)):
        raise ValueError("invalid Signal holder")
    db.execute(
        """
        INSERT INTO signal_closed (session_id, message_id, at)
        SELECT ?, ?, ? WHERE NOT EXISTS (SELECT 1 FROM signal_closed WHERE session_id = ?)
        """,
        (session_id, message_id, now.isoformat(), session_id),
    )


def closed(db: sqlite3.Connection, session_id: str) -> bool:
    if not is_session_id(session_id):
        raise ValueError("invalid Signal holder")
    row = db.execute("SELECT 1 FROM signal_closed WHERE session_id = ?", (session_id,)).fetchone()
    return row is not None


def registrable(name: str) -> bool:
    return SG3_WITNESSED or name not in WITHHELD_TOOLS


def loadable(db: sqlite3.Connection, holders: Iterable[Holder]) -> tuple[Holder, ...]:
    """Hide any holder that carries Signal material until the runtime is witnessed."""
    if SG3_WITNESSED:
        return tuple(holders)
    sql = "SELECT 1 FROM signal_carry WHERE holder_kind = ? AND holder_id = ? LIMIT 1"
    return tuple(
        holder
        for holder in holders
        if db.execute(sql, (holder.kind, _key(holder))).fetchone() is None
    )
