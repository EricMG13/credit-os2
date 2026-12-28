"""Scripted runner checks for the frozen EX-20A-10 through EX-20A-12."""

import asyncio
import json
import sqlite3
from dataclasses import replace
from unittest.mock import Mock

import pytest
import test_iq_runner as base
from test_iq_runner_handler import _tool

import proof.iq_scripted_runtime as scripted
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, files, outbound, outbound_policy, runner
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat import Labelled
from deploy_workflow.model.copilot_adapter import ToolDef
from react_frontend import iq_tools

rig = base.rig


def _build(rig, *steps, cap=20):
    script = base.script(scripted.TurnStart("t1"), *steps)
    result = rig({"Example question": script})
    with result.store.write() as db:
        result.spend.set_settings(db, cap, 2, actor_id=7, now=base.NOW)
    return result


def _session(r):
    with r.store.write() as db:
        return chat.new_session(db, 1, base.MODEL, context_bytes=0, now=base.NOW)


def _start(r, session_id=None, *, cos=True, web=False):
    answer = r.ask(session_id=session_id)
    with r.store.write() as db:
        db.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            (f"chat_turn_tools:{answer.id}", json.dumps([cos, web])),
        )
    r.runner.start(answer.session_id, answer.id)
    return answer


def _terminal(r, answer):
    done = r.wait(answer)
    event = [
        json.loads(e.body)
        for e in r.events(answer)
        if e.kind == "state" and e.message_id == answer.id
    ][-1]
    assert event["state"] == done.state
    return done.state, event.get("cause")


def _deliver_without_hook(monkeypatch, tool):
    """Supply a delivered SDK callback, including a stale definition if it is hidden now."""
    hooks = runner.Runner._hooks

    def without_pre_tool(self, *args):
        result = hooks(self, *args)
        del result["on_pre_tool_use"]
        return result

    def delivered_tools(self, live, holder):
        return (
            ToolDef(
                tool.name,
                tool.description,
                self._tool_handler(tool, live.session_id, holder),
                tool.parameters,
            ),
        )

    monkeypatch.setattr(runner.Runner, "_hooks", without_pre_tool)
    monkeypatch.setattr(runner.Runner, "_tool_defs", delivered_tools)


def _check_handler_stop(r, answer, reason):
    assert _terminal(r, answer) == ("stopped", reason)
    session = r.clients[0].sessions[0]
    assert session.hook_outputs == []
    assert session.answered == {}
    assert session.aborted == 1
    assert r.message(answer).host_requests == 1


@pytest.mark.parametrize("lock", ["private", "incomplete_scan", "policy_error", "open"])
def test_ex_20a_10_outbound_without_sdk_hook(rig, tmp_path, monkeypatch, lock):
    execute = Mock(return_value=Labelled("public result", "public"))
    tool = replace(_tool(execute, name="web_search"), inbound=False)
    _deliver_without_hook(monkeypatch, tool)
    r = _build(rig, scripted.Call("c1", tool.name, {}), scripted.Idle())
    r.runner.tools = (tool,)
    s = _session(r)
    if lock == "private":
        with r.store.write() as db:
            chat.raise_label(db, s.id, now=base.NOW)
    if lock == "incomplete_scan":
        folder = tmp_path / "files"
        folder.mkdir(mode=0o700)
        files.attach(
            r.store,
            folder,
            s.id,
            rev=s.rev,
            name="report.txt",
            data=b"Public report",
            mark="public",
            replaces=None,
            accept_private=False,
            now=base.NOW,
        )
        with r.store.read() as db:
            assert (
                outbound_policy.policy_for(db, s.id).deny_reason == "attachment_scan_not_recorded"
            )
    if lock == "policy_error":
        r.runner.hook_policy_for = Mock(side_effect=sqlite3.OperationalError("unreadable"))
    if lock == "open":
        with r.store.read() as db:
            assert outbound_policy.policy_for(db, s.id) == outbound.Policy(outbound.Guard(), None)

    answer = _start(r, s.id, web=True)

    if lock == "open":
        assert _terminal(r, answer) == ("complete", None)
        execute.assert_called_once()
        assert r.clients[0].sessions[0].answered == {"c1": "public result"}
    else:
        reason = "outbound_policy_unreadable" if lock == "policy_error" else "outbound_tool_locked"
        _check_handler_stop(r, answer, reason)
        execute.assert_not_called()


@pytest.mark.parametrize(
    "case",
    [
        ("find_issuer", True, False, False),
        ("web_search", True, True, False),
        ("retired_tool", False, True, False),
    ],
    ids=["cos_disabled", "web_disabled", "unregistered"],
)
def test_ex_20a_10_11_unavailable_capability(rig, monkeypatch, case):
    name, registered, cos, web = case
    execute = Mock(return_value=Labelled("unexpected result", "public"))
    tool = replace(_tool(execute, name=name), inbound=name != "web_search")
    _deliver_without_hook(monkeypatch, tool)
    r = _build(rig, scripted.Call("c1", name, {}), scripted.Idle())
    r.runner.tools = (tool,) if registered else ()

    answer = _start(r, cos=cos, web=web)

    _check_handler_stop(r, answer, f"capability_unavailable:{name}")
    execute.assert_not_called()


