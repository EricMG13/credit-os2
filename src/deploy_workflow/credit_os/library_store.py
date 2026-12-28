"""Local SQLite publication, with a separate disposable cache for extracted run data.

Publication writers own the index and payloads. Readers use mode=ro and see
SQLite's committed WAL snapshot. Cache writers can only add a result for an
identity that the publisher still holds.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import os
import sqlite3
import stat
import sys
import tempfile
import time
import unicodedata
import zlib
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PureWindowsPath
from typing import Any, NamedTuple, NotRequired, TypedDict

from deploy_workflow.storage_core.external_authority import issuer_grant_key

SCHEMA_VERSION = 1
MADE_BY = "credit-os-library/1"

_LOG = logging.getLogger(__name__)
_IS_WINDOWS = sys.platform == "win32"
_BUSY_SECONDS = 30
_DB_NAME = "library.db"
_MAX_UNPACK_BYTES = 128 * 1024 * 1024
_DIGEST_META = ("method_specs_digest", "visuals_sha256", "excluded_json", "issues_json")
_SYSTEM_META = frozenset(
    {"made_by", "schema_version", "publication_revision", "publication_digest"}
)
_INITIAL_META = {
    "made_by": MADE_BY,
    "schema_version": str(SCHEMA_VERSION),
    "publication_revision": "0",
    "method_specs_digest": "",
    "visuals_sha256": "",
    "preview_json": "null",
    "excluded_json": "[]",
    "issues_json": "[]",
    "visuals_json": "{}",
    "models_json": "[]",
    "pins_json": "[]",
    "catalogue_sources_json": "[]",
}
_SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE runs(
    folder TEXT PRIMARY KEY,
    run_key TEXT NOT NULL,
    run_id TEXT,
    issuer_key TEXT NOT NULL,
    issuer_id TEXT,
    issuer_name TEXT NOT NULL,
    recorded_name TEXT,
    sector TEXT,
    as_of TEXT,
    pathway TEXT,
    case_kind TEXT,
    assessment_scope TEXT,
    published_at TEXT,
    execution_mode TEXT,
    publication_verified INTEGER NOT NULL CHECK(publication_verified IN (0, 1)),
    latest INTEGER NOT NULL CHECK(latest IN (0, 1)),
    latest_shared_with INTEGER NOT NULL DEFAULT 0,
    delivery_sha256 TEXT NOT NULL,
    workflow_sha256 TEXT NOT NULL,
    completion_sha256 TEXT NOT NULL,
    manifest_sha256 TEXT,
    run_fingerprint_sha256 TEXT NOT NULL,
    catalogue_json TEXT NOT NULL,
    run_summary_json TEXT NOT NULL,
    not_assessable_json TEXT NOT NULL,
    delivered_with_gaps_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_runs_issuer_as_of ON runs(issuer_key, as_of DESC);
CREATE INDEX idx_runs_as_of_folder ON runs(as_of DESC, folder);
CREATE INDEX idx_runs_run_key ON runs(run_key);
CREATE TABLE run_payloads(
    folder TEXT PRIMARY KEY REFERENCES runs(folder) ON DELETE CASCADE,
    payload_zlib BLOB NOT NULL
);
CREATE TABLE evidence_documents(
    id INTEGER PRIMARY KEY,
    run_folder TEXT NOT NULL REFERENCES runs(folder) ON DELETE CASCADE,
    issuer_key TEXT NOT NULL,
    issuer_name TEXT NOT NULL,
    run_as_of TEXT,
    doc_date TEXT,
    document_name TEXT NOT NULL,
    document_type TEXT NOT NULL,
    source TEXT NOT NULL,
    usage TEXT NOT NULL,
    read_by_json TEXT NOT NULL,
    sha256 TEXT,
    evidence_url TEXT NOT NULL,
    sort_date INTEGER NOT NULL,
    issuer_cf TEXT NOT NULL,
    doc_cf TEXT NOT NULL,
    type_cf TEXT NOT NULL,
    source_cf TEXT NOT NULL,
    search_cf TEXT NOT NULL
);
CREATE INDEX idx_ev_sort ON evidence_documents(sort_date, issuer_cf, doc_cf, run_folder);
CREATE INDEX idx_ev_folder ON evidence_documents(run_folder);
CREATE INDEX idx_ev_issuer ON evidence_documents(issuer_key);
CREATE INDEX idx_ev_type ON evidence_documents(type_cf);
CREATE INDEX idx_ev_source ON evidence_documents(source_cf);
CREATE TABLE run_cache(
    folder TEXT NOT NULL REFERENCES runs(folder) ON DELETE CASCADE,
    cache_kind TEXT NOT NULL,
    extractor_version TEXT NOT NULL,
    delivery_sha256 TEXT NOT NULL,
    workflow_sha256 TEXT NOT NULL,
    completion_sha256 TEXT NOT NULL,
    run_fingerprint_sha256 TEXT NOT NULL,
    payload_zlib BLOB NOT NULL,
    PRIMARY KEY(folder, cache_kind)
);
"""


