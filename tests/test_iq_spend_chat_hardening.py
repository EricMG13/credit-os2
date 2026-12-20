"""Causal regression tests for PR-IQ1b spend, chat, and labels hardening."""

from __future__ import annotations

import os
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from threading import Condition, Event
from typing import Any, cast

import pytest

from deploy_workflow.iq import chat, labels
from deploy_workflow.iq.chat import Cite, Labelled, Pin, Waiters
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.labels import FILE_REPLACED, Held, Released, release
from deploy_workflow.iq.spend import (
    BUDGET,
    TOO_LONG,
    BudgetState,
    Hold,
    LabelWouldRise,
    Spend,
    usage_of,
)
from deploy_workflow.iq.store import Store

NOW = datetime(2026, 1, 20, 9, tzinfo=UTC)
LUNA = "copilot-luna-xhigh"
OPUS = "copilot-opus-high"
MAX_INT64 = (1 << 63) - 1
_SEND_KW: dict[str, Any] = {"text": "Q", "private_pick": False, "seat_tokens": None, "now": NOW}


@pytest.fixture
def store(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> ChatStore:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    Store(tmp_path)
    return ChatStore(tmp_path)


@pytest.fixture
def spend() -> Spend:
    return Spend(call=lambda _model: Decimal("1.00"))


def _started(
    db: sqlite3.Connection,
    *,
    model: str = LUNA,
    context: int = 10,
    ceiling: int = 1_050_000,
    label: chat.Label = "public",
) -> tuple[str, int, Hold]:
    s = chat.new_session(db, 1, model, context_bytes=context, label=label, now=NOW)
    _, ans = chat.add_turn(db, s, text="Question", pins=(), raise_private=False, now=NOW)
    (hid,) = db.execute(
        """INSERT INTO holds
            (account_id, message_id, month, model, cap, allowance, context_tokens, usd, state)
            VALUES (1, ?, '2026-01', ?, 8, 2, ?, '16', 'held') RETURNING id""",
        (ans.id, model, ceiling),
    ).fetchone()
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hid, ans.id))
    gen = chat.acquire_generation(db, ans.id)
    assert gen is not None and chat.begin_send(db, ans.id, gen, 8, now=NOW)
    db.execute("UPDATE sessions SET context_bytes = ? WHERE id = ?", (context, s.id))
    d16 = Decimal(16)
    hold = Hold(hid, 1, ans.id, "2026-01", model, 8, 2, ceiling, d16, None, None, "held", False)
    return s.id, ans.id, hold


def _seed_unknown_hold(db: sqlite3.Connection, account_id: int, idx: int) -> None:
    s = chat.new_session(db, account_id, LUNA, context_bytes=0, now=NOW)
    (mid,) = db.execute(
        """INSERT INTO messages
           (session_id, seq, role, kind, body, state, host_requests, created_at)
           VALUES (?, 1, 'assistant', 'turn', '', 'interrupted', 1, ?) RETURNING id""",
        (s.id, NOW.isoformat()),
    ).fetchone()
    (hid,) = db.execute(
        """INSERT INTO holds (account_id, message_id, month, model, cap, allowance,
                              context_tokens, usd, settled_usd, first_settled_at, state)
           VALUES (?, ?, '2026-01', ?, 8, 2, 1050000, '16.00', NULL, NULL, 'unknown')
           RETURNING id""",
        (account_id, mid, LUNA),
    ).fetchone()
    db.execute("UPDATE messages SET hold_id = ? WHERE id = ?", (hid, mid))
    db.execute(
        """INSERT INTO charges (session_id, hold_id, request_id, nano_aiu, usd,
                               reported_at, late, month)
           VALUES (?, ?, ?, '100000000000', '1.00', ?, 0, '2026-01')""",
        (s.id, hid, f"req-{idx}-a", NOW.isoformat()),
    )
    db.execute(
        """INSERT INTO admin_settlements (hold_id, percent, usd, actor_id, reason, at)
           VALUES (?, '110', '17.60', 9, 'first', ?), (?, '120', '19.20', 9, 'second', ?)""",
        (hid, NOW.isoformat(), hid, NOW.isoformat()),
    )


