"""Acceptance examples for the IQ memory store."""

from __future__ import annotations

import secrets
import sqlite3
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from typing import Any
from unittest.mock import patch

import pytest
from iq_1b_fixtures import add_session, iq_db, sid

from deploy_workflow.iq import memory, signal_carry
from deploy_workflow.iq.outbound import Label
from deploy_workflow.signal import ai_ledger, store

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
LATER = NOW + timedelta(hours=1)
PAGE = memory.PageWriter(1)
PUBLIC = memory.SessionWriter(1, sid(11))
PRIVATE = memory.SessionWriter(1, sid(12))
SECRET = "Example P private refinancing"
PUBLIC_HOLDER = signal_carry.Holder("session", sid(11))
PRIVATE_HOLDER = signal_carry.Holder("session", sid(12))


def seed_session(db: sqlite3.Connection, writer: memory.SessionWriter, label: Label) -> None:
    add_session(db, writer.session_id, owner_id=writer.owner_id, label=label)


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    with iq_db() as connection:
        seed_session(connection, PUBLIC, "public")
        seed_session(connection, PRIVATE, "private")
        connection.commit()
        yield connection


@pytest.fixture
def signal(tmp_path: Path) -> Iterator[tuple[Path, sqlite3.Connection, signal_carry.Carried]]:
    url = "https://news.example.test/example-p"
    with closing(store.open_db(tmp_path)) as connection:
        source_id = store.propose_source(connection, "Example P", "news", url, "owner")
        store.set_source_state(connection, source_id, "approved")
        row = store.set_source_policy(connection, source_id, ai_permitted=True)
        admitted = ai_ledger.AdmittedSource(
            source_id, "news", url, False, row["ai_epoch"], row["excerpt_epoch"]
        )
        record = signal_carry.from_admitted(admitted, ai_ledger.store_id(connection))
        yield tmp_path, connection, record


def test_add_edit_remove_and_listing(db: sqlite3.Connection) -> None:
    public = memory.add(db, PAGE, "Example P", now=NOW)
    private = memory.add(db, PAGE, SECRET, now=NOW, label="private")
    edited = memory.edit(db, public.id, PAGE, memory.Edit(1, "Example Q"), now=LATER)
    assert edited.text == "Example Q"
    assert memory.listing(db, 1) == (edited, private)
    removed = memory.remove(db, public.id, PAGE, rev=2, now=LATER)
    assert removed.state == "removed"
    assert memory.listing(db, 1) == (private,)
    assert memory.load(db, 1, PUBLIC_HOLDER, now=LATER).rows == ()
    assert memory.load(db, 1, PRIVATE_HOLDER, now=LATER).rows == (private,)


def test_text_rule(db: sqlite3.Connection) -> None:
    row = memory.add(db, PAGE, "Example P", now=NOW)
    for text in ("", "x" * 2001, "A\0B", "A\u200dB", "A\ud800B", "A\tB", None, 1):
        value: Any = text
        with pytest.raises(memory.InvalidText) as added:
            memory.add(db, PAGE, value, now=NOW)
        with pytest.raises(memory.InvalidText) as edited:
            memory.edit(db, row.id, PAGE, memory.Edit(1, value), now=NOW)
        assert added.value.args == edited.value.args == ("invalid memory text",)
        assert not db.in_transaction
    assert memory.listing(db, 1) == (row,)
    added_row = memory.add(db, PAGE, "Example P\nExample Q", now=NOW)
    assert added_row.text == "Example P\nExample Q"
    assert memory.add(db, PAGE, "x" * 2000, now=NOW).text == "x" * 2000


def _check_conflict(error: memory.RevisionConflict, memory_id: int, rev: int, state: str) -> None:
    assert (error.memory_id, error.rev, error.state) == (memory_id, rev, state)
    assert error.args == ("memory revision conflict",)


