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
C1, C2, D1, D2, _MOD = "1" * 32, "2" * 32, "3" * 32, "4" * 32, "copilot-luna-xhigh"
_C_INS = "INSERT INTO iq_chains VALUES (?,?,?,?,?,?,?,?,?,?,?)"
_S_INS = "INSERT INTO iq_chain_steps VALUES (?,?,?,?,?,?,?,?,?,?)"
_U = "UPDATE iq_chain_steps SET state=?,message_id=?,hold_id=?,cause=? WHERE chain_id=? AND idx=0"
_U1 = "UPDATE iq_chain_steps SET state=?,message_id=?,hold_id=? WHERE chain_id=? AND idx=1"
_DR = "INSERT INTO iq_run_drafts VALUES (?,?,7,'xp','E','f','[]','{}',?,?,?,?,NULL,NULL,1,?,?)"
_R = "UPDATE iq_run_drafts SET state='ready',returned_run_id='r',rev=3,delivery_digest=? WHERE id=?"
_VF = "INSERT INTO iq_view_first VALUES (?,?,?,?,?,?,?,?,?)"
_MP = "INSERT INTO messages(session_id,seq,role,kind,body,state,created_at)VALUES"
_M_INS = f"{_MP}(?,?,'analyst','turn','hi','complete',?)RETURNING id"
_HP = "INSERT INTO holds(account_id,message_id,month,model,cap,allowance,context_tokens,usd,state)"
_H_INS = f"{_HP}VALUES(7,?,'2026-12','copilot-luna-xhigh',8,2,1000,'1.00','held')RETURNING id"


def _setup(tmp_path):
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    ChatStore(tmp_path)
    for fam in (thesis.FAMILY, FAMILY):
        install.ensure(tmp_path, fam)
    with install.connect(tmp_path / store.FILE) as db, db:
        db.execute("BEGIN IMMEDIATE")
        ns, ci, av = chat.new_session, thesis.create_idea, thesis.add_version
        s1, s2 = (ns(db, o, _MOD, context_bytes=0, now=NOW).id for o in (7, 8))
        i1, i2 = (ci(db, owner_id=o, title=f"P{o}", topic_ids=(1,), now=NOW) for o in (7, 8))
        r1, tv1 = av(db, i1.id, rev=1, actor_id=7, text="B", issuers=("id:xp",), now=NOW)
        _, tv1b = av(db, i1.id, rev=r1.rev, actor_id=7, text="V", issuers=("id:xp",), now=NOW)
        _, tv2 = av(db, i2.id, rev=1, actor_id=8, text="O", issuers=("id:xo",), now=NOW)
        m1, m2 = (db.execute(_M_INS, (s1, n, TS)).fetchone()[0] for n in (1, 2))
        mo = db.execute(_M_INS, (s2, 1, TS)).fetchone()[0]
        h1, h2 = (db.execute(_H_INS, (m,)).fetchone()[0] for m in (m1, m2))
    return tmp_path / store.FILE, s1, s2, tv1.id, tv1b.id, tv2.id, m1, m2, mo, h1, h2


def _fail(db, sql, params=()):
    for s in (sql,) if isinstance(sql, str) else sql:
        for item in params if isinstance(params, list) else (params,):
            with pytest.raises(sqlite3.IntegrityError), db:
                db.execute(s, item)


def _ok(db, sql, *rows):
    with db:
        db.executemany(sql, rows)


def test_families_install_on_v2_without_bumping_schema_version(tmp_path):
    db_path, *_ = _setup(tmp_path)
    f, tf = FAMILY, thesis.FAMILY
    assert (tf.name, tf.version, tf.backup) == ("thesis", 2, "iq.db.before-thesis-2")
    assert (f.name, f.version, f.backup) == ("iq2chat", 2, "iq.db.before-iq2chat-2")
    assert store.SCHEMA_VERSION == 2 and f.names.isdisjoint(install._SLICE_0_NAMES)
    assert "iq_view_first_no_update" in f.names and "iq_view_first_guard_update" not in f.names
    assert all(n == n.lower() for n in f.names) and all(k != "view" for k, _ in f.schema)
    assert all(t != "meta" for _, (t, _) in f.schema.items())
    for fam in (tf, f):
        install.ensure(tmp_path, fam)
    with closing(sqlite3.connect(db_path)) as db:
        assert db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone() == ("2",)


def _c(s1, **kw):
    d = {"cid": C2, "oid": 7, "pk": "b" * 64, "tv": None, "st": "queued", "rev": 1} | kw
    return (d["cid"], s1, d["oid"], d["pk"], "auto", d["tv"], "use_run", d["st"], d["rev"], TS, TS)


def _s(idx=1, st="queued", mid=None):
    return (C1, idx, "s", None, "[]", "[]", st, mid, None, None)


def _v(i=2, o=7, s=None, c=None, t=None):
    return (i, o, s, c, t, None, "direction", "Ok", TS)


