"""Version 1 of the analyst inputs store."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from deploy_workflow.accounts import store as accounts

FILE = "iq.db"
SCHEMA_VERSION = 1
KINDS = ("recommendation", "research", "note", "reviewed")

_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE topics (
    id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, rev INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('issuer', 'sector', 'industry', 'market'))
);
CREATE TABLE topic_moves (
    from_topic_id INTEGER NOT NULL REFERENCES topics(id),
    to_topic_id INTEGER NOT NULL REFERENCES topics(id),
    source_rev INTEGER NOT NULL, target_rev INTEGER, actor_id INTEGER NOT NULL,
    reason TEXT NOT NULL, at TEXT NOT NULL, input_ids TEXT NOT NULL
);
CREATE TABLE inputs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, topic_id INTEGER NOT NULL REFERENCES topics(id),
    kind TEXT NOT NULL CHECK (kind IN ('recommendation', 'research', 'note', 'reviewed')),
    author_id INTEGER NOT NULL, text TEXT, grade TEXT, thesis_version_id INTEGER,
    run_id TEXT NOT NULL, run_as_of TEXT, run_digest TEXT NOT NULL, run_case_kind TEXT,
    label TEXT NOT NULL CHECK (label IN ('public', 'private')),
    state TEXT NOT NULL CHECK (state IN ('published', 'replaced', 'withdrawn')),
    committed_at TEXT NOT NULL, rev INTEGER NOT NULL,
    withdrawn_by INTEGER, withdrawn_at TEXT, withdrawn_reason TEXT
);
CREATE INDEX inputs_by_topic ON inputs(topic_id);
CREATE UNIQUE INDEX one_review ON inputs(author_id, run_id)
    WHERE kind = 'reviewed' AND state = 'published';
CREATE TABLE run_marks (
    run_id TEXT NOT NULL, n INTEGER NOT NULL, author_id INTEGER NOT NULL,
    run_as_of TEXT, run_digest TEXT NOT NULL, run_case_kind TEXT,
    state TEXT NOT NULL CHECK (state IN ('published', 'withdrawn')),
    committed_at TEXT NOT NULL, rev INTEGER NOT NULL,
    withdrawn_by INTEGER, withdrawn_at TEXT, withdrawn_reason TEXT,
    PRIMARY KEY (run_id, n)
);
CREATE UNIQUE INDEX one_run_mark ON run_marks(run_id, author_id) WHERE state = 'published';
"""
_SCHEMA_HASH = hashlib.sha256(_SCHEMA.encode()).hexdigest()
RefusalReason = Literal["not_this_build", "unknown_version", "not_private", "cannot_open"]
_OPEN_ERRORS = {sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB}


