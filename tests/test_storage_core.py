"""Contract checks for the two SQLite stores and their FTS5 input boundary."""

import errno
import os
import sqlite3
import stat
import sys
from collections.abc import Iterable
from contextlib import closing
from functools import partial
from pathlib import Path, PureWindowsPath

import pytest

from deploy_workflow import storage_core
from deploy_workflow.storage_core import host_private
from deploy_workflow.storage_core.fts import MAX_FTS5_QUERY_CHARS, sanitize_fts5_query
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.protocols import StoreError, TrustZoneViolation
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog


@pytest.fixture(autouse=True)
def local_appdata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("foo OR bar", '"foo" "OR" "bar"'),
        ("NEAR/5 (AND+NOT)", '"NEAR" "5" "AND" "NOT"'),
        ("col:term* ^more-less", '"col" "term" "more" "less"'),
        ('"unterminated', '"unterminated"'),
        ("café\x01投資\t2026", '"café" "投資" "2026"'),
        ("cafe\u0301teria", '"caféteria"'),
        (' \n*():^+-_"', ""),
        ("", ""),
    ],
)
def test_sanitize_fts5_terms(query: str, expected: str) -> None:
    assert sanitize_fts5_query(query) == expected


def test_fts5_rejects_nul_and_overlong_input() -> None:
    with pytest.raises(ValueError, match="NUL"):
        sanitize_fts5_query("abc\x00def")
    assert MAX_FTS5_QUERY_CHARS == 512
    at_limit = "a" * 512
    assert sanitize_fts5_query(at_limit) == f'"{at_limit}"'
    with pytest.raises(ValueError, match="search query exceeds maximum length"):
        sanitize_fts5_query(at_limit + "a")


@pytest.mark.parametrize(
    ("private", "insert", "search"),
    [
        (
            True,
            "INSERT INTO fts_notes (note_id, body) VALUES (?, ?)",
            "SELECT note_id FROM fts_notes WHERE fts_notes MATCH ?",
        ),
        (
            True,
            "INSERT INTO fts_private_passages (passage_id, body) VALUES (?, ?)",
            "SELECT passage_id FROM fts_private_passages WHERE fts_private_passages MATCH ?",
        ),
        (
            False,
            "INSERT INTO fts_public_passages (passage_id, body) VALUES (?, ?)",
            "SELECT passage_id FROM fts_public_passages WHERE fts_public_passages MATCH ?",
        ),
        (
            False,
            "INSERT INTO fts_signal (item_id, excerpt) VALUES (?, ?)",
            "SELECT item_id FROM fts_signal WHERE fts_signal MATCH ?",
        ),
    ],
)
def test_fts5_match_treats_operators_as_literal_terms(
    tmp_path: Path, private: bool, insert: str, search: str
) -> None:
    open_store = open_host_private if private else open_shared_catalog
    with closing(open_store(tmp_path / "store")) as db, db:
        db.executemany(
            insert, [("literal", "foo OR bar NEAR 5 col term unterminated"), ("decoy", "foo")]
        )
        for query in ("foo OR bar", "NEAR/5", "col:term*", '"unterminated'):
            assert db.execute(search, (sanitize_fts5_query(query),)).fetchall() == [("literal",)]


def test_host_private_rejects_resolved_shared_root(tmp_path: Path) -> None:
    shared_root = tmp_path / "shared"
    shared_root.mkdir()
    for folder in (shared_root, shared_root / "private", tmp_path / "shared" / ".." / "shared"):
        with pytest.raises(TrustZoneViolation, match="outside the shared root"):
            open_host_private(folder, shared_root=shared_root)
    with pytest.raises(TrustZoneViolation, match="outside the shared root"):
        open_host_private(tmp_path, shared_root=shared_root)
    assert list(shared_root.iterdir()) == []


