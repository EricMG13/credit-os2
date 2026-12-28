"""EX-20D-08: queue edits, migrations and write-lock admission revalidation."""

import asyncio
import sqlite3
from contextlib import closing

import pytest
from test_iq_runner import NOW, Rig

from deploy_workflow.iq import chat, files, install, queue, queue_schema
from react_frontend import iq_admission

pytest_plugins = ["test_iq_10b_e2e_controls"]


@pytest.mark.parametrize("version", [None, 1, 2, 3])
def test_edit_guard_and_refusal_purge(tmp_path, version):
    rig = Rig(tmp_path, {})
    with closing(rig.host):
        family = queue_schema.ACTIVE_FAMILY
        assert family.version == 4
        if version is not None:
            migration = next(m for m in family.migrations if m.from_version == version)
            install.ensure(
                tmp_path, install.Family(name=family.name, version=version, ddl=migration.from_ddl)
            )
        turn = rig.ask()
        sid = turn.session_id
        if version is not None:
            with rig.store.write() as db:
                db.execute(
                    """INSERT INTO queued_messages
                           (session_id, owner_id, position, body, topic_ids, accept_private,
                            state, created_at, updated_at)
                       VALUES (?, 1, 1, 'Original Q1', '[]', 0, 'queued', 'before', 'before')""",
                    (sid,),
                )
        install.ensure(tmp_path, family)
        with rig.store.write() as db:
            item = queue.NewItem("Original Q1", (), False)
            first = (
                queue.enqueue(db, sid, 1, item, now=NOW) if version is None else queue.head(db, sid)
            )
            assert first is not None and first.body == "Original Q1"
            cancelled = queue.enqueue(db, sid, 1, item, now=NOW)
            refused = queue.enqueue(db, sid, 1, item, now=NOW)
            assert (
                queue.update_body(db, (sid, 1, first.id), "Edited Q1", now=NOW).body == "Edited Q1"
            )
            for edit in ("position=500", "owner_id=2", "binding='[]'", "topic_ids='[1]'"):
                with pytest.raises(sqlite3.IntegrityError, match="update refused"):
                    db.execute(f"UPDATE queued_messages SET {edit} WHERE id=?", (first.id,))
            queue.mark_dispatched(db, first.id, turn.id, now=NOW)
            assert queue.cancel(db, sid, 1, cancelled.id, now=NOW)
            assert queue.mark_refused(db, refused.id, "refused", now=NOW)
            for qid in (first.id, cancelled.id, refused.id):
                with pytest.raises(sqlite3.IntegrityError, match="update refused"):
                    db.execute("UPDATE queued_messages SET body='Invalid edit' WHERE id=?", (qid,))
            rig.spend.finish(db, turn.id, "stopped", now=NOW)
            chat.purge_refused_turn(db, turn.id, now=NOW)
            row = db.execute(
                "SELECT state, body, error_code FROM queued_messages WHERE id=?", (first.id,)
            ).fetchone()
            assert tuple(row) == ("refused", "", "refused")


@pytest.mark.parametrize("edit", ["Edited Q1", "Original Q1", "Check 42.75", None])
def test_drain_reprepares_after_http_mutation(wave, monkeypatch, edit):
    wave.root.mkdir()
    wave.start()
    deps, sid = wave.deps, wave.session()
    private_sid = wave.session()
    files.attach(
        deps.store,
        wave.accounts,
        private_sid,
        rev=1,
        name="private.txt",
        data=b"42.75",
        mark="private",
        replaces=None,
        accept_private=True,
        now=deps.clock(),
    )
    monkeypatch.setattr(deps.runner, "start", lambda *_: None)
    turn = wave.send(sid, "Running turn")["messageId"]
    qid = wave.send(sid, "Original Q1", queued=True)["item"]["id"]
    q2 = wave.send(sid, "Cancel me", queued=True)["item"]["id"]
    uri = f"/iq/sessions/{sid}/queue"
    for body in (
        {},
        {"text": "  "},
        {"text": "x", "extra": 1},
        {"text": "a\x00b"},
        {"text": "Check 42.\u200b75"},
    ):
        assert wave.call("PATCH", f"{uri}/{qid}", body, status=400)["error"] == "invalid_request"
    assert wave.call("PATCH", f"{uri}/999", {"text": "x"}, status=404)["error"] == "not_found"
    edited = wave.call("PATCH", f"{uri}/{q2}", {"text": "Cancel this edit"})
    assert edited["item"]["body"] == "Cancel this edit"
    wave.call("DELETE", f"{uri}/{q2}")
    cancelled = wave.call("PATCH", f"{uri}/{q2}", {"text": "x"}, status=409)
    assert cancelled["error"] == "revision_conflict"
    with deps.store.write() as db:
        assert db.execute("SELECT state FROM messages WHERE id=?", (turn,)).fetchone()[0] == "saved"
        db.execute("UPDATE queued_messages SET updated_at='before' WHERE id=?", (qid,))
        assert chat.begin_send(db, turn, chat.acquire_generation(db, turn), 8, now=deps.clock())
        deps.spend.finish(db, turn, "complete", now=deps.clock())

    apply = iq_admission._apply_once
    attempts = []

    def interleave(deps, pending, args):
        if not attempts:
            if edit is None:
                monkeypatch.setattr(iq_admission, "drain_from_request", lambda *_: None)
                wave.call("DELETE", f"{uri}/{qid}")
            else:
                reply = wave.call("PATCH", f"{uri}/{qid}", {"text": edit})
                assert reply["item"] == pending.item.payload() | {"body": edit}
                assert reply["queued"]["items"] == [reply["item"]]
        result = apply(deps, pending, args)
        attempts.append((pending.item.body, result))
        return result

    monkeypatch.setattr(iq_admission, "_apply_once", interleave)
    result = asyncio.run(iq_admission.drain_next(deps, sid))
    if edit is None:
        assert attempts == [("Original Q1", None)]
    else:
        assert attempts == [("Original Q1", "retry"), (edit, result)]
    expected = [] if edit in (None, "Check 42.75") else [(edit,)]
    assert wave.rows("SELECT body FROM messages WHERE role='analyst' AND id > ?", turn) == expected
    if edit == "Check 42.75":
        assert wave.call("GET", uri)["pauseCause"] == "private_figure_warning"
    elif result is not None:
        reply = wave.call("PATCH", f"{uri}/{qid}", {"text": "Again"}, status=409)
        assert reply["error"] == "revision_conflict"
