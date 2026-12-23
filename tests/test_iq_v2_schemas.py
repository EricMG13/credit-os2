"""Install the IQ additions against the frozen store and check their constraints."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from iq_install_fixtures import CHAT_SHA256, make_slice_0

from deploy_workflow.iq import (
    chat_schema,
    chat_store,
    install,
    notes_schema,
    step_holds_schema,
    thesis,
    workbench_schema,
)

_NEW_FAMILIES = (step_holds_schema.FAMILY, notes_schema.FAMILY)
_CHAT_OBJECTS = (
    "SELECT type, name, tbl_name, sql FROM sqlite_schema "
    "WHERE tbl_name IN ('holds', 'sessions') ORDER BY type, name"
)


@pytest.fixture
def live(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    path = make_slice_0(tmp_path)
    for family in (chat_store.CHAT, thesis.FAMILY, workbench_schema.FAMILY):
        install.ensure(tmp_path, family)
    return path


def test_additive_install_preserves_frozen_schema_and_backups(live: Path) -> None:
    with install.connect(live, preserve_wal=True) as db:
        frozen_objects = [tuple(row) for row in db.execute(_CHAT_OBJECTS)]
    for family in _NEW_FAMILIES:
        install.ensure(live.parent, family)

    backups = [
        live.with_name("iq.db.before-iq2stepholds-1"),
        live.with_name("iq.db.before-iq2notes-1"),
    ]
    for backup, absent in zip(backups, ("step_holds", "research_notes"), strict=True):
        with closing(sqlite3.connect(f"{backup.as_uri()}?mode=ro", uri=True)) as db:
            assert db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            table = db.execute("SELECT name FROM sqlite_schema WHERE name = ?", (absent,))
            assert table.fetchone() is None

    with install.connect(live, preserve_wal=True) as db, db:
        db.execute("BEGIN")
        assert [tuple(row) for row in db.execute(_CHAT_OBJECTS)] == frozen_objects
        assert chat_schema.DDL_SHA256 == CHAT_SHA256
        digest = db.execute("SELECT value FROM meta WHERE key = 'chat_schema_sha256'").fetchone()
        assert digest[0] == CHAT_SHA256
        assert db.execute("SELECT name FROM sqlite_schema WHERE type = 'view'").fetchall() == []
        for family in (chat_store.CHAT, thesis.FAMILY, workbench_schema.FAMILY, *_NEW_FAMILIES):
            assert install.installed(db, live, family)

    paths = [live, *backups, live.with_name("iq.db-wal")]
    before = [path.read_bytes() if path.exists() else None for path in paths]
    for family in _NEW_FAMILIES:
        install.ensure(live.parent, family)
    assert [path.read_bytes() if path.exists() else None for path in paths] == before


@pytest.fixture
def db(live: Path) -> Iterator[sqlite3.Connection]:
    for family in _NEW_FAMILIES:
        install.ensure(live.parent, family)
    with install.connect(live, preserve_wal=True) as connection, connection:
        yield connection


@pytest.fixture
def chat_session(db: sqlite3.Connection) -> None:
    db.execute(
        """INSERT INTO sessions (id, owner_id, label, model, state, rev, generation,
                                 context_bytes, created_at)
           VALUES ('session', 1, 'public', 'model', 'open', 1, 0, 0, 'now')"""
    )


@pytest.fixture
def parent_hold(db: sqlite3.Connection, chat_session: None) -> None:
    db.execute(
        """INSERT INTO messages (id, session_id, seq, role, kind, body, state, created_at)
           VALUES (10, 'session', 1, 'assistant', 'turn', '', 'saved', 'now')"""
    )
    db.execute(
        """INSERT INTO holds (id, account_id, message_id, month, model, cap, allowance,
                              context_tokens, usd, state)
           VALUES (11, 1, 10, '2026-12', 'model', 8, 2, 100, '1.2', 'held')"""
    )


def test_step_hold_parent_and_immutable_exact_settlement(
    db: sqlite3.Connection, parent_hold: None
) -> None:
    insert_step = "INSERT INTO step_holds VALUES (1, ?, ?, '1.2', '0.22', 'unknown', 'now', 'now')"
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute(insert_step, (11, 0))  # Hold ID and message ID are distinct.
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute(insert_step, (10, -1))
    db.execute(insert_step, (10, 0))

    insert_settlement = (
        "INSERT INTO step_admin_settlements "
        "(step_hold_id, settlement_usd_exact, actor_id, reason, settled_at) "
        "VALUES (1, ?, 2, ?, 'now')"
    )
    exact = "0.22222222222222222222222222222222222222"
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute(insert_settlement, (exact, "  "))
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute("INSERT INTO step_admin_settlements VALUES (-1, 1, '0', 2, 'reviewed', 'now')")
    db.execute(insert_settlement, (exact, "reviewed"))
    for statement in (
        "UPDATE step_admin_settlements SET reason = 'changed'",
        "DELETE FROM step_admin_settlements",
        "INSERT OR REPLACE INTO step_admin_settlements VALUES (1, 1, '0', 2, 'changed', 'now')",
    ):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute(statement)
    settlement = db.execute("SELECT id, settlement_usd_exact FROM step_admin_settlements")
    assert tuple(settlement.fetchone()) == (1, exact)


@pytest.mark.parametrize("value", ["abc", "-5", "", "NaN", "1.0e-07", "1.\0", "1.2.3", "1."])
def test_step_amounts_require_unsigned_fixed_point_text(
    db: sqlite3.Connection, parent_hold: None, value: str
) -> None:
    insert_step = "INSERT INTO step_holds VALUES (1, 10, 0, ?, ?, 'reserved', 'now', 'now')"
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute(insert_step, (value, None))
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute(insert_step, ("1", value))
    db.execute(insert_step, ("1", None))
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute(
            "INSERT INTO step_admin_settlements VALUES (1, 1, ?, 2, 'reviewed', 'now')", (value,)
        )


def test_research_notes_use_integer_idea_keys_and_validate_state(db: sqlite3.Connection) -> None:
    db.execute("INSERT INTO ideas VALUES (12, 1, 'Note', '[]', 'draft', 1, 'now', 'now')")
    insert_note = (
        "INSERT INTO research_notes (idea_id, note_kind, mnpi_label, owner_id, status, created_at, "
        "updated_at) VALUES (?, 'note', 'private', 1, ?, 'now', 'now')"
    )
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute(insert_note, (13, "draft"))
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute(insert_note, (12, "archived"))
    db.execute(insert_note, (12, "draft"))
    note = db.execute("SELECT idea_id, cos_default FROM research_notes").fetchone()
    assert tuple(note) == (12, 1)
    assert db.execute("PRAGMA table_info(ideas)").fetchone()[1:3] == ("id", "INTEGER")
    assert db.execute("PRAGMA table_info(research_notes)").fetchone()[1:3] == (
        "idea_id",
        "INTEGER",
    )
    assert ("ideas", "idea_id", "id") in {
        row[2:5] for row in db.execute("PRAGMA foreign_key_list(research_notes)")
    }


@pytest.fixture
def note_file(db: sqlite3.Connection, chat_session: None) -> None:
    db.execute("INSERT INTO ideas VALUES (12, 1, 'Note', '[]', 'draft', 1, 'now', 'now')")
    db.execute(
        "INSERT INTO research_notes (idea_id, note_kind, mnpi_label, owner_id, status, "
        "created_at, updated_at) VALUES (12, 'note', 'private', 1, 'draft', 'now', 'now')"
    )
    db.execute(
        "INSERT INTO files VALUES "
        "(7, 'session', 'test.pdf', 'digest', 12, 'public', NULL, 'attached')"
    )


def test_attachment_scan_references_frozen_file_id(db: sqlite3.Connection, note_file: None) -> None:
    column = db.execute("PRAGMA table_info(note_file_scans)").fetchone()
    assert column[1:3] == ("file_id", "INTEGER")
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute("INSERT INTO note_file_scans VALUES (8, 12, 'clean', '[]', NULL, NULL, 'now')")
    db.execute(
        "INSERT INTO note_file_scans VALUES (7, 12, 'marker_hit', ?, NULL, NULL, 'now')",
        ('["MNPI"]',),
    )
    assert db.execute("SELECT file_id FROM note_file_scans").fetchone()[0] == 7
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize(
    ("status", "markers", "clearance"),
    [
        ("pending", "[]", (None, None)),
        ("marker_hit", "MNPI", (None, None)),
        ("partial_ocr", "{}", (None, None)),
        ("partial_ocr", "[]", (2, None)),
        ("partial_ocr", "[]", (None, "audited")),
        ("marker_hit", '["MNPI"]', (2, "audited")),
    ],
)
def test_attachment_scan_validates_status_markers_and_clearance(
    db: sqlite3.Connection,
    note_file: None,
    status: str,
    markers: str,
    clearance: tuple[int | None, str | None],
) -> None:
    insert_scan = "INSERT INTO note_file_scans VALUES (7, 12, ?, ?, ?, ?, 'now')"
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute(insert_scan, (status, markers, *clearance))
    db.execute(insert_scan, ("partial_ocr", "[]", 2, "audited"))


def test_attachment_scan_rejects_blank_clearance(db: sqlite3.Connection, note_file: None) -> None:
    insert_scan = "INSERT INTO note_file_scans VALUES (7, 12, 'partial_ocr', '[]', 2, ?, 'now')"
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute(insert_scan, ("   ",))
