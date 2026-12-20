from __future__ import annotations

import ast
from datetime import UTC, datetime
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import threading

import pytest

from deploy_workflow.iq import chains, chat, install, spend, thesis, view_first

NOW = datetime(2026, 12, 20, 14, 0, tzinfo=UTC)
_MONEY_KEYS = frozenset({"usd", "holdUsd", "limitUsd", "settledUsd", "balanceUsd", "priceUsd"})
_ROOT = Path(__file__).resolve().parents[1]


def _setup(db_path: Path | None = None, *, limit: str = "100.00") -> tuple[sqlite3.Connection, int]:
    db = sqlite3.connect(":memory:" if db_path is None else db_path, check_same_thread=False)
    install.ensure_iq_schema(db)
    db.execute(
        "INSERT INTO accounts(id, email, name, role, created_at) "
        "VALUES (1, 'a@ex.com', 'A', 'analyst', '2026-12-20T00:00:00Z'), "
        "(2, 'b@ex.com', 'B', 'analyst', '2026-12-20T00:00:00Z')"
    )
    spend.set_budget(db, Decimal(limit), now=NOW)
    db.commit()
    return db, 1


def _sp(ok_text: str = "done") -> spend.Spend:
    def _call(text: str, _pins: tuple[chat.Pin, ...]) -> tuple[str, int, int]:
        return f"{ok_text}:{text}", 10, 5

    return spend.Spend(call=_call)


def _fin(
    db: sqlite3.Connection, sp: spend.Spend, mid: int, end: str, *, cause: str | None = None
) -> chains.Chain | None:
    if end == "ready":
        chat.begin_send(db, mid, chat.acquire_generation(db, mid), 8, now=NOW)
        chat.set_state(db, mid, "streaming", now=NOW)
    chat.set_state(db, mid, end, cause=cause, now=NOW)
    sp.finish(db, mid, end, cause=cause, now=NOW)
    return chains.on_step_finished(db, mid, end, now=NOW)


def _assert_no_money(payload: dict[str, object]) -> None:
    raw = json.dumps(payload)
    assert "$" not in raw and "USD" not in raw and not any(k in raw for k in _MONEY_KEYS)


def test_hold_percent_text_vectors() -> None:
    assert chains.hold_percent_text(Decimal(48), Decimal(100)) == "48.0%"
    assert chains.hold_percent_text(Decimal(32), Decimal(150)) == "21.4%"
    assert chains.hold_percent_text(Decimal("17.208"), Decimal(100)) == "17.3%"
    assert chains.hold_percent_text(Decimal("229.44"), Decimal(500)) == "45.9%"
    assert chains.hold_percent_text(Decimal(112), Decimal(100)) == "112.0%"
    assert chains.hold_percent_text(Decimal(10), None) is None
    assert chains.hold_percent_text(Decimal(10), Decimal(0)) is None
    with pytest.raises(ValueError):
        chains.hold_percent_text(Decimal(-1), Decimal(100))


def test_plan_chain_expansion_validation_and_redaction() -> None:
    spec = chains.ChainSpec(
        ("earnings-quality", "doubt-check"),
        ("example-p", "example-q"),
        "auto",
        Decimal(16),
        Decimal(100),
    )
    plan = chains.plan_chain(spec)
    assert len(plan.plan_key) == 64
    assert [s.topic_key for s in plan.steps] == ["example-p", "example-q", "*"]
    assert plan.steps[2].depends_on == (0, 1) and plan.hold_percent == "48.0%" and plan.fits_budget
    _assert_no_money(chains.plan_to_dict(plan))
    bad = chains.ChainSpec(("screen-coverage",), ("example-p",), "auto", Decimal(16), Decimal(100))
    with pytest.raises(ValueError):
        chains.plan_chain(bad)


def test_start_chain_guards_and_concurrent_dedupe(tmp_path: Path) -> None:
    db_path = tmp_path / "race.sqlite"
    db, oid = _setup(db_path)
    sid = chat.new_session(db, oid, issuer_key="example-p", now=NOW).id
    tv = thesis.add_version(
        db, thesis.create_idea(db, oid, "Example P", "v1", now=NOW).id, oid, "v2", now=NOW
    )
    bad_tv = thesis.add_version(
        db, thesis.create_idea(db, 2, "Example Z", "o", now=NOW).id, 2, "o", now=NOW
    )
    spec = chains.ChainSpec(
        ("earnings-quality",), ("example-p",), "auto", Decimal(16), Decimal(100), tv.id
    )
    plan = chains.plan_chain(spec)
    with pytest.raises(LookupError, match="Not found"):
        chains.start_chain(db, session_id=sid, owner_id=2, plan=plan, now=NOW)
    for bad_id in (99999, bad_tv.id):
        bp = plan._replace(thesis_version_id=bad_id)
        with pytest.raises(LookupError, match="Not found"):
            chains.start_chain(db, session_id=sid, owner_id=oid, plan=bp, now=NOW)
    for r in range(10):
        rp = plan._replace(plan_key=f"{r:064x}")
        c1 = sqlite3.connect(db_path, timeout=30.0, isolation_level=None)
        c2 = sqlite3.connect(db_path, timeout=30.0, isolation_level=None)
        bar = threading.Barrier(2)
        out: list[tuple[str, bool]] = []

        def _hit(
            conn: sqlite3.Connection,
            b: threading.Barrier = bar,
            p: chains.PlannedChain = rp,
            dst: list[tuple[str, bool]] = out,
        ) -> None:
            b.wait(timeout=5)
            res = chains.start_chain(conn, session_id=sid, owner_id=oid, plan=p, now=NOW)
            dst.append((res.chain.id, res.created))

        t = threading.Thread(target=_hit, args=(c2,))
        t.start()
        _hit(c1)
        t.join(timeout=10)
        c1.close()
        c2.close()
        assert len(out) == 2 and out[0][0] == out[1][0]
        assert sorted(x[1] for x in out) == [False, True]


