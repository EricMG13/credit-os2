"""Task 11 acceptance examples for chat state and request ordering."""

import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

import pytest

from deploy_workflow.iq import chat
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.store import Store

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
MODEL = "copilot-luna-xhigh"
WAIT = 5


@pytest.fixture
def store(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    Store(tmp_path)
    return ChatStore(tmp_path)


def _turn(db, session=None):
    if session is None:
        session = chat.new_session(db, 1, MODEL, context_bytes=10, now=NOW)
    _, answer = chat.add_turn(db, session, text="Question", pins=(), raise_private=False, now=NOW)
    hold_id = db.execute(
        """INSERT INTO holds
            (account_id, message_id, month, model, cap, allowance, context_tokens, usd, state)
            VALUES (1, ?, '2026-12', ?, 8, 2, 1050000, '16', 'held') RETURNING id""",
        (answer.id, MODEL),
    ).fetchone()[0]
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, answer.id))
    return session.id, answer.id, hold_id


def _events(db, session_id):
    return [
        tuple(row)
        for row in db.execute(
            "SELECT message_id, kind, body FROM events WHERE session_id = ? ORDER BY seq",
            (session_id,),
        )
    ]


def _authorisations(db, hold_id):
    return [
        tuple(row)
        for row in db.execute(
            "SELECT n, usage_before FROM authorisations WHERE hold_id = ? ORDER BY n", (hold_id,)
        )
    ]


def _started(db):
    session_id, message_id, hold_id = _turn(db)
    assert chat.acquire_generation(db, message_id) == 1
    assert chat.begin_send(db, message_id, 1, 8, now=NOW) is True
    return session_id, message_id, hold_id


@pytest.mark.parametrize(
    ("before", "after", "cause", "rev"),
    [
        ("saved", "sending", None, None),
        ("saved", "failed", "not sent", 3),
        ("saved", "stopped", None, 3),
        ("sending", "streaming", None, 2),
        ("sending", "complete", None, 3),
        ("sending", "stopped", None, 3),
        ("sending", "capped", "cap", 3),
        ("sending", "failed", "ValueError", 3),
        ("sending", "interrupted", None, 3),
        ("streaming", "complete", None, 3),
        ("streaming", "stopped", None, 3),
        ("streaming", "capped", None, 3),
        ("streaming", "failed", "continue in a new chat", 3),
        ("streaming", "interrupted", None, 3),
        ("complete", "streaming", None, None),
        ("interrupted", "sending", None, None),
        ("refused", "sending", None, None),
        ("saved", "complete", None, None),
    ],
)
def test_state_moves_follow_the_table(store, before, after, cause, rev):
    with store.write() as db:
        if before == "refused":
            s = chat.new_session(db, 1, MODEL, context_bytes=10, now=NOW)
            _, answer = chat.refuse_turn(db, s, text="Question", cause="monthly budget", now=NOW)
            session_id, message_id = s.id, answer.id
        else:
            session_id, message_id, _ = _turn(db)
            db.execute("UPDATE messages SET state = ? WHERE id = ?", (before, message_id))

        initial_events = _events(db, session_id)
        if rev is None:
            changes = db.total_changes
            with pytest.raises(ValueError):
                chat.set_state(db, message_id, after, cause=cause, now=NOW)
            assert db.total_changes == changes
            assert chat.transcript(db, session_id)[-1].state == before
            assert chat.session(db, session_id).rev == 2
            assert _events(db, session_id) == initial_events
        else:
            updated = chat.set_state(db, message_id, after, cause=cause, now=NOW)
            assert (updated.state, updated.cause) == (after, cause)
            assert chat.transcript(db, session_id)[-1] == updated
            assert chat.session(db, session_id).rev == rev
            body = f'{{"state":"{after}","rev":{rev}'
            if cause is not None:
                body += f',"cause":"{cause}"'
            assert _events(db, session_id) == [*initial_events, (message_id, "state", body + "}")]


