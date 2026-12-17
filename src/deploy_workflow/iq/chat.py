"""Chat records and turn writes on the caller's SQLite transaction."""

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal
from uuid import uuid4

from deploy_workflow.accounts.store import utc_text

Label = Literal["public", "private"]
RUNNING = ("saved", "sending", "streaming")
_SAVEPOINT = "iq_chat_write"


@dataclass(frozen=True)
class Cite:
    source: str
    run: str | None
    as_of: str | None
    file_id: int | None = None


@dataclass(frozen=True)
class Labelled:
    text: str
    label: Label
    cites: tuple[Cite, ...] = ()


@dataclass(frozen=True)
class Pin:
    key: str
    run: str
    digest: str
    label: Label


@dataclass(frozen=True)
class Session:
    id: str
    owner_id: int
    label: Label
    model: str
    state: str
    rev: int
    generation: int
    sdk_session_id: str | None
    context_bytes: int
    source_id: str | None


@dataclass(frozen=True)
class Message:
    id: int
    session_id: str
    seq: int
    role: str
    kind: str
    body: str
    state: str
    cause: str | None
    hold_id: int | None
    host_requests: int
    usage_events: int
    stop_requested: bool
    generation: int | None
    pins: tuple[Pin, ...]
    cites: tuple[Cite, ...]
    flags: tuple[str, ...]


@dataclass(frozen=True)
class Event:
    seq: int
    message_id: int | None
    kind: str
    body: str


@dataclass(frozen=True)
class Recovered:
    not_sent: tuple[Message, ...]
    interrupted: tuple[Message, ...]


class Missing(LookupError):
    """The session does not exist."""


class RevConflict(ValueError):
    def __init__(self, rev: int) -> None:
        super().__init__("The chat revision has changed.")
        self.rev = rev


class Running(ValueError):
    """The session has an answer in progress."""


class Closed(ValueError):
    """The session is archived."""


@dataclass(frozen=True)
class _Turn:
    text: str
    pins: Sequence[Pin] = ()
    kind: str = "turn"
    raise_private: bool = False
    state: Literal["saved", "refused"] = "saved"
    cause: str | None = None


def _session(row: sqlite3.Row) -> Session:
    return Session(
        id=row["id"],
        owner_id=row["owner_id"],
        label=row["label"],
        model=row["model"],
        state=row["state"],
        rev=row["rev"],
        generation=row["generation"],
        sdk_session_id=row["sdk_session_id"],
        context_bytes=row["context_bytes"],
        source_id=row["source_id"],
    )


def _pins(raw: str) -> tuple[Pin, ...]:
    return tuple(Pin(**pin) for pin in json.loads(raw))


def _message(row: sqlite3.Row) -> Message:
    return Message(
        id=row["id"],
        session_id=row["session_id"],
        seq=row["seq"],
        role=row["role"],
        kind=row["kind"],
        body=row["body"],
        state=row["state"],
        cause=row["cause"],
        hold_id=row["hold_id"],
        host_requests=row["host_requests"],
        usage_events=row["usage_events"],
        stop_requested=bool(row["stop_requested"]),
        generation=row["generation"],
        pins=_pins(row["pins"]),
        cites=tuple(Cite(**cite) for cite in json.loads(row["cites"])),
        flags=tuple(json.loads(row["flags"])),
    )


def new_session(  # noqa: PLR0913 - signature fixed by plan Task 10
    db: sqlite3.Connection,
    owner_id: int,
    model: str,
    *,
    context_bytes: int,
    label: Label = "public",
    source_id: str | None = None,
    now: datetime,
) -> Session:
    row = db.execute(
        """INSERT INTO sessions
            (id, owner_id, label, model, state, rev, generation,
             context_bytes, source_id, created_at)
            VALUES (?, ?, ?, ?, 'open', 1, 0, ?, ?, ?) RETURNING *""",
        (uuid4().hex, owner_id, label, model, context_bytes, source_id, utc_text(now)),
    ).fetchone()
    return _session(row)


def session(db: sqlite3.Connection, session_id: str) -> Session:
    row = db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise Missing("The chat does not exist.")
    return _session(row)


def sessions_of(db: sqlite3.Connection, owner_id: int) -> tuple[Session, ...]:
    rows = db.execute(
        "SELECT * FROM sessions WHERE owner_id = ? ORDER BY created_at DESC, id", (owner_id,)
    )
    return tuple(_session(row) for row in rows)


def transcript(db: sqlite3.Connection, session_id: str) -> tuple[Message, ...]:
    rows = db.execute("SELECT * FROM messages WHERE session_id = ? ORDER BY seq", (session_id,))
    return tuple(_message(row) for row in rows)


def check_turn(db: sqlite3.Connection, s: Session, *, rev: int) -> None:
    """Check the current session in the caller's snapshot before a turn is attempted."""
    current = session(db, s.id)
    if rev != current.rev:
        raise RevConflict(current.rev)
    if current.state == "archived":
        raise Closed("The chat is archived.")
    running = db.execute(
        "SELECT 1 FROM messages WHERE session_id = ? AND state IN (?, ?, ?)",
        (s.id, *RUNNING),
    ).fetchone()
    if running is not None:
        raise Running("An answer is running.")


