"""Version 2 of the analyst inputs store."""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from deploy_workflow.accounts import store as accounts
from deploy_workflow.iq import topic_keys

FILE = "iq.db"
SCHEMA_VERSION = 2
KINDS = ("recommendation", "research", "note", "reviewed")
_VERSION_1_HASH = "eb92096da15f3ffd90b1ebfbd612f3dcdbf32617470efeff64c041ebd6817fee"
_LOG = logging.getLogger(__name__)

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
    run_id TEXT, run_as_of TEXT, run_digest TEXT, run_case_kind TEXT,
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
CREATE TABLE theme_claims (
    version_id INTEGER NOT NULL, position INTEGER NOT NULL CHECK (position >= 0),
    claim_id TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('sourced', 'derived', 'accepted')),
    body TEXT NOT NULL, issuer_key TEXT NOT NULL, metric TEXT,
    period_kind TEXT CHECK (period_kind IS NULL OR period_kind IN ('FY', 'LTM', 'quarter')),
    period_end TEXT, PRIMARY KEY (version_id, position), UNIQUE (version_id, claim_id)
);
CREATE TABLE theme_drawn (version_id INTEGER PRIMARY KEY, draft TEXT NOT NULL, body TEXT NOT NULL);
"""
_SCHEMA_HASH = hashlib.sha256(_SCHEMA.encode()).hexdigest()
_STATEMENTS = tuple(statement.strip() for statement in _SCHEMA.strip().rstrip(";").split(";"))
_INPUT_OBJS = frozenset(
    {("table", "inputs"), ("index", "inputs_by_topic"), ("index", "one_review")}
)
_V1_TABLES = frozenset({"meta", "topics", "topic_moves", "inputs", "run_marks"})
_V1_INDEXES = {"inputs_by_topic": "inputs", "one_review": "inputs", "one_run_mark": "run_marks"}
_INPUT_COLS = (
    "id, topic_id, kind, author_id, text, grade, thesis_version_id, run_id, run_as_of, run_digest,"
    " run_case_kind, label, state, committed_at, rev, withdrawn_by, withdrawn_at, withdrawn_reason"
)
_COPY_INPUTS = (
    "INSERT INTO main.inputs (id, topic_id, kind, author_id, text, grade, thesis_version_id,"
    " run_id, run_as_of, run_digest, run_case_kind, label, state, committed_at, rev,"
    " withdrawn_by, withdrawn_at, withdrawn_reason) SELECT id, topic_id, kind, author_id, text,"
    " grade, thesis_version_id, run_id, run_as_of, run_digest, run_case_kind, label, state,"
    " committed_at, rev, withdrawn_by, withdrawn_at, withdrawn_reason FROM temp.inputs_holding"
)
_THEME_TABLES = frozenset({"theme_claims", "theme_drawn"})
_PreservedState = tuple[list[tuple[object, ...]], list[tuple[object, ...]]]
with closing(sqlite3.connect(":memory:")) as _mem:
    _mem.executescript(_SCHEMA)
    _rows = _mem.execute("SELECT type, name FROM sqlite_master")
    _V2_OBJS = frozenset((str(k).lower(), str(n).lower()) for k, n in _rows)
RefusalReason = Literal["not_this_build", "unknown_version", "not_private", "cannot_open"]
_OPEN_ERRORS = {sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB}
_OPEN_ERRORS |= {sqlite3.SQLITE_READONLY}  # also a journal or WAL a reader cannot replay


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
    run_id: str | None
    run_as_of: str | None
    run_digest: str | None
    run_case_kind: str | None
    label: str
    state: str
    committed_at: str
    rev: int
    withdrawn_by: int | None
    withdrawn_at: str | None
    withdrawn_reason: str | None
    grade: str | None = None


@dataclass(frozen=True)
class NewInput:
    kind: str
    author_id: int
    text: str | None
    run_id: str | None
    run_as_of: str | None
    run_digest: str | None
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
    (has_meta,) = db.execute(
        "SELECT max(type = 'table' AND name = 'meta' AND sql LIKE 'CREATE TABLE %')"
        " FROM sqlite_master"
    ).fetchone()
    if has_meta is None:
        return False
    columns = {row["name"] for row in db.execute("PRAGMA table_info(meta)")} if has_meta else set()
    meta = dict(db.execute("SELECT key, value FROM meta")) if {"key", "value"} <= columns else {}
    version = meta.get("schema_version")
    if version is not None and version != str(SCHEMA_VERSION):
        raise StoreRefused("unknown_version", f"The IQ store {path} has an unknown version.")
    if version is None or meta.get("schema_hash") != _SCHEMA_HASH:
        raise StoreRefused("not_this_build", f"The IQ store {path} was not made by this build.")
    return True


def _is_version_1(db: sqlite3.Connection) -> bool:
    q = "SELECT max(type='table' AND name='meta' AND sql LIKE 'CREATE TABLE %') FROM sqlite_master"
    (has_meta,) = db.execute(q).fetchone()
    cols = {col["name"] for col in db.execute("PRAGMA table_info(meta)")} if has_meta else set()
    meta = dict(db.execute("SELECT key, value FROM meta")) if {"key", "value"} <= cols else {}
    return meta.get("schema_version") == "1" and meta.get("schema_hash") == _VERSION_1_HASH


def _has_v1_core(
    db: sqlite3.Connection, objects: Mapping[tuple[str, str], tuple[str, str]]
) -> bool:
    for table in _V1_TABLES:
        entry = objects.get(("table", table))
        if entry is None or entry[0] != table or " ".join(entry[1].split()[:2]) != "CREATE TABLE":
            return False
    if any(objects.get(("index", i), ("", ""))[0] != t for i, t in _V1_INDEXES.items()):
        return False
    meta_cols = tuple(str(row["name"]) for row in db.execute("PRAGMA main.table_xinfo(meta)"))
    input_cols = tuple(str(row["name"]) for row in db.execute("PRAGMA main.table_xinfo(inputs)"))
    return meta_cols == ("key", "value") and input_cols == tuple(_INPUT_COLS.split(", "))


def _is_v1_objects(db: sqlite3.Connection) -> bool:
    objects: dict[tuple[str, str], tuple[str, str]] = {}
    q = "SELECT type, name, tbl_name, sql FROM main.sqlite_master"
    for kind, name, tbl_name, sql in db.execute(q):
        kind_l, name_l, tbl_l = str(kind).lower(), str(name).lower(), str(tbl_name).lower()
        is_meta_obj = (kind_l, name_l) == ("table", "meta") or (
            kind_l == "index" and name_l.startswith("sqlite_autoindex_meta_") and sql is None
        )
        bad_input = tbl_l == "inputs" and (kind_l, name_l) not in _INPUT_OBJS
        bad_meta = tbl_l == "meta" and not is_meta_obj
        if bad_input or bad_meta or name_l in _THEME_TABLES or tbl_l in _THEME_TABLES:
            return False
        objects[(kind_l, name_l)] = (tbl_l, "" if sql is None else str(sql).upper())
    return _has_v1_core(db, objects)


def _probe_store(db: sqlite3.Connection, path: Path) -> bool | None:
    if _is_version_1(db):
        if not _is_v1_objects(db):
            raise StoreRefused("not_this_build", "The IQ store was not made by this build.")
        return None
    return _verify(db, path)


def _check_v1_migratable(db: sqlite3.Connection, path: Path) -> bool:
    state = _probe_store(db, path)
    if state is False:
        raise StoreRefused("not_this_build", "The IQ store was not made by this build.")
    return state is None


def _preserved_state(db: sqlite3.Connection) -> _PreservedState:
    rows = db.execute("SELECT type, name, tbl_name, sql FROM main.sqlite_master ORDER BY 1, 2")
    master = [tuple(r) for r in rows if (str(r[0]).lower(), str(r[1]).lower()) not in _V2_OBJS]
    meta_q = (
        "SELECT key, value FROM main.meta"
        " WHERE key NOT IN ('schema_version', 'schema_hash') ORDER BY key"
    )
    return master, [tuple(r) for r in db.execute(meta_q)]


def _apply_v2_schema(db: sqlite3.Connection) -> None:
    db.execute("CREATE TEMP TABLE inputs_holding AS SELECT * FROM main.inputs")
    db.execute("DROP TABLE main.inputs")
    db.execute(_STATEMENTS[3])
    if db.execute("SELECT 1 FROM temp.inputs_holding LIMIT 1").fetchone() is not None:
        db.execute(_COPY_INPUTS)
    db.execute("DROP TABLE temp.inputs_holding")
    for idx in (4, 5, 8, 9):
        db.execute(_STATEMENTS[idx])
    meta = ((str(SCHEMA_VERSION), "schema_version"), (_SCHEMA_HASH, "schema_hash"))
    db.executemany("UPDATE main.meta SET value = ? WHERE key = ?", meta)


def _check_migrated(
    db: sqlite3.Connection,
    before_digests: Mapping[str, str],
    before_state: _PreservedState,
    after_digests: Mapping[str, str],
) -> bool:
    before_keys, after_keys = set(before_digests), set(after_digests)
    if after_keys - before_keys != _THEME_TABLES or before_keys - after_keys:
        return False
    changed = {k for k, v in before_digests.items() if after_digests[k] != v}
    if changed - {"sqlite_master", "meta"} or _preserved_state(db) != before_state:
        return False
    meta_q = "SELECT key, value FROM main.meta WHERE key IN ('schema_version', 'schema_hash')"
    expected_meta = {"schema_version": str(SCHEMA_VERSION), "schema_hash": _SCHEMA_HASH}
    meta_rows = db.execute(meta_q).fetchall()
    if len(meta_rows) != len(expected_meta) or dict(meta_rows) != expected_meta:
        return False
    no_rows = (
        "SELECT 1 FROM main.theme_claims LIMIT 1",
        "SELECT 1 FROM main.theme_drawn LIMIT 1",
        *(f"PRAGMA main.foreign_key_check({t})" for t in ("inputs", *_THEME_TABLES)),
    )
    return all(db.execute(query).fetchone() is None for query in no_rows)


def _checked_text(text: str | None) -> str | None:
    if text is not None and any("\ud800" <= character <= "\udfff" for character in text):
        raise ValueError("The input contains invalid Unicode.")
    return text


def _input(row: sqlite3.Row) -> InputRow:
    fields = dict(row)
    del fields["thesis_version_id"]
    return InputRow(**fields)


def _require_revision(row: sqlite3.Row | None, input_id: int | str, rev: int) -> None:
    if row is None:
        raise Missing("The input does not exist.")
    if row["rev"] != rev or row["state"] != "published":
        raise RevisionConflict(input_id, row["rev"], row["state"])


def _topic_for(db: sqlite3.Connection, key: str, expected_kind: str) -> Topic | None:
    row = db.execute("SELECT id, key, rev, kind FROM topics WHERE key = ?", (key,)).fetchone()
    if row is None:
        return None
    if row["kind"] != expected_kind:
        raise ValueError("Topic kind does not match topic key.")
    return Topic(row["id"], row["key"], row["rev"])


def _make_topic(db: sqlite3.Connection, key: str) -> Topic:
    kind = topic_keys.kind_of(key)
    row = db.execute(
        "INSERT INTO topics (key, rev, kind) VALUES (?, 0, ?) RETURNING id", (key, kind)
    ).fetchone()
    return Topic(row[0], key, 0)


def _require_issuer_key(key: str) -> None:
    if topic_keys.kind_of(key) != "issuer":
        raise ValueError("Only issuer topics can be moved.")


def _has_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _validate_add(key: str, new: NewInput) -> str:
    topic_kind = topic_keys.kind_of(key)
    if topic_kind == "issuer":
        if not _has_text(new.run_id) or not _has_text(new.run_digest):
            raise ValueError("The run reference and digest are required.")
    elif topic_kind in ("sector", "industry"):
        run_fields = (new.run_id, new.run_as_of, new.run_digest, new.run_case_kind)
        if any(field is not None for field in run_fields):
            raise ValueError("A sector or industry input cannot carry a run reference.")
        if new.kind == "reviewed":
            raise ValueError("A sector or industry topic cannot hold a reviewed mark.")
    else:
        raise ValueError("Unknown topic kind.")
    _checked_text(new.text)
    return topic_kind


class Store:
    """Use one connection per operation and serialize writes before reading revisions."""

    def __init__(self, folder: Path) -> None:
        self._path = folder / FILE
        _check_folder(folder)
        if not self._path.exists() and not self._path.is_symlink():
            accounts._create_file(self._path)
        # A writable reader removes the -wal/-shm it made; beside a journal, read only (no replay).
        journal = any(Path(f"{self._path}{end}").exists() for end in ("-wal", "-shm", "-journal"))
        try:
            if not self._open_verified(journal):
                self._initialize()
            from deploy_workflow.iq import install

            with install.connect(self._path, preserve_wal=True) as db:
                accounts._enable_wal(db)
        except sqlite3.DatabaseError as error:
            if (getattr(error, "sqlite_errorcode", 0) & 0xFF) not in _OPEN_ERRORS:
                raise
            message = f"Could not open the IQ store {self._path}."
            raise StoreRefused("cannot_open", message) from error

    def _read_snapshot[T](
        self, mode: Literal["ro", "rw"], action: Callable[[sqlite3.Connection], T]
    ) -> T:
        with self._db(mode=mode) as db:

            def run() -> T:
                db.execute("BEGIN")
                try:
                    return action(db)
                finally:
                    if db.in_transaction:
                        db.rollback()

            return accounts._retry_locked(run)

    def _open_verified(self, journal: bool) -> bool:
        mode: Literal["ro", "rw"] = "ro" if journal else "rw"
        state = self._read_snapshot(mode, lambda db: _probe_store(db, self._path))
        if state is not None:
            return state
        self._migrate_to_v2()
        return self._read_snapshot(mode, lambda db: _verify(db, self._path))

    def _migrate_to_v2(self) -> None:
        from deploy_workflow.iq import install

        try:
            with install.connect(self._path, preserve_wal=True) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if not _check_v1_migratable(db, self._path):
                    return
                db.execute("DELETE FROM main.meta WHERE 0")
                install.verified_copy(self._path, f"{FILE}.before-2")
                before_digests, before_state = install.table_digests(db), _preserved_state(db)
                _apply_v2_schema(db)
                if not _check_migrated(db, before_digests, before_state, install.table_digests(db)):
                    _LOG.warning("IQ store migration check failed")
                    raise accounts.StoreError("The IQ store could not be migrated.")
        except sqlite3.Error as error:
            err = (type(error).__name__, getattr(error, "sqlite_errorname", None))
            _LOG.warning("IQ store migration failed (%s, %s)", *err)
            raise accounts.StoreError("The IQ store could not be migrated.") from None

    def _initialize(self) -> None:
        with self._write() as db:
            if _verify(db, self._path):
                return
            for statement in _STATEMENTS:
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
        with closing(sqlite3.connect(uri, uri=True, timeout=30)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            yield db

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
        topic_kind = _validate_add(key, new)
        with self._write() as db:
            if new.kind == "reviewed":
                existing = db.execute(
                    "SELECT * FROM inputs WHERE author_id = ? AND run_id = ?"
                    " AND kind = 'reviewed' AND state = 'published'",
                    (new.author_id, new.run_id),
                ).fetchone()
                if existing is not None:
                    return _input(existing), False
            topic = _topic_for(db, key, topic_kind) or _make_topic(db, key)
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
        _require_issuer_key(target_key)
        with self._write() as db:
            found = db.execute(
                "SELECT id, key, rev, kind FROM topics WHERE id = ?", (source,)
            ).fetchone()
            if found is None:
                raise Missing("The source topic does not exist.")
            if found["kind"] != "issuer":
                raise ValueError("Only issuer topics can be moved.")
            origin = Topic(found["id"], found["key"], found["rev"])
            _require_issuer_key(origin.key)
            dest = _topic_for(db, target_key, "issuer")
            current = None if dest is None else (dest.id, dest.rev)
            if origin.rev != source_rev or target != current:
                raise TopicConflict((origin.id, origin.rev), current)
            rows = db.execute(
                "SELECT id, run_id, run_digest FROM inputs WHERE topic_id = ? ORDER BY id",
                (source,),
            ).fetchall()
            if not rows:
                raise Missing("The source topic holds no input.")
            if any(row["run_id"] is None or row["run_digest"] is None for row in rows):
                raise ValueError("Only issuer topics can be moved.")
            ids = [row["id"] for row in rows]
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