def test_the_first_delta_writes_the_streaming_state_event(store):
    with store.write() as db:
        session_id, message_id, _ = _started(db)
        initial_events = _events(db, session_id)
        first = chat.append_text(db, message_id, "café", now=NOW)
        assert (first.seq, first.message_id, first.kind) == (4, message_id, "delta")
        assert first.body == "café"
        assert _events(db, session_id) == [
            *initial_events,
            (message_id, "state", '{"state":"streaming","rev":2}'),
            (message_id, "delta", "café"),
        ]
        second = chat.append_text(db, message_id, " au lait", now=NOW)
        assert (second.seq, second.kind, second.body) == (5, "delta", " au lait")
        assert _events(db, session_id)[3:] == [
            (message_id, "delta", "café"),
            (message_id, "delta", " au lait"),
        ]
        assert chat.transcript(db, session_id)[-1].body == "café au lait"
        assert chat.session(db, session_id).context_bytes == 31


def test_begin_send_moves_saved_to_sending_once(store):
    with store.write() as db:
        session_id, message_id, hold_id = _turn(db)
        assert chat.acquire_generation(db, message_id) == 1
        for generation, cap in [(0, 8), (1, 0)]:
            changes = db.total_changes
            assert chat.begin_send(db, message_id, generation, cap, now=NOW) is False
            assert db.total_changes == changes

        db.execute("INSERT INTO authorisations VALUES (?, 1, 0)", (hold_id,))
        with pytest.raises(sqlite3.IntegrityError):
            chat.begin_send(db, message_id, 1, 8, now=NOW)
        saved = chat.transcript(db, session_id)[-1]
        assert (saved.state, saved.host_requests) == ("saved", 0)
        assert _events(db, session_id) == [(message_id, "state", '{"state":"saved","rev":2}')]
        db.execute("DELETE FROM authorisations WHERE hold_id = ?", (hold_id,))

        assert chat.begin_send(db, message_id, 1, 8, now=NOW) is True
        message = chat.transcript(db, session_id)[-1]
        assert (message.state, message.host_requests, message.generation) == ("sending", 1, 1)
        assert _authorisations(db, hold_id) == [(1, 0)]
        assert _events(db, session_id) == [
            (message_id, "state", '{"state":"saved","rev":2}'),
            (message_id, "state", '{"state":"sending","rev":2}'),
        ]
        changes = db.total_changes
        assert chat.begin_send(db, message_id, 1, 8, now=NOW) is False
        assert db.total_changes == changes


def test_begin_send_after_a_stop_request_sends_nothing(store):
    with store.write() as db:
        session_id, message_id, hold_id = _turn(db)
        assert chat.acquire_generation(db, message_id) == 1
        events = _events(db, session_id)
        stopped = chat.request_stop(db, session_id)
        assert stopped is not None
        assert (stopped.id, stopped.state, stopped.stop_requested) == (message_id, "saved", True)
        changes = db.total_changes
        assert chat.begin_send(db, message_id, 1, 8, now=NOW) is False
        assert chat.publish_sdk_session(db, message_id, 1, "s1") is False
        assert db.total_changes == changes
        message = chat.transcript(db, session_id)[-1]
        assert (message.state, message.host_requests) == ("saved", 0)
        assert _authorisations(db, hold_id) == []
        assert _events(db, session_id) == events


def test_authorise_is_conditional(store):
    with store.write() as db:
        session_id, message_id, hold_id = _started(db)
        for count, usage in [(2, 1), (3, 3), (4, 4), (5, 5), (6, 7), (7, 8), (8, 9)]:
            db.execute("UPDATE messages SET usage_events = ? WHERE id = ?", (usage, message_id))
            assert chat.authorise(db, message_id, 8) == count
        assert _authorisations(db, hold_id) == [
            (1, 0),
            (2, 1),
            (3, 3),
            (4, 4),
            (5, 5),
            (6, 7),
            (7, 8),
            (8, 9),
        ]
        changes = db.total_changes
        assert chat.authorise(db, message_id, 8) is None
        assert db.total_changes == changes

        chat.set_state(db, message_id, "stopped", now=NOW)
        changes = db.total_changes
        assert chat.authorise(db, message_id, 9) is None
        assert db.total_changes == changes

        _, other, _ = _turn(db, chat.session(db, session_id))
        assert chat.acquire_generation(db, other) == 2
        assert chat.begin_send(db, other, 2, 8, now=NOW) is True
        analyst = chat.transcript(db, session_id)[-2]
        changes = db.total_changes
        assert chat.authorise(db, message_id, 9) is None
        assert chat.authorise(db, analyst.id, 8) is None
        assert db.total_changes == changes


