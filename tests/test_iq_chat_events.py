"""Task 12 acceptance examples for IQ event replay, waiting and Admin reads."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Condition, Event
from time import monotonic

import pytest

from deploy_workflow.iq import chat
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.store import Store

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
MODEL = "copilot-luna-xhigh"
WAIT = 0.5


@pytest.fixture
def store(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    Store(tmp_path)
    return ChatStore(tmp_path)


@pytest.fixture
def sleeping(monkeypatch):
    entered_wait = Event()

    class ObservedCondition(Condition):
        def wait(self, timeout=None):
            entered_wait.set()
            return super().wait(timeout)

    monkeypatch.setattr(chat, "Condition", ObservedCondition)
    return entered_wait


def _session(db, *, label="public"):
    return chat.new_session(db, 1, MODEL, context_bytes=0, label=label, now=NOW)


def _refuse(db, session_id):
    return chat.refuse_turn(
        db, chat.session(db, session_id), text="Question", cause="monthly budget", now=NOW
    )


def test_event_seq_rises_by_one_per_session(store):
    with store.write() as db:
        first, second = _session(db), _session(db)
        for session_id in (first.id, second.id, first.id):
            _refuse(db, session_id)
        chat.raise_label(db, second.id, now=NOW)
        _refuse(db, first.id)

    with store.read() as db:
        first_events = chat.events_after(db, first.id, 0).events
        second_events = chat.events_after(db, second.id, 0).events
        assert [event.seq for event in first_events] == [1, 2, 3]
        assert [event.seq for event in second_events] == [1, 2]
        assert second_events[-1] == chat.Event(2, None, "notice", "This chat is now private.")
        assert chat.last_seq(db, first.id) == 3
        assert chat.last_seq(db, second.id) == 2


def test_events_after_is_exclusive_ordered_and_capped(store):
    with store.write() as db:
        s = _session(db)
        assert chat.last_seq(db, s.id) == 0
        db.executemany(
            "INSERT INTO events (session_id, seq, kind, body, at) VALUES (?, ?, 'notice', ?, ?)",
            [(s.id, seq, f"Notice {seq}", NOW.isoformat()) for seq in range(1, 502)],
        )

    with store.read() as db:
        skipped = chat.events_after(db, s.id, 3)
        assert [event.seq for event in skipped.events] == list(range(4, 502))
        assert (skipped.last_seq, skipped.more) == (501, False)
        first = chat.events_after(db, s.id, 0)
        assert [event.seq for event in first.events] == list(range(1, 501))
        assert (first.last_seq, first.more) == (500, True)
        second = chat.events_after(db, s.id, 500)
        assert second == chat.Batch((chat.Event(501, None, "notice", "Notice 501"),), 501, False)
        assert chat.events_after(db, s.id, 501) == chat.Batch((), 501, False)
        assert chat.events_after(db, s.id, 505) == chat.Batch((), 505, False)
        assert chat.last_seq(db, s.id) == 501


def test_an_event_commits_with_the_change_it_reports(store):
    with store.write() as db:
        s = _session(db)

    with store.write() as db:
        _, answer = _refuse(db, s.id)
        with store.read() as reader:
            assert chat.session(reader, s.id).rev == 1
            assert chat.transcript(reader, s.id) == ()
            assert chat.events_after(reader, s.id, 0) == chat.Batch((), 0, False)

    with store.read() as db:
        refusal = chat.Event(
            1, answer.id, "state", '{"state":"refused","rev":2,"cause":"monthly budget"}'
        )
        committed = chat.Batch((refusal,), 1, False)
        assert chat.events_after(db, s.id, 0) == committed
        assert chat.transcript(db, s.id)[-1] == answer
        assert chat.session(db, s.id).rev == 2

    with pytest.raises(RuntimeError, match="rollback"), store.write() as db:
        _refuse(db, s.id)
        assert chat.last_seq(db, s.id) == 2
        raise RuntimeError("rollback")

    with store.read() as db:
        assert chat.events_after(db, s.id, 0) == committed
        assert chat.transcript(db, s.id)[-1] == answer
        assert chat.session(db, s.id).rev == 2


def _send(db, message_id):
    hold_id = db.execute(
        """INSERT INTO holds
            (account_id, message_id, month, model, cap, allowance, context_tokens, usd, state)
            VALUES (1, ?, '2026-12', ?, 8, 2, 1050000, '16', 'held') RETURNING id""",
        (message_id, MODEL),
    ).fetchone()[0]
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, message_id))
    generation = chat.acquire_generation(db, message_id)
    assert chat.begin_send(db, message_id, generation, 8, now=NOW) is True


def test_a_finished_message_holds_its_whole_body(store):
    with store.write() as db:
        s = _session(db)
        _, answer = chat.add_turn(db, s, text="Question", pins=(), raise_private=False, now=NOW)
        _send(db, answer.id)
        chat.append_text(db, answer.id, "A café", now=NOW)
        chat.append_text(db, answer.id, " opens.", now=NOW)
        chat.set_state(db, answer.id, "complete", now=NOW)

    with store.read() as db:
        finished = chat.transcript(db, s.id)[-1]
        assert (finished.state, finished.body) == ("complete", "A café opens.")
        assert chat.events_after(db, s.id, 5) == chat.Batch(
            (chat.Event(6, answer.id, "state", '{"state":"complete","rev":3}'),), 6, False
        )


def test_a_bump_between_the_read_and_the_wait_is_not_lost():
    waiters = chat.Waiters()
    seen = waiters.generation("first")
    assert seen == 0
    waiters.bump("first")
    started = monotonic()
    assert waiters.wait("first", seen, WAIT) == 1
    assert monotonic() - started < WAIT / 2


def test_wait_returns_at_its_bound():
    waiters = chat.Waiters()
    waiters.bump("first")
    started = monotonic()
    assert waiters.wait("first", 1, 0.05) == 1
    assert 0.04 <= monotonic() - started < WAIT


def _poll_next(store, waiters, session_id, after):
    seen = waiters.generation(session_id)
    with store.read() as db:
        assert chat.events_after(db, session_id, after) == chat.Batch((), after, False)
    changed = waiters.wait(session_id, seen, WAIT)
    with store.read() as db:
        return changed, chat.events_after(db, session_id, after)


def test_waiting_holds_no_transaction(store, sleeping):
    with store.write() as db:
        s = _session(db)
    waiters = chat.Waiters()
    with ThreadPoolExecutor(max_workers=1) as pool:
        for seq in range(1, 101):
            sleeping.clear()
            pending = pool.submit(_poll_next, store, waiters, s.id, seq - 1)
            assert sleeping.wait(timeout=WAIT)
            with store.write() as db:
                _, answer = _refuse(db, s.id)
            assert not pending.done()
            waiters.bump(s.id)
            changed, batch = pending.result(timeout=WAIT)
            assert changed == seq
            assert (batch.last_seq, batch.more) == (seq, False)
            assert [(event.seq, event.message_id) for event in batch.events] == [(seq, answer.id)]


def test_two_sessions_do_not_wake_each_other(sleeping):
    waiters = chat.Waiters()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(waiters.wait, "first", 0, WAIT)
        assert sleeping.wait(timeout=WAIT)
        sleeping.clear()
        waiters.bump("second")
        assert sleeping.wait(timeout=WAIT)
        assert not pending.done()
        assert waiters.generation("second") == 1
        assert waiters.generation("first") == 0
        waiters.bump("first")
        assert pending.result(timeout=WAIT) == 1


def test_a_fifth_waiter_is_not_admitted():
    waiters = chat.Waiters()
    assert [waiters.enter(7) for _ in range(4)] == [True, True, True, True]
    assert waiters.enter(7) is False
    assert waiters.enter(8) is True
    waiters.leave(7)
    assert waiters.enter(7) is True
    assert waiters.enter(7) is False


def test_global_waiter_ceiling_rejects_beyond_limit():
    waiters = chat.Waiters()
    admitted = [waiters.enter(account_id) for account_id in range(1, 4) for _ in range(4)]
    assert admitted == [True] * 12
    assert waiters.enter(99) is False
    waiters.leave(1)
    assert waiters.enter(99) is True
    assert waiters.enter(100) is False


def test_admin_read_is_logged_and_listed(store):
    later = datetime(2026, 12, 17, 10, tzinfo=UTC)
    with store.write() as db:
        s = _session(db, label="private")
        other = _session(db, label="private")
        chat.log_admin_read(db, 7, s.id, "Review the transcript", now=NOW)
        chat.log_admin_read(db, 7, s.id, "Review the transcript", now=later)
        chat.log_admin_read(db, 8, other.id, "Check a separate chat", now=later)

    with store.read() as db:
        assert chat.admin_reads(db, s.id) == (
            chat.AdminRead(7, "2026-12-17T09:00:00+00:00", "Review the transcript"),
            chat.AdminRead(7, "2026-12-17T10:00:00+00:00", "Review the transcript"),
        )
        assert chat.admin_reads(db, other.id) == (
            chat.AdminRead(8, "2026-12-17T10:00:00+00:00", "Check a separate chat"),
        )
