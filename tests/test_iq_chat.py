"""Acceptance examples for IQ chat records, sessions and turns."""

import os
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier

import pytest

from deploy_workflow.accounts.store import StoreError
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


def _session(store):
    with store.write() as db:
        return chat.new_session(db, 1, MODEL, context_bytes=1234, now=NOW)


def _turn(db, session, *, text="What is a covenant?", private=False):
    return chat.add_turn(db, session, text=text, pins=(), raise_private=private, now=NOW)


def _events(db, session_id):
    return [
        tuple(row)
        for row in db.execute(
            "SELECT seq, message_id, kind, body FROM events WHERE session_id = ? ORDER BY seq",
            (session_id,),
        )
    ]


def test_new_session_is_public_open_rev_1_and_holds_its_starting_context(store):
    session = _session(store)
    assert re.fullmatch(r"[0-9a-f]{32}", session.id)
    with store.write() as db:
        other = chat.new_session(db, 2, MODEL, context_bytes=9, label="private", now=NOW)
    with store.read() as db:
        saved = chat.session(db, session.id)
        assert saved == session
        assert (saved.label, saved.state, saved.rev, saved.generation) == ("public", "open", 1, 0)
        assert (saved.owner_id, saved.model, saved.context_bytes) == (1, MODEL, 1234)
        assert saved.sdk_session_id is None
        assert saved.source_id is None
        assert chat.sessions_of(db, 1) == (saved,)
        assert chat.sessions_of(db, 2) == (other,)
        with pytest.raises(chat.Missing):
            chat.session(db, "missing")


def test_add_turn_saves_both_rows_and_one_state_event(store):
    session = _session(store)
    with store.write() as db:
        chat.check_turn(db, session, rev=1)
        analyst, answer = _turn(db, session, text="café")
    with store.read() as db:
        assert chat.transcript(db, session.id) == (analyst, answer)
        assert (analyst.seq, analyst.role, analyst.state, analyst.body) == (
            1,
            "analyst",
            "complete",
            "café",
        )
        assert (answer.seq, answer.role, answer.state, answer.body) == (2, "assistant", "saved", "")
        saved = chat.session(db, session.id)
        assert (saved.rev, saved.context_bytes) == (2, 1239)
        assert _events(db, session.id) == [(1, answer.id, "state", '{"state":"saved","rev":2}')]


def test_an_old_rev_stores_nothing(store):
    stale = _session(store)
    with store.write() as db:
        db.execute("UPDATE sessions SET rev = 2 WHERE id = ?", (stale.id,))
    with pytest.raises(chat.RevConflict) as error, store.write() as db:
        chat.check_turn(db, stale, rev=1)
        _turn(db, stale, private=True)
    assert error.value.rev == 2
    with store.read() as db:
        assert chat.transcript(db, stale.id) == ()
        assert _events(db, stale.id) == []
        assert chat.session(db, stale.id).label == "public"


@pytest.mark.parametrize("refuse", [False, True])
def test_turn_writes_refuse_a_stale_session(store, refuse):
    stale = _session(store)
    with store.write() as db:
        db.execute("UPDATE sessions SET rev = 2 WHERE id = ?", (stale.id,))
    with pytest.raises(chat.RevConflict) as error, store.write() as db:
        if refuse:
            chat.refuse_turn(db, stale, text="x", cause="monthly budget", now=NOW)
        else:
            _turn(db, stale, private=True)
    assert error.value.rev == 2
    with store.read() as db:
        assert chat.transcript(db, stale.id) == ()
        assert _events(db, stale.id) == []
        assert (chat.session(db, stale.id).label, chat.session(db, stale.id).rev) == ("public", 2)


def test_a_stale_session_is_refused_after_another_turn_commits(store):
    stale = _session(store)
    with store.write() as db:
        _turn(db, stale)
        db.execute("UPDATE messages SET state = 'complete' WHERE session_id = ?", (stale.id,))
    with pytest.raises(chat.RevConflict) as error, store.write() as db:
        _turn(db, stale)
    assert error.value.rev == 2
    with store.read() as db:
        assert len(chat.transcript(db, stale.id)) == 2
        assert chat.session(db, stale.id).rev == 2