@pytest.mark.parametrize("bad_label", ["", "Private", "restricted", None])
def test_send_fails_closed_for_non_public_pin_labels(
    store: ChatStore, spend: Spend, bad_label: Any
) -> None:
    pin = Pin("id:xp", "P2", "digest-1", cast(Any, bad_label))
    with store.write() as db:
        spend.set_budget(db, 1, Decimal("100.00"), LUNA, actor_id=7, now=NOW)
        s = chat.new_session(db, 1, LUNA, context_bytes=0, now=NOW)
        with pytest.raises(LabelWouldRise):
            spend.send(db, s, rev=s.rev, pins=(pin,), accept_private=False, **_SEND_KW)
        assert chat.session(db, s.id).label == "public"
        assert chat.transcript(db, s.id) == ()


def test_send_and_add_turn_normalize_or_reject_unrecognised_pins(
    store: ChatStore, spend: Spend
) -> None:
    pin = Pin("id:xp", "P2", "digest-1", cast(Any, "restricted"))
    with store.write() as db:
        spend.set_budget(db, 1, Decimal("100.00"), LUNA, actor_id=7, now=NOW)
        s = chat.new_session(db, 1, LUNA, context_bytes=0, now=NOW)
        with pytest.raises(ValueError, match="non-public pin"):
            chat.add_turn(db, s, text="Q", pins=(pin,), raise_private=False, now=NOW)
        assert chat.session(db, s.id).rev == 1

        sent = spend.send(db, s, rev=s.rev, pins=(pin,), accept_private=True, **_SEND_KW)
        assert chat.session(db, s.id).label == "private"
        assert sent.answer.pins == (Pin("id:xp", "P2", "digest-1", "private"),)


@pytest.mark.parametrize(
    "bad_month", ["2026-00", "2026-13", "2026-19", "2026-1", "2026-01\n", "2026-01\x00"]
)
def test_spend_rejects_invalid_calendar_months(
    store: ChatStore, spend: Spend, bad_month: str
) -> None:
    with store.read() as db:
        for call in (spend.budget, spend.month_total, spend.blocking):
            with pytest.raises(ValueError, match="calendar month 01-12"):
                call(db, 1, bad_month)


def test_budget_and_id_bounds_enforced(store: ChatStore, spend: Spend) -> None:
    with store.write() as db:
        started = time.perf_counter()
        with pytest.raises(ValueError, match="too large"):
            spend.set_budget(db, 1, Decimal("1E+1000000"), LUNA, actor_id=7, now=NOW)
        assert time.perf_counter() - started < 1.0
        with pytest.raises(ValueError, match="too large"):
            spend.set_budget(db, 1, Decimal("1E+201"), LUNA, actor_id=7, now=NOW)

        for bad_type in (True, False, "1", 1.5):
            bad_val: Any = bad_type
            with pytest.raises(TypeError):
                spend.set_budget(db, bad_val, Decimal("100.00"), LUNA, actor_id=7, now=NOW)
            with pytest.raises(TypeError):
                spend.set_budget(db, 1, Decimal("100.00"), LUNA, actor_id=bad_val, now=NOW)
            with pytest.raises(TypeError):
                spend.set_settings(db, 8, 2, actor_id=bad_val, now=NOW)

        for bad_id in (0, -1, MAX_INT64 + 1):
            with pytest.raises(ValueError):
                spend.set_budget(db, bad_id, Decimal("100.00"), LUNA, actor_id=7, now=NOW)
            with pytest.raises(ValueError):
                spend.set_budget(db, 1, Decimal("100.00"), LUNA, actor_id=bad_id, now=NOW)
            with pytest.raises(ValueError):
                spend.set_settings(db, 8, 2, actor_id=bad_id, now=NOW)
            with pytest.raises(ValueError):
                spend.clear_stop(db, bad_id, actor_id=9, reason="Example", now=NOW)
            with pytest.raises(ValueError):
                spend.clear_stop(db, 1, actor_id=bad_id, reason="Example", now=NOW)
            with pytest.raises(ValueError):
                spend.admin_settle(db, bad_id, Decimal("10"), actor_id=9, reason="Ok", now=NOW)
            with pytest.raises(ValueError):
                spend.admin_settle(db, 1, Decimal("10"), actor_id=bad_id, reason="Ok", now=NOW)


