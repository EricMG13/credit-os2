"""Task 20 acceptance examples for the release function."""

import json
import os
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from deploy_workflow.iq import chat, holds
from deploy_workflow.iq.chat import Cite, Labelled
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.labels import FILE_REPLACED, LABEL_CAUSE, Held, Released, release
from deploy_workflow.iq.spend import TOO_LONG, Hold
from deploy_workflow.iq.store import Store

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
LUNA = "copilot-luna-xhigh"
OPUS = "copilot-opus-high"
CEILING = 1_050_000


@pytest.fixture
def store(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    Store(tmp_path)
    return ChatStore(tmp_path)


def _hold(message_id, model, hold_id):
    return Hold(
        id=hold_id,
        account_id=1,
        message_id=message_id,
        month="2026-12",
        model=model,
        cap=8,
        allowance=2,
        context_tokens=CEILING,
        usd=Decimal(16),
        settled_usd=None,
        first_settled_at=None,
        state="held",
        forced=False,
    )


def _started(db, *, model=LUNA, context=10, private=False, session=None):
    if session is None:
        session = chat.new_session(db, 1, model, context_bytes=context, now=NOW)
    _, answer = chat.add_turn(db, session, text="Question", pins=(), raise_private=private, now=NOW)
    hold_id = db.execute(
        """INSERT INTO holds
            (account_id, message_id, month, model, cap, allowance, context_tokens, usd, state)
            VALUES (1, ?, '2026-12', ?, 8, 2, 1050000, '16', 'held') RETURNING id""",
        (answer.id, model),
    ).fetchone()[0]
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, answer.id))
    generation = chat.acquire_generation(db, answer.id)
    assert chat.begin_send(db, answer.id, generation, 8, now=NOW) is True
    # the turn's own bytes are counted by add_turn; the examples fix the context exactly
    db.execute("UPDATE sessions SET context_bytes = ? WHERE id = ?", (context, session.id))
    return session.id, answer.id, _hold(answer.id, model, hold_id)


