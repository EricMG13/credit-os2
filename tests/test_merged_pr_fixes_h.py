"""Regression tests for merged-PR review findings 9 and 11 (group H)."""

import os
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from deploy_workflow.iq import chat
from deploy_workflow.iq.chat import Labelled
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.labels import Held, Released, release
from deploy_workflow.iq.spend import Hold
from deploy_workflow.iq.store import Store

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
MODEL = "copilot-luna-xhigh"


@pytest.fixture
def store(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    Store(tmp_path)
    return ChatStore(tmp_path)


def _saved_turn(db):
    session = chat.new_session(db, 1, MODEL, context_bytes=10, now=NOW)
    _, answer = chat.add_turn(db, session, text="Question", pins=(), raise_private=False, now=NOW)
    hold_id = db.execute(
        """INSERT INTO holds
            (account_id, message_id, month, model, cap, allowance, context_tokens, usd, state)
            VALUES (1, ?, '2026-12', ?, 2, 2, 1050000, '16', 'held') RETURNING id""",
        (answer.id, MODEL),
    ).fetchone()[0]
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, answer.id))
    return session.id, answer.id, hold_id


def _hold(message_id, hold_id):
    return Hold(
        id=hold_id,
        account_id=1,
        message_id=message_id,
        month="2026-12",
        model=MODEL,
        cap=2,
        allowance=2,
        context_tokens=1_050_000,
        usd=Decimal(16),
        settled_usd=None,
        first_settled_at=None,
        state="held",
        forced=False,
    )


def test_release_uses_the_stored_cap_not_the_callers_copy(store):
    # finding 9: stored cap is 2, both requests used; a Hold claiming cap=1000 must not pass
    with store.write() as db:
        session_id, message_id, hold_id = _saved_turn(db)
        generation = chat.acquire_generation(db, message_id)
        assert chat.begin_send(db, message_id, generation, 2, now=NOW) is True
        assert chat.authorise(db, message_id, 2) == 2
        forged = replace(_hold(message_id, hold_id), cap=1000)
        result = release(db, session_id, message_id, Labelled("Example P", "public"), forged)
        assert result == Held("cap")
        assert not isinstance(result, Released)


def test_set_state_cannot_enter_sending(store):
    # finding 11: saved -> sending must go through begin_send, which counts the first request
    with store.write() as db:
        session_id, message_id, _ = _saved_turn(db)
        changes = db.total_changes
        with pytest.raises(ValueError):
            chat.set_state(db, message_id, "sending", now=NOW)
        assert db.total_changes == changes
        message = chat.transcript(db, session_id)[-1]
        assert (message.state, message.host_requests) == ("saved", 0)