def test_modes_view_first_and_interrupted_recovery() -> None:
    db, oid = _setup(limit="36.00")
    sp, adv, req = _sp(), chains.advance_next_step, chains.AdvanceRequest
    sid = chat.new_session(db, oid, issuer_key="example-p", now=NOW).id
    spec = chains.ChainSpec(
        ("earnings-quality", "covenants"), ("example-p",), "grill", Decimal(16), Decimal("36.00")
    )
    ch = chains.start_chain(
        db, session_id=sid, owner_id=oid, plan=chains.plan_chain(spec), now=NOW
    ).chain
    pause = adv(db, sp, req(ch.id, oid, ch.rev), now=NOW)
    assert pause.status == "needs_you" and pause.missing_points == ("direction",)
    assert pause.hold_id is None
    _assert_no_money(chains.advance_to_dict(pause))
    view_first.record(
        db, owner_id=oid, point_key="direction", value_text="W", chain_id=ch.id, now=NOW
    )
    need_c = adv(db, sp, req(ch.id, oid, pause.chain.rev), now=NOW)
    assert need_c.status == "needs_you" and need_c.hold_id is None
    run0 = adv(db, sp, req(ch.id, oid, need_c.chain.rev, confirm_step_idx=0), now=NOW)
    assert run0.status == "running" and run0.hold_id is not None and run0.message_id is not None
    chat.begin_send(db, run0.message_id, chat.acquire_generation(db, run0.message_id), 8, now=NOW)
    chat.recover(db, now=NOW)
    sp.finish(db, run0.message_id, "interrupted", forced_unknown=True, now=NOW)
    rec = chains.recover_interrupted(db, (run0.message_id,), now=NOW)
    assert rec[0].state == "stopped" and rec[0].steps[0].cause == "interrupted"
    assert rec[0].steps[1].state == "queued"
    restarted = adv(db, sp, req(ch.id, oid, rec[0].rev, confirm_step_idx=0), now=NOW)
    assert restarted.status == "running" and restarted.message_id != run0.message_id
    assert restarted.chain.steps[0].cause is None and restarted.message_id is not None
    done0 = _fin(db, sp, restarted.message_id, "ready")
    assert done0 is not None
    refused = adv(db, sp, req(ch.id, oid, done0.rev, confirm_step_idx=1), now=NOW)
    assert refused.status == "refused" and refused.cause == "monthly budget"
    _assert_no_money(chains.advance_to_dict(refused))


def test_blocking_guided_pause_and_thesis_drift() -> None:
    db, oid = _setup()
    sp, adv, req = _sp(), chains.advance_next_step, chains.AdvanceRequest
    sid = chat.new_session(db, oid, issuer_key="example-p", now=NOW).id
    idea = thesis.create_idea(db, oid, "Example P", "v1", now=NOW)
    tv1 = thesis.add_version(db, idea.id, oid, "v1 text", now=NOW)
    thesis.add_version(db, idea.id, oid, "v2 text", now=NOW)
    view_first.record(
        db, owner_id=oid, point_key="direction", value_text="T", thesis_version_id=tv1.id, now=NOW
    )
    spec = chains.ChainSpec(
        ("earnings-quality", "doubt-check"),
        ("example-p", "example-q"),
        "guided",
        Decimal(16),
        Decimal(100),
        tv1.id,
    )
    plan = chains.plan_chain(spec)
    ch = chains.start_chain(db, session_id=sid, owner_id=oid, plan=plan, now=NOW).chain
    drift = chains.thesis_status(db, ch)
    assert drift == chains.ThesisDrift(1, 2, True, "written against version 1")
    _assert_no_money(chains.chain_to_dict(ch, drift=drift))
    r0 = adv(db, sp, req(ch.id, oid, ch.rev), now=NOW)
    assert r0.message_id is not None
    c1 = _fin(db, sp, r0.message_id, "failed", cause="not sent")
    assert c1 is not None and c1.steps[2].state == "blocked" and c1.state == "needs_you"
    r1 = adv(db, sp, req(ch.id, oid, c1.rev), now=NOW)
    assert r1.step is not None and r1.step.idx == 1 and r1.message_id is not None
    c2 = _fin(db, sp, r1.message_id, "ready")
    assert c2 is not None and c2.state == "failed"
    assert chains.start_chain(db, session_id=sid, owner_id=oid, plan=plan, now=NOW).created


def test_chains_ast_hygiene() -> None:
    src = (_ROOT / "src" / "deploy_workflow" / "iq" / "chains.py").read_text()
    tree = ast.parse(src)
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.update(node.module.split("."))
        assert not isinstance(node, ast.Assert)
    bad = {"urllib", "http", "httpx", "requests", "aiohttp", "socket", "run_start", "scheduler"}
    assert not (mods & bad)
