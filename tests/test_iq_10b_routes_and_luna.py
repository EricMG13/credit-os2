"""Offline IQ admission and refusal controls from Wave 1."""

import inspect

import pytest
from test_iq_runner import NOW, Rig

from deploy_workflow.iq import chat, holds, install, queue_schema, workbench_schema
from react_frontend import iq_chat

QUESTION = "Unique rejected question about the Dogwood cohort"


@pytest.mark.parametrize("model", holds.MODELS)
def test_admission_preserves_catalog_but_only_allows_luna(model):
    assert holds.worst_case_call(model) > 0
    if model == "copilot-luna-xhigh":
        holds.require_admitted_model(model)
    else:
        with pytest.raises(holds.ModelUnavailable):
            holds.require_admitted_model(model)


@pytest.mark.parametrize("source", ["auto", "user"])
def test_refusal_removes_partial_answer_and_repairs_title(tmp_path, source):
    rig = Rig(tmp_path, {})
    try:
        install.ensure(tmp_path, workbench_schema.FAMILY)
        answer = rig.ask(QUESTION)
        sid = answer.session_id
        with rig.store.write() as db:
            assert chat.acquire_generation(db, answer.id) == 1
            assert chat.begin_send(db, answer.id, 1, 8, now=NOW)
            chat.append_text(db, answer.id, "Unique partial answer", now=NOW)
            workbench_schema.set_title(db, sid, QUESTION, source=source, now=NOW)
            rig.spend.finish(db, answer.id, "stopped", now=NOW)
            chat.purge_refused_turn(db, answer.id, now=NOW)
        with rig.store.read() as db:
            assert [(m.state, m.body) for m in chat.transcript(db, sid)] == [
                ("failed", ""),
                ("failed", ""),
            ]
            batch = chat.events_after(db, sid, 0)
            assert all(event.kind != "delta" for event in batch.events)
            assert batch.last_seq == chat.last_seq(db, sid)
            expected = "New research" if source == "auto" else QUESTION
            assert workbench_schema.get_title(db, sid) == expected
            hold = db.execute("SELECT state, message_id FROM holds").fetchone()
            assert tuple(hold) == ("unknown", answer.id)
    finally:
        rig.host.close()


def test_execution_refuses_legacy_model_and_retains_its_identity(tmp_path):
    rig = Rig(tmp_path, {})
    try:
        legacy = "copilot-sol-high"
        answer = rig.ask(QUESTION)
        with rig.store.write() as db:
            db.execute("UPDATE sessions SET model = ?", (legacy,))
        rig.runner.start(answer.session_id, answer.id)
        assert rig.wait(answer).cause == "ModelUnavailable"
        assert not rig.clients
        with rig.store.read() as db:
            assert chat.session(db, answer.session_id).model == legacy
            assert db.execute("SELECT state FROM holds").fetchone()[0] == "released"
    finally:
        rig.host.close()


def test_runner_admit_model_injection_and_unavailable_latch(tmp_path):
    from deploy_workflow.iq.runner import _End

    rig = Rig(tmp_path, {})
    try:
        legacy = "copilot-sol-high"
        answer = rig.ask(QUESTION)
        with rig.store.write() as db:
            db.execute("UPDATE sessions SET model = ?", (legacy,))
        rig.runner.admit_model = holds._require_model
        live = rig.on_loop(lambda: rig.runner._acquire(answer.id))
        assert live is not None and not isinstance(live, _End)
        answer2 = rig.ask("Second question", session_id=answer.session_id)
        rig.runner._last_act(answer.id, answer.session_id, _End("stopped"))
        live2 = rig.on_loop(lambda: rig.runner._acquire(answer2.id))
        assert live2 is not None and not isinstance(live2, _End)

        def deny(_model: str) -> None:
            raise holds.ModelUnavailable("blocked")

        rig.runner.admit_model = deny
        assert rig.host.run(rig.runner._open(live)).result(5) is None
        assert live.outcome() == _End("failed", "ModelUnavailable")
        rig.host.run(rig.runner._send_and_handle(live2, object())).result(5)
        assert live2.outcome() == _End("failed", "ModelUnavailable")
        assert not rig.clients
    finally:
        rig.host.close()


def test_last_act_signature_and_terminal_guard(tmp_path):
    from deploy_workflow.iq.runner import _End

    rig = Rig(tmp_path, {})
    try:
        params = list(inspect.signature(rig.runner._last_act).parameters)
        assert params == ["message_id", "session_id", "end", "send_id"]
        answer = rig.ask(QUESTION)
        sid, mid = answer.session_id, answer.id
        assert rig.runner._last_act(mid, sid, _End("stopped")) == "stopped"
        assert rig.runner._last_act(mid, sid, _End("refused")) is None
        with rig.store.read() as db:
            state, body = db.execute(
                "SELECT state, body FROM messages WHERE id = ?", (mid - 1,)
            ).fetchone()
            assert (state, body) == ("complete", QUESTION)
            hold_state = db.execute(
                "SELECT state FROM holds WHERE message_id = ?", (mid,)
            ).fetchone()[0]
            assert hold_state == "released"
    finally:
        rig.host.close()


def test_readable_pins_uses_explicit_actor(tmp_path):
    rig = Rig(tmp_path, {})
    try:
        seen: list[int] = []
        rig.runner.filter_pins = lambda actor, pins: (seen.append(actor), pins)[1]
        answer = rig.ask(QUESTION)
        with rig.store.read() as db:
            sess = chat.session(db, answer.session_id)
            rig.runner.readable_pins(db, sess)
            rig.runner.readable_pins(db, sess, actor=99)
        assert seen == [sess.owner_id, 99]
    finally:
        rig.host.close()


def test_queue_v1_rewrite_sql_matches_queue_ddl(tmp_path):
    expected = queue_schema._QUEUE.rstrip(";").replace("'", "''")
    assert queue_schema._V1_REWRITE_SQL == (
        f"UPDATE sqlite_schema SET sql = '{expected}' WHERE name = 'queued_messages'"
    )
    rig = Rig(tmp_path, {})
    try:
        install.ensure(tmp_path, queue_schema.FAMILY)
        install.ensure(tmp_path, queue_schema.ACTIVE_FAMILY)
        with rig.store.read() as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        rig.host.close()


def test_maybe_auto_title_ignores_refused_analyst_row(tmp_path):
    from deploy_workflow.iq.spend import Sent

    rig = Rig(tmp_path, {})
    try:
        install.ensure(tmp_path, workbench_schema.FAMILY)
        first = rig.ask(QUESTION)
        sid = first.session_id
        with rig.store.write() as db:
            rig.spend.finish(db, first.id, "stopped", now=NOW)
            chat.purge_refused_turn(db, first.id, now=NOW)
            second = rig.spend.send(
                db,
                chat.session(db, sid),
                rev=chat.session(db, sid).rev,
                text="Fresh credit question",
                pins=(),
                private_pick=False,
                accept_private=False,
                seat_tokens=None,
                now=NOW,
            )
            assert isinstance(second, Sent)
            iq_chat._maybe_auto_title(db, sid, second.analyst.id, "Fresh credit question", NOW)
            assert workbench_schema.get_title(db, sid) == "Fresh credit question"
    finally:
        rig.host.close()
