"""Task 43 acceptance examples for IQ continuation reservations and destinations."""

import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from threading import Barrier

import pytest

from deploy_workflow.iq import chat
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import NoSummary, Spend, Summary, SummaryRefused
from deploy_workflow.iq.store import Store

NOW = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)
LUNA = "copilot-luna-xhigh"
SOL = "copilot-sol-high"
OPUS = "copilot-opus-high"


@pytest.fixture
def store(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    Store(tmp_path)
    return ChatStore(tmp_path)


@pytest.fixture
def spend():
    return Spend(call=lambda model: Decimal("1.00"))


def _budget(spend, db, account=1, limit="100.00"):
    spend.set_budget(db, account, Decimal(limit), LUNA, actor_id=7, now=NOW)


def _session(db, account=1, *, model=LUNA, context=0, sdk=None):
    created = chat.new_session(db, account, model, context_bytes=context, now=NOW)
    if sdk is not None:
        db.execute("UPDATE sessions SET sdk_session_id = ? WHERE id = ?", (sdk, created.id))
        return chat.session(db, created.id)
    return created


def _archive(db, s):
    db.execute("UPDATE sessions SET state = 'archived' WHERE id = ?", (s.id,))
    return chat.session(db, s.id)


def _seed_spent(db, account, amount):
    earlier = _session(db, account)
    (answer_id,) = db.execute(
        """INSERT INTO messages (session_id, seq, role, kind, body, state, created_at)
           VALUES (?, 1, 'assistant', 'turn', '', 'complete', ?) RETURNING id""",
        (earlier.id, NOW.isoformat()),
    ).fetchone()
    (hold_id,) = db.execute(
        """INSERT INTO holds (account_id, message_id, month, model, cap, allowance,
                              context_tokens, usd, settled_usd, first_settled_at, state)
           VALUES (?, ?, '2026-12', ?, 8, 2, 1050000, '16.00', ?, ?, 'settled')
           RETURNING id""",
        (account, answer_id, LUNA, amount, NOW.isoformat()),
    ).fetchone()
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hold_id, answer_id))


def _seed_stop(db, account, cause, month):
    db.execute(
        """INSERT INTO stops (account_id, cause, month, opened_at, state)
           VALUES (?, ?, ?, ?, 'open')""",
        (account, cause, month, NOW.isoformat()),
    )


def _held(db, account=1):
    return [
        (row[0], Decimal(row[1]))
        for row in db.execute(
            "SELECT message_id, usd FROM holds WHERE account_id = ? AND state = 'held'",
            (account,),
        )
    ]


def test_the_exact_ceiling(store):
    real_spend = Spend()
    prompt_bytes = len(chat.SUMMARY_PROMPT.encode("utf-8"))
    with store.write() as db:
        _budget(real_spend, db, limit="1000.00")
        opus_ok = _session(db, model=OPUS, context=1_045_904 - prompt_bytes, sdk="sdk-opus-ok")
        opus_over = _session(db, model=OPUS, context=1_045_905 - prompt_bytes, sdk="sdk-opus-over")
        ok = real_spend.reserve_summary(db, opus_ok, rev=1, seat_tokens=None, now=NOW)
        over = real_spend.reserve_summary(db, opus_over, rev=1, seat_tokens=None, now=NOW)
        assert isinstance(ok, Summary)
        assert ok.hold.usd == Decimal("175.36")
        assert over == NoSummary("too_long")
        assert chat.transcript(db, opus_over.id) == ()
        assert chat.events_after(db, opus_over.id, 0).events == ()
        assert chat.session(db, opus_over.id).rev == 1
        assert _held(db) == [(ok.answer.id, Decimal("175.36"))]

        for model in (LUNA, "copilot-sol-medium", SOL):
            fit = _session(db, model=model, context=3_137_712 - prompt_bytes, sdk=f"sdk-{model}")
            too_long = _session(
                db, model=model, context=3_137_713 - prompt_bytes, sdk=f"sdk-{model}-over"
            )
            res_ok = real_spend.reserve_summary(db, fit, rev=1, seat_tokens=None, now=NOW)
            res_over = real_spend.reserve_summary(db, too_long, rev=1, seat_tokens=None, now=NOW)
            assert isinstance(res_ok, Summary)
            assert res_over == NoSummary("too_long")
            assert chat.transcript(db, too_long.id) == ()
            assert chat.events_after(db, too_long.id, 0).events == ()
            assert chat.session(db, too_long.id).rev == 1


