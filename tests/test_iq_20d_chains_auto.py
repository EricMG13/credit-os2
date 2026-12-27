"""EX-20D-06 and EX-20D-07 through the HTTP handler and the offline IQ runner."""

import asyncio
import json
import sqlite3
from datetime import datetime
from decimal import ROUND_UP, Decimal
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_iq_10b_e2e_controls import complete, until
from test_iq_20a_readiness import _update_run

from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chains, chat, files, queue, runner, typed_results
from proof import iq_seed
from react_frontend import iq_admission, iq_chat, iq_chat_v2

pytest_plugins = ["test_iq_10b_e2e_controls"]
ISSUERS = ("id:iss-a", "id:iss-b", "id:iss-c")
SKILLS = ("earnings-quality", "liquidity")
FOCUS = "Focus on covenant headroom"
DECISION = {"direction": "Review the downside."}


@pytest.fixture
def case(wave, monkeypatch):
    runs = tuple(iq_seed._Run(f"{s}1", f"ISS-{s}", f"ISS-{s}") for s in "ABC")
    monkeypatch.setitem(iq_seed._SCENARIOS, "20d", runs)
    wave.start("20d")
    return wave, wave.session()


def _start(wave, sid, mode, topics=ISSUERS, skills=SKILLS):
    path = f"/sessions/{sid}"
    receipts = {
        topic: wave.post(f"{path}/evidence-check", {"issuerKey": topic})["readinessReceiptId"]
        for topic in topics
    }
    body = {"skills": skills, "topics": topics, "mode": mode, "readinessReceiptIds": receipts}
    return wave.post(f"{path}/chains", body, status=201)


def _chain(wave, sid, chain):
    rows = wave.call("GET", f"/iq/sessions/{sid}/chains")["chains"]
    return next(row for row in rows if row["id"] == chain["id"])


def _advance(wave, sid, chain, status=200, **body):
    return wave.post(
        f"/sessions/{sid}/chains/{chain['id']}/continue",
        {"rev": chain["rev"], **body},
        status=status,
    )


def _view(wave, sid, chain, topic=None):
    body = {"chainId": chain["id"], "point": "direction", "text": DECISION["direction"]}
    if topic is not None:
        body["subjectKey"] = topic
    wave.post(f"/sessions/{sid}/view-first", body, status=201)


def _counts(wave):
    [(messages, holds)] = wave.rows(
        "SELECT (SELECT count(*) FROM messages), (SELECT count(*) FROM holds)"
    )
    return messages, holds


def _finish(wave, mid, end="complete"):
    # Settle via the production spend and chain hooks with the outbound runner held.
    d = wave.deps
    with d.store.write() as db:
        now = d.clock()
        assert chat.begin_send(db, mid, chat.acquire_generation(db, mid), 8, now=now)
        chat.append_text(db, mid, "4.35x coverage.", now=now)
        d.spend.finish(db, mid, end, now=now)
        return chains.on_step_finished(db, mid, end, now=now)


@pytest.mark.parametrize("mode", ["guided", "grill"])
def test_six_steps_need_each_name_and_explicit_grill_confirmation(case, mode):
    wave, sid = case
    chain = _start(wave, sid, mode)
    assert len(chain["steps"]) == 6
    for idx, topic in enumerate((*ISSUERS, *ISSUERS)):
        if idx < 3:
            _view(wave, sid, chain)  # A subject-less entry cannot satisfy any name.
            refused = _advance(wave, sid, chain, 409)
            assert (refused["error"], refused["topicKey"], refused["topicLabel"]) == (
                "view_first_required",
                topic,
                f"ISS-{'ABC'[idx]}",
            )
            chain = refused["chain"]
            _view(wave, sid, chain, topic)
        sent = _advance(wave, sid, chain)
        if mode == "grill":
            assert (sent["status"], sent["cause"]) == ("needs_you", "confirm")
            sent = _advance(wave, sid, sent["chain"], confirmStepIdx=idx)
        assert (sent["status"], sent["stepIdx"]) == ("running", idx)

        def ready(chain=chain, idx=idx):
            row = _chain(wave, sid, chain)
            return row if row["steps"][idx]["state"] == "ready" else None

        chain = until(ready)
        if mode == "guided" and idx < 5:
            assert chain["state"] == "needs_you"
    assert chain["state"] == "ready"
    assert _counts(wave) == (12, 6)


