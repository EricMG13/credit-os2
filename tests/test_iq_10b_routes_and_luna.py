"""Offline IQ admission and refusal controls from Wave 1."""

import pytest
from test_iq_runner import NOW, Rig

from deploy_workflow.iq import chat, holds, install, workbench_schema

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
                ("refused", ""),
                ("refused", ""),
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