def _append_event(
    db: sqlite3.Connection,
    session_id: str,
    entry: tuple[int | None, str, str],
    at: str,
) -> Event:
    message_id, kind, body = entry
    row = db.execute(
        """INSERT INTO events (session_id, seq, message_id, kind, body, at)
            SELECT ?, COALESCE(MAX(seq), 0) + 1, ?, ?, ?, ?
            FROM events WHERE session_id = ? RETURNING seq""",
        (session_id, message_id, kind, body, at, session_id),
    ).fetchone()
    return Event(row[0], message_id, kind, body)


def _state_event(db: sqlite3.Connection, answer: Message, rev: int, at: str) -> Event:
    payload: dict[str, str | int] = {"state": answer.state, "rev": rev}
    if answer.cause is not None:
        payload["cause"] = answer.cause
    return _append_event(
        db, answer.session_id, (answer.id, "state", json.dumps(payload, separators=(",", ":"))), at
    )


def _advance_turn(db: sqlite3.Connection, s: Session, n: int) -> int:
    row = db.execute(
        "UPDATE sessions SET rev = rev + 1, context_bytes = context_bytes + ? "
        "WHERE id = ? AND rev = ? RETURNING rev",
        (n, s.id, s.rev),
    ).fetchone()
    if row is None:
        raise RevConflict(session(db, s.id).rev)
    rev: int = row[0]
    return rev


def _store_turn(
    db: sqlite3.Connection, s: Session, turn: _Turn, now: datetime
) -> tuple[Message, Message]:
    at = utc_text(now)
    if any(not isinstance(pin, Pin) for pin in turn.pins):
        raise TypeError("Turn pins must be Pin records.")
    pins_json = json.dumps([asdict(pin) for pin in turn.pins])
    refused = turn.state == "refused"
    rev = _advance_turn(db, s, 0 if refused else len(turn.text.encode("utf-8")))
    if turn.raise_private:
        raise_label(db, s.id, now=now)
    seq = db.execute(
        "SELECT COALESCE(MAX(seq), 0) + 1 FROM messages WHERE session_id = ?", (s.id,)
    ).fetchone()[0]
    rows = db.execute(
        """INSERT INTO messages (session_id, seq, role, kind, body, state, cause, pins, created_at)
            VALUES (:session, :seq, :role, :kind, :text, :first_state, :cause, '[]', :at),
                   (:session, :seq + 1, 'assistant', :kind, '', :state, :cause, :pins, :at)
            RETURNING *""",
        {
            "session": s.id,
            "seq": seq,
            "role": "host" if turn.kind == "summary" else "analyst",
            "kind": turn.kind,
            "text": turn.text,
            "first_state": "refused" if refused else "complete",
            "state": turn.state,
            "cause": turn.cause,
            "pins": pins_json,
            "at": at,
        },
    )
    first_row, answer_row = sorted(rows, key=lambda row: row["seq"])
    first, answer = _message(first_row), _message(answer_row)
    _state_event(db, answer, rev, at)
    return first, answer


@contextmanager
def _savepoint(db: sqlite3.Connection) -> Iterator[None]:
    """Roll back only this operation within the caller's transaction."""
    if not db.in_transaction:
        raise sqlite3.ProgrammingError("Chat writes require an active transaction.")
    db.execute(f"SAVEPOINT {_SAVEPOINT}")
    try:
        yield
        db.execute(f"RELEASE {_SAVEPOINT}")
    except BaseException:
        db.execute(f"ROLLBACK TO {_SAVEPOINT}")
        db.execute(f"RELEASE {_SAVEPOINT}")
        raise


def add_turn(  # noqa: PLR0913 - signature fixed by plan Task 10
    db: sqlite3.Connection,
    s: Session,
    *,
    text: str,
    pins: Sequence[Pin],
    raise_private: bool,
    kind: str = "turn",
    now: datetime,
) -> tuple[Message, Message]:
    """Add a turn after check_turn passes in the same write() that read s.

    A stale snapshot raises RevConflict with the current revision.
    """
    if kind not in ("turn", "summary"):
        raise ValueError("A turn must be a chat turn or summary.")
    with _savepoint(db):
        return _store_turn(db, s, _Turn(text, pins, kind, raise_private=raise_private), now)


def refuse_turn(
    db: sqlite3.Connection, s: Session, *, text: str, cause: str, now: datetime
) -> tuple[Message, Message]:
    """Record a refusal after check_turn passes in the same write() that read s.

    A stale snapshot raises RevConflict with the current revision.
    """
    with _savepoint(db):
        return _store_turn(db, s, _Turn(text, state="refused", cause=cause), now)


def raise_label(db: sqlite3.Connection, session_id: str, *, now: datetime) -> bool:
    """Raise the label once. The caller accounts for the enclosing request's revision."""
    at = utc_text(now)
    with _savepoint(db):
        updated = db.execute(
            "UPDATE sessions SET label = 'private' WHERE id = ? AND label = 'public'",
            (session_id,),
        )
        if updated.rowcount == 0:
            return False
        _append_event(db, session_id, (None, "notice", "This chat is now private."), at)
        return True


def add_context(db: sqlite3.Connection, session_id: str, n: int) -> None:
    db.execute(
        "UPDATE sessions SET context_bytes = context_bytes + ? WHERE id = ?", (n, session_id)
    )


def pins(db: sqlite3.Connection, session_id: str) -> tuple[Pin, ...]:
    rows = db.execute(
        "SELECT pins FROM messages WHERE session_id = ? AND pins <> '[]' ORDER BY seq",
        (session_id,),
    )
    return tuple(pin for row in rows for pin in _pins(row[0]))