@pytest.mark.parametrize("missing", [False, True])
def test_one_auto_continue_carries_prompt_through_runner(case, missing):
    wave, sid = case
    ch = _start(wave, sid, "auto")
    for topic in ISSUERS[:1] if missing else ISSUERS:
        _view(wave, sid, ch, topic)
    sent = _advance(wave, sid, ch, stepPrompt=FOCUS)
    assert sent["stepIdx"] == 0
    end = "needs_you" if missing else "ready"
    chain = until(lambda: row if (row := _chain(wave, sid, ch))["state"] == end else None)
    ready = 1 if missing else 6
    assert [s["state"] for s in chain["steps"][:ready]] == ["ready"] * ready
    assert len(wave.arrivals) == ready and all(FOCUS in prompt for prompt in wave.arrivals)
    assert _counts(wave) == (2 * ready, ready)
    if missing:
        assert chain["steps"][1]["topicKey"] == ISSUERS[1]
        assert chain["steps"][1]["state"] == "needs_you"


@pytest.mark.parametrize("halt", ["stop", "drift", "cap", "private"])
def test_auto_halts_before_reserving_another_step(case, monkeypatch, halt):
    wave, sid = case
    d = wave.deps
    ch = _start(wave, sid, "auto")
    for topic in ISSUERS:
        _view(wave, sid, ch, topic)
    monkeypatch.setattr(d.runner, "start", Mock())
    prompt = "Check 42.75 coverage."
    mid = _advance(wave, sid, ch, stepPrompt=prompt)["messageId"]
    _finish(wave, mid)
    if halt == "drift":
        _update_run(SimpleNamespace(layout=Layout(wave.root)), "A1", "a" * 64, terms_version="new")
    if halt == "private":
        files.attach(
            d.store,
            wave.accounts,
            wave.session(),
            rev=1,
            name="private.txt",
            data=b"42.75",
            mark="private",
            replaces=None,
            accept_private=True,
            now=d.clock(),
        )
    with d.store.write() as db:
        if halt == "stop":
            queue.set_paused(db, sid, "stopped", now=d.clock())
        if halt == "cap":
            model = chat.session(db, sid).model
            one_hold = d.spend.hold_amount(db, model).quantize(Decimal("0.01"), rounding=ROUND_UP)
            d.spend.set_budget(
                db,
                wave.owner.id,
                one_hold,
                model,
                actor_id=wave.owner.id,
                now=d.clock(),
            )
    assert asyncio.run(d.runner.on_auto_advance(sid, mid)) is None
    assert _counts(wave) == (4 if halt == "cap" else 2, 1)
    assert _chain(wave, sid, ch)["steps"][1]["messageId"] is None
    if halt == "drift":
        assert wave.rows("SELECT review_state, requires_fresh_decision FROM typed_results") == [
            ("needs_review", 1)
        ]
    if halt == "cap":
        assert _chain(wave, sid, ch)["state"] == "stopped"
        assert not wave.rows("SELECT 1 FROM meta WHERE key=?", f"chain_step_prompt:{ch['id']}")


