"""Property checks for per-session IQ event sequences and replay."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from hypothesis import example, given, settings
from hypothesis import strategies as st

from deploy_workflow.iq import chat
from deploy_workflow.iq.chat_schema import DDL

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
MODEL = "copilot-luna-xhigh"


def _send(db, session_id, message_id):
    hold_id = db.execute(
        """INSERT INTO holds
            (account_id, message_id, month, model, cap, allowance, context_tokens, usd, state)
            VALUES (1, ?, '2026-12', ?, 8, 2, 1050000, '16', 'held') RETURNING id""",
        (message_id, MODEL),
    ).fetchone()[0]
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, message_id))
    generation = chat.acquire_generation(db, message_id)
    assert chat.begin_send(db, message_id, generation, 8, now=NOW) is True
    return next(m for m in chat.transcript(db, session_id) if m.id == message_id)


def _apply(db, s, action, answer):
    if action == "notice":
        chat.raise_label(db, s.id, now=NOW)
        return answer, int(s.label == "public")
    if answer is None and action in ("turn", "refusal"):
        if action == "refusal":
            chat.refuse_turn(db, s, text="Question", cause="monthly budget", now=NOW)
        else:
            _, answer = chat.add_turn(db, s, text="Question", pins=(), raise_private=False, now=NOW)
        return answer, 1
    if answer is not None:
        if action == "send" and answer.state == "saved":
            return _send(db, s.id, answer.id), 1
        if action == "delta" and answer.state in ("sending", "streaming"):
            chat.append_text(db, answer.id, "Text", now=NOW)
            return chat.transcript(db, s.id)[-1], 2 if answer.state == "sending" else 1
        if action == "finish":
            terminal = "stopped" if answer.state == "saved" else "complete"
            chat.set_state(db, answer.id, terminal, now=NOW)
            return None, 1
    return answer, 0


def _check_replay(db, session_id, count, after, limit):
    rows = db.execute(
        "SELECT seq, message_id, kind, body FROM events WHERE session_id = ? ORDER BY seq",
        (session_id,),
    )
    expected = [tuple(row) for row in rows]
    assert [row[0] for row in expected] == list(range(1, count + 1))
    assert chat.last_seq(db, session_id) == count

    cursor = after
    for offset in range(after, max(after + 1, count), limit):
        batch = chat.events_after(db, session_id, cursor, limit)
        page = expected[offset : offset + limit]
        assert [(e.seq, e.message_id, e.kind, e.body) for e in batch.events] == page
        assert batch.last_seq == (page[-1][0] if page else cursor)
        assert batch.more is (offset + limit < count)
        cursor = batch.last_seq
    assert cursor == max(after, count)


@settings(max_examples=199, derandomize=True)
@given(
    actions=st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=2),
            st.sampled_from(("turn", "refusal", "send", "delta", "finish", "notice")),
        ),
        max_size=45,
    ),
    after=st.integers(min_value=0, max_value=45),
    limit=st.integers(min_value=1, max_value=7),
)
@example(
    actions=[
        (0, "turn"),
        (1, "refusal"),
        (2, "notice"),
        (0, "send"),
        (1, "turn"),
        (0, "delta"),
        (1, "send"),
        (1, "delta"),
        (0, "delta"),
        (0, "finish"),
        (2, "refusal"),
        (1, "finish"),
    ],
    after=1,
    limit=2,
)
def test_each_sessions_events_replay_exactly_once_in_order(actions, after, limit):
    with closing(sqlite3.connect(":memory:")) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN")
        for statement in DDL:
            db.execute(statement)
        sessions = [chat.new_session(db, 1, MODEL, context_bytes=0, now=NOW) for _ in range(3)]
        counts = [0, 0, 0]
        answers = [None, None, None]
        for index, action in actions:
            current = chat.session(db, sessions[index].id)
            answers[index], added = _apply(db, current, action, answers[index])
            counts[index] += added

        for s, count in zip(sessions, counts, strict=True):
            _check_replay(db, s.id, count, after, limit)
