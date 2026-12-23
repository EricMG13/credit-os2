"""Exercise IQ step accounting and sibling elevation on the additive schemas."""

import os
import sqlite3
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.iq import chat, install, notes_schema, step_holds_schema, thesis
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import ABOVE_HOLD, BUDGET, Sent, Spend, Usage
from deploy_workflow.iq.store import Store

START = datetime(2026, 12, 23, 12, tzinfo=UTC)
END = START.replace(minute=1)
MONTH = "2026-12"
MODEL = "copilot-luna-xhigh"


@pytest.fixture
def legacy_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ChatStore:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    Store(tmp_path)
    return ChatStore(tmp_path)


@pytest.fixture
def store(tmp_path: Path, legacy_store: ChatStore) -> ChatStore:
    for family in (step_holds_schema.FAMILY, thesis.FAMILY, notes_schema.FAMILY):
        install.ensure(tmp_path, family)
    return legacy_store


def _reserve(db: sqlite3.Connection, spend: Spend, *, budget: Decimal = Decimal(25)) -> Sent:
    spend.set_budget(db, 1, budget, MODEL, actor_id=1, now=START)
    session = chat.new_session(db, 1, MODEL, context_bytes=0, now=START)
    sent = spend.send(
        db,
        session,
        rev=session.rev,
        text="Example question",
        pins=(),
        private_pick=False,
        accept_private=False,
        seat_tokens=None,
        now=START,
    )
    assert isinstance(sent, Sent)
    return sent


def test_v1_release_and_elevation_without_additive_tables(legacy_store: ChatStore) -> None:
    spend = Spend(call=lambda _model: Decimal("0.075"))
    with legacy_store.write() as db:
        sent = _reserve(db, spend)
        hold = spend.finish(db, sent.answer.id, "failed", cause="not sent", now=END)
        assert hold.state == "released" and spend.month_total(db, 1, MONTH) == 0
        assert chat.raise_label(db, sent.answer.session_id, now=END)
        with pytest.raises(chat.Missing, match="Step hold"):
            spend.admin_settle_step(db, 1, Decimal(0), actor_id=7, reason="Void", now=END)


def test_keyed_usage_accumulates_once_and_settles_on_success(store: ChatStore) -> None:
    spend = Spend(call=lambda _model: Decimal("0.075"))
    with store.write() as db:
        sent = _reserve(db, spend)
        step = "SELECT step_index, state, observed_usd, updated_at FROM step_holds"
        assert tuple(db.execute(step).fetchone()) == (1, "reserved", None, START.isoformat())
        assert chat.acquire_generation(db, sent.answer.id) == 1
        assert chat.begin_send(db, sent.answer.id, 1, 8, now=START)
        assert db.execute(step).fetchone()["state"] == "dispatched"

        amount = Decimal("0.12345678901234567890123456789012345678")
        first = Usage("req-1", amount, None, 10, 5, "stop")
        second = Usage("req-2", Decimal("0.010"), None, 10, 5, "stop")
        session_id = sent.answer.session_id
        assert spend.record_usage(db, session_id, first, generation=1, now=END) == "charge"
        assert spend.record_usage(db, session_id, first, generation=1, now=END) == "replay"
        assert spend.record_usage(db, session_id, second, generation=1, now=END) == "charge"
        expected = "0.13345678901234567890123456789012345678"
        assert tuple(db.execute(step).fetchone()) == (1, "dispatched", expected, END.isoformat())
        hold = spend.finish(db, sent.answer.id, "complete", now=END)
        assert hold.state == "settled" and hold.settled_usd == Decimal(expected)
        assert tuple(db.execute(step).fetchone()) == (1, "settled", expected, END.isoformat())
        assert spend.month_total(db, 1, MONTH) == Decimal(expected)


