"""The one function every IQ tool result passes through before the model sees it."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass

from deploy_workflow.iq import chat, holds
from deploy_workflow.iq.chat import Cite, Labelled
from deploy_workflow.iq.spend import _MAX_SQLITE_INTEGER, TOO_LONG, Hold

LABEL_CAUSE = "reading this would turn the chat private"
FILE_REPLACED = "That file was replaced. Read the new one."
_CAP = "cap"


@dataclass(frozen=True)
class Released:
    text: str
    count: int


@dataclass(frozen=True)
class Held:
    cause: str


def _files_are_current(
    db: sqlite3.Connection,
    session_id: str,
    cites: tuple[Cite, ...],
    *,
    session_label: str = "public",
) -> bool:
    file_ids: set[int] = set()
    for cite in cites:
        if cite.file_id is not None:
            if type(cite.file_id) is not int or not 1 <= cite.file_id <= _MAX_SQLITE_INTEGER:
                return False
            file_ids.add(cite.file_id)
    for file_id in file_ids:
        row = db.execute(
            "SELECT session_id, state, mark FROM files WHERE id = ?", (file_id,)
        ).fetchone()
        if row is None or row["session_id"] != session_id or row["state"] != "attached":
            return False
        if session_label != "private" and row["mark"] != "public":
            return False
    return True


def _store_cites(db: sqlite3.Connection, message_id: int, cites: tuple[Cite, ...]) -> None:
    if not cites:
        return
    (stored,) = db.execute("SELECT cites FROM messages WHERE id = ?", (message_id,)).fetchone()
    merged = [*json.loads(stored), *(asdict(cite) for cite in cites)]
    db.execute("UPDATE messages SET cites = ? WHERE id = ?", (json.dumps(merged), message_id))


def _owner_hold(
    db: sqlite3.Connection, session_id: str, message_id: int, hold: Hold
) -> sqlite3.Row:
    owner: sqlite3.Row | None = db.execute(
        """SELECT m.session_id, m.hold_id, h.model, h.cap, h.context_tokens
            FROM messages AS m LEFT JOIN holds AS h ON h.id = m.hold_id
            WHERE m.id = ?""",
        (message_id,),
    ).fetchone()
    if owner is None or owner["session_id"] != session_id:
        raise chat.Missing("The message does not belong to the chat.")
    if (
        owner["hold_id"] is None
        or owner["model"] is None
        or type(hold.id) is not int
        or owner["hold_id"] != hold.id
        or hold.message_id != message_id
    ):
        raise chat.Missing("The hold does not belong to the message.")
    return owner


def release(
    db: sqlite3.Connection, session_id: str, message_id: int, result: Labelled, hold: Hold
) -> Released | Held:
    """Release a labelled tool result into the chat, or hold it and write nothing."""
    with chat._savepoint(db):
        owner = _owner_hold(db, session_id, message_id, hold)
        current = chat.session(db, session_id)
        # the stored hold, not the caller's copy, sets the cap, model and context ceiling
        if not _files_are_current(db, session_id, result.cites, session_label=current.label):
            result = Labelled(FILE_REPLACED, "public")
        # a label that is present and not recognised is private (D1197, D1198)
        if result.label != "public" and current.label == "public":
            return Held(LABEL_CAUSE)
        size = len(result.text.encode("utf-8"))
        if not holds.fits(owner["model"], current.context_bytes + size, owner["context_tokens"]):
            return Held(TOO_LONG)
        count = chat.authorise(db, message_id, owner["cap"])
        if count is None:
            return Held(_CAP)
        _store_cites(db, message_id, result.cites)
        chat.add_context(db, session_id, size)
        return Released(result.text, count)