def test_state_setter_cannot_enter_sending_after_stop(store):
    with store.write() as db:
        session_id, message_id, hold_id = _turn(db)
        assert chat.acquire_generation(db, message_id) == 1
    with store.write() as db:
        chat.request_stop(db, session_id)
    with store.write() as db:
        before = _events(db, session_id)
        changes = db.total_changes
        with pytest.raises(ValueError):
            chat.set_state(db, message_id, "sending", now=NOW)
        assert db.total_changes == changes
        message = chat.transcript(db, session_id)[-1]
        assert (message.state, message.host_requests) == ("saved", 0)
        assert _authorisations(db, hold_id) == []
        assert _events(db, session_id) == before


@pytest.mark.parametrize("with_generation", [False, True])
def test_the_first_authorisation_needs_begin_send(store, with_generation):
    with store.write() as db:
        session_id, message_id, hold_id = _turn(db)
        if with_generation:
            assert chat.acquire_generation(db, message_id) == 1
        with pytest.raises(ValueError):
            chat.set_state(db, message_id, "sending", now=NOW)
        # state 'sending' with no counted first request: authorise refuses on host_requests >= 1
        db.execute("UPDATE messages SET state = 'sending' WHERE id = ?", (message_id,))
        changes = db.total_changes
        assert chat.authorise(db, message_id, 8) is None
        assert db.total_changes == changes
        assert chat.transcript(db, session_id)[-1].host_requests == 0
        assert _authorisations(db, hold_id) == []


def test_authorise_rejects_a_stale_generation(store):
    with store.write() as db:
        session_id, message_id, hold_id = _started(db)
        db.execute("UPDATE sessions SET generation = 2 WHERE id = ?", (session_id,))
        changes = db.total_changes
        assert chat.authorise(db, message_id, 8) is None
        assert db.total_changes == changes
        assert _authorisations(db, hold_id) == [(1, 0)]


def test_authorise_counts_while_streaming(store):
    with store.write() as db:
        _, message_id, hold_id = _started(db)
        chat.append_text(db, message_id, "Part", now=NOW)
        assert chat.authorise(db, message_id, 8) == 2
        assert _authorisations(db, hold_id) == [(1, 0), (2, 0)]


def test_a_delta_on_a_message_that_is_not_answering_writes_nothing(store):
    with store.write() as db:
        session_id, message_id, _ = _turn(db)
        changes = db.total_changes
        with pytest.raises(ValueError):
            chat.append_text(db, message_id, "early", now=NOW)
        assert db.total_changes == changes
        assert chat.acquire_generation(db, message_id) == 1
        assert chat.begin_send(db, message_id, 1, 8, now=NOW) is True
        chat.set_state(db, message_id, "complete", now=NOW)
        changes = db.total_changes
        with pytest.raises(ValueError):
            chat.append_text(db, message_id, "late", now=NOW)
        assert db.total_changes == changes
        assert chat.transcript(db, session_id)[-1].body == ""


@pytest.mark.parametrize("published_id", [None, "s1"])
def test_publish_after_the_first_send_changes_nothing(store, published_id):
    with store.write() as db:
        session_id, message_id, _ = _turn(db)
        assert chat.acquire_generation(db, message_id) == 1
        if published_id is not None:
            assert chat.publish_sdk_session(db, message_id, 1, "s1") is True
        assert chat.begin_send(db, message_id, 1, 8, now=NOW) is True
        changes = db.total_changes
        assert chat.publish_sdk_session(db, message_id, 1, "late") is False
        assert db.total_changes == changes
        assert chat.session(db, session_id).sdk_session_id == published_id