@pytest.mark.parametrize("premarked", [False, True])
def test_completion_is_bound_and_consumed_once(case, monkeypatch, premarked):
    wave, sid = case
    d = wave.deps
    left = _start(wave, sid, "auto")
    right = _start(wave, sid, "auto", ISSUERS[1:2])
    ordinary = wave.send(sid, "Ordinary question")["messageId"]
    assert complete(wave, sid) == ordinary
    assert asyncio.run(d.runner.on_auto_advance(sid, ordinary)) is None
    assert _counts(wave) == (2, 1)
    monkeypatch.setattr(d.runner, "start", Mock())
    for topic in ISSUERS:
        _view(wave, sid, left, topic)
    first = _advance(wave, sid, left, viewFirst=DECISION)["messageId"]
    _finish(wave, first)
    queued = wave.send(sid, "Follow after the chain", queued=True)["item"]
    assert iq_admission.drain_from_request(d, sid) is None
    assert wave.rows("SELECT state FROM queued_messages WHERE id=?", queued["id"]) == [("queued",)]
    other = _advance(wave, sid, right, viewFirst=DECISION)["messageId"]
    _finish(wave, other)
    key = f"auto_adv_consumed:{left['id']}:{first}"
    if premarked:
        with d.store.write() as db:
            db.execute("INSERT INTO meta VALUES (?, 'previously consumed')", (key,))
        assert asyncio.run(d.runner.on_auto_advance(sid, first)) is None
        assert wave.rows("SELECT value FROM meta WHERE key=?", key) == [("previously consumed",)]
        assert _counts(wave) == (6, 3)
        return
    seat, barrier = iq_chat._check_seat, Barrier(2)

    def simultaneous(*args):
        barrier.wait(timeout=5)
        return seat(*args)

    monkeypatch.setattr(iq_chat, "_check_seat", simultaneous)

    async def duplicate():
        return await asyncio.gather(*(d.runner.on_auto_advance(sid, first) for _ in range(2)))

    a, b = asyncio.run(duplicate())
    assert (a is None) != (b is None)
    assert _counts(wave) == (8, 4)
    assert _chain(wave, sid, right)["steps"][1]["state"] == "queued"
    (marker,) = wave.rows("SELECT value FROM meta WHERE key=?", key)
    assert datetime.fromisoformat(marker[0]).tzinfo is not None
    assert _finish(wave, a or b).state == "queued"
    monkeypatch.setattr(iq_chat, "_check_seat", seat)
    assert asyncio.run(d.runner.on_auto_advance(sid, first)) is None
    assert _counts(wave) == (8, 4)
    assert _chain(wave, sid, left)["steps"][2]["state"] == "queued"


def test_delayed_auto_callback_cannot_restart_after_later_stop(case, monkeypatch):
    wave, sid = case
    d = wave.deps
    ch = _start(wave, sid, "auto")
    for topic in ISSUERS:
        _view(wave, sid, ch, topic)
    monkeypatch.setattr(d.runner, "start", Mock())
    first = _advance(wave, sid, ch)["messageId"]
    _finish(wave, first)
    later = _advance(wave, sid, _chain(wave, sid, ch))
    assert later["stepIdx"] == 1
    assert wave.post(f"/sessions/{sid}/stop", {"messageId": later["messageId"]})["stopped"]
    assert d.runner._last_act(later["messageId"], sid, runner._End("stopped")) == "stopped"
    stopped = _chain(wave, sid, ch)
    assert stopped["state"] == "queued" and stopped["steps"][1]["state"] == "failed"
    assert wave.call("GET", f"/iq/sessions/{sid}/queue")["paused"] is False
    assert asyncio.run(d.runner.on_auto_advance(sid, first)) is None
    assert _counts(wave) == (4, 2)


def test_recovery_reconciles_orphaned_auto_completion(case, monkeypatch):
    wave, sid = case
    d = wave.deps
    ch = _start(wave, sid, "auto")
    monkeypatch.setattr(d.runner, "start", Mock())
    first = _advance(wave, sid, ch, viewFirst=DECISION)["messageId"]
    _finish(wave, first)
    key = f"auto_adv_consumed:{ch['id']}:{first}"
    assert not wave.rows("SELECT value FROM meta WHERE key=?", key)
    d.runner.start.reset_mock()
    d.runner.recover()
    d.runner.start.assert_not_called()
    assert _counts(wave) == (2, 1)
    with d.store.write() as db:
        queue.set_paused(db, sid, "stopped", now=d.clock())
    queued = wave.send(sid, "Q1 after restart", queued=True)["item"]
    resumed = wave.post(f"/sessions/{sid}/queue/resume", {})
    assert resumed["dispatchedMessageId"] is not None
    assert wave.rows("SELECT state FROM queued_messages WHERE id=?", queued["id"]) == [
        ("dispatched",)
    ]
    assert wave.rows("SELECT count(*) FROM meta WHERE key=?", key) == [(1,)]
    assert _counts(wave) == (4, 2)