def _rows(db):
    return [
        [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY 1, 2")]
        for table in ("messages", "sessions", "events", "authorisations")
    ]


def _file(db, session_id, state="attached"):
    return db.execute(
        """INSERT INTO files (session_id, name, sha256, size, mark, state)
            VALUES (?, 'f', 'h', 1, 'public', ?) RETURNING id""",
        (session_id, state),
    ).fetchone()[0]


def _answer(db, session_id):
    return chat.transcript(db, session_id)[-1]


def test_a_public_result_is_released_and_counted(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db)
        cite = Cite("Example P", "run-1", "2026-12-01")
        result = Labelled("Example Q", "public", (cite,))
        assert release(db, session_id, message_id, result, hold) == Released("Example Q", 2)
        answer = _answer(db, session_id)
        assert answer.host_requests == 2
        assert answer.cites == (cite,)
        assert chat.session(db, session_id).context_bytes == 10 + len(b"Example Q")


def test_cites_append_to_what_is_stored(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db)
        first, second = Cite("Example P", "r1", None), Cite("Example Q", "r2", "2026-12-02")
        one = release(db, session_id, message_id, Labelled("a", "public", (first,)), hold)
        two = release(db, session_id, message_id, Labelled("b", "public", (second,)), hold)
        assert (one, two) == (Released("a", 2), Released("b", 3))
        assert _answer(db, session_id).cites == (first, second)


def test_a_private_result_on_a_public_session_is_held(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db)
        before = _rows(db)
        result = Labelled("Example P", "private", (Cite("Example Q", "r", None),))
        assert release(db, session_id, message_id, result, hold) == Held(LABEL_CAUSE)
        assert chat.session(db, session_id).label == "public"
        assert _rows(db) == before
        assert _answer(db, session_id).host_requests == 1
        assert _answer(db, session_id).cites == ()
        assert chat.session(db, session_id).context_bytes == 10


def test_a_private_result_on_a_private_session_is_released(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db, private=True)
        assert chat.session(db, session_id).label == "private"
        result = Labelled("Example P", "private")
        assert release(db, session_id, message_id, result, hold) == Released("Example P", 2)
        assert chat.session(db, session_id).label == "private"


def test_a_public_result_leaves_a_private_session_private(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db, private=True)
        assert release(db, session_id, message_id, Labelled("Example P", "public"), hold) == (
            Released("Example P", 2)
        )
        assert chat.session(db, session_id).label == "private"


def test_a_result_that_will_not_fit_is_held(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db, model=OPUS, context=1_045_900)
        before = _rows(db)
        assert release(db, session_id, message_id, Labelled("12345", "public"), hold) == Held(
            TOO_LONG
        )
        assert TOO_LONG == "too long for its model"
        assert _rows(db) == before
        assert release(db, session_id, message_id, Labelled("1234", "public"), hold) == Released(
            "1234", 2
        )
        assert chat.session(db, session_id).context_bytes == 1_045_904


def test_a_release_at_the_cap_is_held(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db)
        db.execute("UPDATE messages SET host_requests = 8 WHERE id = ?", (message_id,))
        before = _rows(db)
        assert release(db, session_id, message_id, Labelled("Example P", "public"), hold) == Held(
            "cap"
        )
        assert _rows(db) == before


def test_a_release_after_a_stop_request_is_held(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db)
        chat.request_stop(db, session_id)
        before = _rows(db)
        assert release(db, session_id, message_id, Labelled("Example P", "public"), hold) == Held(
            "cap"
        )
        assert _rows(db) == before


def test_a_release_after_stop_is_held(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db)
        chat.set_state(db, message_id, "stopped", now=NOW)
        before = _rows(db)
        assert release(db, session_id, message_id, Labelled("Example P", "public"), hold) == Held(
            "cap"
        )
        assert _rows(db) == before


@pytest.mark.parametrize("case", ["replaced", "other session", "missing"])
def test_a_result_from_a_replaced_file_is_not_released(store, case):
    with store.write() as db:
        session_id, message_id, hold = _started(db)
        other = chat.new_session(db, 1, LUNA, context_bytes=0, now=NOW)
        file_id = {
            "replaced": lambda: _file(db, session_id, "replaced"),
            "other session": lambda: _file(db, other.id),
            "missing": lambda: 999,
        }[case]()
        keep = Cite("Example N", "r", None)
        result = Labelled("Example U", "public", (keep, Cite("Example P", None, None, file_id)))
        assert release(db, session_id, message_id, result, hold) == Released(FILE_REPLACED, 2)
        assert FILE_REPLACED == "That file was replaced. Read the new one."
        assert _answer(db, session_id).cites == ()
        assert chat.session(db, session_id).context_bytes == 10 + len(FILE_REPLACED)
        assert (
            json.loads(
                db.execute("SELECT cites FROM messages WHERE id = ?", (message_id,)).fetchone()[0]
            )
            == []
        )
        db.execute("UPDATE messages SET host_requests = 8 WHERE id = ?", (message_id,))
        before = _rows(db)
        cited = Labelled("Example U", "public", (Cite("Example P", None, None, file_id),))
        assert release(db, session_id, message_id, cited, hold) == Held("cap")
        assert _rows(db) == before


def test_an_attached_file_cite_is_kept(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db)
        cite = Cite("Example P", None, None, _file(db, session_id))
        assert release(
            db, session_id, message_id, Labelled("Example Q", "public", (cite,)), hold
        ) == (Released("Example Q", 2))
        assert _answer(db, session_id).cites == (cite,)


def test_a_label_never_lowers(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db, private=True)
        for label in ("public", "private", "public"):
            release(db, session_id, message_id, Labelled("x", label), hold)
            assert chat.session(db, session_id).label == "private"


@pytest.mark.parametrize("label", ["Private", "PRIVATE", "private ", "confidential", None, ""])
def test_an_unrecognised_label_is_held_on_a_public_session(store, label):
    with store.write() as db:
        session_id, message_id, hold = _started(db)
        before = _rows(db)
        assert release(db, session_id, message_id, Labelled("Example P", label), hold) == Held(
            LABEL_CAUSE
        )
        assert chat.session(db, session_id).label == "public"
        assert _rows(db) == before


@pytest.mark.parametrize("label", ["Private", "PRIVATE", "private ", "confidential", None, ""])
def test_an_unrecognised_label_is_released_on_a_private_session(store, label):
    with store.write() as db:
        session_id, message_id, hold = _started(db, private=True)
        assert release(db, session_id, message_id, Labelled("Example P", label), hold) == Released(
            "Example P", 2
        )
        assert chat.session(db, session_id).label == "private"


def test_another_messages_hold_is_refused(store):
    with store.write() as db:
        session_id, message_id, _ = _started(db)
        _, _, foreign = _started(db)
        before = _rows(db)
        with pytest.raises(chat.Missing, match=r"^The hold does not belong to the message\.$"):
            release(db, session_id, message_id, Labelled("Example P", "public"), foreign)
        assert _rows(db) == before


def test_a_hold_naming_another_message_is_refused(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db)
        forged = replace(hold, message_id=message_id + 1)
        before = _rows(db)
        with pytest.raises(chat.Missing, match=r"^The hold does not belong to the message\.$"):
            release(db, session_id, message_id, Labelled("Example P", "public"), forged)
        assert _rows(db) == before


@pytest.mark.parametrize("which", ["wrong id", "no hold on the message"])
def test_the_holds_own_id_is_checked(store, which):
    with store.write() as db:
        session_id, message_id, hold = _started(db)
        if which == "wrong id":
            presented = replace(hold, id=hold.id + 1)
        else:
            db.execute("UPDATE messages SET hold_id = NULL WHERE id = ?", (message_id,))
            presented = hold
        before = _rows(db)
        with pytest.raises(chat.Missing, match=r"^The hold does not belong to the message\.$"):
            release(db, session_id, message_id, Labelled("Example P", "public"), presented)
        assert _rows(db) == before


@pytest.mark.parametrize("which", ["other session", "missing"])
def test_a_message_of_another_chat_is_refused(store, which):
    with store.write() as db:
        session_id, _, hold = _started(db)
        other_session, other_message, _ = _started(db)
        target = {"other session": other_message, "missing": 99_999}[which]
        before = _rows(db)
        with pytest.raises(chat.Missing, match=r"^The message does not belong to the chat\.$"):
            release(db, session_id, target, Labelled("Example P", "public"), hold)
        assert other_session != session_id
        assert _rows(db) == before


def test_the_file_check_runs_before_the_label_check(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db)
        file_id = _file(db, session_id, "replaced")
        result = Labelled("Example U", "private", (Cite("Example P", None, None, file_id),))
        assert release(db, session_id, message_id, result, hold) == Released(FILE_REPLACED, 2)
        assert chat.session(db, session_id).label == "public"
        assert _answer(db, session_id).cites == ()


def test_context_grows_by_bytes_not_characters(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db)
        release(db, session_id, message_id, Labelled("\u00e9\u20ac", "public"), hold)
        assert chat.session(db, session_id).context_bytes == 10 + 5


def test_the_holds_own_ceiling_is_used(store):
    with store.write() as db:
        session_id, message_id, hold = _started(db, model=OPUS, context=395_900)
        # production gets the ceiling from the seat's prompt limit through holds.ceiling
        ceiling = holds.ceiling(400_000)
        db.execute("UPDATE holds SET context_tokens = ? WHERE id = ?", (ceiling, hold.id))
        # a caller-supplied copy with a higher ceiling must not override the stored hold
        forged = replace(hold, context_tokens=CEILING)
        before = _rows(db)
        assert release(db, session_id, message_id, Labelled("12345", "public"), forged) == Held(
            TOO_LONG
        )
        assert _rows(db) == before
        assert release(db, session_id, message_id, Labelled("1234", "public"), forged) == Released(
            "1234", 2
        )