class LibraryStoreError(ValueError):
    """The local publication could not be opened or its data was invalid."""


@dataclass(frozen=True, slots=True)
class PublicationState:
    revision: int
    digest: str
    method_specs_digest: str
    visuals_sha256: str


class RunRow(TypedDict):
    """Publication row. Nullable columns may be omitted on write."""

    folder: str
    run_key: str
    run_id: NotRequired[str | None]
    issuer_key: str
    issuer_id: NotRequired[str | None]
    issuer_name: str
    recorded_name: NotRequired[str | None]
    sector: NotRequired[str | None]
    as_of: NotRequired[str | None]
    pathway: NotRequired[str | None]
    case_kind: NotRequired[str | None]
    assessment_scope: NotRequired[str | None]
    published_at: NotRequired[str | None]
    execution_mode: NotRequired[str | None]
    publication_verified: int
    latest: int
    latest_shared_with: NotRequired[int]
    delivery_sha256: str
    workflow_sha256: str
    completion_sha256: str
    manifest_sha256: NotRequired[str | None]
    run_fingerprint_sha256: str
    catalogue_json: str
    run_summary_json: str
    not_assessable_json: str
    delivered_with_gaps_json: str
    updated_at: str


class RunCacheKeys(NamedTuple):
    delivery_sha256: str
    workflow_sha256: str
    completion_sha256: str
    run_fingerprint_sha256: str


@dataclass(frozen=True, slots=True)
class EvidenceDocument:
    """A publishable document; issuer and run metadata come from its parent run."""

    document_name: str
    document_type: str
    source: str
    usage: str
    evidence_url: str
    doc_date: str | None = None
    read_by: Sequence[str] = ()
    sha256: str | None = None


@dataclass(frozen=True, slots=True)
class RunWrite:
    row: RunRow
    payload: Mapping[str, Any]
    evidence_documents: Sequence[EvidenceDocument] = ()


@dataclass(frozen=True, slots=True)
class RunSummaryPatch:
    """Cross-run fields. Read the current summary separately from the intrinsic payload."""

    folder: str
    issuer_key: str
    issuer_name: str
    latest: int
    latest_shared_with: int
    catalogue_json: str
    run_summary_json: str


def db_path(library_dir: Path) -> Path:
    return library_dir / _DB_NAME


def _windows_drive_type(root: str) -> int:
    # ctypes.windll is only provided on Windows.
    loader = getattr(ctypes, "windll", None)
    if loader is None:
        raise LibraryStoreError("Cannot determine the type of the Windows publication drive")
    return int(loader.kernel32.GetDriveTypeW(root))


def _check_local(path: Path) -> None:
    if str(path).startswith(("\\\\", "//")):
        raise LibraryStoreError("The library publication requires a local path")
    if _IS_WINDOWS:
        root = PureWindowsPath(str(path.absolute())).anchor
        if _windows_drive_type(root) in (0, 1, 4):
            raise LibraryStoreError("The library publication requires a local Windows drive")


def _check_path(path: Path, *, directory: bool = False) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(info.st_mode) or path.is_junction():
        raise LibraryStoreError(f"Invalid library publication path: {path}")


def _is_macos_system_link(ancestor: Path) -> bool:
    return (
        sys.platform == "darwin"
        and ancestor.parent == Path("/")
        and ancestor.name in ("tmp", "var", "etc")
        and ancestor.resolve() == Path("/private") / ancestor.name
    )


def _check_ancestors(library_dir: Path) -> None:
    _check_path(library_dir, directory=True)
    for ancestor in library_dir.parents:
        if _is_macos_system_link(ancestor):
            continue
        _check_path(ancestor, directory=True)