def test_edit_compare_and_set(tmp_path: Path) -> None:
    path = tmp_path / "iq.db"
    with iq_db(path) as db:
        row = memory.add(db, PAGE, SECRET, now=NOW)
        with pytest.raises(memory.RevisionConflict) as stale:
            memory.edit(db, row.id, PAGE, memory.Edit(0, "Example P"), now=NOW)
        _check_conflict(stale.value, row.id, 1, "active")
        current = memory.edit(db, row.id, PAGE, memory.Edit(1, "Example P"), now=NOW)
        assert current.rev == 2

    def compete(text: str) -> memory.MemoryRow | memory.RevisionConflict:
        with closing(sqlite3.connect(path)) as connection:
            ready.wait(timeout=10)
            try:
                return memory.edit(
                    connection, row.id, PAGE, memory.Edit(current.rev, text), now=LATER
                )
            except memory.RevisionConflict as error:
                return error

    with ThreadPoolExecutor(max_workers=2) as pool:
        for _ in range(10):
            ready = Barrier(2)
            results = tuple(pool.map(compete, ("Example Q", "Example R")))
            winners = [result for result in results if isinstance(result, memory.MemoryRow)]
            losers = [result for result in results if isinstance(result, memory.RevisionConflict)]
            assert len(winners) == len(losers) == 1
            assert winners[0].rev == current.rev + 1
            _check_conflict(losers[0], row.id, winners[0].rev, "active")
            current = winners[0]


def test_every_revision_is_kept(db: sqlite3.Connection) -> None:
    row = memory.add(db, PUBLIC, "Example P", now=NOW)
    memory.edit(db, row.id, PRIVATE, memory.Edit(1, "Example Q"), now=LATER)
    memory.edit(db, row.id, PAGE, memory.Edit(2, "Example R"), now=LATER)
    memory.remove(db, row.id, PAGE, rev=3, now=LATER)
    saved = db.execute(
        "SELECT rev, text, state, written_in_session, created_at, changed_at"
        " FROM memory_revs ORDER BY rev"
    )
    assert tuple(map(tuple, saved)) == (
        (
            1,
            "Example P",
            "active",
            sid(11),
            "2026-12-17T09:00:00+00:00",
            "2026-12-17T09:00:00+00:00",
        ),
        (
            2,
            "Example Q",
            "active",
            sid(12),
            "2026-12-17T09:00:00+00:00",
            "2026-12-17T10:00:00+00:00",
        ),
        (3, "Example R", "active", None, "2026-12-17T09:00:00+00:00", "2026-12-17T10:00:00+00:00"),
        (4, "Example R", "removed", None, "2026-12-17T09:00:00+00:00", "2026-12-17T10:00:00+00:00"),
    )
    for statement in ("UPDATE memory_revs SET text = 'Example Q'", "DELETE FROM memory_revs"):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(statement)
        db.rollback()
    assert db.execute("SELECT count(*) FROM memory_revs").fetchone()[0] == 4


def test_label_is_never_lowered(db: sqlite3.Connection) -> None:
    private = memory.add(db, PAGE, SECRET, now=NOW, label="private")
    with pytest.raises(memory.LabelLowered):
        memory.edit(db, private.id, PAGE, memory.Edit(1, "Example P", "public"), now=LATER)
    public = memory.add(db, PAGE, "Example P", now=NOW)
    raised = memory.edit(db, public.id, PRIVATE, memory.Edit(1, SECRET), now=LATER)
    assert raised.label == "private"
    assert memory.edit(db, raised.id, PAGE, memory.Edit(2, SECRET), now=LATER).label == "private"
    assert memory.load(db, 1, PUBLIC_HOLDER, now=LATER).rows == ()


@pytest.mark.parametrize("label", ["public", "private"])
def test_an_omitted_label_keeps_the_rows_label(db: sqlite3.Connection, label: Label) -> None:
    row = memory.add(db, PAGE, "Example P", now=NOW, label=label)
    assert memory.edit(db, row.id, PAGE, memory.Edit(1, "Example Q"), now=LATER).label == label


