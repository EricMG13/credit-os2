"""Causal regression tests for IQ CR4-02, CR4-03, CR4-04, and CR4-05 hardening."""

from __future__ import annotations

import logging
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.iq import (
    chains,
    chat,
    claims,
    files,
    holds,
    install,
    private_warning,
    spend,
    store,
    theme_claims,
    theme_evidence,
    thesis,
    view_first,
    workflows_schema,
)
from deploy_workflow.iq.chat_store import ChatStore

NOW = datetime(2026, 12, 20, 14, 0, tzinfo=UTC)
MOD = holds.DEFAULT_MODEL
ACCEPTED = theme_evidence.ThemeClaim(
    claims.Accepted("c-m", "Covenant headroom stated", 7),
    "id:q",
    "interest cover",
    None,
    None,
)


@contextmanager
def _write(path: Path) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        yield db


def _setup_chat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, limit: str = "20.00"
) -> tuple[ChatStore, spend.Spend, int, str]:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.mkdir(mode=0o700, exist_ok=True)
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    cs = ChatStore(tmp_path)
    sp = spend.Spend(call=lambda _m: Decimal(1))
    for fam in (thesis.FAMILY, workflows_schema.FAMILY):
        install.ensure(tmp_path, fam)
    with cs.write() as db:
        sp.set_budget(db, 1, Decimal(limit), MOD, actor_id=1, now=NOW)
        sid = chat.new_session(db, 1, MOD, context_bytes=0, now=NOW).id
    return cs, sp, 1, sid


def _attach_private(cs: ChatStore, fd: Path, sid: str, name: str, data: bytes) -> None:
    with cs.read() as db:
        rev = chat.session(db, sid).rev
    files.attach(
        cs,
        fd,
        sid,
        rev=rev,
        name=name,
        data=data,
        mark="private",
        replaces=None,
        accept_private=True,
        now=NOW,
    )