def test_exact_settlement_waits_for_every_step_and_survives_reopen(store: ChatStore) -> None:
    spend = Spend(call=lambda _model: Decimal("0.125"))
    with store.write() as db:
        sent = _reserve(db, spend, budget=Decimal("2.00"))
        message_id = sent.answer.id
        assert chat.acquire_generation(db, message_id) == 1
        assert chat.begin_send(db, message_id, 1, 8, now=START)
        (first,) = db.execute(
            "UPDATE step_holds SET reserved_usd = '1.00' WHERE message_id = ? RETURNING id",
            (message_id,),
        ).fetchone()
        (second,) = db.execute(
            """INSERT INTO step_holds (message_id, step_index, reserved_usd, state,
                                       created_at, updated_at)
               VALUES (?, 2, '1.00', 'dispatched', ?, ?) RETURNING id""",
            (message_id, START.isoformat(), START.isoformat()),
        ).fetchone()
        db.execute(
            """INSERT INTO step_holds (message_id, step_index, reserved_usd, observed_usd,
                                       state, created_at, updated_at)
               VALUES (?, 0, '0.20', '0.13', 'settled', ?, ?)""",
            (message_id, START.isoformat(), START.isoformat()),
        )
        spend.finish(db, message_id, "interrupted", now=END)

        tiny = Decimal("0.00000000000000000000000000000000000007")
        partial = spend.admin_settle_step(db, first, tiny, actor_id=7, reason="Invoice A", now=END)
        assert partial.state == "unknown" and partial.settled_usd is None
        assert spend.month_total(db, 1, MONTH) == Decimal("2.00")
        assert spend.open_stops(db, 1) == ()
        settled = spend.admin_settle_step(
            db, second, Decimal("0.37"), actor_id=7, reason="Invoice B", now=END
        )
        expected = Decimal("0.50000000000000000000000000000000000007")
        assert settled.settled_usd == spend.month_total(db, 1, MONTH) == expected

        unreadable = Usage("late-unreadable", None, None, None, None, "stop")
        outcome = spend.record_usage(db, sent.answer.session_id, unreadable, generation=1, now=END)
        assert outcome == "reopened"
        assert spend.cumulative(db, settled.id) == expected
        settled_again = spend.admin_settle_step(
            db, second, Decimal("0.20"), actor_id=7, reason="Second review", now=END
        )
        assert settled_again.settled_usd == expected


def _settle_first_step(db: sqlite3.Connection, spend: Spend) -> Sent:
    sent = _reserve(db, spend, budget=Decimal("1.25"))
    assert sent.hold.usd == Decimal("1.00")
    message_id = sent.answer.id
    assert chat.acquire_generation(db, message_id) == 1
    assert chat.begin_send(db, message_id, 1, 8, now=START)
    assert chat.authorise(db, message_id, 8) == 2
    (first,) = db.execute(
        "UPDATE step_holds SET reserved_usd = '0.90' WHERE message_id = ? RETURNING id",
        (message_id,),
    ).fetchone()
    db.execute(
        """INSERT INTO step_holds (message_id, step_index, reserved_usd, state,
                                   created_at, updated_at)
           VALUES (?, 2, '0.10', 'dispatched', ?, ?)""",
        (message_id, START.isoformat(), START.isoformat()),
    )
    usage = Usage("step-2", Decimal("0.60"), None, 10, 5, "stop")
    assert spend.record_usage(db, sent.answer.session_id, usage, generation=1, now=END) == "charge"
    assert spend.finish(db, message_id, "interrupted", now=END).state == "unknown"
    assert spend.month_total(db, 1, MONTH) == Decimal("1.00")
    assert spend.open_stops(db, 1) == ()

    partial = spend.admin_settle_step(
        db, first, Decimal("0.90"), actor_id=7, reason="Invoice A", now=END
    )
    assert partial.state == "unknown" and partial.settled_usd is None
    step = db.execute(
        "SELECT state, observed_usd FROM step_holds WHERE message_id = ? AND step_index = 2",
        (message_id,),
    ).fetchone()
    assert tuple(step) == ("unknown", "0.60")
    return sent


def test_partial_settlement_counts_exposure_and_opens_both_stops(store: ChatStore) -> None:
    spend = Spend(call=lambda _model: Decimal("0.0625"))
    with store.write() as db:
        sent = _settle_first_step(db, spend)
        assert spend.cumulative(db, sent.hold.id) == Decimal("1.50")
        assert {(stop.cause, stop.month) for stop in spend.open_stops(db, 1)} == {
            (ABOVE_HOLD, None),
            (BUDGET, MONTH),
        }
        assert spend.month_total(db, 1, MONTH) == Decimal("1.50")