@pytest.mark.parametrize("private_inside", [True, False])
def test_host_private_rejects_shared_root_alias_by_file_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, private_inside: bool
) -> None:
    base = tmp_path.resolve()
    root, alias = base / "root", base / "alias"
    root.mkdir()
    alias.mkdir()
    samefile = os.path.samefile

    def compare(left: Path, right: Path) -> bool:
        return {left, right} == {root, alias} or samefile(left, right)

    monkeypatch.setattr(os.path, "samefile", compare)
    inside = alias / "existing" / "new"
    inside.parent.mkdir()
    private, shared = (inside, root) if private_inside else (root, inside.parent)
    with pytest.raises(TrustZoneViolation, match="outside the shared root"):
        open_host_private(private, shared_root=shared)
    assert not (private / "host_private.db").exists()


@pytest.mark.parametrize("private", [True, False])
def test_store_rejects_folder_and_database_symlinks(tmp_path: Path, private: bool) -> None:
    open_store = open_host_private if private else open_shared_catalog
    filename = "host_private.db" if private else "shared_catalog.db"
    target = tmp_path / "target"
    target.mkdir(mode=0o700)
    folder_link = tmp_path / "folder-link"
    try:
        folder_link.symlink_to(target, target_is_directory=True)
        (target / filename).symlink_to(tmp_path / "missing.db")
    except OSError:
        pytest.skip("Symlink creation is unavailable")
    for folder in (folder_link, target):
        with pytest.raises(TrustZoneViolation, match="must not be links"):
            open_store(folder)
    with pytest.raises(TrustZoneViolation, match="must not be links"):
        open_store(folder_link / "nested")
    assert not (tmp_path / "missing.db").exists()


@pytest.mark.parametrize("private", [True, False])
@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal"])
@pytest.mark.parametrize("kind", ["symlink", "hardlink", "directory"])
def test_store_refuses_unsafe_database_and_sidecar_entries(
    tmp_path: Path, private: bool, suffix: str, kind: str
) -> None:
    filename = "host_private.db" if private else "shared_catalog.db"
    folder = tmp_path / "store"
    folder.mkdir(mode=0o700)
    entry = folder / (filename + suffix)
    target = tmp_path / "unchanged"
    target.write_bytes(b"keep")
    if kind == "directory":
        entry.mkdir()
    else:
        make_link = entry.symlink_to if kind == "symlink" else entry.hardlink_to
        try:
            make_link(target)
        except (NotImplementedError, OSError):
            pytest.skip(f"{kind} creation is unavailable")
    open_store = open_host_private if private else open_shared_catalog
    with pytest.raises(TrustZoneViolation):
        open_store(folder)
    if not private:
        with pytest.raises(TrustZoneViolation):
            open_shared_catalog(folder, read_only=True)
    assert target.read_bytes() == b"keep"


@pytest.mark.parametrize(
    ("folder", "local", "allowed"),
    [
        (r"c:\USERS\Analyst\Local\child", r"C:\Users\analyst\Local", True),
        (r"C:\Users\Analyst\Local\..\other", r"C:\Users\Analyst\Local", False),
        (r"C:\Users\Analyst\Local-other", r"C:\Users\Analyst\Local", False),
        (r"C:\Local\storage", None, False),
        (r"C:\Local\storage", r"C:Local", False),
        (r"C:\Local\storage", "Local", False),
        (r"C:Local\storage", r"C:\Local", False),
        (r"\\server\share\storage", r"\\server\share", False),
    ],
)
def test_windows_local_appdata_containment(folder: str, local: str | None, allowed: bool) -> None:
    assert host_private._inside_local_appdata(PureWindowsPath(folder), local) == allowed


@pytest.mark.parametrize("prefix", ["//", "\\\\"])
def test_shared_catalog_refuses_unc(prefix: str) -> None:
    with pytest.raises(TrustZoneViolation, match="local"):
        open_shared_catalog(Path(prefix + "server/share"), read_only=True)


@pytest.mark.skipif(os.name != "nt", reason="Windows drive classification")
@pytest.mark.parametrize("drive_type", [0, 1, 4])
def test_stores_refuse_nonlocal_windows_drives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drive_type: int
) -> None:
    monkeypatch.setattr(storage_core, "_windows_drive_type", lambda _: drive_type)
    for open_store in (open_host_private, open_shared_catalog):
        with pytest.raises(TrustZoneViolation, match="local Windows drive"):
            open_store(tmp_path / "store")
    assert not (tmp_path / "store").exists()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux POSIX ACLs")
