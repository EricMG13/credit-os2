"""Contract checks for the two SQLite stores and their FTS5 input boundary."""

import os
import sqlite3
import stat
from contextlib import closing
from pathlib import Path

import pytest

from deploy_workflow.storage_core.fts import MAX_FTS5_QUERY_CHARS, sanitize_fts5_query
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.protocols import StoreError, TrustZoneViolation
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog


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
    assert list(shared_root.iterdir()) == []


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
    assert not (tmp_path / "missing.db").exists()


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


def _assert_writer_pragmas(db: sqlite3.Connection) -> None:
    assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    assert db.execute("PRAGMA busy_timeout").fetchone() == (30000,)
    assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
    assert db.execute("PRAGMA synchronous").fetchone() == (1,)
    assert db.execute("SELECT * FROM schema_meta").fetchall() == [("schema_version", "1")]
    assert db.execute("SELECT name FROM sqlite_schema WHERE type = 'view'").fetchall() == []


def test_private_schema_constraints_and_reopen(tmp_path: Path) -> None:
    folder = tmp_path / "private"
    with closing(open_host_private(folder)) as db, db:
        _assert_writer_pragmas(db)
        db.execute(
            "INSERT INTO adm_audit_log (action, target, reason, created_at) "
            "VALUES ('edit', 'lite', 'reviewed', 'now')"
        )
        for statement in (
            "UPDATE adm_audit_log SET reason = 'changed'",
            "DELETE FROM adm_audit_log",
            "INSERT OR REPLACE INTO adm_audit_log (id, action, target, reason, created_at) "
            "VALUES (1, 'edit', 'lite', 'changed', 'now')",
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
        assert db.execute("SELECT reason FROM adm_audit_log").fetchall() == [("reviewed",)]
        assert db.execute("SELECT id FROM deliv_revisions").fetchall() == [("v1",)]


def test_catalog_uri_read_only_with_live_writer(tmp_path: Path) -> None:
    folder = tmp_path / "shared #1"
    with pytest.raises(sqlite3.OperationalError, match="unable to open"):
        open_shared_catalog(folder, read_only=True)
    assert not folder.exists()
    with closing(open_shared_catalog(folder)) as writer:
        _assert_writer_pragmas(writer)
        with writer:
            writer.execute("INSERT INTO issuers VALUES ('issuer', 'Issuer', NULL, NULL, 'now')")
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