def test_an_explicit_raise_is_applied(db: sqlite3.Connection) -> None:
    row = memory.add(db, PAGE, "Example P", now=NOW)
    kept = memory.edit(db, row.id, PAGE, memory.Edit(1, "Example Q", "public"), now=LATER)
    assert (kept.label, kept.rev) == ("public", 2)
    raised = memory.edit(db, row.id, PAGE, memory.Edit(2, SECRET, "private"), now=LATER)
    assert (raised.label, raised.rev) == ("private", 3)


def test_a_session_write_raises_to_the_sessions_label(db: sqlite3.Connection) -> None:
    row = memory.add(db, PAGE, "Example P", now=NOW)
    kept = memory.edit(db, row.id, PUBLIC, memory.Edit(1, "Example Q"), now=LATER)
    assert kept.label == "public"
    with db:
        db.execute("UPDATE sessions SET label = 'private' WHERE id = ?", (sid(11),))
    raised = memory.edit(db, row.id, PUBLIC, memory.Edit(2, SECRET, "public"), now=LATER)
    assert raised.label == "private"


def test_a_removed_row_is_a_conflict_not_missing(db: sqlite3.Connection) -> None:
    row = memory.add(db, PAGE, SECRET, now=NOW, label="private")
    memory.remove(db, row.id, PAGE, rev=1, now=LATER)
    for rev in (1, 2):
        with pytest.raises(memory.RevisionConflict) as edit:
            memory.edit(db, row.id, PAGE, memory.Edit(rev, "Example Q"), now=LATER)
        with pytest.raises(memory.RevisionConflict) as remove:
            memory.remove(db, row.id, PAGE, rev=rev, now=LATER)
        for error in (edit.value, remove.value):
            _check_conflict(error, row.id, 2, "removed")


def test_checks_run_in_the_stated_order(db: sqlite3.Connection) -> None:
    row = memory.add(db, PAGE, SECRET, now=NOW, label="private")
    removed = memory.add(db, PAGE, "Example P", now=NOW)
    memory.remove(db, removed.id, PAGE, rev=1, now=LATER)
    with pytest.raises(memory.Missing):
        memory.edit(db, removed.id, memory.PageWriter(2), memory.Edit(0, ""), now=LATER)
    with pytest.raises(memory.RevisionConflict) as gone:
        memory.edit(db, removed.id, PAGE, memory.Edit(0, ""), now=LATER)
    _check_conflict(gone.value, removed.id, 2, "removed")
    with pytest.raises(memory.RevisionConflict) as stale:
        memory.edit(db, row.id, PAGE, memory.Edit(0, ""), now=LATER)
    _check_conflict(stale.value, row.id, 1, "active")
    with pytest.raises(memory.InvalidText):
        memory.edit(db, row.id, PAGE, memory.Edit(1, "", "public"), now=LATER)
    with pytest.raises(memory.LabelLowered):
        memory.edit(db, row.id, PAGE, memory.Edit(1, "Example Q", "public"), now=LATER)
    assert memory.listing(db, 1) == (row,)