def test_authorise_after_a_stop_request_changes_no_row(store):
    with store.write() as db:
        session_id, message_id, hold_id = _started(db)
        events = _events(db, session_id)
        stopped = chat.request_stop(db, session_id)
        assert stopped is not None and stopped.stop_requested
        assert stopped.state == "sending"
        changes = db.total_changes
        assert chat.authorise(db, message_id, 8) is None
        assert db.total_changes == changes
        assert chat.transcript(db, session_id)[-1].host_requests == 1
        assert _authorisations(db, hold_id) == [(1, 0)]
        assert _events(db, session_id) == events


def test_stop_and_authorise_from_two_threads(store):
    def stop(session_id, ready):
        ready.wait(timeout=WAIT)
        with store.write() as db:
            stopped = chat.request_stop(db, session_id)
            assert stopped is not None
            return stopped.host_requests

    def release(message_id, ready):
        ready.wait(timeout=WAIT)
        with store.write() as db:
            return chat.authorise(db, message_id, 8)

    order_counts = {(1, None): 0, (2, 2): 0}
    with ThreadPoolExecutor(max_workers=2) as pool:
        for _ in range(100):
            with store.write() as db:
                session_id, message_id, hold_id = _started(db)
            ready = Barrier(2)
            stop_result = pool.submit(stop, session_id, ready)
            release_result = pool.submit(release, message_id, ready)
            outcome = (stop_result.result(timeout=WAIT), release_result.result(timeout=WAIT))
            assert outcome in order_counts, order_counts
            order_counts[outcome] += 1
            # The Stop transaction saw exactly the authorisations that committed before it.
            with store.read() as db:
                message = chat.transcript(db, session_id)[-1]
                assert (message.stop_requested, message.host_requests) == (True, outcome[0])
                expected = [(1, 0)] if outcome == (1, None) else [(1, 0), (2, 0)]
                assert _authorisations(db, hold_id) == expected


def test_authorise_counts_in_the_store(store, tmp_path):
    with store.write() as db:
        session_id, message_id, hold_id = _started(db)
        assert chat.authorise(db, message_id, 8) == 2
        assert chat.authorise(db, message_id, 8) == 3
    reopened = ChatStore(tmp_path)
    with reopened.read() as db:
        assert chat.transcript(db, session_id)[-1].host_requests == 3
        assert _authorisations(db, hold_id) == [(1, 0), (2, 0), (3, 0)]


def test_a_generation_is_acquired_only_by_the_running_unstopped_saved_message(store):
    with store.write() as db:
        session_id, message_id, _ = _turn(db)
        second_id, second_message, _ = _turn(db)
        assert chat.acquire_generation(db, message_id) == 1
        assert chat.session(db, session_id).generation == 1
        assert chat.transcript(db, session_id)[-1].generation == 1
        assert chat.session(db, second_id).generation == 0
        assert chat.transcript(db, second_id)[-1].generation is None

        assert chat.begin_send(db, message_id, 1, 8, now=NOW) is True
        analyst = chat.transcript(db, session_id)[0]
        chat.request_stop(db, second_id)
        for ignored in (message_id, second_message, analyst.id):
            changes = db.total_changes
            assert chat.acquire_generation(db, ignored) is None
            assert db.total_changes == changes
        chat.set_state(db, second_message, "stopped", now=NOW)
        changes = db.total_changes
        assert chat.acquire_generation(db, second_message) is None
        assert db.total_changes == changes
        assert chat.session(db, session_id).generation == 1
        assert chat.session(db, second_id).generation == 0


