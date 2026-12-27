"""Frozen EX-20D-05 and EX-20D-09, using the real spend, HTTP and backup paths."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from shutil import copy2

import pytest
from test_iq_10b_e2e_controls import wave as offline_wave

import react_frontend
from deploy_workflow.iq import (
    chains,
    chat,
    chat_backup,
    holds,
    queue,
    queue_schema,
    spend,
    store,
    view_first,
    workbench_schema,
)
from deploy_workflow.iq import typed_results as results
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runner import Runner
from react_frontend import routes_notes

__all__ = ["offline_wave"]

NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)
MONTH = "2026-12"
TOPICS = ("id:iss-a", "id:iss-b", "id:iss-c")
SEND = {"rev": 1, "text": "Check the credit outlook", "operationId": "op-k11-1"}
RECEIPT = spend.Usage("req-late-031", Decimal("0.31"), None, 10, 5, "stop")
REQUIRED_TABLES = {
    "sessions",
    "messages",
    "holds",
    "charges",
    "stops",
    "step_holds",
    "step_admin_settlements",
    "iq_chains",
    "iq_chain_steps",
    "iq_view_first",
    "typed_results",
    "result_source_edges",
    "queued_messages",
    "meta",
}


def _chat_routes(patch, deps):
    def dispatch(handler, url, routes):
        return routes_notes._iq_chat_request(handler, url, routes._replace(iq_chat=deps))

    patch.setattr(react_frontend, "_iq_chat_request", dispatch)


@pytest.fixture
def exposure(offline_wave, monkeypatch):
    wave = offline_wave
    wave.root.mkdir()
    wave.start()
    reserved = []
    monkeypatch.setattr(Runner, "start", lambda _, sid, mid: reserved.append((sid, mid)))
    accounting = spend.Spend(call=lambda _: Decimal("0.075"))
    deps = replace(wave.deps, spend=accounting, clock=lambda: NOW)
    _chat_routes(monkeypatch, deps)
    actor = wave.owner.id
    with deps.store.write() as db:
        accounting.set_settings(db, 8, 2, actor_id=actor, now=NOW)
        accounting.set_budget(
            db, actor, Decimal("1.50"), holds.DEFAULT_MODEL, actor_id=actor, now=NOW
        )
        assert accounting.hold_amount(db, holds.DEFAULT_MODEL) == Decimal("1.20")

    sid = wave.session()
    route = f"/sessions/{sid}/messages"
    reply = wave.post(route, SEND, status=202)
    mid = reply["messageId"]
    assert reserved == [(sid, mid)]
    with deps.store.write() as db:
        generation = chat.acquire_generation(db, mid)
        assert generation == 1 and chat.begin_send(db, mid, generation, 8, now=NOW)
        (requests,) = db.execute(
            "SELECT host_requests FROM messages WHERE id = ?", (mid,)
        ).fetchone()
        assert requests >= 1
        step_id, reserve, state = db.execute(
            "SELECT id, reserved_usd, state FROM step_holds WHERE message_id = ?", (mid,)
        ).fetchone()
        assert Decimal(reserve) == Decimal("1.20") and state == "dispatched"
        hold = accounting.finish(db, mid, "interrupted", forced_unknown=True, now=NOW)
        assert hold.state == "unknown" and hold.usd == Decimal("1.20")
        assert accounting.month_total(db, actor, MONTH) == Decimal("1.20")
        assert accounting.open_stops(db, actor) == ()
        rev = chat.session(db, sid).rev
        accounting.set_settings(db, 8, 1, actor_id=actor, now=NOW)
        assert accounting.hold_amount(db, holds.DEFAULT_MODEL) == Decimal("0.60")

    refusal = wave.post(route, {"rev": rev, "text": "Follow-up over budget"}, status=402)
    assert (refusal["error"], refusal["cause"]) == ("stopped", "monthly budget")
    with deps.store.write() as db:
        assert db.execute("SELECT count(*) FROM holds").fetchone()[0] == 1
        assert chat.session(db, sid).generation == generation
        settled = accounting.admin_settle_step(
            db, step_id, Decimal("0.50"), actor_id=actor, reason="Confirmed invoice", now=NOW
        )
        assert settled.state == "settled" and settled.settled_usd == Decimal("0.50")
        decision = db.execute(
            "SELECT step_hold_id, settlement_usd_exact FROM step_admin_settlements"
        ).fetchone()
        assert decision[0] == step_id and Decimal(decision[1]) == Decimal("0.50")
        assert accounting.record_usage(db, sid, RECEIPT, generation=generation, now=NOW) == "late"
        _assert_totals(db, accounting, sid, hold.id, actor)
    return wave, deps, sid, reply, generation, hold.id


def _assert_totals(db, accounting, sid, hold_id, actor):
    assert accounting.cumulative(db, hold_id) == Decimal("0.81")
    assert accounting.month_total(db, actor, MONTH) == Decimal("0.81")
    (charge,) = db.execute("SELECT * FROM charges WHERE session_id = ?", (sid,)).fetchall()
    assert charge["hold_id"] == hold_id and charge["request_id"] == "req-late-031"
    assert Decimal(charge["usd"]) == Decimal("0.31") and charge["late"] == 1
    assert charge["month"] == MONTH


def test_late_receipt_posts_exactly_once_after_unknown_exposure_is_settled(exposure):
    wave, deps, sid, _, generation, hold_id = exposure
    with deps.store.write() as db:
        for _ in range(2):
            assert (
                deps.spend.record_usage(db, sid, RECEIPT, generation=generation, now=NOW)
                == "replay"
            )
            _assert_totals(db, deps.spend, sid, hold_id, wave.owner.id)


def _add_workflow(db, sid, actor):
    plan = chains.plan_chain(
        chains.ChainSpec(
            ("covenants", "earnings-refresh"), TOPICS, "guided", Decimal("0.60"), Decimal("4.00")
        )
    )
    chain = chains.start_chain(db, session_id=sid, owner_id=actor, plan=plan, now=NOW).chain
    assert len(chain.steps) == 6
    for topic in TOPICS:
        view_first.record(
            db,
            owner_id=actor,
            session_id=sid,
            chain_id=chain.id,
            subject_key=topic,
            point="direction",
            text="Hold while coverage is stable",
            now=NOW,
        )
    key = f"run:{TOPICS[0]}:FY25"
    output = results.ResultInput(
        sid,
        "step_output",
        {"finding": "Coverage stable"},
        chain_id=chain.id,
        step_id="W-A1",
        source_pins=({"issuerKey": TOPICS[0]},),
    )
    edge = results.SourceEdge("step", "W-A1", "run", key, "initial")
    result_id = results.record_result(db, output, edges=(edge,), now=NOW)
    changed = results.propagate_source_change(
        db, source_kind="run", source_key=key, new_version="corrected", now=NOW
    )
    assert changed.advanced_results == (result_id,)
    queue.enqueue(db, sid, actor, ("Review corrected coverage", (), False, ()), now=NOW)


def _populated_rows(path):
    contents = {}
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        tables = db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        for (name,) in tables:
            identifier = '"' + name.replace('"', '""') + '"'
            rows = db.execute(f"SELECT * FROM {identifier}").fetchall()
            if rows:
                contents[name] = sorted(rows, key=repr)
    return contents


def test_ae8_isolated_restore_keeps_every_populated_table_and_both_replays(
    exposure, tmp_path, monkeypatch
):
    wave, deps, sid, reply, generation, hold_id = exposure
    src_root = wave.accounts
    live = src_root / store.FILE
    with deps.store.write() as db:
        _add_workflow(db, sid, wave.owner.id)
        spend._open_stop(db, wave.owner.id, spend.BUDGET, MONTH, NOW.isoformat())

    restore_root = tmp_path / "restore"
    restore_root.mkdir(mode=0o700)
    assert list(restore_root.iterdir()) == []
    # Retain the install-time snapshot under a separate name for this backup proof.
    install_backup = live.with_name(chat_backup.BACKUP)
    if install_backup.exists():
        install_backup.rename(tmp_path / "installation-backup.sqlite")
    with deps.store.write():
        backup = chat_backup.verified_copy(live)
    assert backup.parent == src_root and backup != live
    restored_file = restore_root / store.FILE
    copy2(backup, restored_file)
    original = _populated_rows(live)
    assert REQUIRED_TABLES <= original.keys()
    meta = dict(original["meta"])
    assert meta[workbench_schema.FAMILY.version_key] == "7"
    family = queue_schema.ACTIVE_FAMILY
    assert meta[family.version_key] == str(family.version)
    assert f"send_op:{sid}:op-k11-1" in meta
    assert any(key.startswith("source_observed:") for key in meta)
    assert any(key.startswith("source_generation:") for key in meta)
    assert _populated_rows(restored_file) == original

    restored = ChatStore(restore_root)
    _chat_routes(monkeypatch, replace(deps, store=restored))
    offline = live.with_name("source-offline.db")
    live.rename(offline)
    try:
        with restored.write() as db:
            result = deps.spend.record_usage(db, sid, RECEIPT, generation=generation, now=NOW)
            assert result == "replay"
            _assert_totals(db, deps.spend, sid, hold_id, wave.owner.id)
        assert wave.post(f"/sessions/{sid}/messages", SEND, status=202) == reply
    finally:
        offline.rename(live)
    assert _populated_rows(restored_file) == original
