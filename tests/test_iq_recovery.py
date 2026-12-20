"""Task 26 acceptance examples: recovery and session resume (scripted runtime, price 1.00)."""

import asyncio
import hashlib
import os
import threading
from decimal import Decimal
from types import SimpleNamespace

import pytest
import test_iq_runner as base

import proof.iq_scripted_runtime as scripted
from deploy_workflow.iq import chat, files, runner
from deploy_workflow.iq.chat import Labelled
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runtime import Runtime, SessionNotFound
from deploy_workflow.iq.spend import Spend
from deploy_workflow.iq.store import Store

NOW = base.NOW


class _Rig(base.Rig):
    """A runner stack on an existing folder, optionally initialising store and budget."""

    def __init__(self, tmp_path, scripts, *, tools=(), fresh=True):
        self.clients = []
        inner = scripted.factory(lambda t: scripts.get(t, scripted.Script([])))

        def make(request):
            self.clients.append(client := inner(request))
            return client

        if fresh:
            tmp_path.chmod(0o700)
            Store(tmp_path)
        self.store = ChatStore(tmp_path)
        self.spend = Spend(call=lambda model: Decimal("1.00"))
        self.waiters = chat.Waiters()
        self.host = Runtime(make, tmp_path, {}, idle_s=600.0)
        self.runner = runner.Runner(
            self.store,
            self.host,
            self.spend,
            self.waiters,
            system=base.SYSTEM,
            clock=lambda: NOW,
            tools=tools,
            files=tmp_path,
        )
        if fresh:
            with self.store.write() as db:
                self.spend.set_budget(db, 1, Decimal("100.00"), base.MODEL, actor_id=7, now=NOW)