def test_clear_stop_requires_transaction(store: ChatStore, spend: Spend) -> None:
    with store._db() as db:
        assert not db.in_transaction
        with pytest.raises(sqlite3.ProgrammingError):
            spend.clear_stop(db, 1, actor_id=9, reason="Example", now=NOW)
        assert db.total_changes == 0

    with store.read() as db, pytest.raises(sqlite3.OperationalError):
        spend.clear_stop(db, 1, actor_id=9, reason="Example", now=NOW)


def test_send_and_add_turn_reject_non_sequence_pins(store: ChatStore, spend: Spend) -> None:
    priv = Pin("id:xp", "P2", "digest-1", "private")
    with store.write() as db:
        spend.set_budget(db, 1, Decimal("100.00"), LUNA, actor_id=7, now=NOW)
        s = chat.new_session(db, 1, LUNA, context_bytes=0, now=NOW)
        for bad in ((p for p in (priv,)), "not-a-pin-seq"):
            bad_pins = cast(Any, bad)
            with pytest.raises(TypeError, match="sequence of Pin"):
                spend.send(db, s, rev=s.rev, pins=bad_pins, accept_private=False, **_SEND_KW)
            with pytest.raises(TypeError, match="sequence of Pin"):
                chat.add_turn(db, s, text="Q", pins=bad_pins, raise_private=False, now=NOW)
        assert chat.session(db, s.id).rev == 1 and chat.transcript(db, s.id) == ()


def test_batched_queries_in_month_total_unknown_holds_and_highest_ratio(
    store: ChatStore, spend: Spend
) -> None:
    with store.write() as db:
        for idx in range(10):
            _seed_unknown_hold(db, 1, idx)

    with store.read() as db:
        queries: list[str] = []
        db.set_trace_callback(queries.append)
        total = spend.month_total(db, 1, "2026-01")
        total_queries = len(queries)
        queries.clear()
        unknowns = spend.unknown_holds(db)
        unknown_queries = len(queries)
        queries.clear()
        ratio = spend.highest_ratio(db)
        ratio_queries = len(queries)

        assert total == Decimal("192.00")
        assert len(unknowns) == 10 and all(item.seen_percent == "6.25" for item in unknowns)
        assert ratio == "1.20"
        assert total_queries <= 3 and unknown_queries == 1 and ratio_queries <= 2


def test_state_avoids_duplicate_budget_total_and_blocking_queries(
    store: ChatStore, spend: Spend
) -> None:
    with store.write() as db:
        spend.set_budget(db, 1, Decimal("100.00"), LUNA, actor_id=7, now=NOW)

    with store.read() as db:
        queries: list[str] = []
        db.set_trace_callback(queries.append)
        assert spend.state(db, 1, now=NOW) == BudgetState(0, "OK", None, None, None)
        assert sum("FROM budgets" in q for q in queries) == 1
        assert sum("FROM stops" in q for q in queries) == 1
        assert sum("FROM holds" in q for q in queries) == 1

    with store.write() as db:
        db.execute(
            """INSERT INTO budgets (account_id, month, limit_usd, model, actor_id, at)
               VALUES (1, '2026-01', '100.00', 'copilot-terra-high', 7, ?)""",
            (NOW.isoformat(),),
        )
        assert spend.state(db, 1, now=NOW) == BudgetState(0, "Stopped", BUDGET, None, "raise")