def test_a_session_of_another_owner_is_missing(
    db: sqlite3.Connection, signal: tuple[Path, sqlite3.Connection, signal_carry.Carried]
) -> None:
    _, _, record = signal
    with db:
        seed_session(db, memory.SessionWriter(2, sid(21)), "private")
        signal_carry.carry(db, signal_carry.Holder("session", sid(21)), (record,), now=NOW)
    row = memory.add(db, PAGE, SECRET, now=NOW, label="private")
    for session_id in (sid(21), sid(99)):
        writer = memory.SessionWriter(1, session_id)
        with pytest.raises(memory.Missing) as add:
            memory.add(db, writer, "Example P", now=NOW)
        with pytest.raises(memory.Missing) as edit:
            memory.edit(db, row.id, writer, memory.Edit(1, "Example P"), now=LATER)
        with pytest.raises(memory.Missing) as remove:
            memory.remove(db, row.id, writer, rev=1, now=LATER)
        with pytest.raises(memory.Missing) as load:
            memory.load(db, 1, signal_carry.Holder("session", session_id), now=LATER)
        for error in (add.value, edit.value, remove.value, load.value):
            assert error.args == ("memory not found",)
        assert not db.in_transaction
    assert db.execute("SELECT count(*) FROM memory_revs").fetchone()[0] == 1
    assert db.execute("SELECT count(*) FROM signal_carry").fetchone()[0] == 1
    with pytest.raises(ValueError):
        memory.load(db, 1, signal_carry.Holder("memory", 1), now=LATER)


def test_a_page_add_takes_its_label(db: sqlite3.Connection) -> None:
    assert memory.add(db, PAGE, "Example P", now=NOW).label == "public"
    assert memory.add(db, PAGE, SECRET, now=NOW, label="private").label == "private"
    assert memory.add(db, PUBLIC, SECRET, now=NOW, label="private").label == "private"
    assert memory.add(db, PRIVATE, SECRET, now=NOW).label == "private"


def test_public_session_loads_public_rows_and_one_boolean(db: sqlite3.Connection) -> None:
    draws: list[int] = []
    randbelow = secrets.randbelow

    def draw(limit: int) -> int:
        draws.append(randbelow(limit) + 1)
        return draws[-1] - 1

    with patch("secrets.randbelow", side_effect=draw):
        a = memory.add(db, PUBLIC, "Example P", now=NOW)
        for _ in range(3):
            memory.add(db, memory.PageWriter(2), SECRET, now=NOW, label="private")
        b = memory.add(db, PUBLIC, "Example Q", now=NOW)
    assert (a.id, b.id) == (draws[0], draws[-1])
    assert memory.load(db, 1, PUBLIC_HOLDER, now=NOW).private_part_exists is False
    private = memory.add(db, PAGE, SECRET, now=NOW, label="private")
    loaded = memory.load(db, 1, PUBLIC_HOLDER, now=NOW)
    assert asdict(loaded) == {"rows": (asdict(a), asdict(b)), "private_part_exists": True}
    assert loaded.private_part_exists is True
    assert memory.load(db, 1, PRIVATE_HOLDER, now=NOW) == memory.Loaded((a, b, private), False)
    memory.remove(db, private.id, PAGE, rev=1, now=LATER)
    assert memory.load(db, 1, PUBLIC_HOLDER, now=LATER).private_part_exists is False
    unused = next(value for value in range(1, 8) if value not in draws and value != private.id)
    collision = a.id - 1
    with patch("secrets.randbelow", side_effect=[collision, unused - 1] + [collision] * 8) as rnd:
        assert memory.add(db, PUBLIC, SECRET, now=NOW).id == unused
        with pytest.raises(sqlite3.IntegrityError, match="^memory store operation failed$"):
            memory.add(db, PUBLIC, SECRET, now=NOW)
        assert rnd.call_count == 10
    assert db.execute("SELECT count(*) FROM memory_revs").fetchone()[0] == 8


def test_another_owner_reaches_nothing(db: sqlite3.Connection) -> None:
    outsider = memory.PageWriter(2)
    with db:
        seed_session(db, memory.SessionWriter(2, sid(21)), "public")
    row = memory.add(db, PAGE, SECRET, now=NOW, label="private")
    outsider_session = signal_carry.Holder("session", sid(21))
    assert memory.load(db, 2, outsider_session, now=NOW) == memory.Loaded((), False)
    assert memory.listing(db, 2) == ()
    for memory_id, writer in ((row.id, outsider), (99, outsider), (row.id, PUBLIC)):
        with pytest.raises(memory.Missing) as edit:
            memory.edit(db, memory_id, writer, memory.Edit(1, "Example P"), now=LATER)
        with pytest.raises(memory.Missing) as remove:
            memory.remove(db, memory_id, writer, rev=1, now=LATER)
        assert edit.value.args == remove.value.args == ("memory not found",)