def validate_local_library_dir(library_dir: Path, *, check_existing_files: bool = True) -> Path:
    """Resolve a local library directory after refusing links and non-regular store paths."""
    try:
        _check_local(library_dir)
        _check_ancestors(library_dir)
        resolved = library_dir.resolve()
        if resolved != library_dir:
            _check_local(resolved)
        if check_existing_files:
            _check_path(resolved / "downloads", directory=True)
            for name in (_DB_NAME, f"{_DB_NAME}-wal", f"{_DB_NAME}-shm", f"{_DB_NAME}-journal"):
                _check_path(resolved / name)
    except (OSError, RuntimeError) as exc:
        raise LibraryStoreError(f"Could not validate the library directory: {library_dir}") from exc
    return resolved


def _retry_locked[T](action: Callable[[], T]) -> T:
    """Some SQLite schema and journal operations can report locked before the busy timeout."""
    deadline = time.monotonic() + _BUSY_SECONDS
    while True:
        try:
            return action()
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() or time.monotonic() >= deadline:
                raise
            time.sleep(0.02)


@contextmanager
def _transaction(db: sqlite3.Connection) -> Iterator[None]:
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


def _uninitialized(db: sqlite3.Connection) -> bool:
    # A SQLite database with allocated pages needs a valid publication marker, even if empty.
    return int(db.execute("PRAGMA page_count").fetchone()[0]) == 0


def _create_schema(db: sqlite3.Connection) -> None:
    with _transaction(db):
        # BEGIN IMMEDIATE can allocate page one. Check whether another opener made the schema.
        if db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone() is None:
            for statement in _SCHEMA.split(";"):
                if statement.strip():
                    db.execute(statement)
            digest = _publication_digest(db, _INITIAL_META)
            initial = {**_INITIAL_META, "publication_digest": digest}
            _write_meta(db, initial)


def _verify_schema(db: sqlite3.Connection) -> None:
    markers = dict(
        db.execute("SELECT key, value FROM meta WHERE key IN ('made_by', 'schema_version')")
    )
    if markers != {"made_by": MADE_BY, "schema_version": str(SCHEMA_VERSION)}:
        raise LibraryStoreError("Unsupported library publication maker or schema version")


def _configure_db(db: sqlite3.Connection, *, create: bool, read_only: bool) -> None:
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=30000")
    db.execute("PRAGMA foreign_keys=ON")
    db.create_function("name_key", 1, _name_key, deterministic=True)
    db.create_function("evidence_search", 6, _search_fold, deterministic=True)
    if create and _retry_locked(lambda: _uninitialized(db)):
        _retry_locked(lambda: _create_schema(db))
    _retry_locked(lambda: _verify_schema(db))
    if not read_only:
        journal = _retry_locked(lambda: db.execute("PRAGMA journal_mode=WAL").fetchone())
        if journal[0] != "wal":
            raise LibraryStoreError("Could not enable WAL for the library publication")
        db.execute("PRAGMA synchronous=NORMAL")


def _prepare_shared_db(path: Path) -> None:
    try:
        path.parent.mkdir(mode=0o755, parents=True)
    except FileExistsError:
        _check_path(path.parent, directory=True)
    else:
        path.parent.chmod(0o755)
    _publish_staged(path)


def _publish_staged(path: Path) -> None:
    """Expose library.db only once its schema is committed, so a reader never sees it empty."""
    if path.exists(follow_symlinks=False):
        _check_path(path)
        return
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-stage-")
    os.close(fd)
    staged = Path(name)
    try:
        db = sqlite3.connect(staged.as_uri() + "?mode=rw", uri=True, isolation_level=None)
        try:
            _configure_db(db, create=True, read_only=True)
        finally:
            db.close()
        # Set the mode before exposing the database to concurrent WAL initializers.
        staged.chmod(0o644)
        try:
            os.link(staged, path)
        except FileExistsError:
            _check_path(path)
    finally:
        staged.unlink(missing_ok=True)


def _is_non_writable_dir(directory: Path) -> bool:
    if os.name == "nt":
        return False
    if sys.platform != "win32":
        st_rdonly = int(getattr(os, "ST_RDONLY", 0))
        if st_rdonly and (os.statvfs(directory).f_flag & st_rdonly):
            return True
    return (stat.S_IMODE(directory.lstat().st_mode) & 0o222) == 0