def test_a_stale_setup_publishes_nothing(store):
    with store.write() as db:
        session_id, first, first_hold = _turn(db)
        assert chat.acquire_generation(db, first) == 1
        chat.request_stop(db, session_id)
        chat.set_state(db, first, "stopped", now=NOW)
        _, second, second_hold = _turn(db, chat.session(db, session_id))
        assert chat.acquire_generation(db, second) == 2
        assert chat.publish_sdk_session(db, second, 2, "s2") is True

        changes = db.total_changes
        assert chat.publish_sdk_session(db, first, 1, "s1") is False
        assert chat.begin_send(db, first, 1, 8, now=NOW) is False
        assert chat.publish_sdk_session(db, second, 1, "s1") is False
        assert chat.begin_send(db, second, 1, 8, now=NOW) is False
        assert db.total_changes == changes
        session = chat.session(db, session_id)
        second_message = chat.transcript(db, session_id)[-1]
        assert (session.generation, session.sdk_session_id) == (2, "s2")
        assert (second_message.generation, second_message.host_requests) == (2, 0)
        assert _authorisations(db, first_hold) == _authorisations(db, second_hold) == []

        # Match the message's generation alone, then the session's alone.
        db.execute("UPDATE messages SET generation = 3 WHERE id = ?", (second,))
        changes = db.total_changes
        for generation in (2, 3):
            assert chat.publish_sdk_session(db, second, generation, "stale") is False
            assert chat.begin_send(db, second, generation, 8, now=NOW) is False
        assert db.total_changes == changes


def test_recover_marks_by_what_was_sent(store):
    with store.write() as db:
        saved_id, saved, _ = _turn(db)
        sending_id, sending, _ = _started(db)
        streaming_id, streaming, _ = _started(db)
        complete_id, complete, _ = _started(db)
        chat.append_text(db, streaming, "Partial answer", now=NOW)
        chat.append_text(db, complete, "Finished answer", now=NOW)
        finished = chat.set_state(db, complete, "complete", now=NOW)
        saved_events = _events(db, saved_id)
        sending_events = _events(db, sending_id)
        streaming_events = _events(db, streaming_id)
        complete_events = _events(db, complete_id)

    with store.write() as db:
        recovered = chat.recover(db, now=NOW)
        failed = chat.transcript(db, saved_id)[-1]
        interrupted = chat.transcript(db, sending_id)[-1]
        partial = chat.transcript(db, streaming_id)[-1]
        assert recovered == chat.Recovered((failed,), (interrupted, partial))
        assert (failed.state, failed.cause, failed.host_requests) == ("failed", "not sent", 0)
        assert (interrupted.state, interrupted.cause, interrupted.body) == ("interrupted", None, "")
        assert (partial.state, partial.body) == ("interrupted", "Partial answer")
        assert chat.transcript(db, complete_id)[-1] == finished
        assert _events(db, saved_id) == [
            *saved_events,
            (saved, "state", '{"state":"failed","rev":3,"cause":"not sent"}'),
        ]
        assert _events(db, sending_id) == [
            *sending_events,
            (sending, "state", '{"state":"interrupted","rev":3}'),
        ]
        assert _events(db, streaming_id) == [
            *streaming_events,
            (streaming, "state", '{"state":"interrupted","rev":3}'),
        ]
        assert _events(db, complete_id) == complete_events
        assert chat.request_stop(db, complete_id) is None
        changes = db.total_changes
        assert chat.recover(db, now=NOW) == chat.Recovered((), ())
        assert db.total_changes == changes


def test_rev_rises_on_a_turn_and_its_end_not_on_a_delta(store):
    with store.write() as db:
        s = chat.new_session(db, 1, MODEL, context_bytes=10, now=NOW)
        assert s.rev == 1
        session_id, message_id, _ = _turn(db, s)
        assert chat.session(db, session_id).rev == 2
        generation = chat.acquire_generation(db, message_id)
        assert chat.begin_send(db, message_id, generation, 8, now=NOW) is True
        chat.append_text(db, message_id, "First", now=NOW)
        chat.append_text(db, message_id, " second", now=NOW)
        assert chat.session(db, session_id).rev == 2
        chat.set_state(db, message_id, "complete", now=NOW)
        assert chat.session(db, session_id).rev == 3
