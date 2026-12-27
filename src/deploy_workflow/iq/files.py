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
from deploy_workflow.iq import chat, file_classifier
from deploy_workflow.iq.chat import Label
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import LabelWouldRise
from deploy_workflow.model.handoff import _workbook_pages
from deploy_workflow.research import pdf_extract
from deploy_workflow.storage_core.publications import NoteFileScanDto, is_note_web_locked

MAX_BYTES = 10 * 1024 * 1024
FILES = "iq-files"
REPLACED_FLAG = "file replaced"
REPLACED_NOTICE = "A file this chat cited was replaced."

_LOG = logging.getLogger(__name__)
_TEMP_SUFFIX = ".part"
_GRACE_SECONDS = 10 * 60  # the sweep leaves younger .part files and empty folders to a live attach
_MAX_NAME = 255
_BAD_NAME_CHAR = re.compile(
    r'[/\\<>:"|?*\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069\u061c\u200e\u200f\ud800-\udfff]'
)
_RESERVED_NAME = re.compile(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", re.IGNORECASE | re.ASCII)
_SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SHA256 = re.compile(r"[a-f0-9]{64}")
_NOT_STORED = "The file could not be stored."
_NOT_SWEPT = "The stored files could not be swept."
_DAMAGED = "The stored file is damaged."
_CLEARABLE_SCAN_LOCKS = frozenset({"file_scan_partial_ocr", "file_scan_unreadable"})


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


def _prepare_place(folder: Path, files: Path, place: Path) -> None:
    if not files.exists():
        _make_private_folder(files)
    _require_directory(files)
    _make_private_folder(place)
    platform_io.fsync_directory(folder)
    platform_io.fsync_directory(files)


def _publish(store: ChatStore, folder: Path, session_id: str, data: bytes, sha256: str) -> None:
    """Put the bytes at their content address and sync the folder."""
    files = folder / FILES
    place = _session_folder(folder, session_id)
    try:
        _prepare_place(folder, files, place)
        staged = _write_temporary(place, data)
    except FileNotFoundError:
        _prepare_place(folder, files, place)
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


def _cites_file(cites_json: str, replaced: int) -> bool:
    for cite in json.loads(cites_json):
        file_id = cite.get("file_id")
        if type(file_id) is int and file_id == replaced:
            return True
    return False


def _flag_answers(db: sqlite3.Connection, session_id: str, replaced: int, at: datetime) -> None:
    flagged = False
    rows = db.execute("SELECT id, cites, flags FROM messages WHERE session_id = ?", (session_id,))
    for row in rows.fetchall():
        if not _cites_file(row["cites"], replaced):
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


def _check_session_request(
    db: sqlite3.Connection, session_id: str, request: _Request
) -> chat.Session:
    current = chat.session(db, session_id)
    if current.rev != request.rev:
        raise chat.RevConflict(current.rev)
    _, _, _, mark, replaces = request.row
    if replaces is not None:
        _check_replacement(db, session_id, replaces, mark)
    if mark == "private" and current.label == "public" and not request.accept_private:
        raise LabelWouldRise("Attaching this file would make the chat private.")
    return current


def _note_for_scan(db: sqlite3.Connection, session_id: str) -> tuple[int, str | None] | None:
    installed = db.execute(
        "SELECT count(*) FROM sqlite_schema WHERE type = 'table' "
        "AND name IN ('note_file_scans', 'research_notes')"
    ).fetchone()[0]
    if installed != 2:
        return None
    row = db.execute(
        "SELECT n.idea_id, n.web_lock_reason FROM research_notes n "
        "JOIN sessions s ON s.idea_id = n.idea_id WHERE s.id = ?",
        (session_id,),
    ).fetchone()
    return (row[0], row[1]) if row is not None else None


def _note_scan_lock(db: sqlite3.Connection, idea_id: int) -> str | None:
    if db.execute(
        "SELECT 1 FROM note_file_scans WHERE idea_id = ? AND scan_status = 'marker_hit' LIMIT 1",
        (idea_id,),
    ).fetchone():
        return "mnpi_marker_hit"
    rows = db.execute(
        "SELECT scans.* FROM files f JOIN sessions s ON s.id = f.session_id "
        "LEFT JOIN note_file_scans scans ON scans.file_id = f.id AND scans.idea_id = s.idea_id "
        "WHERE s.idea_id = ? AND f.state = 'attached' ORDER BY f.id",
        (idea_id,),
    )
    scans: list[NoteFileScanDto] = []
    missing = False
    for row in rows:
        if row["file_id"] is None:
            missing = True
            continue
        data = dict(row)
        data["matched_markers"] = json.loads(data.pop("matched_markers_json"))
        scans.append(NoteFileScanDto.from_dict(data))
    _, reason = is_note_web_locked(scans)
    # An active file predating scan records needs a clean replacement or a scan of its own.
    return reason or ("file_scan_unreadable" if missing else None)


def _record_note_scan(
    db: sqlite3.Connection, session_id: str, file_id: int, scan: file_classifier.ScanResult, at: str
) -> None:
    note = _note_for_scan(db, session_id)
    if note is None:
        return
    idea_id, existing = note
    status, markers = scan
    db.execute(
        "INSERT INTO note_file_scans "
        "(file_id, idea_id, scan_status, matched_markers_json, cleared_by, cleared_reason, "
        "scanned_at) "
        "VALUES (?, ?, ?, ?, NULL, NULL, ?)",
        (file_id, idea_id, status, json.dumps(markers), at),
    )
    scan_lock = _note_scan_lock(db, idea_id)
    if scan_lock == "mnpi_marker_hit" or existing is None or existing in _CLEARABLE_SCAN_LOCKS:
        db.execute(
            "UPDATE research_notes SET web_lock_reason = ? WHERE idea_id = ?",
            (scan_lock, idea_id),
        )


def _record(
    db: sqlite3.Connection,
    session_id: str,
    request: _Request,
    now: datetime,
    scan: file_classifier.ScanResult,
) -> StoredFile:
    current = _check_session_request(db, session_id, request)
    name, sha256, size, mark, replaces = request.row
    if mark == "private" and current.label == "public":
        chat.raise_label(db, session_id, now=now)
    added = db.execute(
        """INSERT INTO files (session_id, name, sha256, size, mark, replaces, state)
            VALUES (?, ?, ?, ?, ?, ?, 'attached') RETURNING *""",
        (session_id, name, sha256, size, mark, replaces),
    ).fetchone()
    if replaces is not None:
        db.execute("UPDATE files SET state = 'replaced' WHERE id = ?", (replaces,))
        _flag_answers(db, session_id, replaces, now)
    stored = _stored(added)
    _record_note_scan(db, session_id, stored.id, scan, utc_text(now))
    chat._advance_turn(db, current, 0)
    return stored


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
    request = _Request(rev, (name, sha256, len(data), checked, replaces), accept_private)
    with store.read() as db:  # refuse invalid chat, rev, replacement or rise before disk I/O
        _check_session_request(db, session_id, request)
    scan = file_classifier.classify_bytes(name, data)
    _store_bytes(store, folder, session_id, data, sha256)
    with store.write() as db:
        _require_stored(folder, session_id, sha256)
        return _record(db, session_id, request, now, scan)


def extract_workbook_text(raw: bytes) -> str:
    """Render stored cell text and formula caches with Desk RV omissions applied."""
    try:
        with file_classifier.checked_ooxml_archive(raw):
            pages = _workbook_pages(raw, strict_iq=True)
    except file_classifier.DOCUMENT_PARSE_ERRORS as error:
        raise ValueError(f"Workbook text is unreadable ({type(error).__name__}).") from None
    if not pages:
        raise ValueError("Workbook has no readable sheets.")
    return "\n\n".join(pages)


def extract_pdf_text(raw: bytes) -> str:
    """Read an attached PDF in the isolated worker, retaining page-level limitations."""
    result = pdf_extract.extract_pdf_pages(raw)
    match result:
        case pdf_extract.PdfExtractRefused():
            raise ValueError("PDF text is unreadable.")
    pages = [
        f"[Page {page.page_number}]\n{page.text}"
        if page.status == "ok"
        else f"[Page {page.page_number}: unreadable — no extractable text; not treated as absent]"
        for page in result.pages
    ]
    if result.truncated:
        pages.append("PDF extract truncated.")
    return "\n\n".join(pages)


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


def _should_sweep(entry: os.DirEntry[str], session_id: str, named: set[tuple[str, str]]) -> bool:
    if not entry.is_file(follow_symlinks=False):
        return False
    if entry.name.endswith(_TEMP_SUFFIX):
        return not _young(entry.stat(follow_symlinks=False).st_mtime)
    return bool(_SHA256.fullmatch(entry.name)) and (session_id, entry.name) not in named


def _sweep_folder(place: Path, session_id: str, named: set[tuple[str, str]]) -> int:
    removed = 0
    with os.scandir(place) as entries:
        for entry in list(entries):
            try:
                if _should_sweep(entry, session_id, named):
                    os.unlink(entry.path)
                    removed += 1
            except FileNotFoundError:
                continue  # an attach moved its own .part file outside the lock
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
                if entry.is_dir(follow_symlinks=False) and _SESSION_ID.fullmatch(entry.name):
                    # read the age before the sweep touches the folder
                    young = _young(entry.stat(follow_symlinks=False).st_mtime)
                    removed += _sweep_folder(Path(entry.path), entry.name, named)
                    gone = (not young and _remove_if_empty(Path(entry.path))) or gone
            except FileNotFoundError:
                continue  # a session folder vanished after the listing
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