def _read_only_query(path: Path, *, immutable: bool) -> str:
    """Choose the SQLite read-only URI query.

    SQLite WAL cannot create ``-shm`` in a non-writable (``0o555`` or read-only mount) directory
    without sidecars, so ``mode=ro&immutable=1`` is used strictly when explicitly requested or
    when the parent directory itself is non-writable and has no WAL sidecars; mutable directories
    always use ``mode=ro`` so locking and change detection remain active.
    """
    has_sidecars = any(
        path.with_name(f"{path.name}-{suffix}").exists(follow_symlinks=False)
        for suffix in ("wal", "shm")
    )
    if immutable:
        if has_sidecars:
            raise LibraryStoreError("Immutable library publication requires absent WAL sidecars")
        return "mode=ro&immutable=1"
    if has_sidecars or os.access(path.parent, os.W_OK) or not _is_non_writable_dir(path.parent):
        return "mode=ro"
    return "mode=ro&immutable=1"


def open_db(
    library_dir: Path, *, create: bool = False, read_only: bool = False, immutable: bool = False
) -> sqlite3.Connection:
    """Open a checked store. Use immutable only for a checkpointed, fixed publication.

    SQLite WAL cannot create ``-shm`` in a non-writable (``0o555``) directory without sidecars,
    so ``mode=ro&immutable=1`` is selected strictly for non-writable checkpointed directories; live
    concurrent publishing requires a writable directory or active WAL sidecars.
    """
    library_dir = validate_local_library_dir(library_dir)
    path = db_path(library_dir)
    read_only = read_only or immutable
    create = create and not read_only
    try:
        query = "mode=rw"
        if create:
            if os.name == "nt":
                library_dir.mkdir(parents=True, exist_ok=True)
                _publish_staged(path)
            else:
                _prepare_shared_db(path)
        if read_only:
            query = _read_only_query(path, immutable=immutable)
        db = sqlite3.connect(
            f"{path.as_uri()}?{query}",
            uri=True,
            timeout=_BUSY_SECONDS,
            isolation_level=None,
        )
        try:
            _configure_db(db, create=create, read_only=read_only)
        except BaseException:
            db.close()
            raise
    except (OSError, sqlite3.DatabaseError) as exc:
        raise LibraryStoreError("Could not open the library publication") from exc
    return db


def read_meta(db: sqlite3.Connection) -> dict[str, str]:
    return dict(db.execute("SELECT key, value FROM meta"))


def overlay_run_summary(run: dict[str, Any], summary: Mapping[str, Any], folder: str) -> None:
    """Bring a stored run payload up to date with its incrementally patched summary.

    Matches the legacy library: issuer identity fields are overlaid, a group key that
    became the folder (the issuer is now ungrouped) is cleared, and cross-run keys the
    summary no longer carries (a deleted sibling) are removed.
    """
    if "issuerName" in summary:
        run["issuerName"] = summary["issuerName"]
    for field in ("issuerHeading", "issuerTerms", "revisions"):
        if field in summary:
            run[field] = summary[field]
        else:
            run.pop(field, None)
    if "issuerKey" in summary:
        if summary["issuerKey"] != folder:
            run["issuerKey"] = summary["issuerKey"]
        elif run.get("issuerKey") != folder:
            # The publisher uses the folder as a SQL grouping key for an unrecorded issuer.
            if "issuerKey" in run:
                run["issuerKey"] = None
            else:
                run.pop("issuerKey", None)


def get_publication_state(db: sqlite3.Connection) -> PublicationState:
    meta = dict(
        db.execute(
            "SELECT key, value FROM meta WHERE key IN "
            "('publication_revision', 'publication_digest', "
            "'method_specs_digest', 'visuals_sha256')"
        )
    )
    try:
        return PublicationState(
            int(meta["publication_revision"]),
            meta["publication_digest"],
            meta["method_specs_digest"],
            meta["visuals_sha256"],
        )
    except (KeyError, ValueError) as exc:
        raise LibraryStoreError("Invalid library publication state") from exc


def _name_key(value: str) -> str:
    return unicodedata.normalize("NFC", value).casefold()


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def _admission_params(
    exclude_folders: Collection[str], exclude_unreadable_stems: Collection[str]
) -> dict[str, str]:
    return {
        "hidden": _json(list(exclude_folders)),
        "unreadable": _json([_name_key(stem) for stem in exclude_unreadable_stems]),
    }


