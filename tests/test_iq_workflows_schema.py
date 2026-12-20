"""Schema and trigger tests for IQ `thesis` v1 and `iq2chat` v1 families (Task 2-7a)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import pytest

from deploy_workflow.iq import chat, install, store, thesis
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.workflows_schema import FAMILY

NOW, TS, DIG = datetime(2026, 12, 20, 12, tzinfo=UTC), "2026-12-20T12:00:00+00:00", "a" * 64
C1, C2, D1, D2 = "1" * 32, "2" * 32, "3" * 32, "4" * 32
_C_INS = "INSERT INTO iq_chains VALUES (?,?,?,?,?,?,?,?,?,?,?)"
_S_INS = "INSERT INTO iq_chain_steps VALUES (?,?,?,?,?,?,?,?,?,?)"
_M_INS = (
    "INSERT INTO messages (session_id, seq, role, kind, body, state, created_at)"
    " VALUES (?, ?, 'analyst', 'turn', 'hi', 'complete', ?) RETURNING id"
)
_H_INS = (
    "INSERT INTO holds (account_id, message_id, month, model, cap, allowance, context_tokens,"
    " usd, state) VALUES (7, ?, '2026-12', 'copilot-luna-xhigh', 8, 2, 1000, '1.00', 'held')"
    " RETURNING id"
)


def _setup(tmp_path):
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    ChatStore(tmp_path)
    install.ensure(tmp_path, thesis.FAMILY)
    install.ensure(tmp_path, FAMILY)
    with install.connect(tmp_path / store.FILE) as db, db:
        db.execute("BEGIN IMMEDIATE")
        s1 = chat.new_session(db, 7, "copilot-luna-xhigh", context_bytes=0, now=NOW).id
        s2 = chat.new_session(db, 8, "copilot-luna-xhigh", context_bytes=0, now=NOW).id
        idea = thesis.create_idea(db, owner_id=7, title="Example P", topic_ids=(1,), now=NOW)
        _, tv1 = thesis.add_version(
            db, idea.id, rev=1, actor_id=7, text="Base", issuers=("id:xp",), now=NOW
        )
        m1 = db.execute(_M_INS, (s1, 1, TS)).fetchone()[0]
        m2 = db.execute(_M_INS, (s1, 2, TS)).fetchone()[0]
        mo = db.execute(_M_INS, (s2, 1, TS)).fetchone()[0]
        h1, h2 = db.execute(_H_INS, (m1,)).fetchone()[0], db.execute(_H_INS, (m2,)).fetchone()[0]
    return tmp_path / store.FILE, s1, s2, tv1.id, m1, m2, mo, h1, h2


def _fail(db, sql, params=()):
    for item in params if isinstance(params, list) else (params,):
        with pytest.raises(sqlite3.IntegrityError), db:
            db.execute(sql, item)


def test_families_install_on_v2_without_bumping_schema_version(tmp_path):
    db_path, *_ = _setup(tmp_path)
    assert (thesis.FAMILY.name, thesis.FAMILY.version) == ("thesis", 1)
    assert thesis.FAMILY.backup == "iq.db.before-thesis-1"
    assert (FAMILY.name, FAMILY.version) == ("iq2chat", 1)
    assert FAMILY.backup == "iq.db.before-iq2chat-1"
    assert store.SCHEMA_VERSION == 2
    assert FAMILY.names.isdisjoint(install._SLICE_0_NAMES)
    assert all(n == n.lower() for n in FAMILY.names)
    assert all(k != "view" for k, _ in FAMILY.schema)
    assert all(t != "meta" for _, (t, _) in FAMILY.schema.items())
    install.ensure(tmp_path, thesis.FAMILY)
    install.ensure(tmp_path, FAMILY)
    with closing(sqlite3.connect(db_path)) as db:
        assert db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone() == ("2",)


def _c(s1, **kw):
    d = {"cid": C2, "oid": 7, "pk": "b" * 64, "st": "queued", "rev": 1} | kw
    return (d["cid"], s1, d["oid"], d["pk"], "auto", None, "use_run", d["st"], d["rev"], TS, TS)


def _s(idx=1, st="queued", mid=None):
    return (C1, idx, "s", None, "[]", "[]", st, mid, None, None)


def test_chains_triggers_and_active_index(tmp_path):
    db_path, s1, _, tv1, *_ = _setup(tmp_path)
    with install.connect(db_path) as db:
        with db:
            db.execute(_C_INS, (C1, s1, 7, DIG, "auto", tv1, "use_run", "queued", 1, TS, TS))
        _fail(db, _C_INS, [_c(s1, pk=DIG), _c(s1, cid=C1), _c(s1, oid=8)])
        _fail(db, _C_INS, [_c(s1, st="running"), _c(s1, rev=2), _c(s1, oid="bad")])
        _fail(
            db,
            "INSERT INTO iq_chains (rowid, id, session_id, owner_id, plan_key, mode,"
            " thesis_version_id, evidence_outcome, state, rev, created_at, updated_at)"
            " VALUES (0, ?, ?, 7, ?, 'auto', NULL, 'use_run', 'queued', 1, ?, ?)",
            (C2, s1, "b" * 64, TS, TS),
        )
        for sql in (
            "UPDATE iq_chains SET rev=1, state='running' WHERE id=?",
            "UPDATE iq_chains SET rev=2, mode='guided' WHERE id=?",
            "DELETE FROM iq_chains WHERE id=?",
        ):
            _fail(db, sql, (C1,))
        with db:
            db.execute("UPDATE iq_chains SET rev=2, state='ready' WHERE id=?", (C1,))
        _fail(db, "UPDATE iq_chains SET rev=3, state='queued' WHERE id=?", (C1,))
        with db:
            db.execute(_C_INS, _c(s1, pk=DIG))
            db.execute("UPDATE iq_chains SET rev=2, state='failed' WHERE id=?", (C2,))


def test_chain_steps_triggers_and_interrupted_restart(tmp_path):
    db_path, s1, _, _, m1, m2, mo, h1, h2 = _setup(tmp_path)
    with install.connect(db_path) as db, db:
        db.execute(_C_INS, (C1, s1, 7, DIG, "auto", None, "use_run", "queued", 1, TS, TS))
        db.execute(_S_INS, _s(idx=0))
    u = "UPDATE iq_chain_steps SET state=?, message_id=?, hold_id=?, cause=? WHERE chain_id=?"
    with install.connect(db_path) as db:
        _fail(db, _S_INS, [_s(idx=0), _s(st="running"), _s(mid=m1), _s(idx="bad")])
        _fail(
            db,
            "INSERT INTO iq_chain_steps (rowid, chain_id, idx, skill_id, topic_key, depends_on,"
            " required_points, state, message_id, hold_id, cause)"
            " VALUES (0, ?, 1, 's', NULL, '[]', '[]', 'queued', NULL, NULL, NULL)",
            (C1,),
        )
        _fail(db, u, [("running", mo, None, None, C1), ("running", m1, h2, None, C1)])
        with db:
            db.execute(u, ("running", m1, h1, None, C1))
            db.execute(u, ("stopped", m1, h1, "interrupted", C1))
        bad_r = [
            ("running", m2, h2, "interrupted", C1),
            ("running", None, h2, None, C1),
            ("running", m2, None, None, C1),
        ]
        _fail(db, u, bad_r)
        with db:
            db.execute(u, ("running", m2, h2, None, C1))
            db.execute(u, ("ready", m2, h2, None, C1))
        _fail(db, u, ("queued", m2, h2, None, C1))
        _fail(db, "DELETE FROM iq_chain_steps WHERE chain_id=?", (C1,))


def test_view_first_and_run_drafts_triggers(tmp_path):
    db_path, s1, s2, tv1, *_ = _setup(tmp_path)
    vf = (
        "INSERT INTO iq_view_first (id, owner_id, session_id, chain_id, thesis_version_id,"
        " subject_key, point, text, created_at) VALUES (?,?,?,?,?,?,?,?,?)"
    )
    dr = (
        "INSERT INTO iq_run_drafts VALUES (?,?,7,'id:xp','Example P','full','[]','{}',"
        "?,?,?,?,NULL,NULL,1,?,?)"
    )
    with install.connect(db_path) as db, db:
        db.execute(_C_INS, (C1, s1, 7, DIG, "auto", None, "use_run", "queued", 1, TS, TS))
        db.execute(vf, (1, 7, s1, C1, tv1, "id:xp", "direction", "Long", TS))
        db.execute(dr, (D1, s1, "public", "draft", None, None, TS, TS))
    with install.connect(db_path) as db:
        cols = {r[1] for r in db.execute("PRAGMA table_info(iq_run_drafts)")}
        assert "continue_url" in cols and "resume" not in cols
        bad_vf = [
            (1, 7, s1, C1, None, None, "direction", "Dup", TS),
            (2, 8, s1, None, None, None, "direction", "Bad sess", TS),
            (2, 8, None, C1, None, None, "direction", "Bad chain", TS),
            (2, 7, s2, C1, None, None, "direction", "Mismatch", TS),
            (0, 7, s1, C1, None, None, "direction", "Zero rowid", TS),
        ]
        _fail(db, vf, bad_vf)
        _fail(db, "UPDATE iq_view_first SET text='Edit' WHERE id=1")
        _fail(db, "DELETE FROM iq_view_first WHERE id=1")
        _fail(db, dr, (D2, s1, "public", "draft", None, None, TS, TS))
        _fail(
            db,
            "INSERT INTO iq_run_drafts (rowid, id, session_id, owner_id, issuer_key, issuer_name,"
            " purpose, file_ids, file_marks, label, state, rev, created_at, updated_at) VALUES"
            " (0, ?, ?, 7, 'id:xq', 'Example Q', 'full', '[]', '{}', 'public', 'draft', 1, ?, ?)",
            (D2, s1, TS, TS),
        )
        with db:
            db.execute("UPDATE iq_run_drafts SET label='private', rev=2 WHERE id=?", (D1,))
        _fail(db, "UPDATE iq_run_drafts SET label='public', rev=3 WHERE id=?", (D1,))
        with db:
            db.execute(
                "UPDATE iq_run_drafts SET state='ready', returned_run_id='r1',"
                " delivery_digest=?, rev=3 WHERE id=?",
                (DIG, D1),
            )
        for sql in (
            "UPDATE iq_run_drafts SET returned_run_id='r2', rev=4 WHERE id=?",
            "UPDATE iq_run_drafts SET state='draft', rev=4 WHERE id=?",
            "DELETE FROM iq_run_drafts WHERE id=?",
        ):
            _fail(db, sql, (D1,))
        with db:
            db.execute(dr, (D2, s1, "public", "draft", None, None, TS, TS))