@pytest.mark.parametrize(("cap", "count", "reason"), [(20, 12, "tool_call_limit"), (4, 2, None)])
def test_ex_20a_12_tool_limit_preserves_tighter_spend_cap(rig, cap, count, reason):
    execute = Mock(return_value=Labelled("successful evidence", "public"))
    calls = tuple(scripted.Call(f"c{n}", "find_issuer", {"n": n}) for n in range(1, 14))
    r = _build(rig, *calls, scripted.Idle(), cap=cap)
    r.runner.tools = (_tool(execute),)

    answer = _start(r)

    assert _terminal(r, answer) == ("capped", reason)
    assert [call.args[0]["n"] for call in execute.call_args_list] == list(range(1, count + 1))
    if reason is not None:
        assert r.clients[0].sessions[0].aborted == 1
    assert r.message(answer).host_requests == (4 if cap == 4 else 12)


@pytest.mark.parametrize(
    ("results", "expected_calls"),
    [
        (("That tool failed.",) * 4, 2),
        (("", " \n ", "", ""), 2),
        (('{"error":"refused"}', '{"error":"refused"}', "success", "success"), 2),
        (("That tool failed.", "success", "That tool failed.", "That tool failed."), 4),
        (('{"error":"first"}', '{"error":"second"}', '{"error":"second"}', "success"), 3),
    ],
)
def test_ex_20a_12_consecutive_no_progress(rig, results, expected_calls):
    execute = Mock(side_effect=[Labelled(text, "public") for text in results])
    calls = [scripted.Call(f"c{n}", "find_issuer", {}) for n in range(1, 6)]
    r = _build(rig, *calls, scripted.Idle())
    r.runner.tools = (_tool(execute),)

    answer = _start(r)

    assert _terminal(r, answer) == ("stopped", "no_progress_limit")
    assert execute.call_count == expected_calls
    assert r.clients[0].sessions[0].aborted == 1


@pytest.mark.parametrize("pending_send", [False, True], ids=["waiting_for_idle", "sending"])
def test_ex_20a_12_turn_timeout(rig, monkeypatch, pending_send):
    assert runner.MAX_TURN_SECONDS == 180.0
    r = _build(rig, scripted.Delta("Partial answer"))
    assert r.runner.turn_timeout_seconds == 180.0
    r.runner.turn_timeout_seconds = 0.05
    if pending_send:
        send = scripted.ScriptedSession.send

        async def pending(self, prompt):
            await send(self, prompt)
            await asyncio.Future()

        monkeypatch.setattr(scripted.ScriptedSession, "send", pending)

    answer = _start(r)

    assert _terminal(r, answer) == ("stopped", "turn_timeout")
    assert r.message(answer).body == "Partial answer"
    assert r.clients[0].sessions[0].aborted == 1
    assert r.hold(answer)[1] != "held"


@pytest.mark.parametrize(
    ("results", "expected_calls"),
    [
        (("That run is not pinned to this chat.",) * 3, 2),
        (("Query is too long.",) * 3, 2),
        (("That tool failed.", "", "unexpected third invocation"), 2),
        (("That tool failed.", "Dated evidence", "", "That tool failed."), 4),
        (("Same evidence",) * 4, 3),
    ],
)
def test_no_progress_includes_tool_refusals_and_repeated_results(rig, results, expected_calls):
    execute = Mock(side_effect=[Labelled(text, "public") for text in results])
    calls = [scripted.Call(f"c{n}", "run_findings", {"folder": "P1"}) for n in range(len(results))]
    r = _build(rig, *calls, scripted.Idle())
    r.runner.tools = (_tool(execute, name="run_findings"),)

    assert _terminal(r, _start(r)) == ("stopped", "no_progress_limit")
    assert execute.call_count == expected_calls


def test_distinct_cited_file_reads_count_as_progress(rig, tmp_path):
    name = "read_attached_file"
    texts = ("Debt is unavailable in Q1.", "Revenue is unavailable in Q2.")
    script = scripted.Script([scripted.TurnStart("t1")])
    r = rig({"Example question": script})
    sess = _session(r)
    for idx, text in enumerate(texts):
        stored = files.attach(
            r.store,
            tmp_path,
            sess.id,
            rev=sess.rev + idx,
            name=f"filing-{idx}.txt",
            data=text.encode(),
            mark="public",
            replaces=None,
            accept_private=False,
            now=base.NOW,
        )
        script.steps.append(scripted.Call(f"c{idx}", name, {"file_id": stored.id}))
    script.steps.append(scripted.Idle())
    deps = iq_tools.ToolDeps(
        Layout(tmp_path),
        tmp_path,
        WatchlistStore(tmp_path),
        iq_store.Store(tmp_path),
        r.store,
        tmp_path,
    )
    r.runner.tools = (next(tool for tool in iq_tools.tools(deps) if tool.name == name),)

    assert _terminal(r, _start(r, sess.id)) == ("complete", None)
    assert r.clients[0].sessions[0].answered == {"c0": texts[0], "c1": texts[1]}