def has_unreadable_runs(
    db: sqlite3.Connection,
    exclude_unreadable_stems: Collection[str],
    *,
    folders: Collection[str] | None = None,
    issuer_keys: Collection[str] | None = None,
) -> bool:
    """Check whether an unreadable scheduler record belongs to an indexed run."""
    if not exclude_unreadable_stems:
        return False
    cursor = db.execute(
        "SELECT folder, issuer_id, issuer_key FROM runs WHERE name_key(folder) IN "
        "(SELECT value FROM json_each(:unreadable))",
        _admission_params((), exclude_unreadable_stems),
    )
    if not folders and not issuer_keys:
        return cursor.fetchone() is not None
    keys = {issuer_grant_key(key) for key in issuer_keys or ()}
    return any(
        folder in (folders or ())
        or issuer_grant_key(issuer_key) in keys
        or (issuer_id is not None and issuer_grant_key(issuer_id) in keys)
        for folder, issuer_id, issuer_key in cursor
    )


def list_runs(
    db: sqlite3.Connection,
    *,
    exclude_folders: Collection[str] = (),
    exclude_unreadable_stems: Collection[str] = (),
) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in db.execute(
            """SELECT * FROM runs
               WHERE folder NOT IN (SELECT value FROM json_each(:hidden))
                 AND name_key(folder) NOT IN (SELECT value FROM json_each(:unreadable))
               ORDER BY as_of DESC, folder""",
            _admission_params(exclude_folders, exclude_unreadable_stems),
        )
    ]


def list_run_folders(
    db: sqlite3.Connection,
    *,
    exclude_folders: Collection[str] = (),
    exclude_unreadable_stems: Collection[str] = (),
) -> list[str]:
    return [
        row[0]
        for row in db.execute(
            """SELECT folder FROM runs
               WHERE folder NOT IN (SELECT value FROM json_each(:hidden))
                 AND name_key(folder) NOT IN (SELECT value FROM json_each(:unreadable))
               ORDER BY as_of DESC, folder""",
            _admission_params(exclude_folders, exclude_unreadable_stems),
        )
    ]


def get_run_row(db: sqlite3.Connection, folder: str) -> dict[str, Any] | None:
    row = db.execute("SELECT * FROM runs WHERE folder=?", (folder,)).fetchone()
    return None if row is None else dict(row)


def _pack(payload: object) -> bytes:
    return zlib.compress(_json(payload).encode("utf-8"))


def _unpack(payload: object) -> Any:
    if not isinstance(payload, (bytes, bytearray, memoryview)):
        raise LibraryStoreError("Invalid compressed library payload")
    decompressor = zlib.decompressobj()
    try:
        raw = decompressor.decompress(payload, _MAX_UNPACK_BYTES + 1)
        too_large = len(raw) > _MAX_UNPACK_BYTES or bool(decompressor.unconsumed_tail)
        incomplete = not decompressor.eof or bool(not too_large and decompressor.flush())
    except zlib.error as exc:
        raise LibraryStoreError("Invalid compressed library payload") from exc
    if too_large or incomplete:
        raise LibraryStoreError("Invalid compressed library payload")
    try:
        return json.loads(raw)
    except (RecursionError, ValueError) as exc:
        raise LibraryStoreError("Invalid compressed library payload") from exc


def get_run_payload(db: sqlite3.Connection, folder: str) -> dict[str, Any] | None:
    """Read one stored payload. Current cross-run fields are in the run row."""
    row = db.execute("SELECT payload_zlib FROM run_payloads WHERE folder=?", (folder,)).fetchone()
    if row is None:
        return None
    payload = _unpack(row[0])
    if not isinstance(payload, dict):
        raise LibraryStoreError("The library run payload is not an object")
    return payload


def _sort_date(value: str | None) -> int:
    if value is None or len(value) != 10:
        return 0
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return 0
    return -int(value.replace("-", "")) if parsed.isoformat() == value else 0


def _search_fold(*fields: str) -> str:
    # The separator prevents a printable substring from spanning two Evidence fields.
    return "\0".join(field.casefold() for field in fields)