def test_signal_carrying_row_is_not_loaded(
    db: sqlite3.Connection, signal: tuple[Path, sqlite3.Connection, signal_carry.Carried]
) -> None:
    _, _, record = signal
    row = memory.add(db, PAGE, "Example P", now=NOW)
    with db:
        signal_carry.carry(db, signal_carry.Holder("memory", row.id), (record,), now=NOW)
    assert memory.load(db, 1, PUBLIC_HOLDER, now=LATER) == memory.Loaded((), False)
    assert memory.load(db, 1, PRIVATE_HOLDER, now=LATER) == memory.Loaded((), False)
    assert memory.listing(db, 1) == (row,)
    assert signal_carry.carried(db, (PUBLIC_HOLDER, PRIVATE_HOLDER)) == ()
    changes = db.total_changes
    for writer in (PUBLIC, PRIVATE):
        for rev in (0, row.rev):
            with pytest.raises(memory.Missing, match="^memory not found$"):
                memory.edit(db, row.id, writer, memory.Edit(rev, SECRET), now=LATER)
            with pytest.raises(memory.Missing, match="^memory not found$"):
                memory.remove(db, row.id, writer, rev=rev, now=LATER)
    assert db.total_changes == changes


def test_a_write_in_a_session_copies_its_records(
    db: sqlite3.Connection, signal: tuple[Path, sqlite3.Connection, signal_carry.Carried]
) -> None:
    _, _, record = signal
    remove_me = memory.add(db, PAGE, "Example P", now=NOW)
    edit_me = memory.add(db, PAGE, "Example Q", now=NOW)
    with db:
        signal_carry.carry(db, PRIVATE_HOLDER, (record,), now=NOW)
    added = memory.add(db, PRIVATE, SECRET, now=LATER)
    edited = memory.edit(db, edit_me.id, PRIVATE, memory.Edit(1, SECRET), now=LATER)
    removed = memory.remove(db, remove_me.id, PRIVATE, rev=1, now=LATER)
    for row in (added, edited, removed):
        assert signal_carry.carried(db, (signal_carry.Holder("memory", row.id),)) == (record,)


@pytest.mark.parametrize("remove", [False, True])
def test_after_the_witness_a_loaded_row_brings_its_records(
    db: sqlite3.Connection,
    signal: tuple[Path, sqlite3.Connection, signal_carry.Carried],
    monkeypatch: pytest.MonkeyPatch,
    remove: bool,
) -> None:
    root, signal_db, record = signal
    monkeypatch.setattr(signal_carry, "SG3_WITNESSED", True)
    row = memory.add(db, PAGE, SECRET, now=NOW, label="private")
    with db:
        signal_carry.carry(db, signal_carry.Holder("memory", row.id), (record,), now=NOW)
    if remove:
        assert memory.remove(db, row.id, PRIVATE, rev=row.rev, now=LATER).text == SECRET
    else:
        assert memory.load(db, 1, PRIVATE_HOLDER, now=LATER) == memory.Loaded((row,), False)
    inherited = signal_carry.carried(db, (PRIVATE_HOLDER,))
    assert inherited == (record,)
    signal_carry.before_send(root, inherited)
    store.set_source_policy(signal_db, record.source_id, ai_permitted=False)
    with pytest.raises(signal_carry.NoLongerPermitted) as refused:
        signal_carry.before_send(root, inherited)
    assert refused.value.args == ("a source is no longer permitted",)