class StoreRefused(accounts.StoreError):
    def __init__(self, reason: RefusalReason, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class Missing(LookupError):
    pass


class RevisionConflict(ValueError):
    def __init__(self, input_id: int | str, rev: int, state: str) -> None:
        super().__init__("The input revision has changed.")
        self.input_id, self.rev, self.state = input_id, rev, state


class TopicConflict(ValueError):
    def __init__(self, source: tuple[int, int], target: tuple[int, int] | None) -> None:
        super().__init__("The topic selection or revision has changed.")
        self.source, self.target = source, target


@dataclass(frozen=True)
class Topic:
    id: int
    key: str
    rev: int


@dataclass(frozen=True)
class InputRow:
    id: int
    topic_id: int
    kind: str
    author_id: int
    text: str | None
    run_id: str
    run_as_of: str | None
    run_digest: str
    run_case_kind: str | None
    label: str
    state: str
    committed_at: str
    rev: int
    withdrawn_by: int | None
    withdrawn_at: str | None
    withdrawn_reason: str | None


@dataclass(frozen=True)
class NewInput:
    kind: str
    author_id: int
    text: str | None
    run_id: str
    run_as_of: str | None
    run_digest: str
    run_case_kind: str | None
    label: str


@dataclass(frozen=True)
class RunMark:
    run_id: str
    n: int
    author_id: int
    run_as_of: str | None
    run_digest: str
    run_case_kind: str | None
    state: str
    committed_at: str
    rev: int
    withdrawn_by: int | None
    withdrawn_at: str | None
    withdrawn_reason: str | None


@dataclass(frozen=True)
class Snapshot:
    topics: Mapping[str, Topic]
    inputs: tuple[InputRow, ...]
    run_marks: tuple[RunMark, ...]


def _check_private(path: Path, label: str) -> None:
    try:
        if accounts._IS_WINDOWS:
            accounts._check_windows_folder(path)
        else:
            accounts._check_private(path, label)
            accounts._check_no_acl(path, label)
    except accounts.StoreError as error:
        raise StoreRefused("not_private", str(error)) from error


def _check_folder(folder: Path) -> None:
    if not folder.is_absolute() or folder.is_symlink():
        raise StoreRefused("not_private", f"Expected an absolute, non-symlink folder: {folder}")
    _check_private(folder, "the account store's folder")


def _verify(db: sqlite3.Connection, path: Path) -> bool:
    found = db.execute(
        "SELECT max(type = 'table' AND name = 'meta' AND sql LIKE 'CREATE TABLE %')"
        " FROM sqlite_master"
    )
    (has_meta,) = found.fetchone()
    if has_meta is None:
        return False
    columns = {row[0] for row in db.execute("PRAGMA table_info(meta)")} if has_meta else set()
    meta = dict(db.execute("SELECT key, value FROM meta")) if {"key", "value"} <= columns else {}
    version = meta.get("schema_version")
    if version is not None and version != str(SCHEMA_VERSION):
        raise StoreRefused("unknown_version", f"The IQ store {path} has an unknown version.")
    if version is None or meta.get("schema_hash") != _SCHEMA_HASH:
        raise StoreRefused("not_this_build", f"The IQ store {path} was not made by this build.")
    return True


def _checked_text(text: str | None) -> str | None:
    if text is not None and any("\ud800" <= character <= "\udfff" for character in text):
        raise ValueError("The input contains invalid Unicode.")
    return text


def _input(row: sqlite3.Row) -> InputRow:
    fields = dict(row)
    del fields["grade"], fields["thesis_version_id"]
    return InputRow(**fields)


def _require_revision(row: sqlite3.Row | None, input_id: int | str, rev: int) -> None:
    if row is None:
        raise Missing("The input does not exist.")
    if row["rev"] != rev or row["state"] != "published":
        raise RevisionConflict(input_id, row["rev"], row["state"])


def _topic_for(db: sqlite3.Connection, key: str) -> Topic | None:
    row = db.execute("SELECT id, key, rev FROM topics WHERE key = ?", (key,)).fetchone()
    return None if row is None else Topic(*row)


def _make_topic(db: sqlite3.Connection, key: str) -> Topic:
    row = db.execute(
        "INSERT INTO topics (key, rev, kind) VALUES (?, 0, 'issuer') RETURNING id", (key,)
    ).fetchone()
    return Topic(row[0], key, 0)


class Store:
    """Use one connection per operation and serialize writes before reading revisions."""

    def __init__(self, folder: Path) -> None:
        self._path = folder / FILE
        _check_folder(folder)
        if not self._path.exists() and not self._path.is_symlink():
            accounts._create_file(self._path)
        try:
            with self._db(mode="ro") as db:
                made = accounts._retry_locked(lambda: _verify(db, self._path))
            if not made:
                self._initialize()
            with self._db() as db:
                accounts._enable_wal(db)
        except sqlite3.DatabaseError as error:
            code = getattr(error, "sqlite_errorcode", 0)
            recovery = (code & 0xFFFF) == sqlite3.SQLITE_READONLY_RECOVERY
            if (code & 0xFF) not in _OPEN_ERRORS and not recovery:
                raise
            message = f"Could not open the IQ store {self._path}."
            raise StoreRefused("cannot_open", message) from error

    def _initialize(self) -> None:
        with self._write() as db:
            if _verify(db, self._path):
                return
            for statement in _SCHEMA.strip().rstrip(";").split(";"):
                db.execute(statement)
            db.executemany(
                "INSERT INTO meta (key, value) VALUES (?, ?)",
                (("schema_version", str(SCHEMA_VERSION)), ("schema_hash", _SCHEMA_HASH)),
            )

    @contextmanager
    def _db(self, mode: Literal["ro", "rw"] = "rw") -> Iterator[sqlite3.Connection]:
        _check_folder(self._path.parent)
        if self._path.is_symlink():
            raise StoreRefused("not_private", f"The IQ store {self._path} is a symlink.")
        if not accounts._IS_WINDOWS:
            _check_private(self._path, "the IQ store")
        uri = f"{self._path.as_uri()}?mode={mode}"
        if mode == "ro" and self._clean_wal():
            uri += "&immutable=1"
        with closing(sqlite3.connect(uri, uri=True, timeout=30)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            yield db

    def _clean_wal(self) -> bool:
        # Keep locking during rollback-mode creation. A WAL reader may update an existing -shm.
        if not self._path.is_file():
            return False
        try:
            with self._path.open("rb") as file:
                wal = file.read(20)[18:20] == b"\x02\x02"  # SQLite header write/read versions
        except OSError:
            # Let SQLite report the open failure with its database error code.
            return False
        return wal and not any(
            self._path.with_name(FILE + suffix).exists() for suffix in ("-wal", "-shm")
        )

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def snapshot(self, private_runs: frozenset[str]) -> Snapshot:
        with self._db() as db, db:
            db.execute("BEGIN")
            topics = {
                row["key"]: Topic(*row)
                for row in db.execute("SELECT id, key, rev FROM topics ORDER BY id")
            }
            inputs = tuple(_input(row) for row in db.execute("SELECT * FROM inputs ORDER BY id"))
            marks = db.execute(
                "SELECT * FROM run_marks WHERE run_id IN (SELECT value FROM json_each(?))"
                " ORDER BY run_id, n",
                (json.dumps(sorted(private_runs)),),
            )
            return Snapshot(topics, inputs, tuple(RunMark(**dict(row)) for row in marks))

    def add(self, key: str, new: NewInput, *, now: datetime) -> tuple[InputRow, bool]:
        _checked_text(new.text)
        with self._write() as db:
            if new.kind == "reviewed":
                existing = db.execute(
                    "SELECT * FROM inputs WHERE author_id = ? AND run_id = ?"
                    " AND kind = 'reviewed' AND state = 'published'",
                    (new.author_id, new.run_id),
                ).fetchone()
                if existing is not None:
                    return _input(existing), False
            topic = _topic_for(db, key) or _make_topic(db, key)
            fields = asdict(new) | {"topic_id": topic.id, "committed_at": accounts.utc_text(now)}
            row = db.execute(
                "INSERT INTO inputs (topic_id, kind, author_id, text, run_id, run_as_of,"
                " run_digest, run_case_kind, label, state, committed_at, rev)"
                " VALUES (:topic_id, :kind, :author_id, :text, :run_id, :run_as_of, :run_digest,"
                " :run_case_kind, :label, 'published', :committed_at, 1) RETURNING *",
                fields,
            ).fetchone()
            db.execute("UPDATE topics SET rev = rev + 1 WHERE id = ?", (topic.id,))
            return _input(row), True

    def withdraw(
        self, input_id: int, *, rev: int, actor_id: int, reason: str | None, now: datetime
    ) -> InputRow:
        with self._write() as db:
            row = db.execute("SELECT rev, state FROM inputs WHERE id = ?", (input_id,)).fetchone()
            _require_revision(row, input_id, rev)
            updated = db.execute(
                "UPDATE inputs SET state = 'withdrawn', rev = rev + 1,"
                " withdrawn_by = ?, withdrawn_at = ?, withdrawn_reason = ?"
                " WHERE id = ? RETURNING *",
                (actor_id, accounts.utc_text(now), _checked_text(reason), input_id),
            ).fetchone()
            return _input(updated)

    def move_inputs(  # noqa: PLR0913 - signature fixed by plan Task 2
        self,
        source: int,
        target_key: str,
        *,
        source_rev: int,
        target: tuple[int, int] | None,
        actor_id: int,
        reason: str,
        now: datetime,
    ) -> Topic:
        with self._write() as db:
            found = db.execute("SELECT id, key, rev FROM topics WHERE id = ?", (source,)).fetchone()
            if found is None:
                raise Missing("The source topic does not exist.")
            origin = Topic(*found)
            dest = _topic_for(db, target_key)
            current = None if dest is None else (dest.id, dest.rev)
            if origin.rev != source_rev or target != current:
                raise TopicConflict((origin.id, origin.rev), current)
            rows = db.execute("SELECT id FROM inputs WHERE topic_id = ? ORDER BY id", (source,))
            ids = [row[0] for row in rows]
            if not ids:
                raise Missing("The source topic holds no input.")
            if dest == origin:
                raise ValueError("The source and target are the same topic.")
            dest = dest or _make_topic(db, target_key)
            db.execute(
                "UPDATE inputs SET topic_id = ?, rev = rev + 1 WHERE topic_id = ?",
                (dest.id, source),
            )
            audit = (source, dest.id, source_rev, target[1] if target else None, actor_id)
            db.execute(
                "INSERT INTO topic_moves (from_topic_id, to_topic_id, source_rev, target_rev,"
                " actor_id, reason, at, input_ids) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (*audit, _checked_text(reason), accounts.utc_text(now), json.dumps(ids)),
            )
            db.execute("UPDATE topics SET rev = rev + 1 WHERE id IN (?, ?)", (source, dest.id))
            return Topic(dest.id, dest.key, dest.rev + 1)

    def add_run_mark(  # noqa: PLR0913 - signature fixed by plan Task 2
        self,
        run_id: str,
        author_id: int,
        *,
        run_as_of: str | None,
        run_digest: str,
        run_case_kind: str | None,
        now: datetime,
    ) -> tuple[RunMark, bool]:
        with self._write() as db:
            existing = db.execute(
                "SELECT * FROM run_marks WHERE run_id = ? AND author_id = ?"
                " AND state = 'published'",
                (run_id, author_id),
            ).fetchone()
            if existing is not None:
                return RunMark(**dict(existing)), False
            committed = accounts.utc_text(now)
            row = db.execute(
                "INSERT INTO run_marks (n, run_id, author_id, run_as_of, run_digest,"
                " run_case_kind, committed_at, state, rev)"
                " VALUES ((SELECT COALESCE(MAX(n), 0) + 1 FROM run_marks WHERE run_id = ?),"
                " ?, ?, ?, ?, ?, ?, 'published', 1) RETURNING *",
                (run_id, run_id, author_id, run_as_of, run_digest, run_case_kind, committed),
            ).fetchone()
            return RunMark(**dict(row)), True

    def withdraw_run_mark(  # noqa: PLR0913 - signature fixed by plan Task 2
        self, run_id: str, n: int, *, rev: int, actor_id: int, reason: str | None, now: datetime
    ) -> RunMark:
        with self._write() as db:
            row = db.execute(
                "SELECT rev, state FROM run_marks WHERE run_id = ? AND n = ?", (run_id, n)
            ).fetchone()
            _require_revision(row, f"r{n}", rev)
            updated = db.execute(
                "UPDATE run_marks SET state = 'withdrawn', rev = rev + 1, withdrawn_by = ?,"
                " withdrawn_at = ?, withdrawn_reason = ? WHERE run_id = ? AND n = ? RETURNING *",
                (actor_id, accounts.utc_text(now), _checked_text(reason), run_id, n),
            ).fetchone()
            return RunMark(**dict(updated))