def _evidence_values(run: RunRow, doc: EvidenceDocument) -> tuple[object, ...]:
    as_of = run.get("as_of")
    folder, key, name = run["folder"], run["issuer_key"], run["issuer_name"]
    return (
        folder,
        key,
        name,
        as_of,
        doc.doc_date,
        doc.document_name,
        doc.document_type,
        doc.source,
        doc.usage,
        _json(list(doc.read_by)),
        doc.sha256,
        doc.evidence_url,
        _sort_date(as_of),
        name.casefold(),
        doc.document_name.casefold(),
        doc.document_type.casefold(),
        doc.source.casefold(),
        _search_fold(
            doc.document_name,
            name,
            key,
            doc.document_type,
            doc.source,
            folder,
        ),
    )


_EVIDENCE_QUERY = """
WITH admitted AS (
    SELECT * FROM evidence_documents
    WHERE run_folder NOT IN (SELECT value FROM json_each(:hidden))
      AND name_key(run_folder) NOT IN (SELECT value FROM json_each(:unreadable))
),
filtered AS (
    SELECT * FROM admitted
    WHERE (:issuer = '' OR issuer_key = :issuer OR issuer_cf = :issuer_cf)
      AND (:issuer_key = '' OR issuer_key = :issuer_key)
      AND (:document_type = '' OR type_cf = :document_type)
      AND (:source = '' OR source_cf = :source)
      AND (:run_folder = '' OR run_folder = :run_folder)
      AND (:q = '' OR instr(search_cf, :q) > 0)
),
page AS (
    SELECT * FROM filtered
    ORDER BY sort_date, issuer_cf, doc_cf, run_folder, id
    LIMIT :limit OFFSET :offset
)
SELECT (SELECT count(*) FROM filtered),
       (SELECT json_group_array(json_array(
           issuer_cf, issuer_key, issuer_name, document_type, source
       )) FROM (
           SELECT DISTINCT issuer_cf, issuer_key, issuer_name, document_type, source
           FROM admitted
       )),
       (SELECT json_group_array(json_object(
           'date', doc_date, 'documentName', document_name, 'issuerKey', issuer_key,
           'issuerName', issuer_name, 'documentType', document_type, 'runAsOf', run_as_of,
           'runFolder', run_folder, 'source', source, 'usage', usage, 'readBy', json(read_by_json),
           'evidenceUrl', evidence_url, 'sha256', sha256
       )) FROM page)
"""


def _evidence_facets(rows: Sequence[Sequence[str]]) -> dict[str, Any]:
    issuers = sorted({(fold, key, name) for fold, key, name, _, _ in rows})
    return {
        "documentTypes": sorted({row[3] for row in rows}),
        "sources": sorted({row[4] for row in rows}),
        "issuers": [{"issuerKey": key, "issuerName": name} for _, key, name in issuers],
    }


def query_evidence(  # noqa: PLR0913 - publication Evidence Hub filter contract
    db: sqlite3.Connection,
    *,
    q: str = "",
    issuer: str = "",
    issuer_key: str = "",
    document_type: str = "",
    source: str = "",
    run_folder: str = "",
    limit: int = 200,
    offset: int = 0,
    exclude_folders: Collection[str] = (),
    exclude_unreadable_stems: Collection[str] = (),
) -> dict[str, Any]:
    """Read unfiltered facets and a filtered page in one committed snapshot."""
    params = {
        **_admission_params(exclude_folders, exclude_unreadable_stems),
        "issuer": issuer.strip(),
        "issuer_cf": issuer.strip().casefold(),
        "issuer_key": issuer_key.strip(),
        "document_type": document_type.strip().casefold(),
        "source": source.strip().casefold(),
        "run_folder": run_folder.strip(),
        "q": q.strip().casefold(),
        "limit": limit,
        "offset": offset,
    }
    total, facets_json, documents_json = db.execute(_EVIDENCE_QUERY, params).fetchone()
    documents = json.loads(documents_json)
    for document in documents:
        sha256 = document["sha256"]
        if sha256 is None or len(sha256) != 64:
            del document["sha256"]
    return {
        "documents": documents,
        "totalCount": total,
        "facets": _evidence_facets(json.loads(facets_json)),
    }


def get_cached(
    db: sqlite3.Connection,
    folder: str,
    cache_kind: str,
    *,
    extractor_version: str,
    expected_keys: RunCacheKeys,
) -> Any | None:
    row = db.execute(
        """SELECT payload_zlib FROM run_cache
           WHERE folder=? AND cache_kind=? AND extractor_version=?
             AND delivery_sha256=? AND workflow_sha256=? AND completion_sha256=?
             AND run_fingerprint_sha256=?""",
        (folder, cache_kind, extractor_version, *expected_keys),
    ).fetchone()
    return None if row is None else _unpack(row[0])


