"""Chat records and turn writes on the caller's SQLite transaction."""

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from itertools import islice
from threading import Condition
from typing import Final, Literal
from uuid import uuid4

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq.workbench_schema import derive_auto_title, has_table

Label = Literal["public", "private"]
RUNNING = ("saved", "sending", "streaming")
REFUSED_CAUSE = "selection_refused"
REFUSAL_MESSAGE = "Couldn’t send"
SUMMARY_PROMPT: Final[str] = (
    "Summarise the conversation so far, including key findings, citations, "
    "and open questions, so it can continue in a new chat."
)
_SAVEPOINT = "iq_chat_write"
_MAX_EVENTS = 500
_MAX_WAITERS = 4
_MAX_GLOBAL_WAITERS = 12
_MAX_GENERATIONS = 1024
_MAX_SQLITE_INTEGER = (1 << 63) - 1
_CONTEXT_BYTES_ERROR = (
    "The stored or resulting context byte count is invalid or out of 64-bit integer range."
)
_ANSWER_ENDS = ("complete", "stopped", "capped", "failed", "interrupted")
_TRANSITIONS = {
    "saved": ("failed", "stopped"),
    "sending": ("streaming", *_ANSWER_ENDS),
    "streaming": _ANSWER_ENDS,
}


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
    sourceKind: str | None = None
    sourceId: str | None = None
    sourceRevision: str | None = None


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
class Batch:
    events: tuple[Event, ...]
    last_seq: int
    more: bool


@dataclass(frozen=True)
class AdminRead:
    admin_id: int
    at: str
    reason: str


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
    context_bytes_delta: int | None = None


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


def _check_non_negative_int(value: int, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"The {name} must be an integer.")
    if value < 0 or value > _MAX_SQLITE_INTEGER:
        raise ValueError(f"The {name} must be a non-negative 64-bit integer.")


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
    _check_non_negative_int(context_bytes, "context byte count")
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


def events_after(
    db: sqlite3.Connection, session_id: str, after: int, limit: int = _MAX_EVENTS
) -> Batch:
    """Read one page after the exclusive cursor, preserving the stored bodies."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("The event page limit must be a positive integer.")
    page_size = min(limit, _MAX_EVENTS)
    rows = db.execute(
        """SELECT seq, message_id, kind, body FROM events
            WHERE session_id = ? AND seq > ? AND NOT (kind = 'delta' AND body = '')
            ORDER BY seq LIMIT ?""",
        (session_id, after, page_size + 1),
    ).fetchall()
    events = tuple(Event(row[0], row[1], row[2], row[3]) for row in rows[:page_size])
    return Batch(events, events[-1].seq if events else after, len(rows) > page_size)


def last_seq(db: sqlite3.Connection, session_id: str) -> int:
    seq: int = db.execute(
        "SELECT COALESCE(MAX(seq), 0) FROM events WHERE session_id = ?", (session_id,)
    ).fetchone()[0]
    return seq


def log_admin_read(
    db: sqlite3.Connection, admin_id: int, session_id: str, reason: str, *, now: datetime
) -> None:
    """Record one authorised read in the caller's transaction."""
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("A reason is required to log an admin read.")
    if "\x00" in reason:
        raise ValueError("The reason may not contain a NUL character.")
    db.execute(
        "INSERT INTO admin_reads (admin_id, session_id, reason, at) VALUES (?, ?, ?, ?)",
        (admin_id, session_id, reason, utc_text(now)),
    )


def admin_reads(db: sqlite3.Connection, session_id: str) -> tuple[AdminRead, ...]:
    rows = db.execute(
        "SELECT admin_id, at, reason FROM admin_reads WHERE session_id = ? ORDER BY rowid",
        (session_id,),
    )
    return tuple(AdminRead(row[0], row[1], row[2]) for row in rows)