@pytest.mark.parametrize(
    ("filename", "attribute"),
    [(".", "system.posix_acl_default"), ("host_private.db", "system.posix_acl_access")],
)
def test_host_private_refuses_posix_acl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, filename: str, attribute: str
) -> None:
    folder = tmp_path / "private"
    target = folder / filename
    monkeypatch.setattr(os, "listxattr", lambda path: [attribute] if path == target else [])
    with pytest.raises(StoreError, match="access-control list"):
        open_host_private(folder)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux POSIX ACLs")
@pytest.mark.parametrize("error", [errno.EOPNOTSUPP, errno.EACCES])
def test_host_private_only_ignores_unsupported_acl_inspection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: int
) -> None:
    def unavailable(path: Path) -> list[str]:
        raise OSError(error, os.strerror(error), path)

    monkeypatch.setattr(os, "listxattr", unavailable)
    folder = tmp_path / "private"
    if error == errno.EOPNOTSUPP:
        with closing(open_host_private(folder)):
            assert (folder / "host_private.db").is_file()
    else:
        with pytest.raises(PermissionError):
            open_host_private(folder)


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission modes")
def test_host_private_uses_private_modes(tmp_path: Path) -> None:
    folder = tmp_path / "private"
    with closing(open_host_private(folder)):
        assert stat.S_IMODE(folder.stat().st_mode) == 0o700
        assert stat.S_IMODE((folder / "host_private.db").stat().st_mode) == 0o600
    folder.chmod(0o755)
    with pytest.raises(TrustZoneViolation, match="folder must be private"):
        open_host_private(folder)
    folder.chmod(0o700)
    (folder / "host_private.db").chmod(0o644)
    with pytest.raises(TrustZoneViolation, match="private regular file"):
        open_host_private(folder)


def _assert_writer_pragmas(
    db: sqlite3.Connection, *, version: int = 1, meta: list[tuple[str, str]] | None = None
) -> None:
    assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    assert db.execute("PRAGMA busy_timeout").fetchone() == (30000,)
    assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
    assert db.execute("PRAGMA synchronous").fetchone() == (1,)
    assert db.execute("PRAGMA user_version").fetchone() == (version,)
    expected_meta = [("schema_version", str(version))] if meta is None else meta
    assert db.execute("SELECT * FROM schema_meta ORDER BY key").fetchall() == expected_meta
    assert db.execute("SELECT name FROM sqlite_schema WHERE type = 'view'").fetchall() == []


def test_private_schema_constraints_and_reopen(tmp_path: Path) -> None:
    folder = tmp_path / "private"
    version = host_private.HOST_PRIVATE_SCHEMA_VERSION
    meta = [("app_projection_seq", "0"), ("desk_roster_rev", "0"), ("schema_version", str(version))]
    with closing(open_host_private(folder)) as db, db:
        _assert_writer_pragmas(db, version=version, meta=meta)
        db.execute(
            "INSERT INTO adm_audit_log (action, target, reason, created_at) "
            "VALUES ('edit', 'lite', 'reviewed', 'now')"
        )
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            db.execute(
                "INSERT INTO adm_audit_log (id, action, target, reason, created_at) "
                "VALUES (-1, 'edit', 'lite', 'reviewed', 'now')"
            )
        db.execute(
            "INSERT INTO adm_audit_log (action, target, reason, created_at) "
            "VALUES ('edit', 'full', 'reviewed again', 'now')"
        )
        for statement in (
            "UPDATE adm_audit_log SET reason = 'changed'",
            "DELETE FROM adm_audit_log",
            (
                "INSERT OR REPLACE INTO adm_audit_log (id, action, target, reason, created_at) "
                "VALUES (1, 'edit', 'lite', 'changed', 'now')"
            ),
        ):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(statement)
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            db.execute("INSERT INTO deal_entitlements VALUES ('issuer', 1, 'admin', NULL, 'now')")
        insert_revision = (
            "INSERT INTO deliv_revisions VALUES "
            "(?, 'issuer', 'run', 'digest', 1, 'private', 'deal', 'draft', 0, 1, NULL, '{}', "
            "'html-digest', 'now')"
        )
        db.execute(insert_revision, ("v1",))
        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
            db.execute(insert_revision, ("duplicate-v1",))
    with closing(open_host_private(folder)) as db:
        assert db.execute("SELECT id, reason FROM adm_audit_log ORDER BY id").fetchall() == [
            (1, "reviewed"),
            (2, "reviewed again"),
        ]
        assert db.execute("SELECT id FROM deliv_revisions").fetchall() == [("v1",)]