def put_cached(  # noqa: PLR0913 - both the cache version and current bound identity are required
    library_dir: Path,
    folder: str,
    cache_kind: str,
    *,
    extractor_version: str,
    keys: RunCacheKeys,
    payload: Any,
    read_only: bool = False,
) -> bool:
    """A failed optional cache write is logged and leaves extraction usable for this request."""
    if read_only:
        return False
    packed = _pack(payload)
    try:
        with closing(open_db(library_dir)) as db, _transaction(db):
            cursor = db.execute(
                """INSERT OR REPLACE INTO run_cache(
                       folder, cache_kind, extractor_version, delivery_sha256, workflow_sha256,
                       completion_sha256, run_fingerprint_sha256, payload_zlib)
                   SELECT folder, ?, ?, delivery_sha256, workflow_sha256, completion_sha256,
                          run_fingerprint_sha256, ?
                   FROM runs WHERE folder=? AND delivery_sha256=? AND workflow_sha256=?
                     AND completion_sha256=? AND run_fingerprint_sha256=?""",
                (cache_kind, extractor_version, packed, folder, *keys),
            )
            return cursor.rowcount == 1
    except (LibraryStoreError, sqlite3.IntegrityError, sqlite3.OperationalError) as exc:
        _LOG.warning("Could not store library run cache: %s", type(exc).__name__)
        return False


_RUN_UPSERT = """
INSERT INTO runs(
    folder, run_key, run_id, issuer_key, issuer_id, issuer_name, recorded_name, sector, as_of,
    pathway, case_kind, assessment_scope, published_at, execution_mode, publication_verified,
    latest, latest_shared_with, delivery_sha256, workflow_sha256, completion_sha256,
    manifest_sha256, run_fingerprint_sha256, catalogue_json, run_summary_json,
    not_assessable_json, delivered_with_gaps_json, updated_at
) VALUES (
    :folder, :run_key, :run_id, :issuer_key, :issuer_id, :issuer_name, :recorded_name, :sector,
    :as_of, :pathway, :case_kind, :assessment_scope, :published_at, :execution_mode,
    :publication_verified, :latest, :latest_shared_with, :delivery_sha256, :workflow_sha256,
    :completion_sha256, :manifest_sha256, :run_fingerprint_sha256, :catalogue_json,
    :run_summary_json, :not_assessable_json, :delivered_with_gaps_json, :updated_at
) ON CONFLICT(folder) DO UPDATE SET
    run_key=excluded.run_key, run_id=excluded.run_id, issuer_key=excluded.issuer_key,
    issuer_id=excluded.issuer_id, issuer_name=excluded.issuer_name,
    recorded_name=excluded.recorded_name, sector=excluded.sector, as_of=excluded.as_of,
    pathway=excluded.pathway, case_kind=excluded.case_kind,
    assessment_scope=excluded.assessment_scope, published_at=excluded.published_at,
    execution_mode=excluded.execution_mode, publication_verified=excluded.publication_verified,
    latest=excluded.latest, latest_shared_with=excluded.latest_shared_with,
    delivery_sha256=excluded.delivery_sha256, workflow_sha256=excluded.workflow_sha256,
    completion_sha256=excluded.completion_sha256, manifest_sha256=excluded.manifest_sha256,
    run_fingerprint_sha256=excluded.run_fingerprint_sha256, catalogue_json=excluded.catalogue_json,
    run_summary_json=excluded.run_summary_json, not_assessable_json=excluded.not_assessable_json,
    delivered_with_gaps_json=excluded.delivered_with_gaps_json, updated_at=excluded.updated_at
"""
_RUN_DEFAULTS = dict.fromkeys(
    (
        "run_id",
        "issuer_id",
        "recorded_name",
        "sector",
        "as_of",
        "pathway",
        "case_kind",
        "assessment_scope",
        "published_at",
        "execution_mode",
        "manifest_sha256",
    )
)