@pytest.fixture
def make_rig(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    made = []

    def build(scripts, *, tools=(), fresh=True):
        rig = _Rig(tmp_path, scripts, tools=tools, fresh=fresh)
        made.append(rig)
        return rig

    yield build
    for each in made:
        each.host.close()


def _tool(run=lambda _a, _c: Labelled("ok", "public")):
    return runner.Tool(
        name="find_issuer",
        description="Find an issuer.",
        parameters={"type": "object", "properties": {"n": {"type": "integer"}}},
        inbound=True,
        run=run,
    )


def _crash(rig, gate=None):
    """Drop the old runtime without letting its last act finish the running message."""
    rig.runner._last_act = lambda *_args, **_kwargs: None
    if rig.clients:
        rig.on_loop(lambda: rig.clients[0]._close())
    if gate is not None:
        gate.set()
    rig.until(lambda: not rig.runner._tasks)
    rig.host.close()


def _interrupted_with_call(make_rig, text="First"):
    entered, gate = threading.Event(), threading.Event()

    def slow(_args, _ctx):
        entered.set()
        assert gate.wait(base.WAIT)
        return Labelled("late", "public")

    steps = (
        scripted.TurnStart("t-old"),
        scripted.Call("c1", "find_issuer", {"n": 1}),
        scripted.Idle(),
    )
    r1 = make_rig({text: base.script(*steps)}, tools=(_tool(slow),))
    ans1 = r1.go(text)
    assert entered.wait(base.WAIT)
    _crash(r1, gate)
    with r1.store.read() as db:
        sdk_id = chat.session(db, ans1.session_id).sdk_session_id
    return ans1, sdk_id


def test_1a_6_a_restart_interrupts_and_keeps_the_hold(make_rig):
    steps = (
        scripted.TurnStart("t1"),
        scripted.Delta("Partial answer."),
        scripted.Charge("r1", base.ONE),
        scripted.Barrier("b"),
    )
    r1 = make_rig({"Example question": base.script(*steps)})
    ans1 = r1.go()
    r1.until(lambda: r1.message(ans1).state == "streaming" and r1.message(ans1).usage_events == 1)
    _crash(r1)

    r2 = make_rig(
        {"Example question": base.script(scripted.TurnStart("t2"), scripted.Idle())},
        fresh=False,
    )
    r2.runner.recover()
    recovered = r2.message(ans1)
    assert (recovered.state, recovered.body, recovered.cause) == (
        "interrupted",
        "Partial answer.",
        None,
    )
    assert r2.hold(ans1)[1:] == ("unknown", None, 1)
    assert r2.total() == Decimal("16.00")

    ans2 = r2.ask("Example question", ans1.session_id)
    assert r2.total() == Decimal("32.00")
    r2.runner.start(ans2.session_id, ans2.id)
    assert r2.wait(ans2).state == "complete"


def test_a_message_saved_and_never_sent(make_rig):
    r1 = make_rig({"Example question": base.script(scripted.TurnStart("t1"), scripted.Idle())})
    ans1 = r1.ask()
    _crash(r1)

    r2 = make_rig({}, fresh=False)
    r2.runner.recover()
    recovered = r2.message(ans1)
    assert (recovered.state, recovered.cause, recovered.host_requests) == ("failed", "not sent", 0)
    assert (r2.hold(ans1)[1], r2.total()) == ("released", Decimal(0))


def test_1a_15_a_pending_tool_call_is_never_answered(make_rig):
    ans1, sdk_id = _interrupted_with_call(make_rig)
    on_resume = [scripted.Call("c1", "find_issuer", {"n": 1}, turn="t-old")]
    scripts = {
        "": base.script(on_resume=on_resume),
        "Second": base.script(
            scripted.TurnStart("t2"),
            scripted.Delta("Done."),
            scripted.Charge("r2", base.ONE),
            scripted.Idle(),
        ),
    }
    r2 = make_rig(scripts, tools=(_tool(),), fresh=False)
    r2.runner.recover()
    ans2 = r2.go("Second", ans1.session_id)
    done = r2.wait(ans2)
    r2.until(lambda: not r2.runner._tasks)
    session = r2.clients[0].sessions[0]
    assert r2.clients[0].resumed == 1
    assert session.session_id == sdk_id
    assert session.options["continue_pending_work"] is False
    assert session.aborted == 1
    assert "c1" not in session.answered
    assert (done.state, done.body, done.host_requests) == ("complete", "Done.", 1)


def test_an_old_call_handled_after_the_new_send_started(make_rig, monkeypatch):
    ans1, _ = _interrupted_with_call(make_rig)
    entered, gate = threading.Event(), []
    real_handler = runner.Runner._tool_handler

    def held_handler(self, tool, session_id, holder):
        inner = real_handler(self, tool, session_id, holder)

        async def wrapped(invocation):
            if invocation.tool_call_id == "c1":
                entered.set()
                event = asyncio.Event()
                gate.append(event)
                await event.wait()
            return await inner(invocation)

        return wrapped

    monkeypatch.setattr(runner.Runner, "_tool_handler", held_handler)
    scripts = {
        "": base.script(on_resume=[scripted.Call("c1", "find_issuer", {"n": 1}, turn="t-old")]),
        "Second": base.script(scripted.TurnStart("t2"), scripted.Barrier("wait_send")),
    }
    r2 = make_rig(scripts, tools=(_tool(),), fresh=False)
    r2.runner.recover()
    ans2 = r2.go("Second", ans1.session_id)
    assert entered.wait(base.WAIT)
    r2.until(lambda: r2.message(ans2).state == "sending")
    r2.on_loop(lambda: gate[0].set())
    done = r2.wait(ans2)
    r2.clients[0].release("wait_send")
    session = r2.clients[0].sessions[0]
    assert session.aborted == 1
    assert "c1" not in session.answered
    assert (done.state, done.cause, done.host_requests) == (
        "stopped",
        "a tool call from an earlier answer",
        1,
    )
    hold_id = r2.hold(ans2)[0]
    with r2.store.read() as db:
        auth_rows = db.execute(
            "SELECT n FROM authorisations WHERE hold_id = ? ORDER BY n", (hold_id,)
        ).fetchall()
    assert [row[0] for row in auth_rows] == [1]


def test_1a_17_a_replayed_usage_event_adds_nothing(make_rig):
    first = base.script(scripted.TurnStart("t1"), scripted.Charge("r1", base.ONE), scripted.Idle())
    r1 = make_rig({"First": first})
    ans1 = r1.go("First")
    assert r1.wait(ans1).state == "complete"
    assert r1.settled(ans1) == ("settled", Decimal("1.00"))
    r1.host.close()

    scripts = {
        "": base.script(on_resume=[scripted.Charge("r1", base.ONE)]),
        "Second": base.script(scripted.TurnStart("t2"), scripted.Idle()),
    }
    r2 = make_rig(scripts, fresh=False)
    r2.runner.recover()
    ans2 = r2.go("Second", ans1.session_id)
    assert r2.wait(ans2).state == "complete"
    with r2.store.read() as db:
        rows = db.execute("SELECT request_id, hold_id, usd FROM charges").fetchall()
    assert [(r, h, Decimal(u)) for r, h, u in rows] == [
        ("r1", r2.hold(ans1)[0], Decimal("1.00")),
    ]
    assert r2.settled(ans1) == ("settled", Decimal("1.00"))


def test_a_replayed_usage_with_a_new_request_id_is_unattributed(make_rig):
    first = base.script(scripted.TurnStart("t1"), scripted.Charge("r1", base.ONE), scripted.Idle())
    r1 = make_rig({"First": first})
    ans1 = r1.go("First")
    assert r1.wait(ans1).state == "complete"
    r1.host.close()

    scripts = {
        "": base.script(on_resume=[scripted.Charge("r-new", base.ONE // 2)]),
        "Second": base.script(
            scripted.TurnStart("t2"), scripted.Charge("r2", base.ONE), scripted.Idle()
        ),
    }
    r2 = make_rig(scripts, fresh=False)
    r2.runner.recover()
    ans2 = r2.go("Second", ans1.session_id)
    assert r2.wait(ans2).state == "complete"
    assert r2.settled(ans1) == ("settled", Decimal("1.00"))
    assert r2.settled(ans2) == ("settled", Decimal("1.00"))
    with r2.store.read() as db:
        assert r2.spend.unattributed(db) == 1


def test_the_count_comes_from_the_store_not_replayed_turns(make_rig):
    first = base.script(scripted.TurnStart("t1"), scripted.Charge("r1", base.ONE), scripted.Idle())
    r1 = make_rig({"First": first})
    ans1 = r1.go("First")
    assert r1.wait(ans1).state == "complete"
    r1.host.close()

    replayed = [
        scripted.TurnStart("t-old-1"),
        scripted.TurnStart("t-old-2"),
        scripted.TurnStart("t-old-3"),
    ]
    scripts = {
        "": base.script(on_resume=replayed),
        "Second": base.script(
            scripted.TurnStart("t2"),
            scripted.Call("c2", "find_issuer", {"n": 2}),
            scripted.Charge("r2", base.ONE),
            scripted.Idle(),
        ),
    }
    r2 = make_rig(scripts, tools=(_tool(),), fresh=False)
    r2.runner.recover()
    ans2 = r2.go("Second", ans1.session_id)
    done = r2.wait(ans2)
    assert (done.state, done.host_requests) == ("complete", 2)


def test_a_missing_sdk_session_makes_the_chat_read_only(make_rig, monkeypatch):
    first = base.script(scripted.TurnStart("t1"), scripted.Charge("r1", base.ONE), scripted.Idle())
    r1 = make_rig({"First": first})
    ans1 = r1.go("First")
    assert r1.wait(ans1).state == "complete"
    r1.host.close()

    async def missing_session(self, session_id, **options):
        raise SessionNotFound("missing")

    monkeypatch.setattr(scripted.ScriptedClient, "resume_session", missing_session)
    r2 = make_rig({}, fresh=False)
    r2.runner.recover()
    ans2 = r2.go("Second", ans1.session_id)
    done = r2.wait(ans2)
    assert (done.state, done.cause, done.host_requests) == (
        "failed",
        "continue in a new chat",
        0,
    )
    assert r2.hold(ans2)[1] == "released"
    with r2.store.read() as db:
        current = chat.session(db, ans1.session_id)
        assert current.state == "archived"
        with pytest.raises(chat.Closed):
            chat.check_turn(db, current, rev=current.rev)


def test_1a_19_events_survive_a_restart(make_rig):
    steps = (
        scripted.TurnStart("t1"),
        scripted.Delta("First chunk."),
        scripted.Barrier("b"),
    )
    r1 = make_rig({"Example question": base.script(*steps)})
    ans1 = r1.go()
    r1.until(lambda: r1.message(ans1).body == "First chunk.")
    with r1.store.read() as db:
        last_drawn = chat.last_seq(db, ans1.session_id)

    def emit_second():
        s = r1.clients[0].sessions[0]
        s._emit("assistant.message_delta", deltaContent=" Second chunk.", messageId="m1")

    r1.on_loop(emit_second)
    r1.until(lambda: r1.message(ans1).body == "First chunk. Second chunk.")
    _crash(r1)

    r2 = make_rig({}, fresh=False)
    r2.runner.recover()
    with r2.store.read() as db:
        batch = chat.events_after(db, ans1.session_id, last_drawn)
        state_json = '{"state":"interrupted","rev":3}'
        assert [(e.message_id, e.kind, e.body) for e in batch.events] == [
            (ans1.id, "delta", " Second chunk."),
            (ans1.id, "state", state_json),
        ]
        assert chat.events_after(db, ans1.session_id, batch.last_seq).events == ()
    assert r2.message(ans1).body == "First chunk. Second chunk."


def test_unreferenced_files_are_removed_at_start_up(make_rig, tmp_path):
    r1 = make_rig({})
    with r1.store.write() as db:
        session = chat.new_session(db, 1, base.MODEL, context_bytes=0, now=NOW)
    kept = files.attach(
        r1.store,
        tmp_path,
        session.id,
        rev=session.rev,
        name="keep.txt",
        data=b"kept",
        mark="public",
        replaces=None,
        accept_private=False,
        now=NOW,
    )
    session_dir = tmp_path / files.FILES / session.id
    orphan_sha = hashlib.sha256(b"orphan").hexdigest()
    orphan = session_dir / orphan_sha
    orphan.write_bytes(b"orphan")
    temp_file = session_dir / ".crash.part"
    temp_file.write_bytes(b"partial")
    old = os.stat(temp_file).st_mtime - 2 * files._GRACE_SECONDS
    os.utime(temp_file, (old, old))
    r1.host.close()

    r2 = make_rig({}, fresh=False)
    r2.runner.recover()
    assert not orphan.exists()
    assert not temp_file.exists()
    assert files.stored_bytes(tmp_path, kept) == b"kept"


def test_late_resume_usage_after_failed_resume_does_not_restore_released_hold(
    make_rig, monkeypatch
):
    first = base.script(scripted.TurnStart("t1"), scripted.Charge("r1", base.ONE), scripted.Idle())
    r1 = make_rig({"First": first})
    ans1 = r1.go("First")
    assert r1.wait(ans1).state == "complete"
    r1.host.close()

    captured = []

    async def failing_resume(self, session_id, **options):
        captured.append(options["on_event"])
        raise RuntimeError("boom")

    monkeypatch.setattr(scripted.ScriptedClient, "resume_session", failing_resume)
    r2 = make_rig({}, fresh=False)
    r2.runner.recover()
    ans2 = r2.go("Second", ans1.session_id)
    done = r2.wait(ans2)
    assert (done.state, done.cause, done.host_requests) == ("failed", "not sent", 0)
    assert r2.hold(ans2)[1] == "released"

    r2.on_loop(lambda: captured[0](base._usage_event("late-resume")))
    assert r2.hold(ans2)[1] == "released"
    assert r2.total() == Decimal("1.00")
    with r2.store.read() as db:
        assert r2.spend.unattributed(db) == 0


def test_session_not_found_during_create_does_not_archive_chat(make_rig, monkeypatch):
    async def missing_create(self, **options):
        raise SessionNotFound("missing")

    monkeypatch.setattr(scripted.ScriptedClient, "create_session", missing_create)
    r = make_rig({})
    ans = r.go("First")
    done = r.wait(ans)
    assert (done.state, done.cause, done.host_requests) == ("failed", "not sent", 0)
    assert r.hold(ans)[1] == "released"
    with r.store.read() as db:
        assert chat.session(db, ans.session_id).state == "open"


def test_second_idle_call_during_resume_abort_waits_before_send(make_rig, monkeypatch):
    ans1, _ = _interrupted_with_call(make_rig)
    real_abort_idle = runner.Runner._abort_idle
    calls = 0
    t2_started = threading.Event()
    release_t2 = asyncio.Event()
    c2_tasks = []

    async def gated_abort_idle(self, session_id, connected):
        nonlocal calls
        calls += 1
        if calls == 1:
            ok = await real_abort_idle(self, session_id, connected)
            inv2 = SimpleNamespace(
                session_id=connected.session.session_id,
                tool_call_id="c2",
                tool_name="find_issuer",
                arguments={"n": 2},
                agent_id=None,
            )
            c2_tasks.append(
                asyncio.create_task(connected.session.options["tools"][0].handler(inv2))
            )
            await asyncio.sleep(0)
            return ok
        t2_started.set()
        await release_t2.wait()
        return await real_abort_idle(self, session_id, connected)

    monkeypatch.setattr(runner.Runner, "_abort_idle", gated_abort_idle)
    scripts = {
        "": base.script(on_resume=[scripted.Call("c1", "find_issuer", {"n": 1}, turn="t-old")]),
        "Second": base.script(scripted.TurnStart("t2"), scripted.Delta("Done."), scripted.Idle()),
    }
    r2 = make_rig(scripts, tools=(_tool(),), fresh=False)
    r2.runner.recover()
    ans2 = r2.go("Second", ans1.session_id)
    assert t2_started.wait(base.WAIT)
    assert r2.message(ans2).state == "saved"
    assert r2.on_loop(lambda: list(r2.clients[0].sessions[0].sent)) == []
    r2.on_loop(release_t2.set)
    done = r2.wait(ans2)
    r2.until(lambda: not r2.runner._tasks and c2_tasks[0].done())
    assert c2_tasks[0].cancelled()
    assert (done.state, done.body, r2.clients[0].sessions[0].aborted) == ("complete", "Done.", 2)


def test_idle_call_during_terminate_is_deduped_and_next_send_completes(make_rig, monkeypatch):
    ans1, _ = _interrupted_with_call(make_rig)
    monkeypatch.setattr(runner, "_ABORT_S", 0.02)
    real_abort, real_term = runner.Runner._abort_idle, runner.Runner._terminate
    abort_calls, entered, release = 0, threading.Event(), asyncio.Event()

    async def count_abort(self, session_id, connected):
        nonlocal abort_calls
        abort_calls += 1
        return await real_abort(self, session_id, connected)

    async def gated_term(self, account, client=None):
        entered.set()
        await release.wait()
        await real_term(self, account, client)

    monkeypatch.setattr(runner.Runner, "_abort_idle", count_abort)
    monkeypatch.setattr(runner.Runner, "_terminate", gated_term)
    scripts = {
        "": base.script(
            ack="never", on_resume=[scripted.Call("c1", "find_issuer", {"n": 1}, turn="t-old")]
        ),
        "Third": base.script(scripted.TurnStart("t3"), scripted.Delta("Done."), scripted.Idle()),
    }
    r2 = make_rig(scripts, tools=(_tool(),), fresh=False)
    r2.runner.recover()
    ans2 = r2.go("Second", ans1.session_id)
    assert entered.wait(base.WAIT)

    async def fire_c2():
        s = r2.clients[0].sessions[0]
        inv = SimpleNamespace(session_id=s.session_id, tool_call_id="c2", tool_name="find_issuer")
        task = asyncio.create_task(s.options["tools"][0].handler(inv))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        return task

    c2 = r2.host.run(fire_c2()).result(base.WAIT)
    assert (abort_calls, r2.message(ans2).state) == (1, "saved")
    r2.on_loop(release.set)
    done2 = r2.wait(ans2)
    r2.until(lambda: not r2.runner._tasks and c2.done())
    assert (done2.state, done2.cause, abort_calls) == ("failed", "not sent", 1) and c2.cancelled()
    scripts.pop("")
    done3 = r2.wait(r2.go("Third", ans1.session_id))
    assert (done3.state, done3.body) == ("complete", "Done.")