def test_failed_carry_rolls_back_revision_and_preserves_callers_transaction(
    db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object, **kwargs: object) -> int:
        raise sqlite3.OperationalError("example copy failure")

    monkeypatch.setattr(signal_carry, "copy", fail)
    with pytest.raises(sqlite3.OperationalError):
        memory.add(db, PRIVATE, SECRET, now=NOW)
    assert memory.listing(db, 1) == ()
    assert not db.in_transaction
    db.execute("BEGIN")
    with pytest.raises(ValueError):
        memory.add(db, PAGE, "Example P", now=NOW)
    assert db.in_transaction
    db.rollback()
    statements: list[str] = []
    db.set_trace_callback(statements.append)
    with pytest.raises(ValueError, match="^invalid memory timestamp$"):
        memory.add(db, PAGE, SECRET, now=NOW.replace(tzinfo=None))
    assert statements == []
    db.close()
    with pytest.raises(sqlite3.OperationalError, match="^memory store operation failed$") as err:
        memory.add(db, PAGE, SECRET, now=NOW)
    assert err.value.__suppress_context__


def test_invalid_ids_and_revisions_cannot_alias_valid_rows(db: sqlite3.Connection) -> None:
    row = memory.add(db, PAGE, "Example P", now=NOW)
    for bad in (True, 1.0, "1", 2**63, float("nan"), "\ud800"):
        value: Any = bad
        with pytest.raises(memory.Missing):
            memory.edit(db, value, PAGE, memory.Edit(1, "Example Q"), now=LATER)
        with pytest.raises(memory.Missing):
            memory.add(db, memory.PageWriter(value), "Example Q", now=LATER)
        with pytest.raises(memory.RevisionConflict) as stale:
            memory.remove(db, row.id, PAGE, rev=value, now=LATER)
        _check_conflict(stale.value, row.id, 1, "active")
        assert not db.in_transaction
    assert memory.listing(db, 1) == (row,)


def test_sql_constants_keep_their_wording() -> None:
    assert memory._CURRENT_ROW == (
        "SELECT memory_id, owner_id, label, text, state, rev, written_in_session, created_at, "
        "changed_at FROM memory_revs WHERE memory_id = ? AND owner_id = ? ORDER BY rev DESC "
        "LIMIT 1"
    )
    assert memory._LIST_ROWS == (
        "\nWITH latest AS (\n    SELECT memory_id, max(rev) AS rev FROM memory_revs WHERE "
        "owner_id = ? GROUP BY memory_id\n), active AS (\n    SELECT memory_revs.* FROM "
        "memory_revs JOIN latest USING (memory_id, rev)\n    WHERE memory_revs.state = "
        "'active'\n)\nSELECT memory_id, owner_id, label, text, state, rev, "
        "written_in_session, created_at, changed_at FROM active WHERE (? OR label = 'public') "
        "ORDER BY (SELECT rowid FROM memory_revs WHERE memory_id = active.memory_id AND rev = "
        "1)"
    )
    assert memory._PRIVATE_PART == (
        "\nWITH latest AS (\n    SELECT memory_id, max(rev) AS rev FROM memory_revs WHERE "
        "owner_id = ? GROUP BY memory_id\n), active AS (\n    SELECT memory_revs.* FROM "
        "memory_revs JOIN latest USING (memory_id, rev)\n    WHERE memory_revs.state = "
        "'active'\n)\nSELECT 1 FROM active WHERE label = 'private' LIMIT 1"
    )


def test_allocated_memory_id_stays_within_js_safe_integer_range(db: sqlite3.Connection) -> None:
    max_safe_json_id = 2**53 - 1
    limits: list[int] = []

    def draw(limit: int) -> int:
        limits.append(limit)
        return limit - 1

    with patch("secrets.randbelow", side_effect=draw):
        row = memory.add(db, PAGE, "Example P", now=NOW)
    assert limits == [9_007_199_254_740_991]
    assert 1 <= row.id <= max_safe_json_id
    assert float(row.id) == row.id
    assert int(float(row.id)) == row.id
    assert int(float(row.id - 1)) == row.id - 1
