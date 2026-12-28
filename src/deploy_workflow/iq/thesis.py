"""Store ideas and immutable thesis versions using caller-owned transactions."""

import json
import sqlite3
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from deploy_workflow.accounts.store import _UNPRINTABLE, utc_text
from deploy_workflow.iq import install
from deploy_workflow.iq.workbench_schema import has_table

STATES = ("draft", "published", "archived")
DDL: tuple[str, ...] = (
    """
        CREATE TABLE ideas (
            id INTEGER PRIMARY KEY,
            owner_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            topic_ids TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('draft', 'published', 'archived')),
            rev INTEGER NOT NULL CHECK (rev >= 1),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
    """
        CREATE TABLE thesis_versions (
            id INTEGER PRIMARY KEY,
            idea_id INTEGER NOT NULL REFERENCES ideas(id),
            n INTEGER NOT NULL CHECK (n >= 1),
            text TEXT NOT NULL,
            issuers TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (idea_id, n)
        )
        """,
    """
        CREATE TABLE thesis_version_topics (
            version_id INTEGER PRIMARY KEY REFERENCES thesis_versions(id),
            topic_ids TEXT NOT NULL
        )
        """,
)
FAMILY = install.Family(
    name="thesis",
    version=2,
    ddl=DDL,
    migrations=(install.Migration(from_version=1, from_ddl=DDL[:2], steps=(DDL[2],)),),
)


class Forbidden(PermissionError):
    """The actor does not own the idea."""


class RevisionConflict(ValueError):
    """The idea's current revision and state."""

    def __init__(self, idea_id: int, rev: int, state: str) -> None:
        self.idea_id = idea_id
        self.rev = rev
        self.state = state
        super().__init__(idea_id, rev, state)


class InvalidTransition(ValueError):
    """The write is unavailable in the idea's current state."""


class NoVersion(ValueError):
    """Publishing requires a thesis version."""


class InvalidValue(ValueError):
    """An invalid input identified by field name."""


@dataclass(frozen=True)
class Idea:
    id: int
    owner_id: int
    title: str
    topic_ids: tuple[int, ...]
    state: str
    rev: int
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ThesisVersion:
    id: int
    idea_id: int
    n: int
    text: str
    issuers: tuple[str, ...]
    created_at: str


def create_tables(db: sqlite3.Connection) -> None:
    """Install the thesis schema during the caller's migration."""
    for statement in DDL:
        db.execute(statement)


def idea(db: sqlite3.Connection, idea_id: int) -> Idea:
    if not _positive_id(idea_id):
        raise LookupError("Idea not found.")
    row = db.execute(
        "SELECT id, owner_id, title, topic_ids, state, rev, created_at, updated_at"
        " FROM ideas WHERE id = ?",
        (idea_id,),
    ).fetchone()
    if row is None:
        raise LookupError("Idea not found.")
    topics = json.loads(row[3])
    if not isinstance(topics, list):
        raise InvalidValue("topic_ids")
    return Idea(row[0], row[1], row[2], tuple(topics), row[4], row[5], row[6], row[7])


def versions(db: sqlite3.Connection, idea_id: int) -> tuple[ThesisVersion, ...]:
    idea(db, idea_id)
    rows = db.execute(
        "SELECT id, idea_id, n, text, issuers, created_at"
        " FROM thesis_versions WHERE idea_id = ? ORDER BY n",
        (idea_id,),
    )
    return tuple(
        ThesisVersion(row[0], row[1], row[2], row[3], tuple(json.loads(row[4])), row[5])
        for row in rows
    )


def latest_version(db: sqlite3.Connection, idea_id: int) -> ThesisVersion | None:
    if not _positive_id(idea_id):
        raise LookupError("Idea not found.")
    row = db.execute(
        "SELECT id, idea_id, n, text, issuers, created_at"
        " FROM thesis_versions WHERE idea_id = ? ORDER BY n DESC LIMIT 1",
        (idea_id,),
    ).fetchone()
    if row is None:
        return None
    issuers = json.loads(row[4])
    if not isinstance(issuers, list):
        raise InvalidValue("issuers")
    return ThesisVersion(row[0], row[1], row[2], row[3], _issuer_list(issuers), row[5])


def version_topics(db: sqlite3.Connection, version_id: int) -> tuple[int, ...]:
    """Return the immutable topic IDs snapshotted when ``version_id`` was written.

    Returns ``()`` for pre-upgrade v1 historical rows without a ``thesis_version_topics`` row;
    v2 versions snapshot 1..50 unique positive topic IDs via ``_topic_list()``.
    """
    if not _positive_id(version_id):
        raise LookupError("Thesis version not found.")
    exists = db.execute("SELECT 1 FROM thesis_versions WHERE id = ?", (version_id,)).fetchone()
    if exists is None:
        raise LookupError("Thesis version not found.")
    row = db.execute(
        "SELECT topic_ids FROM thesis_version_topics WHERE version_id = ?", (version_id,)
    ).fetchone()
    if row is None:
        return ()
    try:
        loaded = json.loads(row[0])
    except (ValueError, TypeError):
        raise InvalidValue("topic_ids") from None
    if not isinstance(loaded, list):
        raise InvalidValue("topic_ids")
    return _topic_list(loaded)


def _require_transaction(db: sqlite3.Connection) -> None:
    if not db.in_transaction:
        raise ValueError("A write transaction is required.")


def _writable_idea(db: sqlite3.Connection, idea_id: int, actor_id: int, rev: int) -> Idea:
    _require_transaction(db)
    current = idea(db, idea_id)
    if type(actor_id) is not int or actor_id != current.owner_id:
        raise Forbidden("Only the owner can change the idea.")
    if type(rev) is not int:
        raise InvalidValue("rev")
    if rev != current.rev:
        raise RevisionConflict(current.id, current.rev, current.state)
    if current.state == "archived":
        raise InvalidTransition("The idea is archived.")
    return current


def _research_note_status(db: sqlite3.Connection, idea_id: int) -> str | None:
    if not has_table(db, "research_notes"):
        return None
    sql = "SELECT status FROM main.research_notes WHERE idea_id = ?"
    row = db.execute(sql, (idea_id,)).fetchone()
    return None if row is None else str(row[0])


def _is_research_note(db: sqlite3.Connection, idea_id: int) -> bool:
    return _research_note_status(db, idea_id) is not None


def _require_editable_note(db: sqlite3.Connection, current: Idea) -> None:
    status = _research_note_status(db, current.id)
    if status is not None and (status != "draft" or current.state != "draft"):
        raise InvalidTransition("Only a draft research note can be edited.")


def _check_text(text: str, field: str, limit: int, *, allow_line_feed: bool = False) -> None:
    if not isinstance(text, str) or not 1 <= len(text) <= limit or not text.strip():
        raise InvalidValue(field)
    for character in text:
        if character == "\n" and allow_line_feed:
            continue
        category = unicodedata.category(character)
        if category in _UNPRINTABLE or (field == "title" and category in ("Zl", "Zp")):
            raise InvalidValue(field)


def _positive_id(value: object) -> bool:
    return type(value) is int and 1 <= value < 2**63


def _topic_list(topic_ids: Sequence[int]) -> tuple[int, ...]:
    if not 1 <= len(topic_ids) <= 50:
        raise InvalidValue("topic_ids")
    topics = tuple(topic_ids)
    if not all(_positive_id(topic) for topic in topics) or len(set(topics)) != len(topics):
        raise InvalidValue("topic_ids")
    return topics


def _issuer_list(issuers: Sequence[str]) -> tuple[str, ...]:
    if isinstance(issuers, str) or not 1 <= len(issuers) <= 50:
        raise InvalidValue("issuers")
    keys = tuple(issuers)
    for key in keys:
        _check_text(key, "issuers", 200)
    if len(set(keys)) != len(keys):
        raise InvalidValue("issuers")
    return keys


def _update(db: sqlite3.Connection, current: Idea, now: datetime) -> Idea:
    updated_at = utc_text(now)
    result = db.execute(
        "UPDATE ideas SET title = ?, topic_ids = ?, state = ?, rev = rev + 1, updated_at = ?"
        " WHERE id = ? AND rev = ?",
        (
            current.title,
            json.dumps(current.topic_ids),
            current.state,
            updated_at,
            current.id,
            current.rev,
        ),
    )
    if result.rowcount != 1:
        latest = idea(db, current.id)
        raise RevisionConflict(latest.id, latest.rev, latest.state)
    return replace(current, rev=current.rev + 1, updated_at=updated_at)


def create_idea(
    db: sqlite3.Connection,
    *,
    owner_id: int,
    title: str,
    topic_ids: Sequence[int],
    now: datetime,
) -> Idea:
    _require_transaction(db)
    if not _positive_id(owner_id):
        raise InvalidValue("owner_id")
    _check_text(title, "title", 200)
    topics = _topic_list(topic_ids)
    stamp = utc_text(now)
    row = db.execute(
        "INSERT INTO ideas (owner_id, title, topic_ids, state, rev, created_at, updated_at)"
        " VALUES (?, ?, ?, 'draft', 1, ?, ?) RETURNING id",
        (owner_id, title, json.dumps(topics), stamp, stamp),
    ).fetchone()
    return Idea(row[0], owner_id, title, topics, "draft", 1, stamp, stamp)


def add_version(  # noqa: PLR0913 - signature fixed by plan Task 4
    db: sqlite3.Connection,
    idea_id: int,
    *,
    rev: int,
    actor_id: int,
    text: str,
    issuers: Sequence[str],
    now: datetime,
) -> tuple[Idea, ThesisVersion]:
    current = _writable_idea(db, idea_id, actor_id, rev)
    if current.state != "draft":
        raise InvalidTransition("Only a draft can take a new thesis version.")
    _require_editable_note(db, current)
    _check_text(text, "text", 20_000, allow_line_feed=True)
    keys = _issuer_list(issuers)
    updated = _update(db, current, now)
    row = db.execute(
        "INSERT INTO thesis_versions (idea_id, n, text, issuers, created_at)"
        " SELECT ?, COALESCE(MAX(n), 0) + 1, ?, ?, ? FROM thesis_versions WHERE idea_id = ?"
        " RETURNING id, n",
        (current.id, text, json.dumps(keys), updated.updated_at, current.id),
    ).fetchone()
    db.execute(
        "INSERT INTO thesis_version_topics (version_id, topic_ids) VALUES (?, ?)",
        (row[0], json.dumps(current.topic_ids)),
    )
    return updated, ThesisVersion(row[0], current.id, row[1], text, keys, updated.updated_at)


def set_title(  # noqa: PLR0913 - signature fixed by plan Task 4
    db: sqlite3.Connection, idea_id: int, *, rev: int, actor_id: int, title: str, now: datetime
) -> Idea:
    current = _writable_idea(db, idea_id, actor_id, rev)
    _require_editable_note(db, current)
    _check_text(title, "title", 200)
    return _update(db, replace(current, title=title), now)


def set_topics(  # noqa: PLR0913 - signature fixed by plan Task 4
    db: sqlite3.Connection,
    idea_id: int,
    *,
    rev: int,
    actor_id: int,
    topic_ids: Sequence[int],
    now: datetime,
) -> Idea:
    current = _writable_idea(db, idea_id, actor_id, rev)
    _require_editable_note(db, current)
    topics = _topic_list(topic_ids)
    return _update(db, replace(current, topic_ids=topics), now)


def publish(
    db: sqlite3.Connection, idea_id: int, *, rev: int, actor_id: int, now: datetime
) -> Idea:
    current = _writable_idea(db, idea_id, actor_id, rev)
    if current.state != "draft":
        raise InvalidTransition("Only a draft can be published.")
    if _is_research_note(db, current.id):
        raise InvalidTransition("Publish through the research note lifecycle.")
    has_version = db.execute(
        "SELECT 1 FROM thesis_versions WHERE idea_id = ? LIMIT 1", (current.id,)
    ).fetchone()
    if has_version is None:
        raise NoVersion("Publishing requires a thesis version.")
    return _update(db, replace(current, state="published"), now)


def archive(
    db: sqlite3.Connection, idea_id: int, *, rev: int, actor_id: int, now: datetime
) -> Idea:
    current = _writable_idea(db, idea_id, actor_id, rev)
    if _is_research_note(db, current.id):
        raise InvalidTransition("Withdraw through the research note lifecycle.")
    return _update(db, replace(current, state="archived"), now)
