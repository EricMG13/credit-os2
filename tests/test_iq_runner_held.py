"""Task 25 acceptance examples: held results and the races (scripted runtime, price 1.00)."""

import asyncio
import logging
import os
import threading
from decimal import Decimal

import pytest
import test_iq_runner as base

import proof.iq_scripted_runtime as scripted
from deploy_workflow.iq import chat, files, runner, runtime
from deploy_workflow.iq.chat import Cite, Labelled
from deploy_workflow.iq.spend import Sent

NOW = base.NOW
ABORT = FORCE = 0.4


@pytest.fixture(autouse=True)
def _short_bounds(monkeypatch):
    monkeypatch.setattr(runner, "_ABORT_S", ABORT, raising=False)
    monkeypatch.setattr(runtime, "_FORCE_S", FORCE)
    monkeypatch.setattr(runner, "_FORCE_S", FORCE, raising=False)


@pytest.fixture
def make_rig(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    made = []

    def build(scripts, *, tools=(), system=base.SYSTEM, **options):
        r = base.Rig(tmp_path, scripts, **options)
        r.runner = runner.Runner(
            r.store, r.host, r.spend, r.waiters, system=system, clock=lambda: NOW, tools=tools
        )
        made.append(r)
        return r

    yield build
    for each in made:
        each.host.close()


def _tool(
    run=lambda _a, _c: Labelled("ok", "public"),
    name="find_issuer",
    description="Find an issuer.",
    parameters=None,
):
    return runner.Tool(
        name=name,
        description=description,
        parameters=parameters or {"type": "object", "properties": {"n": {"type": "integer"}}},
        inbound=True,
        run=run,
    )


def _go(r, text="Example question", *, session_id=None, **send_overrides):
    send_args = base.SEND | send_overrides
    with r.store.write() as db:
        session = (
            chat.session(db, session_id)
            if session_id
            else chat.new_session(db, 1, base.MODEL, context_bytes=0, now=NOW)
        )
        sent = r.spend.send(db, session, rev=session.rev, text=text, **send_args)
    assert isinstance(sent, Sent)
    r.runner.start(sent.answer.session_id, sent.answer.id)
    return sent.answer


def _calls(start, stop, *, prefix="c"):
    return [scripted.Call(f"{prefix}{n}", "find_issuer", {"n": n}) for n in range(start, stop)]


def _pair(start, *, prefix="c"):
    first = scripted.Call(f"{prefix}{start}", "find_issuer", {"n": start})
    second = scripted.Call(f"{prefix}{start + 1}", "find_issuer", {"n": start + 1})
    return scripted.Calls((first, second))


def _counting_tool(seen):
    def run(args, _ctx):
        seen.append(args["n"])
        return Labelled(f"d{args['n']}", "public")

    return _tool(run)


def _install_outcome_spy(monkeypatch, outcomes):
    real_handler = runner.Runner._tool_handler

    def spy_handler(self, tool, session_id, holder):
        inner = real_handler(self, tool, session_id, holder)

        async def wrapped(invocation):
            live = self._latest.get(session_id)
            try:
                reply = await inner(invocation)
            except asyncio.CancelledError:
                ended = live is not None and live.end.done()
                outcomes.append((invocation.tool_call_id, "cancelled", ended))
                raise
            outcomes.append((invocation.tool_call_id, "returned", reply))
            return reply

        return wrapped

    monkeypatch.setattr(runner.Runner, "_tool_handler", spy_handler)


def test_overlapping_handlers_at_six(make_rig):
    seen = []
    steps = (scripted.TurnStart("t1"), *_calls(1, 6), _pair(6), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(_counting_tool(seen),))
    done = r.wait(_go(r))
    session = r.clients[0].sessions[0]
    assert (done.state, done.host_requests) == ("complete", 8)
    assert (session.requests, session.aborted) == (8, 0)
    prefix = {f"c{n}": f"d{n}" for n in range(1, 6)}
    assert {k: session.answered[k] for k in prefix} == prefix
    assert set(session.answered) == {f"c{n}" for n in range(1, 8)}
    pair_replies = {session.answered["c6"], session.answered["c7"]}
    assert pair_replies in ({"d6", "last step: answer now"}, {"d7", "last step: answer now"})
    assert len(seen) == 6


def test_overlapping_handlers_at_seven(make_rig):
    seen = []
    steps = (scripted.TurnStart("t1"), *_calls(1, 7), _pair(7), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(_counting_tool(seen),))
    done = r.wait(_go(r))
    session = r.clients[0].sessions[0]
    assert (done.state, done.host_requests) == ("capped", 8)
    assert (session.requests, session.aborted) == (8, 1)
    expected = {f"c{n}": f"d{n}" for n in range(1, 7)}
    last_steps = [k for k in ("c7", "c8") if session.answered.get(k) == "last step: answer now"]
    assert len(last_steps) == 1
    held_call = "c8" if last_steps[0] == "c7" else "c7"
    assert held_call not in session.answered
    assert session.answered == (expected | {last_steps[0]: "last step: answer now"})
    assert seen == [1, 2, 3, 4, 5, 6]


def test_overlapping_handlers_at_eight(make_rig):
    seen = []
    steps = (scripted.TurnStart("t1"), *_calls(1, 8), _pair(8), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(_counting_tool(seen),))
    done = r.wait(_go(r))
    session = r.clients[0].sessions[0]
    expected = {f"c{n}": f"d{n}" for n in range(1, 7)} | {"c7": "last step: answer now"}
    assert (done.state, done.host_requests) == ("capped", 8)
    assert session.answered == expected
    assert "c8" not in session.answered and "c9" not in session.answered
    assert session.aborted == 1 and seen == [1, 2, 3, 4, 5, 6]


def test_stop_racing_a_pending_result(make_rig):
    entered, gate = threading.Event(), threading.Event()

    def slow(_args, _ctx):
        entered.set()
        assert gate.wait(base.WAIT)
        return Labelled("late result", "public", cites=(Cite("S", "r1", "2026-12-17"),))

    steps = (scripted.TurnStart("t1"), scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(_tool(slow),))
    answer = _go(r)
    assert entered.wait(base.WAIT)
    with r.store.read() as db:
        before_bytes = chat.session(db, answer.session_id).context_bytes
    hold_id = r.hold(answer)[0]
    with r.store.write() as db:
        stopped = r.spend.stop(db, answer.session_id, now=NOW)
    assert stopped is not None and stopped.host_requests == 1
    gate.set()
    done = r.wait(answer)
    session = r.clients[0].sessions[0]
    assert (done.state, done.cause, done.host_requests) == ("stopped", None, 1)
    assert "c1" not in session.answered and session.answered == {}
    assert done.cites == ()
    with r.store.read() as db:
        assert chat.session(db, answer.session_id).context_bytes == before_bytes
        auths = db.execute("SELECT n FROM authorisations WHERE hold_id = ?", (hold_id,)).fetchall()
    assert [row[0] for row in auths] == [1]


def test_stop_racing_the_release_from_two_threads(make_rig):
    race = {"entered": threading.Event(), "barrier": threading.Barrier(2)}

    def racing(_args, _ctx):
        race["entered"].set()
        race["barrier"].wait(base.WAIT)
        return Labelled("ok", "public")

    steps = (scripted.TurnStart("t1"), scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(_tool(racing),))
    with r.store.write() as db:
        r.spend.set_budget(db, 1, Decimal("10000.00"), base.MODEL, actor_id=7, now=NOW)
    for _ in range(100):
        race["entered"] = threading.Event()
        race["barrier"] = threading.Barrier(2)
        answer = _go(r)
        assert race["entered"].wait(base.WAIT)
        with r.store.read() as db:
            sdk_id = chat.session(db, answer.session_id).sdk_session_id
        session = next(s for s in r.clients[0].sessions if s.session_id == sdk_id)
        stopped_box = []

        def stopper(target=answer.session_id, box=stopped_box):
            race["barrier"].wait(base.WAIT)
            with r.store.write() as db:
                box.append(r.spend.stop(db, target, now=NOW))

        thread = threading.Thread(target=stopper, daemon=True)
        thread.start()
        thread.join(base.WAIT)
        assert not thread.is_alive()
        done = r.wait(answer)
        hold_id = r.hold(answer)[0]
        query = "SELECT n FROM authorisations WHERE hold_id = ? ORDER BY n"
        with r.store.read() as db:
            auths = [row[0] for row in db.execute(query, (hold_id,))]
        stopped = stopped_box[0]
        if "c1" in session.answered:
            assert session.answered == {"c1": "ok"}
            assert done.host_requests == 2 and auths == [1, 2]
            assert stopped is None or stopped.host_requests == 2
        else:
            assert session.answered == {}
            assert (done.state, done.host_requests) == ("stopped", 1)
            assert auths == [1]
            assert stopped is not None and stopped.host_requests == 1


def test_a_private_result_on_a_public_session_ends_the_message(make_rig, caplog):
    caplog.set_level(logging.DEBUG)
    tool = _tool(lambda _a, _c: Labelled("secret-tool-output", "private"))
    steps = (scripted.TurnStart("t1"), scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(tool,))
    done = r.wait(_go(r))
    session = r.clients[0].sessions[0]
    assert "c1" not in session.answered and session.answered == {}
    expected = ("stopped", "reading this would turn the chat private", 1)
    assert (done.state, done.cause, done.host_requests) == expected
    with r.store.read() as db:
        assert chat.session(db, done.session_id).label == "public"
    assert "secret-tool-output" not in caplog.text + r.dump()


def test_a_release_that_will_not_fit_ends_the_message(make_rig):
    tool = _tool(lambda _a, _c: Labelled("x" * 1000, "public"))
    steps = (scripted.TurnStart("t1"), scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(tool,))
    done = r.wait(_go(r, seat_tokens=4120))
    session = r.clients[0].sessions[0]
    assert "c1" not in session.answered and session.answered == {}
    expected = ("stopped", "too long for its model", 1)
    assert (done.state, done.cause, done.host_requests) == expected


def test_a_file_replaced_between_the_read_and_the_cite(make_rig, tmp_path):
    entered, gate = threading.Event(), threading.Event()
    file_ids = []

    def read_file(_args, _ctx):
        entered.set()
        assert gate.wait(base.WAIT)
        cite = Cite("memo.txt", "run-1", "2026-12-17", file_ids[0])
        return Labelled("old file text", "public", cites=(cite,))

    steps = (scripted.TurnStart("t1"), scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(_tool(read_file),))
    with r.store.write() as db:
        sess = chat.new_session(db, 1, base.MODEL, context_bytes=0, now=NOW)
    file1 = files.attach(
        r.store,
        tmp_path,
        sess.id,
        rev=sess.rev,
        name="memo.txt",
        data=b"old bytes",
        mark="public",
        replaces=None,
        accept_private=False,
        now=NOW,
    )
    file_ids.append(file1.id)
    answer = _go(r, session_id=sess.id)
    assert entered.wait(base.WAIT)
    with r.store.read() as db:
        rev = chat.session(db, sess.id).rev
    file2 = files.attach(
        r.store,
        tmp_path,
        sess.id,
        rev=rev,
        name="memo.txt",
        data=b"new bytes",
        mark="public",
        replaces=file1.id,
        accept_private=False,
        now=NOW,
    )
    gate.set()
    done = r.wait(answer)
    session = r.clients[0].sessions[0]
    assert (done.state, done.host_requests) == ("complete", 2)
    assert session.answered == {"c1": "That file was replaced. Read the new one."}
    assert "old file text" not in r.dump()
    assert done.cites == ()
    with r.store.read() as db:
        stored_files = files.files_of(db, sess.id)
    expected_files = [(file1.id, "replaced"), (file2.id, "attached")]
    assert [(f.id, f.state) for f in stored_files] == expected_files


def test_a_held_call_is_never_given_a_result_after_the_acknowledgement(make_rig, monkeypatch):
    outcomes = []
    _install_outcome_spy(monkeypatch, outcomes)

    cap_steps = (scripted.TurnStart("t1"), *_calls(1, 10), scripted.Idle())
    r_cap = make_rig(
        {"Example question": base.script(*cap_steps, enforce_hook_deny=False)}, tools=(_tool(),)
    )
    assert r_cap.wait(_go(r_cap)).state == "capped"
    r_cap.until(lambda: any(cid == "c8" for cid, _, _ in outcomes))
    assert "c8" not in r_cap.clients[0].sessions[0].answered
    assert ("c8", "cancelled", True) in outcomes
    assert not any(cid == "c8" and kind == "returned" for cid, kind, _ in outcomes)

    outcomes.clear()
    priv_tool = _tool(lambda _a, _c: Labelled("secret", "private"))
    one_step = (scripted.TurnStart("t1"), scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    r_held = make_rig({"Example question": base.script(*one_step)}, tools=(priv_tool,))
    assert r_held.wait(_go(r_held)).state == "stopped"
    r_held.until(lambda: bool(outcomes))
    assert "c1" not in r_held.clients[0].sessions[0].answered
    assert outcomes == [("c1", "cancelled", True)]

    outcomes.clear()
    entered, gate = threading.Event(), threading.Event()

    def blocked(_args, _ctx):
        entered.set()
        assert gate.wait(base.WAIT)
        return Labelled("after stop", "public")

    r_stop = make_rig({"Example question": base.script(*one_step)}, tools=(_tool(blocked),))
    stop_ans = _go(r_stop)
    assert entered.wait(base.WAIT)
    with r_stop.store.write() as db:
        assert r_stop.spend.stop(db, stop_ans.session_id, now=NOW) is not None
    gate.set()
    assert r_stop.wait(stop_ans).state == "stopped"
    r_stop.until(lambda: bool(outcomes))
    assert "c1" not in r_stop.clients[0].sessions[0].answered
    assert outcomes == [("c1", "cancelled", True)]


def test_a_settings_change_during_a_running_turn(make_rig):
    seen = []
    steps1 = (scripted.TurnStart("t1"), scripted.Barrier("b"), *_calls(1, 9), scripted.Idle())
    steps2 = (scripted.TurnStart("t2"), *_calls(1, 5, prefix="m2c"), scripted.Idle())
    scripts = {"first": base.script(*steps1), "second": base.script(*steps2)}
    r = make_rig(scripts, tools=(_counting_tool(seen),))
    first = _go(r, "first")
    r.until(lambda: "b" in r.clients[0]._barriers and r.message(first).host_requests == 1)
    with r.store.write() as db:
        r.spend.set_settings(db, 4, 2, actor_id=7, now=NOW)
    r.clients[0].release("b")
    done1 = r.wait(first)
    session = r.clients[0].sessions[0]
    assert (done1.state, done1.host_requests) == ("capped", 8)
    assert seen == [1, 2, 3, 4, 5, 6]
    expected1 = {f"c{n}": f"d{n}" for n in range(1, 7)} | {"c7": "last step: answer now"}
    assert session.answered == expected1
    assert "c8" not in session.answered

    seen.clear()
    second = _go(r, "second", session_id=first.session_id)
    done2 = r.wait(second)
    assert (done2.state, done2.host_requests) == ("capped", 4)
    assert seen == [1, 2]
    assert session.answered["m2c1"] == "d1"
    assert session.answered["m2c2"] == "d2"
    assert session.answered["m2c3"] == "last step: answer now"
    assert "m2c4" not in session.answered