class Waiters:
    """Coordinate event polling between commits without holding a database handle.

    Evicting or forgetting an idle session advances the shared generation floor so
    dropped sessions never miss a wakeup, which can cause spurious wakeups for
    unbumped sessions waiting in ``wait()`` when more than ``max_sessions`` churn.
    """

    def __init__(self, *, max_sessions: int = _MAX_GENERATIONS) -> None:
        if type(max_sessions) is not int or max_sessions < 1:
            raise ValueError("The waiter session cap must be a positive integer.")
        self._condition = Condition()
        self._generations: dict[str, int] = {}
        self._floor = 0
        self._max_sessions = max_sessions
        self._accounts: dict[int, int] = {}
        self._waiting: dict[str, int] = {}

    def generation(self, session_id: str) -> int:
        with self._condition:
            return self._generations.get(session_id, self._floor)

    def _evict_session(self, session_id: str) -> None:
        val = self._generations.pop(session_id, None)
        if val is not None:
            self._floor = max(self._floor, val + 1)

    def _evict_idle(self) -> None:
        excess = len(self._generations) - self._max_sessions
        if excess <= 0:
            return
        idle = (sid for sid in self._generations if self._waiting.get(sid, 0) == 0)
        for sid in tuple(islice(idle, excess)):
            self._evict_session(sid)

    def bump(self, session_id: str) -> None:
        """Notify pollers after the transaction that added an event commits."""
        with self._condition:
            current = max(self._generations.pop(session_id, self._floor), self._floor)
            self._generations[session_id] = current + 1
            self._evict_idle()
            self._condition.notify_all()

    def wait(self, session_id: str, seen: int, seconds: float) -> int:
        with self._condition:
            self._waiting[session_id] = self._waiting.get(session_id, 0) + 1
            try:
                self._condition.wait_for(
                    lambda: self._generations.get(session_id, self._floor) > seen,
                    timeout=seconds,
                )
                return self._generations.get(session_id, self._floor)
            finally:
                count = self._waiting[session_id]
                if count <= 1:
                    del self._waiting[session_id]
                    self._evict_idle()
                else:
                    self._waiting[session_id] = count - 1

    def forget(self, session_id: str) -> bool:
        """Evict an idle session's generation counter; return False while a poller waits."""
        with self._condition:
            if self._waiting.get(session_id, 0) > 0:
                return False
            self._evict_session(session_id)
            return True

    def enter(self, account_id: int) -> bool:
        with self._condition:
            count = self._accounts.get(account_id, 0)
            if count >= _MAX_WAITERS or sum(self._accounts.values()) >= _MAX_GLOBAL_WAITERS:
                return False
            self._accounts[account_id] = count + 1
            return True

    def leave(self, account_id: int) -> None:
        """Release a slot acquired by a successful enter."""
        with self._condition:
            count = self._accounts[account_id]
            if count == 1:
                del self._accounts[account_id]
            else:
                self._accounts[account_id] = count - 1


def _state_event(db: sqlite3.Connection, answer: Message, rev: int, at: str) -> Event:
    payload: dict[str, str | int] = {"state": answer.state, "rev": rev}
    if answer.cause is not None:
        payload["cause"] = answer.cause
    return _append_event(
        db, answer.session_id, (answer.id, "state", json.dumps(payload, separators=(",", ":"))), at
    )


def _advance_turn(db: sqlite3.Connection, s: Session, n: int) -> int:
    _check_non_negative_int(n, "context byte count")
    row = db.execute(
        "UPDATE sessions SET rev = rev + 1, context_bytes = context_bytes + ? "
        "WHERE id = ? AND rev = ? AND typeof(context_bytes) = 'integer' "
        "AND context_bytes >= 0 AND context_bytes <= ? "
        "RETURNING rev",
        (n, s.id, s.rev, _MAX_SQLITE_INTEGER - n),
    ).fetchone()
    if row is None:
        current = session(db, s.id)
        if current.rev != s.rev:
            raise RevConflict(current.rev)
        raise ValueError(_CONTEXT_BYTES_ERROR)
    rev: int = row[0]
    return rev


def _checked_pins(pins: Sequence[Pin]) -> tuple[Pin, ...]:
    if isinstance(pins, (str, bytes)) or not isinstance(pins, Sequence):
        raise TypeError("Turn pins must be a sequence of Pin records.")
    checked = tuple(pins)
    if any(not isinstance(pin, Pin) for pin in checked):
        raise TypeError("Turn pins must be Pin records.")
    return checked


