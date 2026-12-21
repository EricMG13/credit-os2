"""Store immutable draft bytes and append session-scoped revisions."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import sqlite3
import stat
import tempfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from deploy_workflow.iq import signal_carry
from deploy_workflow.iq.outbound import Label, Turn, is_session_id
from deploy_workflow.iq.safelog import error_frames
from deploy_workflow.iq.signal_carry import Holder

SUFFIXES = (".md", ".txt", ".csv", ".json", ".html")
MAX_DRAFT = 2 * 1024 * 1024

_LOGGER = logging.getLogger(__name__)
_BAD_NAME_CHAR = re.compile(r"[/\\:\x00-\x1f\x7f\ud800-\udfff]")
_RESERVED_NAME = re.compile(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", re.IGNORECASE | re.ASCII)
_SHA256 = re.compile(r"[a-f0-9]{64}")

_Origin = Literal["model", "sandbox"]
_Refusal = Literal["bad_name", "bad_type", "too_large", "damaged"]


class DraftRefused(ValueError):
    def __init__(self, code: _Refusal) -> None:
        super().__init__(code)
        self.code = code


class Missing(LookupError):
    """The named session or draft is absent from this operation's scope."""


@dataclass(frozen=True)
class Place:
    db: sqlite3.Connection
    folder_of: Callable[[str], Path]
    turn: Turn


@dataclass(frozen=True)
class Draft:
    id: int
    session_id: str
    name: str
    sha256: str
    stored_in: str
    label: Label
    origin: _Origin
    replaces: int | None


@dataclass(frozen=True)
class NewDraft:
    name: str
    content: bytes
    origin: _Origin


def _sqlite_id(value: object) -> bool:
    return type(value) is int and -(2**63) <= value < 2**63


def _session_id(place: Place) -> str:
    if not isinstance(place, Place) or not isinstance(place.turn, Turn):
        raise Missing
    session_id = place.turn.session_id
    if not is_session_id(session_id):
        raise Missing
    if not isinstance(place.db, sqlite3.Connection) or not callable(place.folder_of):
        raise DraftRefused("damaged")
    return session_id


def _validate(new: NewDraft) -> None:
    if not isinstance(new, NewDraft):
        raise DraftRefused("bad_type")
    name = new.name
    if type(name) is not str or _BAD_NAME_CHAR.search(name):
        raise DraftRefused("bad_name")
    stem, dot, suffix = name.rpartition(".")
    if not stem.strip(". ") or stem.endswith(" ") or dot + suffix not in SUFFIXES:
        raise DraftRefused("bad_name")
    if _RESERVED_NAME.fullmatch(name.partition(".")[0]):
        raise DraftRefused("bad_name")
    if type(new.origin) is not str or new.origin not in ("model", "sandbox"):
        raise DraftRefused("bad_type")
    if type(new.content) is not bytes:
        raise DraftRefused("bad_type")
    if len(new.content) > MAX_DRAFT:
        raise DraftRefused("too_large")
    try:
        new.content.decode("utf-8")
    except UnicodeDecodeError:
        raise DraftRefused("bad_type") from None


def validate_many(items: Iterable[NewDraft]) -> tuple[NewDraft, ...]:
    """Validate every draft entry before any staging, publication, or DB write."""
    batch = tuple(items)
    for item in batch:
        _validate(item)
    return batch


def _folder(place: Place, stored_in: str) -> Path:
    try:
        folder = place.folder_of(stored_in)
    except LookupError as error:
        error_frames(_LOGGER, "draft folder", error)
        raise DraftRefused("damaged") from None
    if not isinstance(folder, Path):
        raise DraftRefused("damaged")
    return folder / "drafts"


def _timestamp(now: datetime) -> str:
    if type(now) is not datetime:
        raise DraftRefused("damaged")
    return now.isoformat()


def _require_directory(folder: Path) -> None:
    if not stat.S_ISDIR(os.lstat(folder).st_mode):
        raise DraftRefused("damaged")


def _verified_bytes(path: Path, sha256: str) -> bytes:
    _require_directory(path.parent)
    no_follow = getattr(os, "O_NOFOLLOW", 0)
    nonblock = getattr(os, "O_NONBLOCK", 0)
    if not (no_follow and nonblock) and not stat.S_ISREG(os.lstat(path).st_mode):
        raise DraftRefused("damaged")
    descriptor = os.open(path, os.O_RDONLY | no_follow | nonblock)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise DraftRefused("damaged")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            content = stream.read(MAX_DRAFT + 1)
    finally:
        os.close(descriptor)
    if len(content) > MAX_DRAFT or hashlib.sha256(content).hexdigest() != sha256:
        raise DraftRefused("damaged") from None
    return content