def test_cr4_02_csv_and_tsv_extract_each_cell_independently(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    cs, fd = ChatStore(tmp_path), tmp_path / "files"
    fd.mkdir(mode=0o700, exist_ok=True)
    with cs.write() as db:
        sid = chat.new_session(db, 1, MOD, context_bytes=0, label="private", now=NOW).id
    _attach_private(
        cs,
        fd,
        sid,
        "metrics.csv",
        b'EBITDA,42.75,53.25\nDebt,125,350\nQuoted,"1,250.50",350\n',
    )
    _attach_private(cs, fd, sid, "margins.tsv", b"Margin\t18.5\t22.0\nCapex\t410\t520\n")
    _attach_private(
        cs,
        fd,
        sid,
        "rfc4180-multiline.tsv",
        b'a\t"12.5\n34.5"\t56.5\nb\t"78.5\t90.5"\t44.5\n',
    )

    _attach_private(
        cs,
        fd,
        sid,
        "bom-spaced.csv",
        b'\xef\xbb\xbf"3,450.75",610\nDebt, "4,800.25", 720\n',
    )

    wr, scan = private_warning.WarningResult, private_warning.scan
    with cs.read() as db:
        assert scan(db, fd, 1, "EBITDA 42.75 and 53.25") == wr(2, False)
        assert scan(db, fd, 1, "Debt 125 and 350") == wr(2, False)
        assert scan(db, fd, 1, "Quoted 1250.5") == wr(1, False)
        assert scan(db, fd, 1, "Merged 125350") == wr(0, False)
        assert scan(db, fd, 1, "Margin 18.5 and Capex 410 and 520") == wr(3, False)
        assert scan(db, fd, 1, "RFC 12.5 34.5 56.5 and 78.5 90.5 44.5") == wr(6, False)
        assert scan(db, fd, 1, "BOM 3450.75 610 and 4800.25 720") == wr(4, False)

    huge = b"secret-tag," + b"a" * 140_000 + b",91.25\n"
    _attach_private(cs, fd, sid, "secret-wide.csv", huge)
    caplog.set_level(logging.WARNING, logger=private_warning.__name__)
    with cs.read() as db:
        assert scan(db, fd, 1, "91.25") == wr(1, False)
    assert "secret-wide.csv" not in caplog.text and "secret-tag" not in caplog.text

    _attach_private(cs, fd, sid, "bad-quote.csv", b'Valid,88.5\nEBITDA,"99.5,100\n')
    _attach_private(cs, fd, sid, "bad-tsv.tsv", b'"24 pipe\t987654\nnext\t123456\n')
    with cs.read() as db:
        assert scan(db, fd, 1, "88.5") == wr(1, True)
        assert scan(db, fd, 1, "987654 and 123456") == wr(2, True)

    _attach_private(cs, fd, sid, "older.txt", b"Legacy 4321.5\n")
    for idx in range(10):
        _attach_private(cs, fd, sid, f"bad-{idx}.csv", b'Row,"unclosed\n')
    with cs.read() as db:
        assert scan(db, fd, 1, "4321.5") == wr(1, True)

    with cs.write() as db:
        sid2 = chat.new_session(db, 2, MOD, context_bytes=0, label="private", now=NOW).id
        sid3 = chat.new_session(db, 3, MOD, context_bytes=0, label="private", now=NOW).id
    _attach_private(cs, fd, sid2, "mid-quote.csv", b'Note,EBITDA "$1,250.50m",next\n')
    _attach_private(cs, fd, sid3, "older-docx.txt", b"Dormant 6543.21\n")
    for idx in range(10):
        _attach_private(cs, fd, sid3, f"corrupt-{idx}.docx", b"not-a-zip")
    with cs.read() as db:
        assert scan(db, fd, 2, "1250.5") == wr(0, True)
        assert scan(db, fd, 3, "6543.21") == wr(0, True)


def test_cr4_03_empty_claim_set_blocks_second_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    db_path = tmp_path / store.FILE

    with _write(db_path) as db:
        theme_claims.save(db, 1, ())
    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as ro:
        assert theme_claims.read(ro, 1) == ()
        assert theme_claims.read_drawn(ro, 1) is None

    for second_rows in ((ACCEPTED,), ()):
        with _write(db_path) as db, pytest.raises(ValueError):
            theme_claims.save(db, 1, second_rows)

    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as ro:
        assert theme_claims.read(ro, 1) == ()
        assert theme_claims.read_drawn(ro, 1) is None

    with closing(sqlite3.connect(db_path)) as db:
        db.execute("BEGIN IMMEDIATE")
        theme_claims.save(db, 2, ())
        db.rollback()
    with _write(db_path) as db:
        theme_claims.save(db, 2, (ACCEPTED,))

    with closing(sqlite3.connect(":memory:")) as mem:
        mem.execute(
            "CREATE TABLE theme_claims (version_id INT, position INT, claim_id TEXT, kind TEXT,"
            " body TEXT, issuer_key TEXT, metric TEXT, period_kind TEXT, period_end TEXT)"
        )
        mem.execute("BEGIN IMMEDIATE")
        theme_claims.save(mem, 42, ())
        with pytest.raises(ValueError):
            theme_claims.save(mem, 42, (ACCEPTED,))


def test_cr4_03_temp_table_shadow_and_r49_non_empty_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    db_path = tmp_path / store.FILE

    with _write(db_path) as db:
        theme_claims.save(db, 1, ())
    with _write(db_path) as db:
        db.execute("CREATE TEMP TABLE theme_claim_sets (version_id INTEGER PRIMARY KEY)")
        with pytest.raises(ValueError):
            theme_claims.save(db, 1, (ACCEPTED,))

    with _write(db_path) as db:
        theme_claims.save(db, 3, (ACCEPTED,))
        db.execute("DELETE FROM theme_claims WHERE version_id = 3")
        theme_claims.save(db, 3, (ACCEPTED,))
        assert theme_claims.read(db, 3) == (ACCEPTED,)

    with _write(db_path) as db:
        theme_claims.save(db, 4, (ACCEPTED,))
        with pytest.raises(ValueError):
            theme_claims.save(db, 4, ())


def test_cr4_04_thesis_version_snapshots_topics_across_reassignment() -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        with db:
            thesis.create_tables(db)
            db.execute("BEGIN IMMEDIATE")
            a = thesis.create_idea(db, owner_id=7, title="Idea A", topic_ids=(1, 4), now=NOW)
            b = thesis.create_idea(db, owner_id=7, title="Idea B", topic_ids=(2,), now=NOW)
            a2, va1 = thesis.add_version(
                db, a.id, rev=1, actor_id=7, text="Thesis A1", issuers=("id:xp",), now=NOW
            )
            b2, vb1 = thesis.add_version(
                db, b.id, rev=1, actor_id=7, text="Thesis B1", issuers=("id:xp",), now=NOW
            )
            a3 = thesis.set_topics(db, a.id, rev=a2.rev, actor_id=7, topic_ids=(3,), now=NOW)
            thesis.set_topics(db, b.id, rev=b2.rev, actor_id=7, topic_ids=(3,), now=NOW)
            _, va2 = thesis.add_version(
                db, a.id, rev=a3.rev, actor_id=7, text="Thesis A2", issuers=("id:xp",), now=NOW
            )
            db.execute(
                "INSERT INTO thesis_versions (idea_id, n, text, issuers, created_at)"
                " VALUES (?, 2, 'Legacy', '[\"id:xp\"]', ?)",
                (b.id, a3.updated_at),
            )
            legacy_id = db.execute(
                "SELECT id FROM thesis_versions WHERE idea_id = ? AND n = 2", (b.id,)
            ).fetchone()[0]

        assert thesis.idea(db, a.id).topic_ids == (3,)
        assert thesis.idea(db, b.id).topic_ids == (3,)
        assert thesis.version_topics(db, va1.id) == (1, 4)
        assert thesis.version_topics(db, vb1.id) == (2,)
        assert thesis.version_topics(db, va2.id) == (3,)
        assert thesis.version_topics(db, legacy_id) == ()
        for bad in (0, -1, True, False, 99999):
            with pytest.raises(LookupError):
                thesis.version_topics(db, bad)


def _record_direction(db: sqlite3.Connection, ch: chains.Chain) -> None:
    view_first.record(
        db,
        point="direction",
        text="T",
        owner_id=ch.owner_id,
        session_id=ch.session_id,
        chain_id=ch.id,
        thesis_version_id=None,
        now=NOW,
    )


def test_cr4_05_refused_retry_updates_cause_and_preserves_interrupted_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, sp, oid, sid = _setup_chat(tmp_path / "refuse", monkeypatch, limit="20.00")
    spec = chains.ChainSpec(
        ("earnings-quality",), ("example-p",), "auto", Decimal(16), Decimal(100)
    )
    with cs.write() as db:
        ch = chains.start_chain(
            db, session_id=sid, owner_id=oid, plan=chains.plan_chain(spec), now=NOW
        ).chain
        _record_direction(db, ch)
        req1 = chains.AdvanceRequest(ch.id, oid, ch.rev, seat_tokens=1)
        r1 = chains.advance_next_step(db, sp, req1, now=NOW)
        assert (r1.status, r1.cause) == ("refused", spend.TOO_LONG)
        assert (r1.chain.steps[0].state, r1.chain.steps[0].cause) == ("stopped", spend.TOO_LONG)

        sp.set_settings(db, 8, 3, actor_id=oid, now=NOW)
        r2 = chains.advance_next_step(
            db, sp, chains.AdvanceRequest(ch.id, oid, r1.chain.rev), now=NOW
        )
        assert (r2.status, r2.cause) == ("refused", spend.BUDGET)
        assert (r2.chain.steps[0].state, r2.chain.steps[0].cause) == ("stopped", spend.BUDGET)
        assert chains._load_chain(db, ch.id).steps[0].cause == spend.BUDGET

        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "UPDATE iq_chain_steps SET state='stopped', cause='interrupted'"
                " WHERE chain_id=? AND idx=0",
                (ch.id,),
            )

    cs2, sp2, oid2, sid2 = _setup_chat(tmp_path / "interrupt", monkeypatch, limit="40.00")
    with cs2.write() as db:
        ch2 = chains.start_chain(
            db, session_id=sid2, owner_id=oid2, plan=chains.plan_chain(spec), now=NOW
        ).chain
        _record_direction(db, ch2)
        run1 = chains.advance_next_step(
            db, sp2, chains.AdvanceRequest(ch2.id, oid2, ch2.rev), now=NOW
        )
        assert run1.status == "running" and run1.message_id is not None
        gen = chat.acquire_generation(db, run1.message_id)
        assert gen is not None
        chat.begin_send(db, run1.message_id, gen, 8, now=NOW)
        chat.set_state(db, run1.message_id, "streaming", now=NOW)
        sp2.finish(db, run1.message_id, "interrupted", now=NOW)
        stopped = chains.on_step_finished(db, run1.message_id, "interrupted", now=NOW)
        assert stopped is not None and stopped.steps[0].cause == "interrupted"

        req_retry = chains.AdvanceRequest(ch2.id, oid2, stopped.rev, seat_tokens=1)
        ref = chains.advance_next_step(db, sp2, req_retry, now=NOW)
        assert (ref.status, ref.cause) == ("refused", spend.TOO_LONG)
        assert ref.chain.steps[0].cause == "interrupted"
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "UPDATE iq_chain_steps SET state='stopped', cause=? WHERE chain_id=? AND idx=0",
                (spend.BUDGET, ch2.id),
            )
        resumed = chains.advance_next_step(
            db, sp2, chains.AdvanceRequest(ch2.id, oid2, ref.chain.rev), now=NOW
        )
        assert resumed.status == "running" and resumed.message_id not in (None, run1.message_id)