def test_a_second_turn_while_an_answer_runs_is_refused(store, monkeypatch):
    session = _session(store)
    with store.write() as db:
        chat.check_turn(db, session, rev=1)
        first_turn = _turn(db, session)
    with store.read() as db:
        current = chat.session(db, session.id)
        with pytest.raises(chat.Running):
            chat.check_turn(db, current, rev=2)
    monkeypatch.setattr(chat, "check_turn", lambda *_args, **_kwargs: None)
    with pytest.raises(sqlite3.IntegrityError, match=r"UNIQUE.*messages\.session_id"):
        with store.write() as db:
            chat.check_turn(db, current, rev=2)
            _turn(db, current)
    with store.read() as db:
        assert chat.transcript(db, session.id) == first_turn
        assert chat.session(db, session.id).rev == 2
        assert len(_events(db, session.id)) == 1


def test_unique_index_rejection_leaves_no_session_changes(store):
    s = _session(store)
    with store.write() as db:
        first_turn = _turn(db, s, text="café")
    with store.write() as db:
        current = chat.session(db, s.id)
        with pytest.raises(sqlite3.IntegrityError, match=r"UNIQUE.*messages\.session_id"):
            _turn(db, current, text="Next", private=True)
        saved = chat.session(db, s.id)
        assert (saved.rev, saved.label) == (2, "public")
    with store.read() as db:
        saved = chat.session(db, s.id)
        assert (saved.rev, saved.context_bytes, saved.label) == (2, 1239, "public")
        assert chat.transcript(db, s.id) == first_turn
        assert [event[2] for event in _events(db, s.id)] == ["state"]


@pytest.mark.parametrize(
    ("bad", "error"),
    [
        ("naive_now", StoreError),
        ("cause", sqlite3.IntegrityError),
        ("pin", TypeError),
        ("kind", ValueError),
        ("opening", ValueError),
    ],
)
def test_a_turn_that_raises_leaves_nothing_even_when_caught(store, bad, error):
    s = _session(store)
    calls = {
        "naive_now": lambda db: chat.add_turn(
            db, s, text="x", pins=(), raise_private=True, now=NOW.replace(tzinfo=None)
        ),
        "cause": lambda db: chat.refuse_turn(db, s, text="x", cause="other", now=NOW),
        "pin": lambda db: chat.add_turn(
            db, s, text="x", pins=({"key": "k"},), raise_private=False, now=NOW
        ),
        "kind": lambda db: chat.add_turn(
            db, s, text="x", pins=(), raise_private=False, kind="other", now=NOW
        ),
        "opening": lambda db: chat.add_turn(
            db, s, text="x", pins=(), raise_private=False, kind="opening", now=NOW
        ),
    }
    with store.write() as db:
        with pytest.raises(error):
            calls[bad](db)
    with store.read() as db:
        saved = chat.session(db, s.id)
        assert (saved.rev, saved.label, saved.context_bytes) == (1, "public", 1234)
        assert chat.transcript(db, s.id) == ()
        assert _events(db, s.id) == []


def test_rev_is_compared_before_running_and_closed(store):
    running = _session(store)
    archived = _session(store)
    with store.write() as db:
        _turn(db, running)
        db.execute("UPDATE sessions SET state = 'archived', rev = 2 WHERE id = ?", (archived.id,))
    with store.read() as db:
        for session_id in (running.id, archived.id):
            current = chat.session(db, session_id)
            with pytest.raises(chat.RevConflict) as error:
                chat.check_turn(db, current, rev=1)
            assert error.value.rev == 2
        with pytest.raises(chat.Closed):
            chat.check_turn(db, chat.session(db, archived.id), rev=2)


