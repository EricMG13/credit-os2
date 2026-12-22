"""Owner follow-ups waiting for admission to an IQ session."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import NamedTuple

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq.workbench_schema import has_table

MAX_QUEUED = 20


class InvalidItem(ValueError):
    """The submitted follow-up is invalid or exceeds the queue limit."""


class NewItem(NamedTuple):
    body: str
    topic_ids: tuple[str, ...]
    accept_private: bool


class QueuedItem(NamedTuple):
    id: int
    position: int
    body: str
    topic_ids: tuple[str, ...]
    accept_private: bool
    created_at: str

    def payload(self) -> dict[str, object]:
        return {
            "id": self.id,
            "position": self.position,
            "body": self.body,
            "topicIds": list(self.topic_ids),
            "acceptPrivate": self.accept_private,
            "createdAt": self.created_at,
        }


def available(db: sqlite3.Connection) -> bool:
    return has_table(db, "queued_messages") and has_table(db, "queue_pause")


def _item(row: sqlite3.Row) -> QueuedItem:
    return QueuedItem(row[0], row[1], row[2], tuple(json.loads(row[3])), bool(row[4]), row[5])


def valid_topic(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and "\0" not in value


def enqueue(
    db: sqlite3.Connection, sid: str, owner_id: int, item: NewItem, *, now: datetime
) -> QueuedItem:
    if not available(db):
        raise LookupError("Queue unavailable.")
    body, topics, accept = item
    if (
        not isinstance(body, str)
        or not 1 <= len(body) <= 32_000
        or not body.strip()
        or "\0" in body
        or not isinstance(topics, tuple)
        or not all(map(valid_topic, topics))
        or not isinstance(accept, bool)
    ):
        raise InvalidItem("Invalid queued message.")
    if len(list_queued(db, sid)) >= MAX_QUEUED:
        raise InvalidItem("Queue is full.")
    at = utc_text(now)
    row = db.execute(
        """INSERT INTO queued_messages
               (session_id, owner_id, position, body, topic_ids, accept_private, state,
                created_at, updated_at)
           SELECT ?, ?, COALESCE(MAX(position), 0) + 1, ?, ?, ?, 'queued', ?, ?
           FROM queued_messages WHERE session_id = ?
           RETURNING id, position, body, topic_ids, accept_private, created_at""",
        (sid, owner_id, body, json.dumps(topics), int(accept), at, at, sid),
    ).fetchone()
    return _item(row)


def list_queued(db: sqlite3.Connection, sid: str) -> tuple[QueuedItem, ...]:
    if not has_table(db, "queued_messages"):
        return ()
    return tuple(
        _item(row)
        for row in db.execute(
            """SELECT id, position, body, topic_ids, accept_private, created_at
               FROM queued_messages WHERE session_id = ? AND state = 'queued' ORDER BY position""",
            (sid,),
        )
    )


def head(db: sqlite3.Connection, sid: str) -> QueuedItem | None:
    return next(iter(list_queued(db, sid)), None)


def _pause(db: sqlite3.Connection, sid: str) -> tuple[bool, str | None]:
    if not has_table(db, "queue_pause"):
        return False, None
    row = db.execute(
        "SELECT cause FROM queue_pause WHERE session_id = ? AND paused = 1", (sid,)
    ).fetchone()
    return (True, row[0]) if row is not None else (False, None)


def is_paused(db: sqlite3.Connection, sid: str) -> bool:
    return _pause(db, sid)[0]


def list_payload(db: sqlite3.Connection, sid: str) -> dict[str, object]:
    paused, cause = _pause(db, sid)
    return {
        "items": [r.payload() for r in list_queued(db, sid)],
        "paused": paused,
        "pauseCause": cause,
    }


def _set_pause(db: sqlite3.Connection, sid: str, cause: str | None, now: datetime) -> None:
    if has_table(db, "queue_pause"):
        db.execute(
            """INSERT INTO queue_pause (session_id, paused, cause, updated_at) VALUES (?, ?, ?, ?)
               ON CONFLICT(session_id) DO UPDATE SET paused = excluded.paused,
               cause = excluded.cause, updated_at = excluded.updated_at""",
            (sid, int(cause is not None), cause, utc_text(now)),
        )


def set_paused(db: sqlite3.Connection, sid: str, cause: str, *, now: datetime) -> None:
    if not cause or "\0" in cause:
        raise ValueError("Invalid queue pause cause.")
    _set_pause(db, sid, cause[:64], now)


def clear_paused(db: sqlite3.Connection, sid: str, *, now: datetime) -> None:
    _set_pause(db, sid, None, now)


def cancel(
    db: sqlite3.Connection, sid: str, owner_id: int, qid: int, *, now: datetime
) -> QueuedItem | None:
    if not has_table(db, "queued_messages"):
        return None
    row = db.execute(
        """UPDATE queued_messages SET state = 'cancelled', updated_at = ?
           WHERE id = ? AND session_id = ? AND owner_id = ? AND state = 'queued'
           RETURNING id, position, body, topic_ids, accept_private, created_at""",
        (utc_text(now), qid, sid, owner_id),
    ).fetchone()
    if row is not None and head(db, sid) is None:
        clear_paused(db, sid, now=now)
    return _item(row) if row is not None else None


def mark_dispatched(
    db: sqlite3.Connection, item: QueuedItem, message_id: int, *, now: datetime
) -> None:
    if has_table(db, "queued_messages"):
        db.execute(
            """UPDATE queued_messages SET state = 'dispatched', message_id = ?, updated_at = ?
               WHERE id = ? AND state = 'queued'""",
            (message_id, utc_text(now), item.id),
        )


def mark_refused(
    db: sqlite3.Connection, item: QueuedItem, code: str, *, now: datetime
) -> None:
    if has_table(db, "queued_messages"):
        db.execute(
            """UPDATE queued_messages SET state = 'refused', error_code = ?, updated_at = ?
               WHERE id = ? AND state = 'queued'""",
            (code[:64], utc_text(now), item.id),
        )


def recover_all(db: sqlite3.Connection, *, now: datetime) -> set[str]:
    at = utc_text(now)
    touched: set[str] = set()
    if has_table(db, "queued_messages"):
        rows = db.execute(
            """UPDATE queued_messages SET state = 'refused', error_code = 'start_up_interrupted',
               updated_at = ? WHERE state = 'queued' RETURNING session_id""",
            (at,),
        )
        touched.update(row[0] for row in rows)
    if has_table(db, "queue_pause"):
        rows = db.execute(
            """UPDATE queue_pause SET paused = 0, cause = NULL, updated_at = ?
               WHERE paused = 1 RETURNING session_id""",
            (at,),
        )
        touched.update(row[0] for row in rows)
    return touched
