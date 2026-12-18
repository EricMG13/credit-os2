"""Shared fixtures for the installer's tests (spec 2026-12-18-iq-install, section 5).

Nothing here imports `install` at module level or computes an expected value through it.
"""

import hashlib
import importlib
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from deploy_workflow.iq.store import FILE, NewInput, Store

PROBE_DDL = (
    "CREATE TABLE probe_items (id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL UNIQUE)",
    (
        "CREATE TABLE probe_notes (item_id INTEGER NOT NULL REFERENCES probe_items(id),"
        " body TEXT NOT NULL)"
    ),
    "CREATE INDEX probe_notes_by_item ON probe_notes(item_id)",
    (
        "CREATE TRIGGER probe_items_keep_rows BEFORE DELETE ON probe_items"
        " BEGIN SELECT RAISE(ABORT, 'rows are kept'); END"
    ),
)
OTHER_DDL = (
    "CREATE TABLE other_rows (id INTEGER PRIMARY KEY, label TEXT NOT NULL)",
    (
        "CREATE TRIGGER other_rows_keep_rows BEFORE DELETE ON other_rows"
        " BEGIN SELECT RAISE(ABORT, 'rows are kept'); END"
    ),
)

# Typed by hand from the spec, never read from `install`.
PROBE_BACKUP = "iq.db.before-probe-1"
OTHER_BACKUP = "iq.db.before-other-1"
PROBE_VERSION_KEY = "probe_schema_version"
PROBE_HASH_KEY = "probe_schema_sha256"
OTHER_VERSION_KEY = "other_schema_version"
OTHER_HASH_KEY = "other_schema_sha256"
PROBE_TABLES = frozenset({"probe_items", "probe_notes"})
PROBE_NAMES = frozenset(
    {
        "probe_items",
        "probe_notes",
        "probe_notes_by_item",
        "probe_items_keep_rows",
        "sqlite_autoindex_probe_items_1",
    }
)
PROBE_SHA256 = hashlib.sha256("\n".join(PROBE_DDL).encode()).hexdigest()
OTHER_SHA256 = hashlib.sha256("\n".join(OTHER_DDL).encode()).hexdigest()
CHAT_SHA256 = "ff118d2715b25c229a4202f49efc71c3a8d949b428e70a4e1683fd3bc00e829b"


def make_slice_0(folder: Path) -> Path:
    """The slice 0 file in a private folder, with one note and one run mark."""
    folder.chmod(0o700)
    store = Store(folder)
    now = datetime(2025, 10, 2, 9, tzinfo=UTC)
    store.add(
        "id:xp",
        NewInput("note", 1, "Spoke to management", "P1", "2025-06-30", "p1", "public", "public"),
        now=now,
    )
    store.add_run_mark(
        "Q1", 2, run_as_of="2025-09-30", run_digest="q1", run_case_kind="private", now=now
    )
    return folder / FILE


def sql(live: Path, *statements: str) -> None:
    """Raw SQL on the file, committed; as the last closer it checkpoints a WAL and removes it."""
    with closing(sqlite3.connect(live)) as db, db:
        for statement in statements:
            db.execute(statement)


def hand_install(live: Path, ddl: tuple[str, ...], name: str, sha256: str) -> None:
    """A family's statements and its two keys by raw SQL, with no call into `install`."""
    with closing(sqlite3.connect(live)) as db, db:
        for statement in ddl:
            db.execute(statement)
        db.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            ((f"{name}_schema_version", "1"), (f"{name}_schema_sha256", sha256)),
        )


def hand_install_probe(live: Path) -> None:
    hand_install(live, PROBE_DDL, "probe", PROBE_SHA256)


def hand_install_other(live: Path) -> None:
    hand_install(live, OTHER_DDL, "other", OTHER_SHA256)


def build(name: str, version: int, ddl: tuple[str, ...]):
    return importlib.import_module("deploy_workflow.iq.install").Family(
        name=name, version=version, ddl=ddl
    )


def probe():
    return build("probe", 1, PROBE_DDL)


def other():
    return build("other", 1, OTHER_DDL)