def _store_turn(
    db: sqlite3.Connection, s: Session, turn: _Turn, now: datetime
) -> tuple[Message, Message]:
    at = utc_text(now)
    turn_pins = _checked_pins(turn.pins)
    refused = turn.state == "refused"
    delta = turn.context_bytes_delta
    if delta is None:
        delta = len(turn.text.encode("utf-8"))
    rev = _advance_turn(db, s, 0 if refused else delta)
    if turn.raise_private:
        raise_label(db, s.id, now=now)
    # Fail closed if a non-public pin reaches storage while the session is still public.
    if any(pin.label != "public" for pin in turn_pins) and session(db, s.id).label == "public":
        raise ValueError("A non-public pin cannot be stored in a public session.")
    pins_json = json.dumps(
        [
            asdict(replace(pin, label="public" if pin.label == "public" else "private"))
            for pin in turn_pins
        ]
    )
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
    context_bytes_delta: int | None = None,
) -> tuple[Message, Message]:
    """Add a turn after check_turn passes in the same write() that read s.

    A stale snapshot raises RevConflict with the current revision.
    """
    if kind not in ("turn", "summary"):
        raise ValueError("A turn must be a chat turn or summary.")
    turn = _Turn(text, pins, kind, raise_private, context_bytes_delta=context_bytes_delta)
    with _savepoint(db):
        return _store_turn(db, s, turn, now)


def refuse_turn(
    db: sqlite3.Connection, s: Session, *, text: str, cause: str, now: datetime
) -> tuple[Message, Message]:
    """Record a refusal after check_turn passes in the same write() that read s.

    A stale snapshot raises RevConflict with the current revision.
    """
    with _savepoint(db):
        return _store_turn(db, s, _Turn(text, state="refused", cause=cause), now)


