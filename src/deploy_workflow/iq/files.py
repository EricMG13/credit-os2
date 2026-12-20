"""Attached files: content-addressed bytes on disk and one row each in the chat store.

The bytes reach their content address before the row's transaction commits, so a reader of
a committed row always finds them. A refusal or a failed commit leaves the content file in
place for the sweep, which is the only thing that removes one. The sweep and the row's
transaction both hold the write lock, and the transaction re-checks the file first.
"""

from __future__ import annotations

import errno
import hashlib
import json
import logging
import os
import re
import sqlite3
import stat
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from deploy_workflow import platform_io
from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq import chat
from deploy_workflow.iq.chat import Label
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import LabelWouldRise

MAX_BYTES = 10 * 1024 * 1024
FILES = "iq-files"
REPLACED_FLAG = "file replaced"
REPLACED_NOTICE = "A file this chat cited was replaced."

_LOG = logging.getLogger(__name__)
_TEMP_SUFFIX = ".part"
_GRACE_SECONDS = 10 * 60  # the sweep leaves younger .part files and empty folders to a live attach
_MAX_NAME = 255
_BAD_NAME_CHAR = re.compile(
    r'[/\\:<>|?*"\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069\u061c\u200e\u200f\ud800-\udfff]'
)
_RESERVED_NAME = re.compile(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", re.IGNORECASE | re.ASCII)
_SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SHA256 = re.compile(r"[a-f0-9]{64}")
_NOT_STORED = "The file could not be stored."
_NOT_SWEPT = "The stored files could not be swept."
_DAMAGED = "The stored file is damaged."


class DamagedFile(OSError):
    """A stored file that a row names fails verification."""


class Unmarked(ValueError):
    """The file has no public or private mark."""


class MarkLowered(ValueError):
    """A replacement may not make a private file public."""


class StaleReplacement(ValueError):
    """The file to replace has already been replaced."""


@dataclass(frozen=True)
class StoredFile:
    id: int
    session_id: str
    name: str
    sha256: str
    size: int
    mark: Label
    replaces: int | None
    state: str


@dataclass(frozen=True)
class _Request:
    rev: int
    row: tuple[str, str, int, Label, int | None]
    accept_private: bool


def _stored(row: sqlite3.Row) -> StoredFile:
    mark: Label = "private" if row["mark"] == "private" else "public"
    return StoredFile(
        id=row["id"],
        session_id=row["session_id"],
        name=row["name"],
        sha256=row["sha256"],
        size=row["size"],
        mark=mark,
        replaces=row["replaces"],
        state=row["state"],
    )


def _check_mark(mark: str | None) -> Label:
    if mark == "public":
        return "public"
    if mark == "private":
        return "private"
    raise Unmarked("The file needs a public or private mark.")


def _check_name(name: str) -> None:
    if type(name) is not str or not name or len(name) > _MAX_NAME:
        raise ValueError("The file name is not allowed.")
    if _BAD_NAME_CHAR.search(name) or not name.strip(". "):
        raise ValueError("The file name is not allowed.")
    if name.startswith(" ") or name.endswith((" ", ".")) or name.rpartition(".")[0].endswith(" "):
        raise ValueError("The file name is not allowed.")
    if _RESERVED_NAME.fullmatch(name.partition(".")[0].rstrip(" ")):
        raise ValueError("The file name is not allowed.")


def _check_types(rev: object, replaces: object, accept_private: object) -> None:
    if type(rev) is not int:
        raise TypeError("The chat revision must be an integer.")
    if replaces is not None and type(replaces) is not int:
        raise TypeError("The file to replace must be an integer id.")
    if type(accept_private) is not bool:
        raise TypeError("The private accept must be true or false.")


def _check_input(session_id: str, name: str, data: bytes) -> None:
    _check_name(name)
    if type(session_id) is not str or not _SESSION_ID.fullmatch(session_id):
        raise ValueError("The chat id is not allowed.")
    if type(data) is not bytes:
        raise ValueError("The file content must be bytes.")
    if len(data) > MAX_BYTES:
        raise ValueError("The file is over the size limit.")


def _session_folder(folder: Path, session_id: str) -> Path:
    return folder / FILES / session_id


def _require_directory(path: Path) -> None:
    if not stat.S_ISDIR(os.lstat(path).st_mode):
        raise OSError(_NOT_STORED)


def _make_private_folder(path: Path) -> bool:
    try:
        path.mkdir(mode=0o700)
    except FileExistsError:
        _require_directory(path)
        return False
    return True


def _verified_bytes(path: Path, sha256: str) -> bytes:
    _require_directory(path.parent)
    no_follow = getattr(os, "O_NOFOLLOW", 0)
    nonblock = getattr(os, "O_NONBLOCK", 0)
    if not (no_follow and nonblock) and not stat.S_ISREG(os.lstat(path).st_mode):
        raise DamagedFile(_DAMAGED)
    descriptor = os.open(path, os.O_RDONLY | no_follow | nonblock)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise DamagedFile(_DAMAGED)
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            content = stream.read(MAX_BYTES + 1)
    finally:
        os.close(descriptor)
    if len(content) > MAX_BYTES or hashlib.sha256(content).hexdigest() != sha256:
        raise DamagedFile(_DAMAGED)
    return content


def _write_temporary(folder: Path, data: bytes) -> Path:
    descriptor, name = tempfile.mkstemp(dir=folder, prefix=".", suffix=_TEMP_SUFFIX)
    staged = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    return staged


def _referenced(store: ChatStore, session_id: str, sha256: str) -> bool:
    with store.read() as db:
        row = db.execute(
            "SELECT 1 FROM files WHERE session_id = ? AND sha256 = ?", (session_id, sha256)
        ).fetchone()
    return row is not None


def _intact(final: Path, data: bytes, sha256: str) -> bool:
    try:
        return _verified_bytes(final, sha256) == data
    except DamagedFile:
        return False
    except OSError as error:
        if error.errno in (errno.ENOENT, errno.ELOOP):
            return False  # gone since the check, or a symlink: nothing intact is there
        _LOG.warning("The stored file could not be read to verify it (errno %s).", error.errno)
        raise


def _ensure_session_folder(folder: Path, session_id: str) -> Path:
    files = folder / FILES
    _make_private_folder(files)
    place = _session_folder(folder, session_id)
    _make_private_folder(place)
    platform_io.fsync_directory(folder)
    platform_io.fsync_directory(files)
    return place


def _publish(store: ChatStore, folder: Path, session_id: str, data: bytes, sha256: str) -> None:
    """Put the bytes at their content address and sync the folder."""
    try:
        place = _ensure_session_folder(folder, session_id)
        staged = _write_temporary(place, data)
    except FileNotFoundError:
        # A concurrent sweep can remove an aged empty session folder before lstat or mkstemp runs.
        place = _ensure_session_folder(folder, session_id)
        staged = _write_temporary(place, data)
    final = place / sha256
    try:
        if not os.path.lexists(final) or not _intact(final, data, sha256):
            if os.path.lexists(final) and _referenced(store, session_id, sha256):
                raise DamagedFile(_DAMAGED)
            os.replace(staged, final)  # a damaged copy no row names is healed by the staged one
    finally:
        staged.unlink(missing_ok=True)
    platform_io.fsync_directory(place)


def _store_bytes(store: ChatStore, folder: Path, session_id: str, data: bytes, sha256: str) -> None:
    try:
        _publish(store, folder, session_id, data, sha256)
    except DamagedFile:
        raise
    except OSError as error:
        # The system's message names the path; callers get fixed text and the errno.
        raise OSError(error.errno, _NOT_STORED) from None


def _check_replacement(db: sqlite3.Connection, session_id: str, replaces: int, mark: Label) -> None:
    row = db.execute(
        "SELECT session_id, mark, state FROM files WHERE id = ?", (replaces,)
    ).fetchone()
    if row is None or row["session_id"] != session_id:
        raise chat.Missing("The file does not exist.")
    if row["state"] != "attached":
        raise StaleReplacement("The file was already replaced.")
    if row["mark"] == "private" and mark == "public":
        raise MarkLowered("A private file cannot be replaced by a public one.")


def _cite_matches(cite: object, replaced: int) -> bool:
    if not isinstance(cite, dict):
        return False
    file_id = cite.get("file_id")
    return type(file_id) is int and file_id == replaced


def _flag_answers(db: sqlite3.Connection, session_id: str, replaced: int, at: datetime) -> None:
    flagged = False
    rows = db.execute("SELECT id, cites, flags FROM messages WHERE session_id = ?", (session_id,))
    for row in rows.fetchall():
        if not any(_cite_matches(cite, replaced) for cite in json.loads(row["cites"])):
            continue
        flags = json.loads(row["flags"])
        if REPLACED_FLAG not in flags:
            flags.append(REPLACED_FLAG)
            db.execute("UPDATE messages SET flags = ? WHERE id = ?", (json.dumps(flags), row["id"]))
        flagged = True
    if flagged:
        chat._append_event(db, session_id, (None, "notice", REPLACED_NOTICE), utc_text(at))


def _require_stored(folder: Path, session_id: str, sha256: str) -> None:
    """Inside the row's transaction: the content file is still a regular file."""
    try:
        mode = os.lstat(_session_folder(folder, session_id) / sha256).st_mode
    except OSError as error:
        # The system's message names the path; callers get fixed text and the errno.
        raise OSError(error.errno, _NOT_STORED) from None
    if not stat.S_ISREG(mode):
        raise OSError(_NOT_STORED)


def _record(
    db: sqlite3.Connection, session_id: str, request: _Request, now: datetime
) -> StoredFile:
    current = chat.session(db, session_id)
    if current.rev != request.rev:
        raise chat.RevConflict(current.rev)
    name, sha256, size, mark, replaces = request.row
    accept_private = request.accept_private
    if replaces is not None:
        _check_replacement(db, session_id, replaces, mark)
    if mark == "private" and current.label == "public":
        if not accept_private:
            raise LabelWouldRise("Attaching this file would make the chat private.")
        chat.raise_label(db, session_id, now=now)
    added = db.execute(
        """INSERT INTO files (session_id, name, sha256, size, mark, replaces, state)
            VALUES (?, ?, ?, ?, ?, ?, 'attached') RETURNING *""",
        (session_id, name, sha256, size, mark, replaces),
    ).fetchone()
    if replaces is not None:
        db.execute("UPDATE files SET state = 'replaced' WHERE id = ?", (replaces,))
        _flag_answers(db, session_id, replaces, now)
    chat._advance_turn(db, current, 0)
    return _stored(added)


def attach(  # noqa: PLR0913 - signature fixed by plan Task 21
    store: ChatStore,
    folder: Path,
    session_id: str,
    *,
    rev: int,
    name: str,
    data: bytes,
    mark: str | None,
    replaces: int | None,
    accept_private: bool,
    now: datetime,
) -> StoredFile:
    """Attach bytes to a chat: checks, bytes in place, then one transaction (Q-10)."""
    checked = _check_mark(mark)
    _check_types(rev, replaces, accept_private)
    _check_input(session_id, name, data)
    sha256 = hashlib.sha256(data).hexdigest()
    # Refuse an unknown, stale or disallowed attach before any bytes reach the disk.
    with store.read() as db:
        current = chat.session(db, session_id)
        if current.rev != rev:
            raise chat.RevConflict(current.rev)
        if replaces is not None:
            _check_replacement(db, session_id, replaces, checked)
        if checked == "private" and current.label == "public" and not accept_private:
            raise LabelWouldRise("Attaching this file would make the chat private.")
    _store_bytes(store, folder, session_id, data, sha256)
    with store.write() as db:
        _require_stored(folder, session_id, sha256)
        request = _Request(rev, (name, sha256, len(data), checked, replaces), accept_private)
        return _record(db, session_id, request, now)


def files_of(db: sqlite3.Connection, session_id: str) -> tuple[StoredFile, ...]:
    rows = db.execute("SELECT * FROM files WHERE session_id = ? ORDER BY id", (session_id,))
    return tuple(_stored(row) for row in rows)


def stored_bytes(folder: Path, f: StoredFile) -> bytes:
    """Read the file's bytes from its content address, checking them against the name."""
    if not _SESSION_ID.fullmatch(f.session_id) or not _SHA256.fullmatch(f.sha256):
        raise DamagedFile(_DAMAGED)
    try:
        return _verified_bytes(_session_folder(folder, f.session_id) / f.sha256, f.sha256)
    except DamagedFile:
        raise
    except OSError as error:
        raise OSError(error.errno, _DAMAGED) from None


def _young(entry_mtime: float) -> bool:
    return time.time() - entry_mtime < _GRACE_SECONDS


def _sweep_folder(place: Path, session_id: str, named: set[tuple[str, str]]) -> int:
    removed = 0
    try:
        with os.scandir(place) as entries:
            listed = list(entries)
    except FileNotFoundError:
        return 0
    for entry in listed:
        try:
            if not entry.is_file(follow_symlinks=False):
                continue
            temporary = entry.name.endswith(_TEMP_SUFFIX)
            unnamed = bool(_SHA256.fullmatch(entry.name)) and (session_id, entry.name) not in named
            if not (temporary or unnamed):
                continue
            if temporary and _young(entry.stat(follow_symlinks=False).st_mtime):
                continue  # an attach may still be about to rename it
            os.unlink(entry.path)
        except FileNotFoundError:
            continue  # an attach moved or another process removed it after the listing
        removed += 1
    if removed:
        platform_io.fsync_directory(place)
    return removed


def _remove_if_empty(place: Path) -> bool:
    try:
        os.rmdir(place)  # refuses a folder that is not empty and never follows a symlink
    except OSError as error:
        if error.errno in (errno.ENOTEMPTY, errno.EEXIST, errno.ENOENT):
            return False  # kept: something is in it, or it is already gone
        raise
    return True


def _sweep_root(root: Path, named: set[tuple[str, str]]) -> int:
    removed = 0
    gone = False
    with os.scandir(root) as sessions:
        for entry in list(sessions):
            try:
                if not (entry.is_dir(follow_symlinks=False) and _SESSION_ID.fullmatch(entry.name)):
                    continue
                # read the age before the sweep touches the folder
                young = _young(entry.stat(follow_symlinks=False).st_mtime)
            except FileNotFoundError:
                continue
            removed += _sweep_folder(Path(entry.path), entry.name, named)
            gone = (not young and _remove_if_empty(Path(entry.path))) or gone
    if gone:
        platform_io.fsync_directory(root)
    return removed


def sweep_unreferenced(store: ChatStore, folder: Path) -> int:
    """Sweep under the write lock; the caller must hold no write transaction (waits 30 s)."""
    root = folder / FILES
    try:
        if root.is_symlink() or not root.is_dir():
            return 0
        with store.write() as db:
            rows = db.execute("SELECT session_id, sha256 FROM files")
            return _sweep_root(root, {(row[0], row[1]) for row in rows})
    except OSError as error:
        # The system's message names the path; callers get fixed text and the errno.
        raise OSError(error.errno, _NOT_SWEPT) from None