def test_closed_is_checked_before_running(store):
    s = _session(store)
    with store.write() as db:
        _turn(db, s)
        db.execute("UPDATE sessions SET state = 'archived' WHERE id = ?", (s.id,))
    with store.read() as db, pytest.raises(chat.Closed):
        chat.check_turn(db, chat.session(db, s.id), rev=2)


def test_seq_counts_within_each_session(store):
    first, second = _session(store), _session(store)
    with store.write() as db:
        _turn(db, first, private=True)
        analyst, answer = _turn(db, second)
        assert (analyst.seq, answer.seq) == (1, 2)
        assert [event[0] for event in _events(db, second.id)] == [1]


def test_two_threads_add_one_turn(store):
    def send(session_id, ready):
        ready.wait(timeout=WAIT)
        try:
            with store.write() as db:
                current = chat.session(db, session_id)
                chat.check_turn(db, current, rev=1)
                _turn(db, current)
        except chat.RevConflict as error:
            return error.rev
        return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        for _ in range(100):
            session = _session(store)
            ready = Barrier(2)
            results = [pool.submit(send, session.id, ready) for _ in range(2)]
            assert {result.result(timeout=WAIT) for result in results} == {None, 2}
            with store.read() as db:
                rows = chat.transcript(db, session.id)
                assert [row.state for row in rows] == ["complete", "saved"]
                assert chat.session(db, session.id).rev == 2
                assert len(_events(db, session.id)) == 1


def test_add_and_refuse_race_one_wins(store):
    def send(session_id, ready, refuse):
        ready.wait(timeout=WAIT)
        try:
            with store.write() as db:
                current = chat.session(db, session_id)
                chat.check_turn(db, current, rev=1)
                if refuse:
                    chat.refuse_turn(db, current, text="x", cause="monthly budget", now=NOW)
                else:
                    _turn(db, current, private=True)
        except chat.RevConflict as error:
            return error.rev
        return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        for _ in range(100):
            s = _session(store)
            ready = Barrier(2)
            results = [pool.submit(send, s.id, ready, refuse) for refuse in (False, True)]
            assert {result.result(timeout=WAIT) for result in results} == {None, 2}
            with store.read() as db:
                assert chat.session(db, s.id).rev == 2
                events = _events(db, s.id)
                assert [event[0] for event in events] == list(range(1, len(events) + 1))
                assert [event[2] for event in events].count("state") == 1


def test_accepting_private_raises_rev_once(store):
    session = _session(store)
    with store.write() as db:
        analyst, answer = _turn(db, session, private=True)
    with store.read() as db:
        saved = chat.session(db, session.id)
        assert (saved.label, saved.rev) == ("private", 2)
        assert chat.transcript(db, session.id) == (analyst, answer)
        events = _events(db, session.id)
        assert [event[0] for event in events] == [1, 2]
        assert [event[1:] for event in events if event[2] == "state"] == [
            (answer.id, "state", '{"state":"saved","rev":2}')
        ]
        assert [event[2] for event in events].count("notice") == 1


@pytest.mark.parametrize(
    "cause", ["monthly budget", "charge above its hold", "too long for its model"]
)
def test_a_refused_turn_is_stored_with_no_hold(store, cause):
    session = _session(store)
    with store.write() as db:
        analyst, answer = chat.refuse_turn(db, session, text="café", cause=cause, now=NOW)
    with store.read() as db:
        assert chat.transcript(db, session.id) == (analyst, answer)
        assert (analyst.seq, analyst.role, analyst.body) == (1, "analyst", "café")
        assert (answer.seq, answer.role, answer.body) == (2, "assistant", "")
        assert [(row.state, row.cause, row.hold_id) for row in (analyst, answer)] == [
            ("refused", cause, None),
            ("refused", cause, None),
        ]
        assert tuple(db.execute("SELECT id FROM holds")) == ()
        saved = chat.session(db, session.id)
        assert (saved.rev, saved.context_bytes) == (2, 1234)
        assert _events(db, session.id) == [
            (1, answer.id, "state", '{"state":"refused","rev":2,"cause":"' + cause + '"}')
        ]
    with store.write() as db:
        chat.check_turn(db, saved, rev=2)
        next_analyst, next_answer = _turn(db, saved)
        assert (next_analyst.seq, next_answer.seq, next_answer.state) == (3, 4, "saved")
        assert _events(db, session.id)[1] == (
            2,
            next_answer.id,
            "state",
            '{"state":"saved","rev":3}',
        )