def raise_label(db: sqlite3.Connection, session_id: str, *, now: datetime) -> bool:
    """Raise a chat and its Note siblings together, returning whether this chat changed."""
    at = utc_text(now)
    with _savepoint(db):
        row = db.execute("SELECT idea_id FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if row is None:
            return False
        idea_id = row["idea_id"]
        updated = db.execute(
            "UPDATE sessions SET label = 'private' "
            "WHERE label = 'public' AND (id = ? OR (idea_id IS NOT NULL AND idea_id = ?)) "
            "RETURNING id",
            (session_id, idea_id),
        )
        elevated = {row[0] for row in updated}
        for elevated_id in sorted(elevated):
            _append_event(db, elevated_id, (None, "notice", "This chat is now private."), at)
        if idea_id is not None and has_table(db, "research_notes"):
            db.execute(
                """UPDATE research_notes SET mnpi_label = 'private', updated_at = ?
                   WHERE idea_id = ? AND mnpi_label = 'public'""",
                (at, idea_id),
            )
        return session_id in elevated


def add_context(db: sqlite3.Connection, session_id: str, n: int) -> None:
    _check_non_negative_int(n, "context byte count")
    row = db.execute(
        "UPDATE sessions SET context_bytes = context_bytes + ? "
        "WHERE id = ? AND typeof(context_bytes) = 'integer' "
        "AND context_bytes >= 0 AND context_bytes <= ? "
        "RETURNING context_bytes",
        (n, session_id, _MAX_SQLITE_INTEGER - n),
    ).fetchone()
    if row is None and db.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone():
        raise ValueError(_CONTEXT_BYTES_ERROR)


def pins(db: sqlite3.Connection, session_id: str) -> tuple[Pin, ...]:
    rows = db.execute(
        "SELECT pins FROM messages WHERE session_id = ? AND pins <> '[]' ORDER BY seq",
        (session_id,),
    )
    return tuple(pin for row in rows for pin in _pins(row[0]))


def ancestor_pins(db: sqlite3.Connection, sid: str) -> tuple[Pin, ...]:
    rows = db.execute(
        """WITH RECURSIVE ancestry(id) AS (
               SELECT ? UNION SELECT s.source_id FROM sessions s JOIN ancestry a ON s.id=a.id
               WHERE s.source_id IS NOT NULL
           ) SELECT pins FROM messages JOIN ancestry ON session_id=ancestry.id
             WHERE pins <> '[]'""",
        (sid,),
    )
    return tuple(pin for row in rows for pin in _pins(row[0]))


def turn_pins(db: sqlite3.Connection, message_id: int) -> tuple[Pin, ...]:
    return _pins(db.execute("SELECT pins FROM messages WHERE id = ?", (message_id,)).fetchone()[0])


def _store_state(
    db: sqlite3.Connection, current: sqlite3.Row, state: str, cause: str | None, at: str
) -> Message:
    if state not in _TRANSITIONS.get(current["state"], ()):
        raise ValueError("Invalid message state transition.")
    row = db.execute(
        "UPDATE messages SET state = ?, cause = ? WHERE id = ? RETURNING *",
        (state, cause, current["id"]),
    ).fetchone()
    message = _message(row)
    if state in _ANSWER_ENDS:
        rev = db.execute(
            "UPDATE sessions SET rev = rev + 1 WHERE id = ? RETURNING rev",
            (message.session_id,),
        ).fetchone()[0]
    else:
        rev = session(db, message.session_id).rev
    _state_event(db, message, rev, at)
    return message


def set_state(
    db: sqlite3.Connection,
    message_id: int,
    state: str,
    *,
    cause: str | None = None,
    now: datetime,
) -> Message:
    """Move a message to an allowed state and record the corresponding event."""
    if state == "sending":
        raise ValueError("A message enters sending only through begin_send.")
    at = utc_text(now)
    with _savepoint(db):
        current = db.execute(
            "SELECT id, state FROM messages WHERE id = ?", (message_id,)
        ).fetchone()
        if current is None:
            raise Missing("The message does not exist.")
        return _store_state(db, current, state, cause, at)


def purge_refused_turn(db: sqlite3.Connection, message_id: int, *, now: datetime) -> None:
    """Scrub a stopped turn after hold reconciliation, within the same transaction."""
    row = db.execute(
        "SELECT m.session_id, m.seq FROM messages m JOIN holds h ON h.id = m.hold_id "
        "WHERE m.id = ? AND m.role = 'assistant' AND m.state = 'stopped' AND h.state <> 'held'",
        (message_id,),
    ).fetchone()
    if row is None:
        raise ValueError("Refusal requires a stopped turn and a reconciled hold.")
    sid, seq = row
    at = utc_text(now)
    db.execute(
        "UPDATE messages SET state = 'failed', cause = ?, hold_id = NULL, body = '',"
        " pins = '[]', cites = '[]', flags = '[]' WHERE session_id = ? AND seq IN (?, ?)",
        (REFUSED_CAUSE, sid, seq - 1, seq),
    )
    db.execute("UPDATE events SET body = '' WHERE message_id = ? AND kind = 'delta'", (message_id,))
    db.execute(
        "UPDATE events SET body = json_object('state', 'refused',"
        " 'rev', json_extract(body, '$.rev'), 'message', ?) WHERE session_id = ? AND seq = ("
        "SELECT max(seq) FROM events WHERE message_id = ? AND kind = 'state')",
        (REFUSAL_MESSAGE, sid, message_id),
    )
    db.execute("DELETE FROM meta WHERE key = ?", (f"chat_turn_binding:{message_id}",))
    db.execute("UPDATE sessions SET sdk_session_id = NULL WHERE id = ?", (sid,))
    if has_table(db, "queued_messages"):
        db.execute(
            "UPDATE queued_messages SET state = 'refused', error_code = 'refused', body = '',"
            " topic_ids = '[]', binding = NULL, purged_at = ?, updated_at = ? WHERE message_id = ?",
            (at, at, message_id),
        )
    if has_table(db, "turn_inputs"):
        db.execute(
            "UPDATE turn_inputs SET model_prompt = '[purged]', memory_revs = '[]', purged_at = ?"
            " WHERE message_id = ?",
            (at, message_id),
        )
        prompts = db.execute(
            "SELECT body FROM messages WHERE session_id = ? AND role = 'analyst'"
            " AND kind = 'turn' AND state <> 'refused'"
            " AND NOT (state = 'failed' AND cause = ?) ORDER BY seq",
            (sid, REFUSED_CAUSE),
        )
        titles = (
            derive_auto_title(body.split("\n\nSelected issuer (no retained run): ", 1)[0])
            for (body,) in prompts
        )
        title = next((title for title in titles if title), "New research")
        db.execute(
            "UPDATE session_titles SET title = ?, updated_at = ?"
            " WHERE session_id = ? AND source = 'auto'",
            (title, at, sid),
        )


def append_text(db: sqlite3.Connection, message_id: int, text: str, *, now: datetime) -> Event:
    """Append a delta to an answer and record its first transition to streaming."""
    at = utc_text(now)
    size = len(text.encode("utf-8"))
    with _savepoint(db):
        current = db.execute(
            """UPDATE messages SET body = body || ?
                WHERE id = ? AND state IN ('sending', 'streaming')
                RETURNING id, session_id, state""",
            (text, message_id),
        ).fetchone()
        if current is None:
            raise ValueError("The message cannot accept a delta.")
        if current["state"] == "sending":
            _store_state(db, current, "streaming", None, at)
        session_id = current["session_id"]
        add_context(db, session_id, size)
        return _append_event(db, session_id, (message_id, "delta", text), at)


def acquire_generation(db: sqlite3.Connection, message_id: int) -> int | None:
    """Open a subscription generation for the running, unstopped saved message."""
    with _savepoint(db):
        row = db.execute(
            """UPDATE sessions SET generation = generation + 1
                WHERE id = (SELECT session_id FROM messages
                            WHERE id = ? AND state = 'saved' AND stop_requested = 0)
                RETURNING generation""",
            (message_id,),
        ).fetchone()
        if row is None:
            return None
        generation: int = row[0]
        db.execute("UPDATE messages SET generation = ? WHERE id = ?", (generation, message_id))
        return generation


def publish_sdk_session(
    db: sqlite3.Connection, message_id: int, generation: int, sdk_session_id: str
) -> bool:
    """Save the SDK session id only while its setup still owns the saved message."""
    updated = db.execute(
        """UPDATE sessions SET sdk_session_id = ?
            WHERE generation = ? AND id = (
                SELECT session_id FROM messages
                WHERE id = ? AND generation = ? AND state = 'saved' AND stop_requested = 0
            )""",
        (sdk_session_id, generation, message_id, generation),
    )
    return updated.rowcount == 1


def set_fork_sdk_session(db: sqlite3.Connection, session_id: str, sdk_session_id: str) -> None:
    """Save a fork's initial SDK session id once on a fresh, unstarted session."""
    if type(session_id) is not str or not session_id or "\x00" in session_id:
        raise Missing("The chat does not exist.")
    if (
        type(sdk_session_id) is not str
        or not sdk_session_id
        or sdk_session_id != sdk_session_id.strip()
        or "\x00" in sdk_session_id
        or any("\ud800" <= ch <= "\udfff" for ch in sdk_session_id)
    ):
        raise ValueError("Invalid SDK session id.")
    updated = db.execute(
        """UPDATE sessions SET sdk_session_id = ?
            WHERE id = ? AND state = 'open'
                AND sdk_session_id IS NULL AND generation = 0 AND rev = 1""",
        (sdk_session_id, session_id),
    )
    if updated.rowcount != 1:
        raise Missing("The chat does not exist.")


def _record_authorisation(db: sqlite3.Connection, row: sqlite3.Row) -> int:
    count: int = row["host_requests"]
    db.execute(
        "INSERT INTO authorisations (hold_id, n, usage_before) VALUES (?, ?, ?)",
        (row["hold_id"], count, row["usage_events"]),
    )
    return count


def begin_send(
    db: sqlite3.Connection, message_id: int, generation: int, cap: int, *, now: datetime
) -> bool:
    """Count the first send only under the current generation and before Stop."""
    at = utc_text(now)
    with _savepoint(db):
        row = db.execute(
            """UPDATE messages SET state = 'sending', host_requests = 1
                WHERE id = :id AND state = 'saved' AND stop_requested = 0
                    AND host_requests < :cap AND generation = :generation
                    AND :generation = (
                        SELECT generation FROM sessions WHERE id = messages.session_id
                    )
                RETURNING *""",
            {"id": message_id, "generation": generation, "cap": cap},
        ).fetchone()
        if row is None:
            return False
        _record_authorisation(db, row)
        if has_table(db, "step_holds"):
            db.execute(
                """UPDATE step_holds SET state = 'dispatched', updated_at = ?
                   WHERE message_id = ? AND step_index = 1 AND state = 'reserved'""",
                (at, message_id),
            )
        message = _message(row)
        _state_event(db, message, session(db, message.session_id).rev, at)
        return True


def authorise(db: sqlite3.Connection, message_id: int, cap: int) -> int | None:
    """Count a further request only during the current, unstopped send below cap."""
    with _savepoint(db):
        row = db.execute(
            """UPDATE messages SET host_requests = host_requests + 1
                WHERE id = ? AND state IN ('sending', 'streaming')
                    AND stop_requested = 0 AND host_requests >= 1 AND host_requests < ?
                    AND generation = (
                        SELECT generation FROM sessions WHERE id = messages.session_id
                    )
                RETURNING hold_id, host_requests, usage_events""",
            (message_id, cap),
        ).fetchone()
        if row is None:
            return None
        return _record_authorisation(db, row)


def request_stop(
    db: sqlite3.Connection, session_id: str, *, message_id: int | None = None
) -> Message | None:
    """Record Stop on the running message if it matches the optional target."""
    if message_id is not None and message_id.bit_length() > 63:
        return None
    row = db.execute(
        """UPDATE messages SET stop_requested = 1
            WHERE session_id = ? AND state IN (?, ?, ?)
              AND id = COALESCE(?, id) RETURNING *""",
        (session_id, *RUNNING, message_id),
    ).fetchone()
    return None if row is None else _message(row)


def archive(db: sqlite3.Connection, session_id: str) -> None:
    """Mark the chat archived."""
    row = db.execute(
        "UPDATE sessions SET state = 'archived' WHERE id = ? RETURNING id", (session_id,)
    ).fetchone()
    if row is None:
        raise Missing("The chat does not exist.")


def recover(db: sqlite3.Connection, *, now: datetime) -> Recovered:
    """End unfinished messages at start-up, retaining their bodies and hold ids."""
    at = utc_text(now)
    not_sent: list[Message] = []
    interrupted: list[Message] = []
    with _savepoint(db):
        running = db.execute(
            "SELECT id, state FROM messages WHERE state IN (?, ?, ?) ORDER BY id", RUNNING
        ).fetchall()
        for row in running:
            if row["state"] == "saved":
                not_sent.append(_store_state(db, row, "failed", "not sent", at))
            else:
                interrupted.append(_store_state(db, row, "interrupted", None, at))
    return Recovered(tuple(not_sent), tuple(interrupted))


def continue_into(  # noqa: PLR0913 - signature fixed by plan Task 43
    db: sqlite3.Connection,
    source_id: str,
    *,
    model: str,
    base_bytes: int,
    opening: str | None,
    now: datetime,
) -> Session:
    """Create a continuation destination session and record the transition on the source."""
    if isinstance(base_bytes, bool) or not isinstance(base_bytes, int):
        raise TypeError("The base byte count must be an integer.")
    if base_bytes < 0:
        raise ValueError("The base byte count must be non-negative.")
    if opening is not None and not isinstance(opening, str):
        raise TypeError("The opening summary must be a string or None.")
    at = utc_text(now)
    opening_bytes = len(opening.encode("utf-8")) if opening is not None else 0
    with _savepoint(db):
        source = session(db, source_id)
        dest = new_session(
            db,
            source.owner_id,
            model,
            context_bytes=base_bytes + opening_bytes,
            label=source.label,
            source_id=source.id,
            now=now,
        )
        if opening is not None:
            db.execute(
                """INSERT INTO messages
                    (session_id, seq, role, kind, body, state, cause, pins, created_at)
                    VALUES (?, 1, 'host', 'opening', ?, 'complete', NULL, '[]', ?)""",
                (dest.id, opening, at),
            )
            _append_event(db, dest.id, (None, "notice", "opening:summary"), at)
        else:
            _append_event(db, dest.id, (None, "notice", "opening:empty"), at)
        db.execute("UPDATE sessions SET rev = rev + 1 WHERE id = ?", (source.id,))
        _append_event(db, source.id, (None, "notice", f"continued:{dest.id}"), at)
        return dest