def test_busy_auto_continue_keeps_in_flight_prompt(case, monkeypatch):
    wave, sid = case
    d = wave.deps
    ch = _start(wave, sid, "auto")
    monkeypatch.setattr(d.runner, "start", Mock())
    first = _advance(wave, sid, ch, viewFirst=DECISION, stepPrompt=FOCUS)
    busy = _advance(wave, sid, first["chain"], stepPrompt="Focus on liquidity")
    assert busy["status"] == "running" and busy.get("messageId") is None
    key = f"chain_step_prompt:{ch['id']}"
    assert wave.rows("SELECT value FROM meta WHERE key=?", key) == [(FOCUS,)]
    assert _counts(wave) == (2, 1)


@pytest.mark.parametrize("failure", ["seat", "seat_persistent", "write", "read"])
def test_auto_failure_releases_queued_follow_up(case, monkeypatch, failure):
    wave, sid = case
    d = wave.deps
    ch = _start(wave, sid, "auto")
    for topic in ISSUERS:
        _view(wave, sid, ch, topic)
    monkeypatch.setattr(d.runner, "start", Mock())
    first = _advance(wave, sid, ch)["messageId"]
    _finish(wave, first)
    queued = wave.send(sid, "Q1 after Auto halts", queued=True)["item"]
    key = f"auto_adv_consumed:{ch['id']}:{first}"
    assert wave.rows("SELECT state FROM queued_messages WHERE id=?", queued["id"]) == [("queued",)]
    if failure.startswith("seat"):
        seat = d.runtime.seat
        seat_error = Exception("transient RPC error")

        async def fail_seat(*args):
            if failure == "seat":
                monkeypatch.setattr(d.runtime, "seat", seat)
            raise seat_error

        monkeypatch.setattr(d.runtime, "seat", fail_seat)
    elif failure == "read":
        target = iq_chat_v2._auto_target

        def fail_read_once(*args):
            assert args == (d, sid, first)
            monkeypatch.setattr(iq_chat_v2, "_auto_target", target)
            raise sqlite3.OperationalError("transient initial lookup error")

        monkeypatch.setattr(iq_chat_v2, "_auto_target", fail_read_once)
    else:
        write = iq_chat_v2._auto_in_tx

        def fail_write_once(db, *args):
            assert db.execute("SELECT 1 FROM meta WHERE key=?", (key,)).fetchone()
            monkeypatch.setattr(iq_chat_v2, "_auto_in_tx", write)
            raise sqlite3.OperationalError("transient write error")

        monkeypatch.setattr(iq_chat_v2, "_auto_in_tx", fail_write_once)
    live = SimpleNamespace(session_id=sid, message_id=first)
    asyncio.run(d.runner._after_complete(live))
    assert wave.rows("SELECT count(*) FROM meta WHERE key=?", key) == [(1,)]
    assert _chain(wave, sid, ch)["steps"][1]["messageId"] is None
    if failure == "seat_persistent":
        tray = wave.call("GET", f"/iq/sessions/{sid}/queue")
        assert tray["paused"] and tray["pauseCause"] == "runtime_unavailable"
        assert wave.rows("SELECT state FROM queued_messages WHERE id=?", queued["id"]) == [
            ("refused",)
        ]
        assert _counts(wave) == (2, 1)
        return
    assert wave.rows("SELECT state FROM queued_messages WHERE id=?", queued["id"]) == [
        ("dispatched",)
    ]
    assert _counts(wave) == (4, 2)


def _observe_grill_reversion(wave):
    # Observe both transitions elsewhere while the Grill receipt stays bound to fp2.
    d = wave.deps
    source_key = "run:id:iss-a:A1"
    gen_key = f"source_generation:run:{source_key}"
    [(fp2,)] = wave.rows("SELECT value FROM meta WHERE key=?", f"source_observed:run:{source_key}")
    [(generation,)] = wave.rows("SELECT value FROM meta WHERE key=?", gen_key)
    with d.store.write() as db:
        for fingerprint in ("fp3", fp2):
            typed_results.propagate_source_change(
                db, source_kind="run", source_key=source_key, new_version=fingerprint, now=d.clock()
            )
    assert wave.rows("SELECT value FROM meta WHERE key=?", gen_key) == [(str(int(generation) + 2),)]