def _upsert_run(db: sqlite3.Connection, write: RunWrite) -> None:
    run = write.row
    folder = run["folder"]
    db.execute(_RUN_UPSERT, {**_RUN_DEFAULTS, "latest_shared_with": 0, **run})
    db.execute(
        "INSERT OR REPLACE INTO run_payloads(folder, payload_zlib) VALUES (?, ?)",
        (folder, _pack(dict(write.payload))),
    )
    db.execute("DELETE FROM evidence_documents WHERE run_folder=?", (folder,))
    db.executemany(
        """INSERT INTO evidence_documents(
               run_folder, issuer_key, issuer_name, run_as_of, doc_date, document_name,
               document_type, source, usage, read_by_json, sha256, evidence_url, sort_date,
               issuer_cf, doc_cf, type_cf, source_cf, search_cf)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (_evidence_values(run, doc) for doc in write.evidence_documents),
    )
    db.execute(
        """DELETE FROM run_cache WHERE folder=:folder AND
           (delivery_sha256, workflow_sha256, completion_sha256, run_fingerprint_sha256)
           <> (:delivery_sha256, :workflow_sha256, :completion_sha256, :run_fingerprint_sha256)""",
        dict(run),
    )


def _patch_run_summary(db: sqlite3.Connection, patch: RunSummaryPatch) -> None:
    cursor = db.execute(
        """UPDATE runs SET issuer_key=?, issuer_name=?, latest=?, latest_shared_with=?,
                  catalogue_json=?, run_summary_json=? WHERE folder=?""",
        (
            patch.issuer_key,
            patch.issuer_name,
            patch.latest,
            patch.latest_shared_with,
            patch.catalogue_json,
            patch.run_summary_json,
            patch.folder,
        ),
    )
    if cursor.rowcount != 1:
        raise LibraryStoreError("Cannot refresh a run summary for a missing publication")
    db.execute(
        """UPDATE evidence_documents
           SET issuer_key=:key, issuer_name=:name, issuer_cf=:fold,
               search_cf=evidence_search(
                   document_name, :name, :key, document_type, source, run_folder
               )
           WHERE run_folder=:folder AND (issuer_key<>:key OR issuer_name<>:name)""",
        {
            "key": patch.issuer_key,
            "name": patch.issuer_name,
            "fold": patch.issuer_name.casefold(),
            "folder": patch.folder,
        },
    )


def _write_meta(db: sqlite3.Connection, meta: Mapping[str, str]) -> None:
    db.executemany("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", meta.items())


def _publication_digest(db: sqlite3.Connection, meta: Mapping[str, str]) -> str:
    identities = db.execute(
        """SELECT folder, run_key, run_id, delivery_sha256, workflow_sha256, completion_sha256,
                  manifest_sha256, run_fingerprint_sha256
           FROM runs ORDER BY folder"""
    )
    canonical = [[list(row) for row in identities], [meta[key] for key in _DIGEST_META]]
    return hashlib.sha256(_json(canonical).encode("utf-8")).hexdigest()


def _finish_publish(db: sqlite3.Connection, meta_updates: Mapping[str, str]) -> PublicationState:
    if _SYSTEM_META.intersection(meta_updates):
        raise LibraryStoreError("Publication identity fields are managed by the library store")
    meta = read_meta(db)
    revision = int(meta["publication_revision"]) + 1
    digest = _publication_digest(db, {**meta, **meta_updates})
    _write_meta(
        db, {**meta_updates, "publication_revision": str(revision), "publication_digest": digest}
    )
    return get_publication_state(db)


def upsert_runs_atomic(
    db: sqlite3.Connection,
    *,
    upserts: Sequence[RunWrite],
    remove_folders: Collection[str],
    meta_updates: Mapping[str, str],
    refresh_run_summaries: Sequence[RunSummaryPatch] = (),
) -> PublicationState:
    """Commit changed runs, deletions and cross-run summaries as one publication."""
    with _transaction(db):
        db.executemany("DELETE FROM runs WHERE folder=?", ((folder,) for folder in remove_folders))
        for write in upserts:
            _upsert_run(db, write)
        for patch in refresh_run_summaries:
            _patch_run_summary(db, patch)
        return _finish_publish(db, meta_updates)


def rebuild_atomic(
    db: sqlite3.Connection, *, runs: Sequence[RunWrite], meta_updates: Mapping[str, str]
) -> PublicationState:
    """Replace the complete publication and its derived cache without a visible empty state."""
    with _transaction(db):
        db.execute("DELETE FROM runs")
        for write in runs:
            _upsert_run(db, write)
        return _finish_publish(db, meta_updates)