def test_reopened_percent_settlement_keeps_the_step_floor(store: ChatStore) -> None:
    spend = Spend(call=lambda _model: Decimal("0.0625"))
    with store.write() as db:
        sent = _settle_first_step(db, spend)
        settled = spend.admin_settle(
            db, sent.hold.id, Decimal(80), actor_id=7, reason="Percent review", now=END
        )
        assert settled.settled_usd == spend.month_total(db, 1, MONTH) == Decimal("1.50")

        unreadable = Usage("unreadable", None, None, None, None, "stop")
        outcome = spend.record_usage(db, sent.answer.session_id, unreadable, generation=1, now=END)
        assert outcome == "reopened"
        assert spend.month_total(db, 1, MONTH) == Decimal("1.50")


def test_failed_parent_settlement_rolls_back_step_and_receipt(store: ChatStore) -> None:
    spend = Spend(call=lambda _model: Decimal("0.075"))
    with store.write() as db:
        sent = _reserve(db, spend)
        assert chat.acquire_generation(db, sent.answer.id) == 1
        assert chat.begin_send(db, sent.answer.id, 1, 8, now=START)
        spend.finish(db, sent.answer.id, "interrupted", now=END)
        (step_id,) = db.execute("SELECT id FROM step_holds").fetchone()
        with pytest.raises(ValueError, match="reservation"):
            spend.admin_settle_step(
                db, step_id, Decimal("1.21"), actor_id=7, reason="Over", now=END
            )
        db.execute(
            "CREATE TEMP TRIGGER refuse_settlement BEFORE UPDATE ON main.holds "
            "WHEN NEW.state = 'settled' BEGIN SELECT RAISE(ABORT, 'parent refused'); END"
        )
        with pytest.raises(sqlite3.IntegrityError, match="parent refused"):
            spend.admin_settle_step(db, step_id, Decimal(0), actor_id=7, reason="Void", now=END)
        assert db.execute("SELECT count(*) FROM step_admin_settlements").fetchone()[0] == 0
        assert db.execute("SELECT state FROM step_holds").fetchone()[0] == "unknown"
        assert spend.month_total(db, 1, MONTH) == Decimal("1.20")


def test_sibling_notices_and_note_label_roll_back_together(store: ChatStore) -> None:
    with store.write() as db:
        source, sibling, other = [
            chat.new_session(db, 1, MODEL, context_bytes=0, now=START) for _ in range(3)
        ]
        at = START.isoformat()
        db.execute("INSERT INTO ideas VALUES (1, 1, 'Note', '[]', 'draft', 1, ?, ?)", (at, at))
        db.execute("UPDATE sessions SET idea_id = 1 WHERE id IN (?, ?)", (source.id, sibling.id))
        db.execute(
            """INSERT INTO research_notes (idea_id, note_kind, mnpi_label, owner_id, status,
                                           created_at, updated_at)
               VALUES (1, 'note', 'public', 1, 'draft', ?, ?)""",
            (at, at),
        )
        db.execute(
            "CREATE TEMP TRIGGER refuse_note BEFORE UPDATE ON main.research_notes "
            "BEGIN SELECT RAISE(ABORT, 'note refused'); END"
        )
        with pytest.raises(sqlite3.IntegrityError, match="note refused"):
            chat.raise_label(db, source.id, now=END)
        assert all(chat.session(db, item.id).label == "public" for item in (source, sibling, other))
        assert db.execute("SELECT count(*) FROM events").fetchone()[0] == 0

        db.execute("DROP TRIGGER refuse_note")
        assert chat.raise_label(db, source.id, now=END)
        assert not chat.raise_label(db, sibling.id, now=END)
        assert chat.session(db, other.id).label == "public"
        assert all(chat.session(db, item.id).label == "private" for item in (source, sibling))
        events = db.execute("SELECT session_id, body FROM events")
        assert {tuple(row) for row in events} == {
            (source.id, "This chat is now private."),
            (sibling.id, "This chat is now private."),
        }
        note = db.execute("SELECT mnpi_label, updated_at FROM research_notes").fetchone()
        assert tuple(note) == ("private", END.isoformat())