def test_a_label_rises_once(store):
    session = _session(store)
    with store.write() as db:
        assert chat.raise_label(db, session.id, now=NOW) is True
        events = _events(db, session.id)
        assert len(events) == 1
        seq, message_id, kind, body = events[0]
        assert (seq, message_id, kind) == (1, None, "notice")
        assert body.endswith(".") and "private" in body.lower()
    with store.write() as db:
        statements = []
        db.set_trace_callback(statements.append)
        before = db.total_changes
        assert chat.raise_label(db, session.id, now=NOW) is False
        assert db.total_changes == before
        assert db.execute("SELECT changes()").fetchone()[0] == 0
        assert not any(statement.lstrip().upper().startswith("INSERT") for statement in statements)
        assert _events(db, session.id) == events
        assert chat.session(db, session.id).label == "private"


def test_repeat_label_test_detects_an_earlier_update(store, monkeypatch):
    original = chat.raise_label

    def write_before_retry(db, session_id, *, now):
        db.execute(
            "UPDATE sessions SET rev = rev + 1 WHERE id = ? AND label = 'private'",
            (session_id,),
        )
        return original(db, session_id, now=now)

    monkeypatch.setattr(chat, "raise_label", write_before_retry)
    with pytest.raises(AssertionError):
        test_a_label_rises_once(store)


def test_a_label_raise_that_raises_leaves_the_label(store):
    s = _session(store)
    with store.write() as db:
        with pytest.raises(StoreError):
            chat.raise_label(db, s.id, now=NOW.replace(tzinfo=None))
    with store.read() as db:
        assert chat.session(db, s.id).label == "public"
        assert _events(db, s.id) == []


def test_one_statement_sets_the_label():
    iq_dir = Path(chat.__file__).parent
    sources = [(path.name, path.read_text(encoding="utf-8")) for path in iq_dir.rglob("*.py")]
    update_label = re.compile(r'(?is)UPDATE\s+sessions\s+SET\b[^;"]*?\blabel\s*=')
    assert sum(len(update_label.findall(source)) for _, source in sources) == 1
    matches = [
        (name, match.group())
        for name, source in sources
        for match in re.finditer(r"SET\s+label\b[^\n]*(?:\n[^\n]*WHERE[^\n]*)?", source)
    ]
    assert len(matches) == 1
    name, statement = matches[0]
    assert name == "chat.py"
    assert re.search(r"\bWHERE\b.*\blabel\s*=\s*'public'", statement, re.DOTALL)


def test_pins_are_the_sessions_messages_pins(store):
    session = _session(store)
    other = _session(store)
    public = chat.Pin("id:xp", "P2", "digest-1", "public")
    private = chat.Pin("id:xq", "Q1", "digest-2", "private")
    with store.write() as db:
        chat.add_turn(db, other, text="Other", pins=(private,), raise_private=True, now=NOW)
        analyst, answer = chat.add_turn(
            db, session, text="First", pins=(public,), raise_private=False, now=NOW
        )
        assert analyst.pins == ()
        assert answer.pins == (public,)
        assert chat.pins(db, session.id) == (public,)
        db.execute("UPDATE messages SET state = 'complete' WHERE id = ?", (answer.id,))
        host, summary = chat.add_turn(
            db,
            chat.session(db, session.id),
            text="Second",
            pins=(private,),
            raise_private=True,
            kind="summary",
            now=NOW,
        )
        assert (host.role, host.kind, summary.kind) == ("host", "summary", "summary")
        assert host.pins == ()
    with store.read() as db:
        assert chat.pins(db, session.id) == (public, private)
        assert chat.pins(db, other.id) == (private,)