def test_chains_triggers_and_active_index(tmp_path):
    db_path, s1, _, tv1, _, tv2, *_ = _setup(tmp_path)
    c_row = (
        "INSERT OR REPLACE INTO iq_chains(rowid,id,session_id,owner_id,plan_key,mode,"
        "evidence_outcome,state,rev,created_at,updated_at)"
        "VALUES(?,?,?,?,?,'auto','use_run','queued',1,?,?)"
    )
    with install.connect(db_path) as db:
        _ok(db, _C_INS, (C1, s1, 7, DIG, "auto", tv1, "use_run", "queued", 1, TS, TS))
        _fail(db, _C_INS, [_c(s1, pk=DIG), _c(s1, cid=C1), _c(s1, oid=8), _c(s1, tv=tv2)])
        _fail(db, _C_INS, [_c(s1, st="running"), _c(s1, rev=2), _c(s1, oid="bad")])
        _fail(db, _C_INS.replace("INSERT", "INSERT OR REPLACE"), [_c(s1, pk=DIG), _c(s1, cid=C1)])
        _fail(db, c_row, [(0, C2, s1, 7, "b" * 64, TS, TS), (1, C2, s1, 7, "c" * 64, TS, TS)])
        for q in ("rev=1, state='running'", "rev=2, mode='guided'", "rowid=99, rev=2"):
            _fail(db, f"UPDATE iq_chains SET {q} WHERE id=?", (C1,))
        _fail(db, "DELETE FROM iq_chains WHERE id=?", (C1,))
        _ok(db, "UPDATE iq_chains SET rev=2, state='ready' WHERE id=?", (C1,))
        _fail(db, "UPDATE iq_chains SET rev=3, state='queued' WHERE id=?", (C1,))
        _ok(db, _C_INS, _c(s1, pk=DIG))
        _ok(db, "UPDATE iq_chains SET rev=2, state='failed' WHERE id=?", (C2,))


def test_chain_steps_triggers_and_interrupted_restart(tmp_path):
    db_path, s1, _, _, _, _, m1, m2, mo, h1, h2 = _setup(tmp_path)
    sc = "rowid,chain_id,idx,skill_id,depends_on,required_points,state"
    s_row = f"INSERT INTO iq_chain_steps({sc})VALUES(0,?,2,'s','[]','[]','queued')"

    def _u(st, m, h, c=None):
        return (st, m, h, c, C1)

    with install.connect(db_path) as db:
        _ok(db, _C_INS, (C1, s1, 7, DIG, "auto", None, "use_run", "queued", 1, TS, TS))
        _ok(db, _S_INS, _s(0), _s(1))
        _fail(db, _S_INS, [_s(0), _s(st="running"), _s(mid=m1), _s(idx="bad")])
        _fail(db, s_row, (C1,))
        _fail(db, _U, [_u("running", mo, None), _u("running", m1, h2)])
        _ok(db, _U, _u("running", m1, h1))
        _fail(db, (_U1, _U1.replace("UPDATE", "UPDATE OR REPLACE")), ("running", m1, h1, C1))
        _ok(db, _U, _u("stopped", m1, h1))
        _fail(db, _U, _u("running", m2, h2))
        _ok(db, _U, _u("running", m1, h1), _u("stopped", m1, h1, "interrupted"))
        _fail(db, _U, [_u("running", m2, h2, "interrupted"), _u("running", None, h2)])
        _fail(db, _U, [_u("running", m2, None), _u("running", m1, h2), _u("running", m2, h1)])
        _fail(db, "UPDATE iq_chain_steps SET rowid=99 WHERE chain_id=? AND idx=0", (C1,))
        _ok(db, _U, _u("running", m2, h2), _u("ready", m2, h2))
        _fail(db, _U, _u("queued", m2, h2))
        _fail(db, "DELETE FROM iq_chain_steps WHERE chain_id=?", (C1,))


def test_view_first_and_run_drafts_triggers(tmp_path):
    db_path, s1, s2, tv1, tv1b, tv2, *_ = _setup(tmp_path)
    dc = "rowid,id,session_id,owner_id,issuer_key,issuer_name,purpose,file_ids,file_marks"
    d_row = (
        f"INSERT OR REPLACE INTO iq_run_drafts({dc},label,state,rev,created_at,updated_at)"
        " VALUES (?,?,?,?,'xq','E','f','[]','{}','public','draft',1,?,?)"
    )
    d1 = (D1, s1, "public", "draft", None, None, TS, TS)
    d2 = (D2, *d1[1:])
    with install.connect(db_path) as db:
        _ok(db, _C_INS, (C1, s1, 7, DIG, "auto", tv1, "use_run", "queued", 1, TS, TS))
        _ok(db, _VF, (1, 7, s1, C1, tv1, "id:xp", "direction", "Long", TS))
        _ok(db, _DR, d1)
        cols = {r[1] for r in db.execute("PRAGMA table_info(iq_run_drafts)")}
        assert "continue_url" in cols and "resume" not in cols
        _fail(db, _VF, [_v(1, 7, s1, C1, tv1), _v(2, 8, s1), _v(2, 8, None, C1), _v(2, 7, s2, C1)])
        _fail(db, _VF, [_v(2, 7, None, None, tv2), _v(2, 7, s1, C1, tv1b), _v(0, 7, s1, C1, tv1)])
        _fail(db, _VF, [_v()[:7] + (x, TS) for x in ("\n\t", " " * 2000 + "a", "x" * 2001)])
        _fail(db, "UPDATE iq_view_first SET text='Edit' WHERE id=1")
        _fail(db, "DELETE FROM iq_view_first WHERE id=1")
        _fail(db, (_DR, _DR.replace("INSERT", "INSERT OR REPLACE")), d2)
        _fail(db, _DR.replace("INSERT", "INSERT OR REPLACE"), d1)
        _fail(db, d_row, [(0, D2, s1, 7, TS, TS), (1, D2, s1, 7, TS, TS)])
        _ok(db, "UPDATE iq_run_drafts SET label='private', rev=2 WHERE id=?", (D1,))
        for q in ("label='public', rev=3", "rowid=99, rev=3"):
            _fail(db, f"UPDATE iq_run_drafts SET {q} WHERE id=?", (D1,))
        _ok(db, _R, (DIG, D1))
        for q in ("returned_run_id='r2', rev=4", "state='draft', rev=4"):
            _fail(db, f"UPDATE iq_run_drafts SET {q} WHERE id=?", (D1,))
        _fail(db, "DELETE FROM iq_run_drafts WHERE id=?", (D1,))
        _ok(db, _DR, d2)
