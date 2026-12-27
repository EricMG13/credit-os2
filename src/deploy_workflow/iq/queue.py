"""Owner follow-ups waiting for admission to an IQ session."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import NamedTuple

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq.chat import REFUSAL_MESSAGE
from deploy_workflow.iq.turn_prepare import SelectionBinding
from deploy_workflow.iq.workbench_schema import has_table

MAX_QUEUED = 20


class InvalidItem(ValueError):
    """The submitted follow-up is invalid or exceeds the queue limit."""


class NewItem(NamedTuple):
    body: str
    topic_ids: tuple[str, ...]
    accept_private: bool
    binding: SelectionBinding = SelectionBinding()


class QueuedItem(NamedTuple):
    id: int
    position: int
    body: str
    topic_ids: tuple[str, ...]
    accept_private: bool
    created_at: str
    updated_at: str
    binding: SelectionBinding = SelectionBinding()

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
    binding = SelectionBinding(*json.loads(row[7])) if row[7] else SelectionBinding()
    return QueuedItem(
        row[0], row[1], row[2], tuple(json.loads(row[3])), bool(row[4]), row[5], row[6], binding
    )


def _validate_body(body: object) -> str:
    if (
        not isinstance(body, str)
        or not 1 <= len(body) <= 32_000
        or not body.strip()
        or "\0" in body
    ):
        raise InvalidItem("Invalid queued message.")
    try:
        body.encode("utf-8")
    except UnicodeEncodeError:
        raise InvalidItem("Invalid queued message.") from None
    return body


def enqueue(
    db: sqlite3.Connection, sid: str, owner_id: int, item: NewItem, *, now: datetime
) -> QueuedItem:
    body, topics, accept, binding = item
    _validate_body(body)
    if not isinstance(topics, tuple) or not isinstance(accept, bool):
        raise InvalidItem("Invalid queued message.")
    if any(not isinstance(t, str) or not t.strip() or "\0" in t for t in topics):
        raise InvalidItem("Invalid queued message.")
    try:
        for value in topics:
            value.encode("utf-8")
    except UnicodeEncodeError:
        raise InvalidItem("Invalid queued message.") from None
    if len(_queued(db, sid)) >= MAX_QUEUED:
        raise InvalidItem("Queue is full.")
    at = utc_text(now)
    row = db.execute(
        """INSERT INTO queued_messages
               (session_id, owner_id, position, body, topic_ids, accept_private, state,
                created_at, updated_at, binding)
           SELECT ?, ?, COALESCE(MAX(position), 0) + 1, ?, ?, ?, 'queued', ?, ?, ?
           FROM queued_messages WHERE session_id = ?
           RETURNING id, position, body, topic_ids, accept_private,
                     created_at, updated_at, binding""",
        (
            sid,
            owner_id,
            body,
            json.dumps(topics),
            int(accept),
            at,
            at,
            json.dumps(binding) if any(binding) else None,
            sid,
        ),
    ).fetchone()
    return _item(row)


def update_body(
    db: sqlite3.Connection, target: tuple[str, int, int], body: str, *, now: datetime
) -> QueuedItem | None:
    sid, owner_id, qid = target
    text = _validate_body(body)
    row = db.execute(
        """UPDATE queued_messages SET body = ?, updated_at = ?
           WHERE id = ? AND session_id = ? AND owner_id = ? AND state = 'queued'
           RETURNING id, position, body, topic_ids, accept_private,
                     created_at, updated_at, binding""",
        (text, utc_text(now), qid, sid, owner_id),
    ).fetchone()
    return _item(row) if row is not None else None


def _queued(db: sqlite3.Connection, sid: str, limit: int = -1) -> tuple[QueuedItem, ...]:
    if not has_table(db, "queued_messages"):
        return ()
    rows = db.execute(
        """SELECT id, position, body, topic_ids, accept_private, created_at, updated_at, binding
           FROM queued_messages
           WHERE session_id = ? AND state = 'queued' ORDER BY position LIMIT ?""",
        (sid, limit),
    )
    return tuple(map(_item, rows))


def head(db: sqlite3.Connection, sid: str) -> QueuedItem | None:
    return next(iter(_queued(db, sid, 1)), None)


def paused(db: sqlite3.Connection, sid: str) -> sqlite3.Row | None:
    if not has_table(db, "queue_pause"):
        return None
    q = "SELECT cause FROM queue_pause WHERE session_id = ? AND paused = 1"
    row: sqlite3.Row | None = db.execute(q, (sid,)).fetchone()
    return row


def list_payload(db: sqlite3.Connection, sid: str) -> dict[str, object]:
    pause = paused(db, sid)
    items = [r.payload() for r in _queued(db, sid)]
    return {"items": items, "paused": bool(pause), "pauseCause": pause[0] if pause else None}


def refused_receipt(db: sqlite3.Connection, sid: str, qid: int) -> dict[str, object] | None:
    row = db.execute(
        "SELECT 1 FROM queued_messages WHERE session_id=? AND id=? AND state='refused'",
        (sid, qid),
    ).fetchone()
    return {"id": qid, "state": "refused", "message": REFUSAL_MESSAGE} if row else None


def set_paused(db: sqlite3.Connection, sid: str, cause: str | None, *, now: datetime) -> None:
    if has_table(db, "queue_pause"):
        db.execute(
            """INSERT INTO queue_pause (session_id, paused, cause, updated_at) VALUES (?, ?, ?, ?)
               ON CONFLICT(session_id) DO UPDATE SET paused = excluded.paused,
               cause = excluded.cause, updated_at = excluded.updated_at""",
            (sid, int(cause is not None), cause[:64] if cause is not None else None, utc_text(now)),
        )


def cancel(db: sqlite3.Connection, sid: str, owner_id: int, qid: int, *, now: datetime) -> bool:
    cursor = db.execute(
        """UPDATE queued_messages SET state = 'cancelled', updated_at = ?
           WHERE id = ? AND session_id = ? AND owner_id = ? AND state = 'queued'""",
        (utc_text(now), qid, sid, owner_id),
    )
    if cursor.rowcount == 1 and head(db, sid) is None:
        set_paused(db, sid, None, now=now)
    return cursor.rowcount == 1


def mark_dispatched(db: sqlite3.Connection, qid: int, message_id: int, *, now: datetime) -> None:
    db.execute(
        """UPDATE queued_messages SET state = 'dispatched', message_id = ?, updated_at = ?
           WHERE id = ? AND state = 'queued'""",
        (message_id, utc_text(now), qid),
    )


def mark_refused(db: sqlite3.Connection, qid: int, code: str, *, now: datetime) -> bool:
    cursor = db.execute(
        """UPDATE queued_messages SET state = 'refused', error_code = ?2, updated_at = ?1,
           body = '', topic_ids = '[]', binding = NULL, purged_at = ?1
           WHERE id = ?3 AND state = 'queued'""",
        (utc_text(now), code[:64], qid),
    )
    return cursor.rowcount == 1


def recover_all(db: sqlite3.Connection, *, now: datetime) -> set[str]:
    touched: set[str] = set()
    at = (utc_text(now),)
    if has_table(db, "queued_messages"):
        rows = db.execute(
            """WITH protected AS MATERIALIZED (
               SELECT id FROM queued_messages WHERE state='queued' AND (binding IS NOT NULL
                   OR EXISTS (SELECT 1 FROM json_each(topic_ids)
                              WHERE value GLOB 'watchlist:*' OR value GLOB 'id:*'))
               ) UPDATE queued_messages SET state = 'refused', error_code = 'start_up_interrupted',
               body = CASE WHEN id IN protected THEN '' ELSE body END,
               topic_ids = CASE WHEN id IN protected THEN '[]' ELSE topic_ids END,
               purged_at = CASE WHEN id IN protected THEN ?1 END, binding = NULL,
               updated_at = ?1 WHERE state = 'queued' RETURNING session_id""",
            at,
        )
        touched.update(row[0] for row in rows)
    if has_table(db, "queue_pause"):
        rows = db.execute(
            """UPDATE queue_pause SET paused = 0, cause = NULL, updated_at = ?
               WHERE paused = 1 RETURNING session_id""",
            at,
        )
        touched.update(row[0] for row in rows)
    return touched