def test_an_archived_source_is_summarised(store, spend):
    with store.write() as db:
        _budget(spend, db)
        source = _archive(db, _session(db, context=120, sdk="sdk-archived"))
        result = spend.reserve_summary(db, source, rev=1, seat_tokens=None, now=NOW)

    assert isinstance(result, Summary)
    assert (result.prompt.kind, result.prompt.role, result.prompt.body) == (
        "summary",
        "host",
        chat.SUMMARY_PROMPT,
    )
    assert (result.prompt.state, result.prompt.hold_id) == ("complete", None)
    assert (result.answer.kind, result.answer.role, result.answer.state, result.answer.hold_id) == (
        "summary",
        "assistant",
        "saved",
        result.hold.id,
    )
    assert result.hold.usd == Decimal("16.00")
    with store.read() as db:
        assert chat.transcript(db, source.id) == (result.prompt, result.answer)
        saved = chat.session(db, source.id)
        assert saved.rev == 2
        assert saved.state == "archived"
        assert saved.context_bytes == 120 + len(chat.SUMMARY_PROMPT.encode("utf-8"))
        assert _held(db) == [(result.answer.id, Decimal("16.00"))]


def test_a_missing_sdk_copy_gives_no_summary(store, spend):
    with store.write() as db:
        source = _session(db, sdk=None)
        result = spend.reserve_summary(db, source, rev=1, seat_tokens=None, now=NOW)

    assert result == NoSummary("no_copy")
    with store.read() as db:
        assert chat.transcript(db, source.id) == ()
        assert chat.events_after(db, source.id, 0).events == ()
        assert tuple(db.execute("SELECT id FROM holds")) == ()
        assert chat.session(db, source.id).rev == 1


def test_a_stale_rev_is_refused_first_on_every_path(store, spend):
    with store.write() as db:
        _budget(spend, db)
        _seed_stop(db, 2, "charge above its hold", None)
        cases = [
            _session(db, sdk="sdk-open"),
            _archive(db, _session(db, sdk="sdk-arch")),
            _session(db, sdk=None),
            _session(db, context=3_137_713, sdk="sdk-long"),
            _session(db, account=2, sdk="sdk-stopped"),
        ]
        for source in cases:
            db.execute("UPDATE sessions SET rev = 2 WHERE id = ?", (source.id,))
            with pytest.raises(chat.RevConflict) as error:
                spend.reserve_summary(db, source, rev=1, seat_tokens=None, now=NOW)
            assert error.value.rev == 2
            assert chat.transcript(db, source.id) == ()
            assert chat.events_after(db, source.id, 0).events == ()
            assert chat.session(db, source.id).rev == 2
        assert tuple(db.execute("SELECT id FROM holds")) == ()


def test_a_summary_while_an_answer_runs(store, spend):
    with store.write() as db:
        _budget(spend, db)
        source = _session(db, sdk="sdk-running")
        earlier = chat.add_turn(db, source, text="Running", pins=(), raise_private=False, now=NOW)
        with pytest.raises(chat.Running):
            spend.reserve_summary(db, source, rev=2, seat_tokens=None, now=NOW)
        assert chat.transcript(db, source.id) == earlier
        assert chat.session(db, source.id).rev == 2
        assert tuple(db.execute("SELECT id FROM holds")) == ()


def test_a_refused_reservation_stores_nothing(store, spend):
    with store.write() as db:
        _budget(spend, db, account=1, limit="100.00")
        _seed_spent(db, 1, "90.00")
        budget_source = _session(db, account=1, sdk="sdk-budget")
        budget_result = spend.reserve_summary(db, budget_source, rev=1, seat_tokens=None, now=NOW)

        _seed_stop(db, 2, "charge above its hold", None)
        stop_source = _session(db, account=2, sdk="sdk-stop")
        stop_result = spend.reserve_summary(db, stop_source, rev=1, seat_tokens=None, now=NOW)

    assert budget_result == SummaryRefused("monthly budget")
    assert stop_result == SummaryRefused("charge above its hold")
    with store.read() as db:
        for source in (budget_source, stop_source):
            assert chat.transcript(db, source.id) == ()
            assert chat.events_after(db, source.id, 0).events == ()
            assert chat.session(db, source.id).rev == 1
        assert _held(db, 1) == []
        assert _held(db, 2) == []