@pytest.mark.parametrize(
    "change", ["none", "receipt", "pending", "reverted", "unconfirmed", "retired"]
)
def test_grill_stages_source_decision_until_real_confirmation(case, monkeypatch, change):
    wave, sid = case
    d = wave.deps
    subject = ISSUERS[0]
    source = SimpleNamespace(layout=Layout(wave.root))
    _update_run(source, "A1", "a" * 64, terms_version="v1")
    old = _start(wave, sid, "guided", (subject,), SKILLS[:1])
    first = _advance(wave, sid, old, viewFirst=DECISION)["messageId"]
    assert complete(wave, sid) == first
    _update_run(source, "A1", "a" * 64, terms_version="v2")
    recovery = _start(wave, sid, "grill")
    key = f"grill_vf_staged:{recovery['id']}:0"
    staged = _advance(wave, sid, recovery, viewFirst=DECISION)
    assert (staged["status"], staged["cause"]) == ("needs_you", "confirm")
    [(value,)] = wave.rows("SELECT value FROM meta WHERE key=?", key)
    assert json.loads(value)["topicKey"] == subject and json.loads(value)["versions"]
    assert wave.rows("SELECT requires_fresh_decision FROM typed_results") == [(1,)]
    assert _counts(wave) == (2, 1)
    monkeypatch.setattr(d.runner, "start", Mock())
    if change in ("receipt", "unconfirmed", "retired"):
        _update_run(source, "A1", "a" * 64, terms_version="v3")
    if change == "retired":
        replacement = _start(wave, sid, "grill")
        assert replacement["id"] != recovery["id"]
        assert _chain(wave, sid, recovery)["state"] == "failed"
        assert not wave.rows("SELECT value FROM meta WHERE key=?", key)
        assert _counts(wave) == (2, 1)
        return
    if change == "reverted":
        _observe_grill_reversion(wave)
    if change == "pending":
        with d.store.write() as db:
            changed = db.execute(
                "UPDATE meta SET value='v3-observed' WHERE key GLOB 'typed_result_pending:*:run:*'"
            ).rowcount
            assert changed == 1
    before = d.waiters.generation(sid)
    confirm = {} if change == "unconfirmed" else {"confirmStepIdx": 0}
    reply = _advance(wave, sid, staged["chain"], 200 if change == "none" else 409, **confirm)
    assert wave.rows("SELECT value FROM meta WHERE key=?", key) == []
    assert d.waiters.generation(sid) > before
    if change == "none":
        d.runner.start.assert_called_once_with(sid, reply["messageId"])
        assert _counts(wave) == (4, 2)
        assert wave.rows("SELECT requires_fresh_decision FROM typed_results") == [(0,)]
    else:
        d.runner.start.assert_not_called()
        error = "readiness_stale" if change in ("receipt", "unconfirmed") else "view_first_required"
        assert reply["error"] == error
        assert _counts(wave) == (2, 1)
        assert wave.rows("SELECT requires_fresh_decision FROM typed_results") == [(1,)]


def test_resume_only_interrupted_step(case, monkeypatch):
    wave, sid = case
    ch = _start(wave, sid, "grill")
    monkeypatch.setattr(wave.deps.runner, "start", Mock())
    for topic in ISSUERS:
        _view(wave, sid, ch, topic)
    for idx in range(4):
        sent = _advance(wave, sid, ch, confirmStepIdx=idx)
        _finish(wave, sent["messageId"], "interrupted" if idx == 3 else "complete")
        ch = _chain(wave, sid, ch)
    assert ch["steps"][3]["cause"] == "interrupted"
    original = wave.rows("SELECT * FROM typed_results ORDER BY message_id")
    assert len(original) == 3
    resumed = _advance(wave, sid, ch, confirmStepIdx=3)
    assert resumed["stepIdx"] == 3
    assert resumed["chain"]["steps"][:3] == ch["steps"][:3]
    assert resumed["messageId"] != sent["messageId"] and resumed["holdId"] != sent["holdId"]
    assert wave.rows("SELECT * FROM typed_results ORDER BY message_id") == original
    assert _counts(wave) == (10, 5)
