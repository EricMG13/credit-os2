"""EX-20C-06 through the real IQ installer and verified backup."""

from datetime import UTC, datetime
from shutil import copyfile

from iq_install_fixtures import make_slice_0

from deploy_workflow.iq import (
    chat,
    chat_backup,
    install,
    note_assembly,
    notes_schema,
    thesis,
    workbench_schema,
)
from deploy_workflow.iq import typed_results as results
from deploy_workflow.iq.chat_store import ChatStore

NOW = datetime(2026, 12, 27, tzinfo=UTC)
RUN = "run:id:iss-b:B1"
PIN = chat.Pin("id:iss-b", "B1", "b" * 64, "public")


def _open(folder, version):
    make_slice_0(folder)
    chats = ChatStore(folder)
    for family in (thesis.FAMILY, version, notes_schema.FAMILY):
        install.ensure(folder, family)
    return chats


def _answer(db):
    session = chat.new_session(db, 1, "copilot-luna-xhigh", context_bytes=0, now=NOW)
    _, message = chat.add_turn(
        db, session, text="Check the covenants", pins=(PIN,), raise_private=False, now=NOW
    )
    db.execute(
        "UPDATE messages SET state='complete', body='Retained answer' WHERE id=?", (message.id,)
    )
    return session.id, message.id


def test_populated_v6_migrates_to_v7(tmp_path):
    family = workbench_schema.FAMILY
    prior = next(migration for migration in family.migrations if migration.from_version == 6)
    chats = _open(tmp_path, install.Family(family.name, 6, prior.from_ddl))
    live = tmp_path / "iq.db"
    with chats.write() as db:
        sid, _ = _answer(db)
        workbench_schema.set_title(db, sid, "Review", source="user", now=NOW)
        assert not workbench_schema.has_typed_result_tables(db)
        assert results.project_for_actor(db, "missing", entitled_issuers=set()) == {}
    with install.connect(live) as db:
        note = note_assembly.BoundNote(0, "Covenants", session_id=sid, text="Note text")
        note_assembly.start_bound_note(db, note_assembly.Operation(1, "migration-proof", NOW), note)
        before = install.table_digests(db)
    install.ensure(tmp_path, family)
    with chats.read() as db:
        assert install.installed(db, live, family) and family.version == 8
        after = install.table_digests(db)
        old_tables = before.keys() - {"meta", "sqlite_master"}
        assert all(before[key] == after[key] for key in old_tables)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_verified_copy_restores_v7_and_deduplication(tmp_path):
    chats = _open(tmp_path, workbench_schema.FAMILY)
    with chats.write() as db:
        sid, mid = _answer(db)
        pins = [{"issuerKey": "id:iss-b", "folder": "B1", "digest": "retained"}]
        stale = results.ResultInput(sid, "step_output", {"retained": True}, pins, message_id=mid)
        edge = results.SourceEdge("step", "W-B1", "run", RUN, "fp1")
        rid = results.record_result(db, stale, edges=[edge], now=NOW)
        results.record_result(db, results.ResultInput(sid, "analysis", {}), edges=(), now=NOW)
        assert _drift(db).advanced_results == (rid,)
        versions = db.execute(
            "SELECT pinned_version, observed_version FROM result_source_edges"
        ).fetchone()
        assert tuple(versions) == ("fp1", "fp2")
        expected = install.table_digests(db)

    source, restored = tmp_path / "source", tmp_path / "restored"
    for folder in (source, restored):
        folder.mkdir(mode=0o700)
    _copy(tmp_path / "iq.db", source / "iq.db")
    assert not (source / chat_backup.BACKUP).exists()
    _copy(chat_backup.verified_copy(source / "iq.db"), restored / "iq.db")
    chats = ChatStore(restored)
    install.ensure(restored, workbench_schema.FAMILY)
    with chats.write() as db:
        assert install.table_digests(db) == expected
        assert _drift(db) == results.StaleReport()
        assert install.table_digests(db) == expected


def _copy(source, target):
    copyfile(source, target)
    target.chmod(0o600)


def _drift(db):
    return results.propagate_source_change(
        db, source_kind="run", source_key=RUN, new_version="fp2", now=NOW
    )
