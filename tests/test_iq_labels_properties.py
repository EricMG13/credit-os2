"""Property check: no tool result moves the label, and no private text reaches a public chat."""

import os
import tempfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from deploy_workflow.iq import chat
from deploy_workflow.iq.chat import Labelled
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.labels import Released, release
from deploy_workflow.iq.spend import Hold
from deploy_workflow.iq.store import Store

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
MODEL = "copilot-luna-xhigh"
STEPS = st.one_of(
    st.tuples(st.just("turn"), st.booleans()),
    st.tuples(st.just("raise"), st.just(False)),
    st.tuples(st.just("release"), st.sampled_from(("public", "private"))),
)


def _start(db, session_id):
    session = chat.session(db, session_id)
    _, answer = chat.add_turn(db, session, text="Question", pins=(), raise_private=False, now=NOW)
    return _send(db, answer.id)


def _send(db, message_id):
    hold_id = db.execute(
        """INSERT INTO holds
            (account_id, message_id, month, model, cap, allowance, context_tokens, usd, state)
            VALUES (1, ?, '2026-12', ?, 100, 2, 1050000, '16', 'held') RETURNING id""",
        (message_id, MODEL),
    ).fetchone()[0]
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, message_id))
    generation = chat.acquire_generation(db, message_id)
    assert chat.begin_send(db, message_id, generation, 100, now=NOW) is True
    return message_id, Hold(
        hold_id,
        1,
        message_id,
        "2026-12",
        MODEL,
        100,
        2,
        1_050_000,
        Decimal("16"),
        None,
        None,
        "held",
        False,
    )


@settings(max_examples=200, derandomize=True, deadline=None)
@given(steps=st.lists(STEPS, max_size=25))
def test_the_label_only_rises_and_private_text_never_reaches_a_public_chat(steps):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        root.chmod(0o700)
        if os.name == "nt":
            os.environ["LOCALAPPDATA"] = tmp
        Store(root)
        with ChatStore(root).write() as db:
            session_id = chat.new_session(db, 1, MODEL, context_bytes=0, now=NOW).id
            message_id, hold = _start(db, session_id)
            raised = False
            previous = "public"
            for kind, arg in steps:
                label = chat.session(db, session_id).label
                if kind == "turn":
                    chat.set_state(db, message_id, "complete", now=NOW)
                    _, answer = chat.add_turn(
                        db,
                        chat.session(db, session_id),
                        text="Q",
                        pins=(),
                        raise_private=arg,
                        now=NOW,
                    )
                    message_id, hold = _send(db, answer.id)
                    raised = raised or arg
                elif kind == "raise":
                    chat.raise_label(db, session_id, now=NOW)
                    raised = True
                else:
                    outcome = release(db, session_id, message_id, Labelled("t", arg), hold)
                    if isinstance(outcome, Released):
                        assert not (arg == "private" and label == "public")
                after = chat.session(db, session_id).label
                assert not (previous == "private" and after == "public")
                assert after == ("private" if raised else "public")
                previous = after