def test_host_private_refuses_missing_immutability_trigger(tmp_path: Path) -> None:
    folder = tmp_path / "private"
    with closing(open_host_private(folder)) as db, db:
        db.execute("DROP TRIGGER adm_audit_log_no_update")
    with pytest.raises(StoreError, match="missing required triggers"):
        open_host_private(folder).close()


def test_note_publication_receipts_are_immutable(tmp_path: Path) -> None:
    with closing(open_host_private(tmp_path / "private")) as db, db:
        db.execute("INSERT INTO note_publications (note_id, published_at) VALUES (12, 'now')")
        for statement in (
            "UPDATE note_publications SET published_at = 'later' WHERE note_id = 12",
            "DELETE FROM note_publications WHERE note_id = 12",
            "INSERT OR REPLACE INTO note_publications VALUES (12, 'later')",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                db.execute(statement)
        assert db.execute("SELECT * FROM note_publications").fetchall() == [(12, "now")]


def test_insert_into_other_private_tables(tmp_path: Path) -> None:
    with closing(open_host_private(tmp_path / "private")) as db, db:
        db.execute("INSERT INTO adm_settings VALUES ('setting', 'true', 1, 'now')")
        db.execute("INSERT INTO user_feature_grants VALUES (1, 'research_notes', 1, 2, 'now')")
        db.execute("INSERT INTO coverage_owners VALUES ('issuer', 1, 2, 'now')")
        db.execute("INSERT INTO deal_entitlements VALUES ('issuer', 1, 'owner', 2, 'now')")
        db.execute(
            "INSERT INTO deliv_revisions VALUES "
            "('v1', 'issuer', 'run', 'digest', 1, 'private', 'deal', 'published', 0, 1, "
            "NULL, '{}', 'html-digest', 'now')"
        )
        db.execute(
            "INSERT INTO note_links VALUES ('note', 'v1', 'html-digest', 'run', 'digest', 'now')"
        )
        db.execute(
            "INSERT INTO stale_note_events (note_id, issuer_id, trigger_kind, source_ref, "
            "detected_at) VALUES ('note', 'issuer', 'rv_spread', 'source', 'now')"
        )
        db.execute(
            "INSERT INTO private_lib_facts (issuer_id, run_folder, run_digest, module, metric_key, "
            "period, lifecycle, source_locator, updated_at) "
            "VALUES ('issuer', 'run', 'digest', 'CP-2', 'cash', 'FY26', 'withheld', 'p1', 'now')"
        )
        db.execute(
            "INSERT INTO adm_metrics_proj (event_kind, status, payload_json, recorded_at) "
            "VALUES ('run', 'complete', '{}', 'now')"
        )
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_catalog_uri_read_only_with_live_writer(tmp_path: Path) -> None:
    folder = tmp_path / "shared #1"
    with pytest.raises(StoreError, match="read-only"):
        open_shared_catalog(folder, read_only=True)
    assert not folder.exists()
    with closing(open_shared_catalog(folder)) as writer:
        _assert_writer_pragmas(writer)
        with writer:
            writer.execute("INSERT INTO issuers VALUES ('issuer', 'Issuer', NULL, NULL, 'now')")
            writer.execute("INSERT INTO issuer_aliases VALUES ('alias', 'issuer', 'source', 'now')")
            writer.execute(
                "INSERT INTO issuer_identity_candidates (raw_name, normalized_name, "
                "candidate_issuer_id, match_kind, state, updated_at) "
                "VALUES ('Alias', 'alias', 'issuer', 'name_candidate', 'pending', 'now')"
            )
            writer.execute(
                "INSERT INTO public_lib_facts (issuer_id, run_folder, run_digest, module, "
                "metric_key, period, lifecycle, source_locator, updated_at) VALUES "
                "('issuer', 'run', 'digest', 'CP-2', 'cash', 'FY26', 'published', 'p1', 'now')"
            )
            writer.execute(
                "INSERT INTO instrument_figi_map VALUES "
                "('figi', 'issuer', NULL, NULL, 'loan', 'first_lien', 'USD', 'now')"
            )
            writer.execute("INSERT INTO fts_signal (item_id, title) VALUES ('event', 'Issuance')")
        with closing(open_shared_catalog(folder, read_only=True)) as reader:
            assert reader.execute("SELECT canonical_name FROM issuers").fetchone() == ("Issuer",)
            assert reader.execute("SELECT asset_class FROM instrument_figi_map").fetchone() == (
                "loan",
            )
            assert reader.execute("SELECT item_id FROM fts_signal").fetchone() == ("event",)
            reader.execute("PRAGMA query_only = OFF")
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                reader.execute("UPDATE issuers SET canonical_name = 'Changed'")


def test_catalog_refuses_unsupported_version(tmp_path: Path) -> None:
    folder = tmp_path / "shared"
    with closing(open_shared_catalog(folder)) as db, db:
        db.execute("UPDATE schema_meta SET value = '2' WHERE key = 'schema_version'")
    for read_only in (False, True):
        with pytest.raises(StoreError, match="schema version is unsupported"):
            open_shared_catalog(folder, read_only=read_only)


def test_catalog_refuses_wrong_version_before_switching_to_wal(tmp_path: Path) -> None:
    path = tmp_path / "shared_catalog.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version = 2")
    with pytest.raises(StoreError, match="schema version is unsupported"):
        open_shared_catalog(tmp_path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("delete",)


def test_catalog_refuses_missing_table_at_current_version(tmp_path: Path) -> None:
    with closing(open_shared_catalog(tmp_path)) as db, db:
        db.execute("DROP TABLE issuer_aliases")
    for read_only in (True, False):
        with pytest.raises(StoreError, match="incomplete"):
            open_shared_catalog(tmp_path, read_only=read_only)


def test_catalog_read_only_refuses_uninitialized_file_without_ddl(tmp_path: Path) -> None:
    path = tmp_path / "shared_catalog.db"
    path.touch()
    with pytest.raises(StoreError, match="uninitialized"):
        open_shared_catalog(tmp_path, read_only=True)
    assert path.read_bytes() == b""


def test_existing_catalog_can_open_while_another_writer_holds_a_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connect = sqlite3.connect

    def no_wait(path: str, *, uri: bool, timeout: float) -> sqlite3.Connection:
        return connect(path, uri=uri, timeout=0)

    with closing(open_shared_catalog(tmp_path)) as writer:
        writer.execute("BEGIN IMMEDIATE")
        monkeypatch.setattr(sqlite3, "connect", no_wait)
        with closing(open_shared_catalog(tmp_path)) as observer:
            assert observer.execute("PRAGMA user_version").fetchone() == (1,)


class _WithoutFts5(sqlite3.Connection):
    def execute(self, sql: str, parameters: Iterable[object] = (), /) -> sqlite3.Cursor:
        if sql.startswith("CREATE VIRTUAL TABLE"):
            raise sqlite3.OperationalError("no such module: fts5")
        return super().execute(sql, parameters)


def test_missing_fts5_keeps_schema_uninitialized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connect = sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", partial(connect, factory=_WithoutFts5))
    with pytest.raises(StoreError, match="requires SQLite with FTS5"):
        open_shared_catalog(tmp_path)
    with closing(connect(tmp_path / "shared_catalog.db")) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (0,)
        assert db.execute("SELECT name FROM sqlite_schema").fetchall() == []