def test_context_bytes_and_events_after_limit_guards(store: ChatStore) -> None:
    with store.write() as db:
        for bad in (-1, MAX_INT64 + 1, True, False):
            with pytest.raises(TypeError if isinstance(bad, bool) else ValueError):
                chat.new_session(db, 1, LUNA, context_bytes=bad, now=NOW)
        s = chat.new_session(db, 1, LUNA, context_bytes=0, now=NOW)
        for bad in (-5, MAX_INT64 + 1, True, False):
            with pytest.raises(TypeError if isinstance(bad, bool) else ValueError):
                chat.add_context(db, s.id, bad)
        assert chat.session(db, s.id).context_bytes == 0
        near_max = chat.new_session(db, 1, LUNA, context_bytes=MAX_INT64 - 2, now=NOW)
        with pytest.raises(ValueError, match="64-bit integer"):
            chat.add_context(db, near_max.id, 3)
        with pytest.raises(ValueError, match="64-bit integer"):
            chat.add_turn(db, near_max, text="abc", pins=(), raise_private=False, now=NOW)
        row = db.execute(
            "SELECT rev, context_bytes, typeof(context_bytes) FROM sessions WHERE id = ?",
            (near_max.id,),
        ).fetchone()
        assert tuple(row) == (1, MAX_INT64 - 2, "integer")
        for bad_stored in (-1, "bad"):
            db.execute("UPDATE sessions SET context_bytes = ? WHERE id = ?", (bad_stored, s.id))
            with pytest.raises(ValueError, match="64-bit integer"):
                chat.add_context(db, s.id, 1)
            with pytest.raises(ValueError, match="64-bit integer"):
                chat.add_turn(db, s, text="a", pins=(), raise_private=False, now=NOW)
            cur = chat.session(db, s.id)
            assert (cur.rev, cur.context_bytes) == (1, bad_stored)
        for bad_limit in (True, False, 1.5, 0, -1):
            with pytest.raises(ValueError, match="positive integer"):
                chat.events_after(db, s.id, 0, cast(Any, bad_limit))


def test_log_admin_read_and_usage_reject_blank_or_nul_strings(store: ChatStore) -> None:
    with store.write() as db:
        s = chat.new_session(db, 1, LUNA, context_bytes=0, label="private", now=NOW)
        for bad_reason in ("", "   ", "\t\n", "ok\x00bad"):
            with pytest.raises(ValueError, match="reason"):
                chat.log_admin_read(db, 7, s.id, bad_reason, now=NOW)
        assert chat.admin_reads(db, s.id) == ()

    for bad_id in ("", "   ", "\t", "a\x00b"):
        assert usage_of({"apiCallId": bad_id}).request_id is None
        assert usage_of({"providerCallId": bad_id}).request_id is None
        assert usage_of({"apiCallId": bad_id, "providerCallId": "p-1"}).request_id == "p-1"


def test_waiters_forget_and_safe_leave(monkeypatch: pytest.MonkeyPatch) -> None:
    entered = Event()

    class ObservedCondition(Condition):
        def wait(self, timeout: float | None = None) -> bool:
            entered.set()
            return super().wait(timeout)

    monkeypatch.setattr(chat, "Condition", ObservedCondition)
    waiters = Waiters()
    with pytest.raises(KeyError):
        waiters.leave(42)
    assert [waiters.enter(42) for _ in range(4)] == [True, True, True, True]
    assert waiters.enter(42) is False
    waiters.leave(42)
    assert waiters.enter(42) is True
    waiters.bump("s1")
    assert waiters.generation("s1") == 1 and waiters.forget("s1") is True
    assert waiters.generation("s1") == 2 and "s1" not in waiters._generations

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(waiters.wait, "s2", 2, 0.5)
        assert entered.wait(timeout=0.5) and waiters.forget("s2") is False
        waiters.bump("s2")
        assert pending.result(timeout=0.5) == 3
    assert waiters.forget("s2") is True