def _publish(folder: Path, content: bytes, sha256: str) -> bool:
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    _require_directory(folder)
    descriptor, name = tempfile.mkstemp(dir=folder, suffix=".part")
    staged = Path(name)
    final = folder / sha256
    try:
        owns_descriptor = True
        try:
            with os.fdopen(descriptor, "wb") as stream:
                owns_descriptor = False
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
        finally:
            if owns_descriptor:
                os.close(descriptor)
        try:
            os.link(staged, final)
            return True
        except FileExistsError:
            if _verified_bytes(final, sha256) != content:
                raise DraftRefused("damaged") from None
            return False
    finally:
        staged.unlink(missing_ok=True)


def _publish_many(folder: Path, items: Sequence[tuple[NewDraft, str]], created: list[str]) -> None:
    seen: set[str] = set()
    for new, sha256 in items:
        if sha256 in seen:
            continue
        seen.add(sha256)
        if _publish(folder, new.content, sha256):
            created.append(sha256)


def _acquire_cleanup_lock(db: sqlite3.Connection) -> tuple[bool, bool]:
    if db.in_transaction:
        return True, False
    try:
        db.execute("BEGIN IMMEDIATE")
    except sqlite3.Error as error:
        error_frames(_LOGGER, "draft cleanup lock", error)
        return False, False
    return True, True


def _unlink_unreferenced(db: sqlite3.Connection, dir_fd: int, created: Sequence[str]) -> None:
    query = "SELECT 1 FROM drafts WHERE sha256 = ? LIMIT 1"
    for sha256 in created:
        try:
            if db.execute(query, (sha256,)).fetchone() is None:
                os.unlink(sha256, dir_fd=dir_fd)
        except FileNotFoundError:
            continue
        except (OSError, sqlite3.Error) as error:
            error_frames(_LOGGER, "draft cleanup", error)


def _cleanup_created(db: sqlite3.Connection, folder: Path, created: Sequence[str]) -> None:
    if not created:
        return
    locked, reacquired = _acquire_cleanup_lock(db)
    if not locked:
        return
    dir_fd: int | None = None
    try:
        _require_directory(folder)
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
        dir_fd = os.open(folder, flags)
        _unlink_unreferenced(db, dir_fd, created)
    except (OSError, DraftRefused) as error:
        error_frames(_LOGGER, "draft cleanup dir", error)
    finally:
        if dir_fd is not None:
            os.close(dir_fd)
        if reacquired and db.in_transaction:
            try:
                db.execute("ROLLBACK")
            except sqlite3.Error as error:
                error_frames(_LOGGER, "draft cleanup rollback", error)


def _insert(
    db: sqlite3.Connection,
    values: tuple[str, str, str, str, Label, _Origin, int | None, str],
) -> Draft:
    row = db.execute(
        """
        INSERT INTO drafts (session_id, name, sha256, stored_in, label, origin, replaces, made_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        RETURNING id, session_id, name, sha256, stored_in, label, origin, replaces
        """,
        values,
    ).fetchone()
    if row is None:
        raise DraftRefused("damaged")
    return Draft(*row)


def _label(db: sqlite3.Connection, session_id: str) -> Label:
    row = db.execute("SELECT label FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise Missing
    label = row[0]
    if label == "public":
        return "public"
    if label == "private":
        return "private"
    raise DraftRefused("damaged")


def _append_many(
    db: sqlite3.Connection,
    session_id: str,
    label: Label,
    items: Sequence[tuple[NewDraft, str]],
    now: datetime,
) -> tuple[Draft, ...]:
    session = Holder("session", session_id)
    at = _timestamp(now)
    created: list[Draft] = []
    for new, sha256 in items:
        row = db.execute(
            "SELECT id FROM drafts WHERE session_id = ? AND name = ? ORDER BY id DESC LIMIT 1",
            (session_id, new.name),
        ).fetchone()
        replaces = row[0] if row is not None else None
        draft = _insert(
            db,
            (session_id, new.name, sha256, session_id, label, new.origin, replaces, at),
        )
        signal_carry.copy(db, session, Holder("draft", draft.id), now=now)
        created.append(draft)
    return tuple(created)


def _rollback_savepoint(db: sqlite3.Connection) -> None:
    if not db.in_transaction:
        return
    try:
        db.execute("ROLLBACK TO SAVEPOINT draft_batch")
        db.execute("RELEASE SAVEPOINT draft_batch")
    except sqlite3.Error as error:
        error_frames(_LOGGER, "draft savepoint rollback", error)


def _commit_batch(
    place: Place,
    session_id: str,
    prepared: Sequence[tuple[NewDraft, str]],
    now: datetime,
    *,
    cleanup_on_db_fail: bool,
) -> tuple[Draft, ...]:
    db = place.db
    db.execute("BEGIN IMMEDIATE")
    try:
        label = _label(db, session_id)
        folder = _folder(place, session_id)
        created: list[str] = []
        cleanup = True
        db.execute("SAVEPOINT draft_batch")
        try:
            _publish_many(folder, prepared, created)
            cleanup = cleanup_on_db_fail
            written = _append_many(db, session_id, label, prepared, now)
            db.execute("COMMIT")
            return written
        except BaseException:
            _rollback_savepoint(db)
            if cleanup:
                _cleanup_created(db, folder, created)
            raise
    finally:
        if db.in_transaction:
            try:
                db.execute("ROLLBACK")
            except sqlite3.Error as error:
                error_frames(_LOGGER, "draft transaction rollback", error)


def _write_batch(
    place: Place,
    items: Iterable[NewDraft],
    *,
    now: datetime,
    cleanup_on_db_fail: bool,
) -> tuple[Draft, ...]:
    batch = validate_many(items)
    session_id = _session_id(place)
    db = place.db
    try:
        if db.in_transaction:
            raise DraftRefused("damaged")
        _timestamp(now)
        if not batch:
            return ()
        prepared = tuple((new, hashlib.sha256(new.content).hexdigest()) for new in batch)
        return _commit_batch(
            place, session_id, prepared, now, cleanup_on_db_fail=cleanup_on_db_fail
        )
    except DraftRefused:
        raise
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError) as error:
        error_frames(_LOGGER, "draft write", error)
        raise DraftRefused("damaged") from None