def _seed_v1_families(folder: Path) -> tuple[Path, str]:
    folder.mkdir(mode=0o700, exist_ok=True)
    folder.chmod(0o700)
    store.Store(folder)
    ChatStore(folder)
    t_mig, w_mig = thesis.FAMILY.migrations[0], workflows_schema.FAMILY.migrations[0]
    assert t_mig.from_sha256 == "ff40b5f50efb910298c753812ad00b2c50c32942966714f588aeb73729189702"
    assert w_mig.from_sha256 == "c9bff882d6af532678cadb145ed0eccd4496ad012956e772cc1e327c97fde94e"
    db_path = folder / store.FILE
    with install.connect(db_path) as db, db:
        for fam, mig in ((thesis.FAMILY, t_mig), (workflows_schema.FAMILY, w_mig)):
            for stmt in mig.from_ddl:
                db.execute(stmt)
            db.executemany(
                "INSERT INTO meta (key, value) VALUES (?, ?)",
                ((fam.version_key, "1"), (fam.hash_key, mig.from_sha256)),
            )
    return db_path, NOW.isoformat()


def test_wb1_real_v1_to_v2_migrations_and_refusals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    live_dir = tmp_path / "upgrade"
    db_path, ts = _seed_v1_families(live_dir)
    cid = "1" * 32
    with install.connect(db_path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        sid = chat.new_session(db, 1, MOD, context_bytes=0, now=NOW).id
        idea = thesis.create_idea(db, owner_id=1, title="V1 Idea", topic_ids=(2, 5), now=NOW)
        v1_id = db.execute(
            "INSERT INTO thesis_versions (idea_id, n, text, issuers, created_at)"
            " VALUES (?, 1, 'V1 body', '[\"id:xp\"]', ?) RETURNING id",
            (idea.id, ts),
        ).fetchone()[0]
        db.execute(
            "INSERT INTO iq_chains VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (cid, sid, 1, "a" * 64, "auto", v1_id, "use_run", "queued", 1, ts, ts),
        )
        db.execute(
            "INSERT INTO iq_chain_steps VALUES (?,0,'earnings-quality',NULL,'[]','[]',"
            "'queued',NULL,NULL,NULL)",
            (cid,),
        )
        db.execute(
            "UPDATE iq_chain_steps SET state='stopped', cause='budget' WHERE chain_id=? AND idx=0",
            (cid,),
        )
        db.execute(
            "INSERT INTO iq_view_first VALUES (1,1,?,?,?,'id:xp','direction','Long',?)",
            (sid, cid, v1_id, ts),
        )

    for fam in (thesis.FAMILY, workflows_schema.FAMILY):
        install.ensure(live_dir, fam)
        assert (live_dir / fam.backup).is_file()
        install.ensure(live_dir, fam)

    with install.connect(db_path) as db, db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        db.execute("BEGIN IMMEDIATE")
        assert thesis.idea(db, idea.id).title == "V1 Idea"
        assert [v.id for v in thesis.versions(db, idea.id)] == [v1_id]
        assert thesis.version_topics(db, v1_id) == ()
        _, v2 = thesis.add_version(
            db, idea.id, rev=1, actor_id=1, text="V2 body", issuers=("id:xp",), now=NOW
        )
        assert thesis.version_topics(db, v2.id) == (2, 5)
        db.execute(
            "UPDATE iq_chain_steps SET state='stopped', cause='too_long'"
            " WHERE chain_id=? AND idx=0",
            (cid,),
        )
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "UPDATE iq_chain_steps SET state='stopped', cause='interrupted'"
                " WHERE chain_id=? AND idx=0",
                (cid,),
            )

    tamper_dir = tmp_path / "tampered"
    tamper_db, _ = _seed_v1_families(tamper_dir)
    with install.connect(tamper_db) as db, db:
        db.execute("UPDATE meta SET value = 'deadbeef' WHERE key = ?", (thesis.FAMILY.hash_key,))
    with pytest.raises(store.StoreRefused) as refused:
        install.ensure(tamper_dir, thesis.FAMILY)
    assert refused.value.reason == "not_this_build"

    with install.connect(tamper_db) as db, db:
        db.execute("UPDATE meta SET value = '99' WHERE key = ?", (thesis.FAMILY.version_key,))
    with pytest.raises(store.StoreRefused) as unk:
        install.ensure(tamper_dir, thesis.FAMILY)
    assert unk.value.reason == "unknown_version"
