"""Causal regression tests for Astra CR-3 Slice 1b hardening (CR3-05, CR3-06, CR3-07)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
import threading
import time
from collections.abc import Awaitable, Callable, Mapping
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from iq_1b_fixtures import add_session, iq_db, sid

from deploy_workflow.accounts import store as account_store
from deploy_workflow.iq import (
    chat,
    drafts,
    forks,
    gates,
    install,
    runtime,
    sandbox,
    schema_1b,
    session_locks,
    signal_carry,
    signal_tools,
)
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.outbound import Turn
from deploy_workflow.iq.signal_carry import Carried, Holder
from deploy_workflow.signal import store
from deploy_workflow.signal.feeds import Entry

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
SIGNAL_NOW = datetime(2026, 3, 2, 10, 0, 1, tzinfo=UTC)
_MODEL = "copilot-luna-xhigh"


def _account() -> account_store.Account:
    return account_store.Account(
        1, '["local","u1"]', "U1", "u1@e.com", None, None, "analyst", NOW, False
    )


class _FakeSession:
    def __init__(self, session_id: str, on_disconnect: Callable[[], Awaitable[None]]) -> None:
        self.session_id = session_id
        self._on_disconnect = on_disconnect

    def on(self, _handler: Callable[[Any], None], /) -> Callable[[], None]:
        return lambda: None

    async def send(self, _text: str, /) -> str:
        return ""

    async def abort(self) -> None:
        return None

    async def disconnect(self) -> None:
        await self._on_disconnect()


class _FakeClient:
    def __init__(self, on_fork: Callable[[str, str], Awaitable[runtime.IqSession]]) -> None:
        self._on_fork = on_fork

    async def start(self) -> None:
        return None

    async def list_models(self) -> list[dict[str, Any]]:
        return []

    async def create_session(self, **options: Any) -> runtime.IqSession:
        raise NotImplementedError

    async def resume_session(self, session_id: str, **options: Any) -> runtime.IqSession:
        raise NotImplementedError

    async def fork_session(
        self, session_id: str, to_event_id: str, **options: Any
    ) -> runtime.IqSession:
        return await self._on_fork(session_id, to_event_id)

    async def stop(self) -> None:
        return None

    async def force_stop(self) -> None:
        return None

    def on_close(self, handler: Callable[[], None]) -> None:
        return None


def _fork_rig(
    tmp_path: Path, on_fork: Callable[[str, str], Awaitable[runtime.IqSession]]
) -> tuple[ChatStore, runtime.Runtime, forks.ForkDeps, str, int]:
    folder = tmp_path / "accounts"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    iq_store.Store(folder)
    chats = ChatStore(folder)
    install.ensure(folder, schema_1b.FAMILY)
    install.ensure(folder, forks.FAMILY)
    with chats.write() as db:
        src = chat.new_session(db, 1, _MODEL, context_bytes=0, now=NOW)
        chat.set_fork_sdk_session(db, src.id, "sdk-src")
        analyst, ans = chat.add_turn(db, src, text="Q", pins=(), raise_private=False, now=NOW)
        chat.set_state(db, ans.id, "failed", cause="not sent", now=NOW)
        forks.record_message_event(db, analyst.id, "u1")
    host = runtime.Runtime(lambda _req: _FakeClient(on_fork), folder, {})
    deps = forks.ForkDeps(chats, host, session_locks.SessionLocks(), "Sys.", folder)
    return chats, host, deps, src.id, analyst.id


def test_fork_times_out_pending_future_and_cancels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gates, "ON", frozenset({"fork"}))
    monkeypatch.setattr(forks, "_FORK_TIMEOUT_S", 0.05, raising=False)
    cancelled = threading.Event()

    async def slow_fork(_sid: str, _evt: str) -> runtime.IqSession:
        try:
            await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return _FakeSession("sdk-fork-slow", lambda: asyncio.sleep(0))

    chats, host, deps, src_id, mid = _fork_rig(tmp_path, slow_fork)
    try:
        req = forks.ForkRequest(src_id, "edit", source_message_id=mid)
        with pytest.raises(forks.ForkError) as caught:
            forks.fork(deps, _account(), req, now=NOW)
        assert caught.value.code == "fork_failed"
        assert cancelled.wait(timeout=1.0)
        with chats.read() as db:
            row = db.execute("SELECT target_session_id, state, error_code FROM forks").fetchone()
            assert (row["state"], row["error_code"]) == ("failed", "fork_failed")
            assert not forks.is_offered(db, row["target_session_id"])
    finally:
        host.close()


def test_fork_post_commit_disconnect_cancellation_and_timeout_preserve_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gates, "ON", frozenset({"fork"}))
    monkeypatch.setattr(forks, "_FORK_TIMEOUT_S", 2.0, raising=False)
    monkeypatch.setattr(forks, "_DISCONNECT_S", 0.05, raising=False)
    calls = 0
    disconnect_cancelled = threading.Event()

    async def on_disconnect_cancel() -> None:
        raise asyncio.CancelledError

    async def on_disconnect_hang() -> None:
        try:
            await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            disconnect_cancelled.set()
            raise

    async def on_disconnect_ignore_cancel() -> None:
        try:
            await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            await asyncio.sleep(1.0)

    async def make_fork(_sid: str, _evt: str) -> runtime.IqSession:
        nonlocal calls
        calls += 1
        handlers = (on_disconnect_cancel, on_disconnect_hang, on_disconnect_ignore_cancel)
        return _FakeSession(f"sdk-fork-{calls}", handlers[calls - 1])

    chats, host, deps, src_id, mid = _fork_rig(tmp_path, make_fork)
    try:
        req = forks.ForkRequest(src_id, "edit", source_message_id=mid)
        first, second = (forks.fork(deps, _account(), req, now=NOW) for _ in range(2))
        t0 = time.monotonic()
        third = forks.fork(deps, _account(), req, now=NOW)
        assert time.monotonic() - t0 < 0.5
        assert [(r.state, r.error_code) for r in (first, second, third)] == [("ready", None)] * 3
        assert disconnect_cancelled.wait(timeout=1.0)
        with closing(sqlite3.connect(tmp_path / "accounts" / iq_store.FILE)) as blocker:
            blocker.execute("BEGIN IMMEDIATE")
            assert forks._reconcile_outcome(chats, first.id, now=NOW) == "ready"
            blocker.rollback()
        with chats.read() as db:
            assert all(forks.is_offered(db, r.target_session_id) for r in (first, second, third))
    finally:
        host.close()


class _FixedRunner:
    def __init__(self, text: str, files: Mapping[str, bytes]) -> None:
        self._text = text
        self._files = files

    def run(
        self, code: str, files: Mapping[str, bytes], limits: sandbox.Limits
    ) -> sandbox.RunOutput:
        return sandbox.RunOutput(self._text, self._files)


def _draft_place(db: sqlite3.Connection, root: Path) -> drafts.Place:
    add_session(db, sid(1), label="private")
    db.commit()
    return drafts.Place(db, lambda session_id: root / session_id, Turn(sid(1), None, "x"))


def _run_sb(
    place: drafts.Place, text: str, files: Mapping[str, bytes], limit: int
) -> sandbox.SandboxResult:
    req, contract = sandbox.Request("print(1)", ()), sandbox.Contract(sandbox.Limits(1, limit))
    return sandbox.handle(_FixedRunner(text, files), place, req, contract=contract, now=NOW)


def test_sandbox_enforces_output_bytes_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gates, "ON", frozenset({"sandbox"}))
    with iq_db() as db:
        place = _draft_place(db, tmp_path)
        cases = (("hello", {}, 4), ("abcd", {"a.txt": b"ef", "b.txt": b"ghij"}, 8))
        for text, files, limit in cases:
            with pytest.raises(sandbox.SandboxRefused, match="^bad_ask$"):
                _run_sb(place, text, files, limit)
        assert db.execute("SELECT id FROM drafts").fetchall() == []
        assert list(tmp_path.iterdir()) == []
        assert len(_run_sb(place, "abcd", {"a.txt": b"ef", "b.txt": b"gh"}, 8).drafts) == 2


def test_sandbox_bad_second_file_leaves_zero_partial_drafts_or_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gates, "ON", frozenset({"sandbox"}))
    with iq_db() as db:
        place = _draft_place(db, tmp_path)
        carried = Carried(1, "news", "https://news.example.test/1", False, 1, 1, "a" * 16)
        signal_carry.carry(db, Holder("session", sid(1)), (carried,), now=NOW)
        db.commit()
        with pytest.raises(drafts.DraftRefused, match="^bad_type$"):
            _run_sb(place, "ok", {"first.txt": b"valid", "second.txt": b"\xff\xfe"}, 64)
        assert db.execute("SELECT id FROM drafts").fetchall() == []
        carried_drafts = "SELECT holder_id FROM signal_carry WHERE holder_kind = 'draft'"
        assert db.execute(carried_drafts).fetchall() == []
        assert list(tmp_path.iterdir()) == []


def test_drafts_write_many_commits_atomically(tmp_path: Path) -> None:
    with iq_db() as db:
        place = _draft_place(db, tmp_path)
        carried = Carried(1, "news", "https://news.example.test/1", False, 1, 1, "a" * 16)
        signal_carry.carry(db, Holder("session", sid(1)), (carried,), now=NOW)
        db.commit()
        db.execute("""
            CREATE TEMP TRIGGER fail_second_draft BEFORE INSERT ON drafts
            WHEN NEW.name = 'second.txt'
            BEGIN SELECT RAISE(ABORT, 'second failed'); END
            """)
        first = drafts.NewDraft("first.txt", b"one", "sandbox")
        second = drafts.NewDraft("second.txt", b"two", "sandbox")
        with pytest.raises(drafts.DraftRefused, match="^damaged$"):
            drafts.write_many(place, (first, second), now=NOW)
        assert not db.in_transaction
        assert db.execute("SELECT id FROM drafts").fetchall() == []
        carried_q = "SELECT holder_id FROM signal_carry WHERE holder_kind = 'draft'"
        assert db.execute(carried_q).fetchall() == []
        assert [p for p in tmp_path.rglob("*") if p.is_file()] == []
        add_session(db, sid(2), label="private")
        db.commit()
        p2 = drafts.Place(db, lambda s: tmp_path / s, Turn(sid(2), None, "y"))
        saved = drafts.write(p2, drafts.NewDraft("keep.md", b"shared", "model"), now=NOW)
        shared = drafts.NewDraft("f.txt", b"shared", "sandbox")
        with pytest.raises(drafts.DraftRefused, match="^damaged$"):
            drafts.write_many(place, (shared, second), now=NOW)
        assert (tmp_path / sid(1) / "drafts" / saved.sha256).read_bytes() == b"shared"
        assert drafts.read(p2, saved.id)[1] == b"shared"


def test_drafts_write_many_rollback_and_savepoint_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert forks._timeout_seconds(10**400) == forks._MAX_TIMEOUT_S
    with pytest.raises(forks.ForkError, match="^bad_ask$"):
        forks._timeout_seconds(-(10**400))
    db_file = tmp_path / "drafts.sqlite"
    with iq_db(db_file) as db, closing(sqlite3.connect(db_file)) as other:
        db.execute("PRAGMA busy_timeout = 50")
        place = _draft_place(db, tmp_path)
        add_session(other, sid(2), label="private")
        other.commit()
        first = drafts.NewDraft("first.txt", b"rollback-one", "sandbox")
        second = drafts.NewDraft("second.txt", b"rollback-two", "sandbox")
        first_sha = hashlib.sha256(first.content).hexdigest()
        db.set_authorizer(
            lambda act, _1, a2, _d, _t: (
                sqlite3.SQLITE_DENY
                if act == sqlite3.SQLITE_SAVEPOINT and a2 == "draft_batch"
                else sqlite3.SQLITE_OK
            )
        )
        with pytest.raises(drafts.DraftRefused, match="^damaged$"):
            drafts.write_many(place, (first, second), now=NOW)
        db.set_authorizer(None)
        assert not db.in_transaction
        assert [p for p in tmp_path.rglob("*") if p.is_file()] == [db_file]
        db.execute(
            "CREATE TEMP TRIGGER rb_second BEFORE INSERT ON drafts WHEN NEW.name = 'second.txt' "
            "BEGIN SELECT RAISE(ROLLBACK, 'rb'); END"
        )
        with pytest.raises(drafts.DraftRefused, match="^damaged$"):
            drafts.write_many(place, (first, second), now=NOW)
        assert not db.in_transaction
        assert [p for p in tmp_path.rglob("*") if p.is_file()] == [db_file]
        real_cleanup = drafts._cleanup_created

        def run_with_hook(before: Callable[[], object], after: Callable[[], object]) -> Path:
            def hooked(conn: sqlite3.Connection, folder: Path, created: Any) -> None:
                before()
                try:
                    real_cleanup(conn, folder, created)
                finally:
                    after()

            with monkeypatch.context() as patch:
                patch.setattr(drafts, "_cleanup_created", hooked)
                with pytest.raises(drafts.DraftRefused, match="^damaged$"):
                    drafts.write_many(place, (first, second), now=NOW)
            return tmp_path / sid(1) / "drafts" / first_sha

        blob = run_with_hook(lambda: other.execute("BEGIN IMMEDIATE"), other.rollback)
        assert blob.read_bytes() == first.content
        blob.unlink()
        adopt = (
            "INSERT INTO drafts (session_id, name, sha256, stored_in, label, origin, "
            "replaces, made_at) VALUES (?, 'k.txt', ?, ?, 'private', 'sandbox', NULL, ?)"
        )
        blob = run_with_hook(
            lambda: (
                other.execute(adopt, (sid(2), first_sha, sid(2), NOW.isoformat())),
                other.commit(),
            ),
            lambda: None,
        )
        assert blob.read_bytes() == first.content


def test_signal_search_orders_fractional_seconds_and_offsets_accurately(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as db:
        src = store.propose_source(db, "Example P", "news", "https://news.example.test/s", "owner")
        store.set_source_state(db, src, "approved")
        store.set_source_policy(db, src, ai_permitted=True)
        base = datetime(2026, 3, 2, 10, 0, 0, tzinfo=UTC)
        stamps = (
            (1, "2026-03-02T10:00:00.900000+00:00"),
            (2, "2026-03-02T10:00:00.100000+00:00"),
            (3, "2026-03-02T12:00:00.500+02:00"),
            (4, "2026-03-02T10:00:00.100Z"),
            (5, "2026-03-02T10:00:00.500001+00:00"),
            (6, "2026-03-02T12:00:00.999999+02:00"),
            (7, "2026-03-02T10:00:01.000001Z"),
            (8, "2026-03-02T05:00:00.05-05:00"),
            (9, "2026-03-02T10:00:00.500000+00:00"),
        )
        for story_id, published_at in stamps:
            entry = Entry("Example P subsecond", f"https://news.example.test/{story_id}", base, "")
            store.add_story(db, src, entry, base)
            with db:
                sql = "UPDATE stories SET published_at = ? WHERE id = ?"
                db.execute(sql, (published_at, story_id))

    top_one = signal_tools.handle_search(
        tmp_path, {"query": "Example subsecond", "limit": 1}, now=SIGNAL_NOW
    )
    assert [row["story_id"] for row in json.loads(top_one.text)] == [6]
    all_rows = signal_tools.handle_search(
        tmp_path, {"query": "Example subsecond", "limit": 10}, now=SIGNAL_NOW
    )
    assert [row["story_id"] for row in json.loads(all_rows.text)] == [6, 1, 5, 9, 3, 4, 2, 8]
    at_600ms = datetime(2026, 3, 2, 10, 0, 0, 600_000, tzinfo=UTC)
    item_3 = signal_tools.handle_item(tmp_path, {"story_id": 3}, now=at_600ms)
    item_6 = signal_tools.handle_item(tmp_path, {"story_id": 6}, now=SIGNAL_NOW)
    assert json.loads(item_3.text)["story_id"] == 3
    assert json.loads(item_6.text)["story_id"] == 6
    with pytest.raises(signal_tools.ToolRefused, match="^not_found$"):
        signal_tools.handle_item(tmp_path, {"story_id": 7}, now=SIGNAL_NOW)