def write_many(place: Place, items: Iterable[NewDraft], *, now: datetime) -> tuple[Draft, ...]:
    """Validate and publish all drafts, then commit revisions and provenance together."""
    return _write_batch(place, items, now=now, cleanup_on_db_fail=True)


def write(place: Place, new: NewDraft, *, now: datetime) -> Draft:
    """Publish the bytes, then commit the revision and its records together."""
    return _write_batch(place, (new,), now=now, cleanup_on_db_fail=False)[0]


def read(place: Place, draft_id: int) -> tuple[Draft, bytes]:
    """Read a visible revision using only the stored session and content digest."""
    session_id = _session_id(place)
    if not _sqlite_id(draft_id):
        raise Missing
    db = place.db
    try:
        row = db.execute(
            """
            SELECT id, session_id, name, sha256, stored_in, label, origin, replaces
            FROM drafts WHERE id = ? AND session_id = ?
            """,
            (draft_id, session_id),
        ).fetchone()
        if row is None or not signal_carry.loadable(db, (Holder("draft", draft_id),)):
            raise Missing
        draft = Draft(*row)
        if type(draft.sha256) is not str or not _SHA256.fullmatch(draft.sha256):
            raise DraftRefused("damaged")
        if not is_session_id(draft.stored_in):
            raise DraftRefused("damaged")
        return draft, _verified_bytes(_folder(place, draft.stored_in) / draft.sha256, draft.sha256)
    except DraftRefused:
        raise
    except (OSError, sqlite3.Error, ValueError, TypeError) as error:
        error_frames(_LOGGER, "draft read", error)
        raise DraftRefused("damaged") from None


def copy_rows(db: sqlite3.Connection, source: str, target: str, *, now: datetime) -> int:
    """Copy revisions and provenance in the caller's fork transaction."""
    if not is_session_id(source) or not is_session_id(target) or source == target:
        raise DraftRefused("damaged")
    try:
        if not isinstance(db, sqlite3.Connection) or not db.in_transaction:
            raise DraftRefused("damaged")
        if db.execute("SELECT 1 FROM sessions WHERE id = ?", (target,)).fetchone() is None:
            raise DraftRefused("damaged")
        at = _timestamp(now)
        rows = db.execute(
            """
            SELECT id, session_id, name, sha256, stored_in, label, origin, replaces
            FROM drafts WHERE session_id = ? ORDER BY id
            """,
            (source,),
        ).fetchall()
        copied: dict[int, int] = {}
        for row in rows:
            draft = Draft(*row)
            replaces = copied[draft.replaces] if draft.replaces is not None else None
            new = _insert(
                db,
                (
                    target,
                    draft.name,
                    draft.sha256,
                    draft.stored_in,
                    draft.label,
                    draft.origin,
                    replaces,
                    at,
                ),
            )
            signal_carry.copy(db, Holder("draft", draft.id), Holder("draft", new.id), now=now)
            copied[draft.id] = new.id
        return len(copied)
    except DraftRefused:
        raise
    except (sqlite3.Error, KeyError, TypeError, ValueError, OverflowError) as error:
        error_frames(_LOGGER, "draft copy", error)
        raise DraftRefused("damaged") from None