def test_waiters_forget_and_cap_do_not_drop_wakeups() -> None:
    waiters = Waiters(max_sessions=2)
    for _ in range(3):
        waiters.bump("s1")
    seen = waiters.generation("s1")
    assert seen == 3 and waiters.forget("s1") is True
    waiters.bump("s1")
    started = time.perf_counter()
    assert waiters.wait("s1", seen, 0.5) > seen and time.perf_counter() - started < 0.25

    waiters.bump("s2")
    seen_s2 = waiters.generation("s2")
    waiters.bump("s3")
    waiters.bump("s4")
    assert "s2" not in waiters._generations and len(waiters._generations) == 2
    assert waiters.wait("s2", seen_s2, 0.5) > seen_s2
    waiters._generations.update({"s5": 1, "s6": 2})
    waiters._evict_idle()
    assert len(waiters._generations) == 2


def test_dead_sending_transition_removed_from_table(store: ChatStore) -> None:
    assert "sending" not in chat._TRANSITIONS["saved"]
    with store.write() as db:
        _, mid, _ = _started(db)
        db.execute("UPDATE messages SET state = 'saved' WHERE id = ?", (mid,))
        with pytest.raises(ValueError, match="begin_send"):
            chat.set_state(db, mid, "sending", now=NOW)


def test_labels_defense_in_depth_checks(store: ChatStore) -> None:
    with store.write() as db:
        sid, mid, hold = _started(db)
        (pub_id,) = db.execute(
            """INSERT INTO files (session_id, name, sha256, size, mark, state)
               VALUES (?, 'pub.txt', 'h2', 10, 'public', 'attached') RETURNING id""",
            (sid,),
        ).fetchone()
        assert pub_id == 1
        bool_cite = Labelled("ok", "public", (Cite("pub.txt", None, None, cast(Any, True)),))
        assert release(db, sid, mid, bool_cite, hold) == Released(FILE_REPLACED, 2)

        (priv_id,) = db.execute(
            """INSERT INTO files (session_id, name, sha256, size, mark, state)
               VALUES (?, 'secret.txt', 'h1', 10, 'private', 'attached') RETURNING id""",
            (sid,),
        ).fetchone()
        priv_cite = Labelled("secret", "public", (Cite("secret.txt", None, None, priv_id),))
        assert release(db, sid, mid, priv_cite, hold) == Released(FILE_REPLACED, 3)
        assert chat.transcript(db, sid)[-1].cites == ()
        assert not labels._files_are_current(db, sid, priv_cite.cites, session_label="unknown")

        p_sid, p_mid, p_hold = _started(db, label="private")
        (p_file,) = db.execute(
            """INSERT INTO files (session_id, name, sha256, size, mark, state)
               VALUES (?, 'priv.txt', 'h3', 10, 'private', 'attached') RETURNING id""",
            (p_sid,),
        ).fetchone()
        ok_priv = Labelled("private body", "private", (Cite("priv.txt", None, None, p_file),))
        assert release(db, p_sid, p_mid, ok_priv, p_hold) == Released("private body", 2)

        writes: list[str] = []
        db.set_trace_callback(writes.append)
        plain = Labelled("plain", "public")
        assert release(db, p_sid, p_mid, plain, p_hold) == Released("plain", 3)
        assert not any("SET cites =" in stmt for stmt in writes)


def test_labels_rejects_forged_hold_model_ceiling_and_none_id(store: ChatStore) -> None:
    with store.write() as db:
        sid, mid, hold = _started(db, model=OPUS, context=395_900, ceiling=400_000)
        forged = replace(hold, model=LUNA, context_tokens=1_050_000)
        assert release(db, sid, mid, Labelled("12345", "public"), forged) == Held(TOO_LONG)

        db.execute("UPDATE messages SET hold_id = NULL WHERE id = ?", (mid,))
        forged_none = replace(hold, id=cast(Any, None))
        with pytest.raises(chat.Missing, match=r"^The hold does not belong to the message\.$"):
            release(db, sid, mid, Labelled("ok", "public"), forged_none)