def test_two_tabs_reserve_one_summary(store, spend):
    def reserve(session, ready):
        ready.wait(timeout=5)
        try:
            with store.write() as db:
                return spend.reserve_summary(db, session, rev=1, seat_tokens=None, now=NOW)
        except (chat.RevConflict, chat.Running) as error:
            return error

    with ThreadPoolExecutor(max_workers=2) as pool:
        for account in range(1, 101):
            with store.write() as db:
                _budget(spend, db, account=account)
                source = _session(db, account=account, sdk=f"sdk-{account}")
            ready = Barrier(2)
            futures = [pool.submit(reserve, source, ready) for _ in range(2)]
            results = [future.result(timeout=35) for future in futures]
            (summary,) = [res for res in results if isinstance(res, Summary)]
            (conflict,) = [
                res for res in results if isinstance(res, chat.RevConflict | chat.Running)
            ]
            assert isinstance(conflict, chat.RevConflict | chat.Running)
            with store.read() as db:
                assert _held(db, account) == [(summary.answer.id, Decimal("16.00"))]
                assert chat.session(db, source.id).rev == 2
                assert len(chat.transcript(db, source.id)) == 2


def test_the_destination_takes_the_label_as_it_is_then(store, spend):
    with store.write() as db:
        _budget(spend, db)
        source = _session(db, sdk="sdk-label")
        reserved = spend.reserve_summary(db, source, rev=1, seat_tokens=None, now=NOW)
        assert isinstance(reserved, Summary)
        assert chat.raise_label(db, source.id, now=NOW) is True
        dest = chat.continue_into(
            db, source.id, model=LUNA, base_bytes=100, opening="Summary text", now=NOW
        )

    assert dest.label == "private"
    with store.read() as db:
        saved = chat.session(db, dest.id)
        assert saved.label == "private"
        assert saved.source_id == source.id
        assert [row.kind for row in chat.transcript(db, dest.id)] == ["opening"]
        assert chat.events_after(db, dest.id, 0).events == (
            chat.Event(1, None, "notice", "opening:summary"),
        )


def test_an_opening_is_installed_with_the_destination(store):
    opening = "café summary"
    with store.write() as db:
        source = _session(db, model=OPUS, sdk="sdk-open")
        dest = chat.continue_into(
            db, source.id, model=SOL, base_bytes=200, opening=opening, now=NOW
        )

    assert dest.model == SOL
    assert dest.source_id == source.id
    assert dest.context_bytes == 200 + len(opening.encode("utf-8"))
    with store.read() as db:
        (row,) = chat.transcript(db, dest.id)
        assert (row.seq, row.role, row.kind, row.body, row.state, row.cause, row.pins) == (
            1,
            "host",
            "opening",
            opening,
            "complete",
            None,
            (),
        )
        assert chat.events_after(db, dest.id, 0).events == (
            chat.Event(1, None, "notice", "opening:summary"),
        )
        assert chat.session(db, source.id).rev == 2
        assert chat.events_after(db, source.id, 0).events == (
            chat.Event(1, None, "notice", f"continued:{dest.id}"),
        )


def test_an_empty_start(store):
    with store.write() as db:
        source = _session(db, model=OPUS)
        dest = chat.continue_into(db, source.id, model=LUNA, base_bytes=200, opening=None, now=NOW)

    assert dest.context_bytes == 200
    assert dest.source_id == source.id
    with store.read() as db:
        assert chat.transcript(db, dest.id) == ()
        assert chat.events_after(db, dest.id, 0).events == (
            chat.Event(1, None, "notice", "opening:empty"),
        )
        assert chat.session(db, source.id).rev == 2
        assert chat.events_after(db, source.id, 0).events == (
            chat.Event(1, None, "notice", f"continued:{dest.id}"),
        )


def test_the_destination_and_its_notices_are_one_transaction(store):
    with store.write() as db:
        source = _session(db, model=OPUS, sdk="sdk-tx")
    with store.write() as db:
        db.execute(
            """CREATE TRIGGER fail_continued_notice BEFORE INSERT ON events
               WHEN NEW.body LIKE 'continued:%'
               BEGIN SELECT RAISE(ABORT, 'continued notice failed'); END"""
        )
        with pytest.raises(sqlite3.IntegrityError, match="continued notice failed"):
            chat.continue_into(
                db, source.id, model=LUNA, base_bytes=200, opening="Summary", now=NOW
            )

    with store.read() as db:
        assert [row[0] for row in db.execute("SELECT id FROM sessions")] == [source.id]
        assert chat.session(db, source.id).rev == 1
        assert db.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0
