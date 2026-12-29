"""Independent answer key for IQ slice 1b fork schema family and helpers."""

from __future__ import annotations

import asyncio
import os
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import copilot
import pytest

import react_frontend
from deploy_workflow.accounts import store as account_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    chat,
    chat_schema,
    drafts,
    forks,
    gates,
    install,
    runtime,
    schema_1b,
    session_locks,
    signal_carry,
    spend,
)
from deploy_workflow.iq import runner as iq_runner
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.outbound import Turn
from deploy_workflow.iq.signal_carry import Carried, Holder
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import iq as iq_routes

DIGEST = "43f191e1924f3f861d062b73bc7839ea225aecbec69f5c795ac01396fdc0021d"
NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
_REAL_CONNECT = sqlite3.connect
_WRITES = ("INSERT", "UPDATE", "CREATE", "REPLACE", "DELETE", "DROP", "ALTER", "BEGIN IMMEDIATE")

_EXPECTED_NAMES = frozenset(
    {
        "fork_message_events",
        "fork_message_events_by_event",
        "fork_message_events_guard_update",
        "fork_message_events_no_delete",
        "fork_message_events_no_replacement",
        "fork_message_events_positive_rowid",
        "forks",
        "forks_by_owner_state",
        "forks_by_source",
        "forks_guard_update",
        "forks_no_delete",
        "forks_no_replacement",
        "forks_positive_rowid",
        "sqlite_autoindex_forks_1",
    }
)

# Literal object name sets from origin/gemini/iq-s4-1c-4a (R14-L-E).
_ALERTS_NAMES = frozenset(
    {
        "alerts",
        "alerts_immutable",
        "alerts_keep_rows",
        "alerts_new_key",
        "alerts_one_no_data_per_gap",
        "cover_access",
        "cover_access_immutable",
        "cover_access_keep_rows",
        "cover_access_new_key",
        "covers",
        "covers_end_once",
        "covers_keep_rows",
        "covers_new_key",
        "monitor_state",
        "monitor_state_advance",
        "monitor_state_keep_rows",
        "monitor_state_new_key",
        "monitors",
        "monitors_end_once",
        "monitors_keep_rows",
        "monitors_new_key",
        "observations",
        "observations_immutable",
        "observations_keep_rows",
        "observations_new_key",
        "receipts",
        "receipts_advance",
        "receipts_keep_rows",
        "receipts_new_key",
        "sqlite_autoindex_receipts_1",
    }
)
_VERIFICATIONS_NAMES = frozenset(
    {
        "skill_verifications",
        "skill_verifications_guard_delete",
        "skill_verifications_guard_insert",
        "skill_verifications_guard_update",
    }
)


def _assert_disjoint_names() -> None:
    with closing(sqlite3.connect(":memory:")) as mem:
        mem.executescript(iq_store._SCHEMA)
        store_names = frozenset(
            name.lower() for (name,) in mem.execute("SELECT name FROM sqlite_master")
        )
    chat_names = install.Family(name="chat", version=1, ddl=chat_schema.DDL).names
    for other in (
        store_names,
        chat_names,
        schema_1b.FAMILY.names,
        _ALERTS_NAMES,
        _VERIFICATIONS_NAMES,
    ):
        assert forks.FAMILY.names.isdisjoint(other)


def _refuses_integrity(db: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> None:
    with pytest.raises(sqlite3.IntegrityError), db:
        db.execute(sql, params)


def _insert_fork(
    db: sqlite3.Connection,
    row_id: int,
    sids: tuple[str, str],
    kind: str,
    message_id: int | None,
) -> None:
    source_id, target_id = sids
    cols = (
        "(id, source_session_id, target_session_id, owner_id, kind, source_message_id, "
        "boundary_event_id, source_label, state, error_code, created_at, updated_at)"
    )
    sql = (
        f"INSERT INTO forks {cols} "
        "VALUES (?, ?, ?, 1, ?, ?, 'evt-0', 'public', 'pending', NULL, ?, ?)"
    )
    at = NOW.isoformat()
    with db:
        db.execute(sql, (row_id, source_id, target_id, kind, message_id, at, at))


def _assert_forks_checks(db: sqlite3.Connection, sids: tuple[str, ...], msg_id: int) -> None:
    s_src, s_tgt1, s_tgt2, s_tgt3 = sids
    base = (
        "INSERT INTO forks (source_session_id, target_session_id, owner_id, kind, "
        "source_message_id, boundary_event_id, source_label, state, error_code, "
        "created_at, updated_at) VALUES (?, ?, 1, ?, ?, 'evt-0', 'public', ?, ?, ?, ?)"
    )
    at = NOW.isoformat()
    _refuses_integrity(db, base, (s_src, s_tgt1, "edit", msg_id, "failed", None, at, at))
    _refuses_integrity(db, base, (s_src, s_tgt1, "edit", msg_id, "pending", "fork_failed", at, at))
    _refuses_integrity(db, base, (s_src, s_tgt1, "edit", msg_id, "failed", "other", at, at))
    _refuses_integrity(db, base, (s_src, s_src, "edit", msg_id, "pending", None, at, at))
    _refuses_integrity(db, base, (s_src, s_tgt1, "edit", None, "pending", None, at, at))
    _refuses_integrity(db, base, (s_src, s_tgt1, "regenerate", None, "pending", None, at, at))

    _insert_fork(db, 11, (s_src, s_tgt1), "branch", None)
    _refuses_integrity(db, "UPDATE forks SET state = 'failed', error_code = NULL WHERE id = 11")
    _refuses_integrity(
        db, "UPDATE forks SET state = 'ready', error_code = 'fork_failed' WHERE id = 11"
    )
    with db:
        db.execute(
            "UPDATE forks SET state = 'failed', error_code = 'start_up_interrupted', "
            "updated_at = ? WHERE id = 11",
            (at,),
        )
    _insert_fork(db, 12, (s_src, s_tgt2), "regenerate", msg_id)
    with db:
        db.execute("UPDATE forks SET state = 'failed', error_code = 'fork_failed' WHERE id = 12")
    _refuses_integrity(db, base, (s_src, s_tgt3, "branch", None, "ready", "fork_failed", at, at))


def _assert_forks_triggers(db: sqlite3.Connection, sids: tuple[str, ...], msg_id: int) -> None:
    s_src, s_tgt1, s_tgt2, s_tgt3 = sids
    at = NOW.isoformat()
    _insert_fork(db, 101, (s_src, s_tgt1), "edit", msg_id)
    repl = (
        "INSERT OR REPLACE INTO forks (id, source_session_id, target_session_id, owner_id, kind, "
        "source_message_id, boundary_event_id, source_label, state, error_code, "
        "created_at, updated_at) VALUES (?, ?, ?, 1, 'edit', ?, 'evt-0', 'public', 'pending', "
        "NULL, ?, ?)"
    )
    _refuses_integrity(db, repl, (101, s_src, s_tgt2, msg_id, at, at))
    _refuses_integrity(db, repl, (102, s_src, s_tgt1, msg_id, at, at))
    _refuses_integrity(db, repl, (0, s_src, s_tgt2, msg_id, at, at))
    direct_state = (
        "INSERT INTO forks (id, source_session_id, target_session_id, owner_id, kind, "
        "source_message_id, boundary_event_id, source_label, state, error_code, "
        "created_at, updated_at) "
        "VALUES (?, ?, ?, 1, 'edit', ?, 'evt-0', 'public', ?, ?, ?, ?)"
    )
    _refuses_integrity(db, direct_state, (104, s_src, s_tgt3, msg_id, "ready", None, at, at))
    _refuses_integrity(
        db, direct_state, (105, s_src, s_tgt3, msg_id, "failed", "fork_failed", at, at)
    )
    _refuses_integrity(db, "UPDATE forks SET state = 'pending' WHERE id = 101")

    for col, bad_val in (
        ("id", 999),
        ("source_session_id", s_tgt3),
        ("target_session_id", s_tgt3),
        ("owner_id", 2),
        ("kind", "branch"),
        ("source_message_id", None),
        ("boundary_event_id", "evt-other"),
        ("source_label", "private"),
        ("created_at", "2026-12-20T10:00:00+00:00"),
    ):
        _refuses_integrity(
            db, f"UPDATE forks SET state = 'ready', {col} = ? WHERE id = 101", (bad_val,)
        )

    with db:
        db.execute("UPDATE forks SET state = 'ready' WHERE id = 101")
    _refuses_integrity(
        db, "UPDATE forks SET state = 'failed', error_code = 'fork_failed' WHERE id = 101"
    )
    _insert_fork(db, 103, (s_src, s_tgt2), "edit", msg_id)
    with db:
        db.execute("UPDATE forks SET state = 'failed', error_code = 'fork_failed' WHERE id = 103")
    _refuses_integrity(db, "UPDATE forks SET state = 'ready', error_code = NULL WHERE id = 103")
    _refuses_integrity(db, "DELETE FROM forks WHERE id = 101")


def _assert_message_events_guards(db: sqlite3.Connection, msg_id: int, other_id: int) -> None:
    with db:
        db.execute(
            "INSERT INTO fork_message_events (message_id, sdk_event_id) VALUES (?, ?)",
            (msg_id, "evt-1"),
        )
    _refuses_integrity(
        db,
        "INSERT INTO fork_message_events (message_id, sdk_event_id) VALUES (?, ?)",
        (msg_id, "evt-2"),
    )
    _refuses_integrity(
        db,
        "INSERT OR REPLACE INTO fork_message_events (message_id, sdk_event_id) VALUES (?, ?)",
        (msg_id, "evt-2"),
    )
    _refuses_integrity(
        db, "UPDATE fork_message_events SET sdk_event_id = 'evt-2' WHERE message_id = ?", (msg_id,)
    )
    _refuses_integrity(db, "DELETE FROM fork_message_events WHERE message_id = ?", (msg_id,))
    _refuses_integrity(
        db,
        "INSERT INTO fork_message_events (message_id, sdk_event_id) VALUES (?, ?)",
        (other_id, ""),
    )
    _refuses_integrity(
        db,
        "INSERT INTO fork_message_events (message_id, sdk_event_id) VALUES (?, ?)",
        (other_id, "evt\x001"),
    )


def _private_folder(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


def test_iq1bfork_family_pin_and_disjoint_names(tmp_path: Path) -> None:
    assert len(forks.DDL) == 13
    assert forks.FAMILY.name == "iq1bfork" and forks.FAMILY.version == 1
    assert forks.FAMILY.sha256 == DIGEST
    assert forks.FAMILY.tables == frozenset({"fork_message_events", "forks"})
    assert len(forks.FAMILY.names) == 14 and forks.FAMILY.names == _EXPECTED_NAMES
    assert forks.FAMILY.backup == "iq.db.before-iq1bfork-1"
    assert forks.FAMILY.version_key == "iq1bfork_schema_version"
    assert forks.FAMILY.hash_key == "iq1bfork_schema_sha256"
    _assert_disjoint_names()

    folder = _private_folder(tmp_path / "accounts")
    iq_store.Store(folder)
    chats = ChatStore(folder)
    install.ensure(folder, schema_1b.FAMILY)
    install.ensure(folder, forks.FAMILY)
    assert (folder / "iq.db.before-iq1bfork-1").is_file()

    with chats.write() as db:
        src = chat.new_session(db, 1, "copilot-luna-xhigh", context_bytes=0, now=NOW)
        analyst, assistant = chat.add_turn(
            db, src, text="Question", pins=(), raise_private=False, now=NOW
        )
        check_targets = tuple(
            chat.new_session(db, 1, "copilot-luna-xhigh", context_bytes=0, now=NOW).id
            for _ in range(3)
        )
        trig_targets = tuple(
            chat.new_session(db, 1, "copilot-luna-xhigh", context_bytes=0, now=NOW).id
            for _ in range(3)
        )

    with install.connect(folder / iq_store.FILE) as db:
        meta = dict(
            db.execute(
                "SELECT key, value FROM meta WHERE key IN (?, ?)",
                ("iq1bfork_schema_version", "iq1bfork_schema_sha256"),
            )
        )
        assert meta == {"iq1bfork_schema_version": "1", "iq1bfork_schema_sha256": DIGEST}
        names = {
            name
            for (name,) in db.execute(
                "SELECT name FROM main.sqlite_master "
                "WHERE tbl_name IN ('forks', 'fork_message_events')"
            )
        }
        assert names == _EXPECTED_NAMES
        _assert_forks_checks(db, (src.id, *check_targets), analyst.id)
        _assert_forks_triggers(db, (src.id, *trig_targets), analyst.id)
        _assert_message_events_guards(db, analyst.id, assistant.id)


def test_set_fork_sdk_session_sets_once_on_fresh_session(tmp_path: Path) -> None:
    folder = _private_folder(tmp_path / "accounts")
    iq_store.Store(folder)
    chats = ChatStore(folder)
    with chats.write() as db:
        fresh = chat.new_session(db, 1, "copilot-luna-xhigh", context_bytes=0, now=NOW)
        turned = chat.new_session(db, 1, "copilot-luna-xhigh", context_bytes=0, now=NOW)
        chat.add_turn(db, turned, text="Hello", pins=(), raise_private=False, now=NOW)
        started = chat.new_session(db, 1, "copilot-luna-xhigh", context_bytes=0, now=NOW)
        db.execute("UPDATE sessions SET generation = 1 WHERE id = ?", (started.id,))
        archived = chat.new_session(db, 1, "copilot-luna-xhigh", context_bytes=0, now=NOW)
        chat.archive(db, archived.id)

    with chats.write() as db:
        chat.set_fork_sdk_session(db, fresh.id, "sdk-fork-1")
        assert chat.session(db, fresh.id).sdk_session_id == "sdk-fork-1"
        with pytest.raises(chat.Missing):
            chat.set_fork_sdk_session(db, fresh.id, "sdk-fork-2")
        assert chat.session(db, fresh.id).sdk_session_id == "sdk-fork-1"

        with pytest.raises(chat.Missing):
            chat.set_fork_sdk_session(db, turned.id, "sdk-fork-3")
        assert chat.session(db, turned.id).sdk_session_id is None

        with pytest.raises(chat.Missing):
            chat.set_fork_sdk_session(db, started.id, "sdk-fork-4")
        assert chat.session(db, started.id).sdk_session_id is None

        with pytest.raises(chat.Missing):
            chat.set_fork_sdk_session(db, archived.id, "sdk-1")
        assert chat.session(db, archived.id).sdk_session_id is None

        with pytest.raises(chat.Missing):
            chat.set_fork_sdk_session(db, uuid4().hex, "sdk-fork-5")
        bad_sids: tuple[Any, ...] = ("", "a\x00b", 123, None)
        for bad_sid in bad_sids:
            with pytest.raises(chat.Missing):
                chat.set_fork_sdk_session(db, bad_sid, "sdk-fork-6")
        bad_sdks: tuple[Any, ...] = ("", "   ", "  sdk-1  ", "sdk\x001", "\ud800", 123)
        for bad_sdk in bad_sdks:
            with pytest.raises(ValueError):
                chat.set_fork_sdk_session(db, started.id, bad_sdk)


def _setup_server_dirs(tmp_path: Path, base: Path) -> tuple[Path, Path, Path]:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    csp = "<meta http-equiv='Content-Security-Policy' content=\"connect-src 'none'\">"
    (web / "index.html").write_text(f"<html><head>{csp}</head><body></body></html>", "utf-8")
    folder = tmp_path / f"accounts-{base.name}"
    with closing(account_store.open_db(folder)):
        pass
    iq_seed.publish(Layout(base), "base")
    return base, web, folder


def _assert_partial_fork_starts_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, factory: Any
) -> None:
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as base_name:
        root, web, partial_folder = _setup_server_dirs(tmp_path, Path(base_name))
        iq_store.Store(partial_folder)
        ChatStore(partial_folder)
        install.ensure(partial_folder, schema_1b.FAMILY)
        iq_path = partial_folder / iq_store.FILE
        with closing(sqlite3.connect(iq_path)) as db, db:
            db.execute("CREATE TABLE forks (id INTEGER)")
        before = iq_path.read_bytes()
        deps, chat_store = react_frontend._open_iq(partial_folder, Layout(root), None)
        assert isinstance(deps, iq_routes.Off) and deps.reason == "not_this_build"
        assert chat_store is None and iq_path.read_bytes() == before
        recover_calls = 0

        def count_recover(_self: iq_runner.Runner) -> None:
            nonlocal recover_calls
            recover_calls += 1

        monkeypatch.setattr(iq_runner.Runner, "recover", count_recover)
        with react_frontend.make_server(
            root,
            web=web,
            environ={},
            sign_in=True,
            accounts_dir=partial_folder,
            iq_client_factory=factory,
        ):
            pass
        assert recover_calls == 0 and iq_path.read_bytes() == before


def test_open_iq_installs_iq1bfork_before_recover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert gates.ON == frozenset() and not gates.enabled("fork")
    timeline: list[tuple[str, str]] = []
    original_ensure = install.ensure
    original_recover = iq_runner.Runner.recover

    def tracked_connect(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        conn = _REAL_CONNECT(*args, **kwargs)
        target = str(args[0]) if args else ""
        if target.endswith(iq_store.FILE) or f"{iq_store.FILE}?" in target:
            conn.set_trace_callback(
                lambda sql: (
                    timeline.append(("sql_write", sql))
                    if sql.lstrip().upper().startswith(_WRITES)
                    else None
                )
            )
        return conn

    def tracked_ensure(
        folder: Path, family: install.Family, *, copy: Callable[[Path], Path] | None = None
    ) -> None:
        timeline.append(("ensure_start", family.name))
        try:
            original_ensure(folder, family, copy=copy)
        finally:
            timeline.append(("ensure_done", family.name))

    def tracked_recover(self_runner: iq_runner.Runner) -> None:
        timeline.append(("recover", ""))
        original_recover(self_runner)

    factory = scripted.factory(lambda _text: scripted.Script([]))
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as base_name:
        root, web, folder = _setup_server_dirs(tmp_path, Path(base_name))
        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", tracked_connect)
            patch.setattr(install, "ensure", tracked_ensure)
            patch.setattr(iq_runner.Runner, "recover", tracked_recover)
            with react_frontend.make_server(
                root,
                web=web,
                environ={},
                sign_in=True,
                accounts_dir=folder,
                iq_client_factory=factory,
            ):
                pass

    ensure_done = [(i, n) for i, (k, n) in enumerate(timeline) if k == "ensure_done"]
    ensure_start = [(i, n) for i, (k, n) in enumerate(timeline) if k == "ensure_start"]
    recover_at = [i for i, (k, _) in enumerate(timeline) if k == "recover"]
    assert [n for _, n in ensure_done][:3] == ["chat", "iq1b", "iq1bfork"]
    assert len(recover_at) == 1 and len(ensure_done) == len(ensure_start)
    assert all(done_idx < recover_at[0] for done_idx, _ in ensure_done)
    gaps = [
        timeline[ensure_done[i][0] + 1 : ensure_start[i + 1][0]]
        for i in range(len(ensure_done) - 1)
    ] + [timeline[ensure_done[-1][0] + 1 : recover_at[0]]]
    assert [item for gap in gaps for item in gap if item[0] == "sql_write"] == []

    _assert_partial_fork_starts_off(tmp_path / "partial", monkeypatch, factory)


_MODEL = "copilot-luna-xhigh"


def _account(aid: int = 1, *, role: str = "analyst", off: bool = False) -> account_store.Account:
    return account_store.Account(
        aid, f'["local","u{aid}"]', f"U{aid}", f"u{aid}@e.com", None, None, role, NOW, off
    )


def _raise(exc: BaseException) -> Any:
    raise exc


_SEND_OPT: dict[str, Any] = {"pins": (), "private_pick": False, "accept_private": False}
_SEND_OPT["seat_tokens"], _SEND_OPT["now"] = None, NOW


def _new_s(db: sqlite3.Connection, src_id: str | None = None) -> chat.Session:
    return chat.new_session(db, 1, _MODEL, context_bytes=0, source_id=src_id, now=NOW)


def _open_fork_chats(folder: Path) -> ChatStore:
    iq_store.Store(folder)
    chats = ChatStore(folder)
    install.ensure(folder, schema_1b.FAMILY)
    install.ensure(folder, forks.FAMILY)
    return chats


class _Rig:
    def __init__(self, tmp_path: Path) -> None:
        self.folder, self.clients = _private_folder(tmp_path / "accounts"), []
        self.chats = _open_fork_chats(self.folder)
        base = scripted.factory(lambda _t: scripted.Script([scripted.Delta("A"), scripted.Idle()]))
        self.host = runtime.Runtime(
            lambda r: (self.clients.append(c := base(r)), c)[1], self.folder, {}
        )
        self.spend, self.waiters = spend.Spend(call=lambda _m: Decimal("1.00")), chat.Waiters()
        self.runner = iq_runner.Runner(
            self.chats, self.host, self.spend, self.waiters, system="Sys.", clock=lambda: NOW
        )
        locks = session_locks.SessionLocks()
        self.deps = forks.ForkDeps(self.chats, self.host, locks, "Sys.", self.folder)
        with self.chats.write() as db:
            self.spend.set_budget(db, 1, Decimal("100.00"), _MODEL, actor_id=7, now=NOW)

    def send_turn(self, sid: str | None = None, text: str = "Q") -> tuple[Any, ...]:
        with self.chats.write() as db:
            s = chat.session(db, sid) if sid else _new_s(db)
            sent = self.spend.send(db, s, rev=s.rev, text=text, **_SEND_OPT)
        assert isinstance(sent, spend.Sent)
        self.runner.start(aid := sent.answer.session_id, sent.answer.id)
        dl = time.monotonic() + 5.0
        while time.monotonic() < dl:
            seen = self.waiters.generation(aid)
            with self.chats.read() as db:
                if (m := chat.transcript(db, aid)[-1]).state not in chat.RUNNING:
                    return chat.session(db, aid), sent.analyst, m
            self.waiters.wait(aid, seen, 0.05)
        raise AssertionError("timeout")

    def two_turns(self) -> tuple[chat.Session, chat.Message, chat.Message, chat.Message]:
        s, a1, ans1 = self.send_turn(text="Turn 1")
        s, a2, _ = self.send_turn(s.id, text="Turn 2")
        return s, a1, ans1, a2

    def fork(self, src_id: str, kind: Any = "edit", **kw: Any) -> forks.ForkRecord:
        req = forks.ForkRequest(src_id, kind, kw.get("msg_id"), kw.get("after"))
        return forks.fork(self.deps, kw.get("actor") or _account(), req, now=NOW)

    def counts(self) -> tuple[int, ...]:
        tables = ("sessions", "forks", "signal_carry", "drafts")
        with self.chats.read() as db:
            return tuple(db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables)

    def holds(self) -> tuple[Decimal, int]:
        with self.chats.read() as db:
            t = self.spend.month_total(db, 1, "2026-12")
            return t, db.execute("SELECT COUNT(*) FROM holds").fetchone()[0]


@pytest.fixture
def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Rig]:
    monkeypatch.setattr(gates, "ON", frozenset({"fork"}))
    r = _Rig(tmp_path)
    try:
        yield r
    finally:
        r.host.close()


def _carried(source_id: int = 1) -> Carried:
    return Carried(source_id, "doc", f"https://signal.example/{source_id}", True, 1, 1, "a" * 16)


def test_fork_is_off_by_default(tmp_path: Path) -> None:
    assert gates.ON == frozenset() and not gates.enabled("fork")
    r = _Rig(tmp_path)
    try:
        src, analyst, _ = r.send_turn()
        before = r.counts()
        with pytest.raises(gates.Off) as caught:
            r.fork(src.id, msg_id=analyst.id)
        assert caught.value.part == "fork" and r.counts() == before and r.clients[-1].forked == []
    finally:
        r.host.close()


def _draft(rig: _Rig, sid: str, name: str, body: bytes) -> drafts.Draft:
    with install.connect(rig.folder / iq_store.FILE) as db:
        place = drafts.Place(db, lambda s: rig.folder / s, Turn(sid, None, "d1"))
        return drafts.write(place, drafts.NewDraft(name, body, "model"), now=NOW)


def test_edit_forks_before_the_edited_message(rig: _Rig) -> None:
    src, _, _, analyst2 = rig.two_turns()
    with rig.chats.read() as db:
        src_transcript = chat.transcript(db, src.id)
    rec = rig.fork(src.id, "edit", msg_id=analyst2.id)
    fs = rig.clients[-1].sessions[-1]
    assert (rec.kind, rec.state, rec.error_code) == ("edit", "ready", None)
    assert rec.source_session_id == src.id and rec.target_session_id != src.id
    assert rig.clients[-1].forked == [(src.sdk_session_id, "u2")] and fs.disconnected
    assert fs.options["continue_pending_work"] is False
    assert fs.options["hooks"]["on_pre_tool_use"]({}, {}) == {"permissionDecision": "deny"}
    with rig.chats.read() as db:
        tgt = chat.session(db, rec.target_session_id)
        assert (tgt.source_id, tgt.rev, tgt.generation) == (src.id, 1, 0)
        assert tgt.sdk_session_id == fs.session_id and forks.is_offered(db, tgt.id)
        assert tgt in forks.offered_sessions(db, 1) and tgt.context_bytes == src.context_bytes
        assert chat.transcript(db, src.id) == src_transcript


def test_regenerate_forks_before_the_same_message(rig: _Rig) -> None:
    src, a1, _, a2 = rig.two_turns()
    rec2 = rig.fork(src.id, "regenerate", msg_id=a2.id)
    rec1 = rig.fork(src.id, "regenerate", msg_id=a1.id)
    assert rec2.kind == rec1.kind == "regenerate" and rec2.state == rec1.state == "ready"
    assert rig.clients[-1].forked == [(src.sdk_session_id, "u2"), (src.sdk_session_id, "u1")]


def test_branch_forks_through_the_chosen_event(rig: _Rig) -> None:
    src, _, answer1, _ = rig.two_turns()
    r_skip = rig.fork(src.id, "branch", after="u1")
    with rig.chats.write() as db:
        forks.record_message_event(db, answer1.id, "a1")
        oa, _ = chat.add_turn(db, o := _new_s(db), text="O", pins=(), raise_private=False, now=NOW)
        for sid, eid in ((src.id, "u1"), (src.id, "\ud800"), (o.id, "u-cross")):
            rig.runner._record_send_event(db, answer1.id, sid, eid)
        assert oa.id not in {r[0] for r in db.execute("SELECT message_id FROM fork_message_events")}
        sent = rig.spend.send(db, chat.session(db, src.id), rev=src.rev, text="T3", **_SEND_OPT)
    assert isinstance(sent, spend.Sent)
    rig.runner._last_act(sent.answer.id, src.id, iq_runner._End("failed", "not sent"), "\ud800")
    with rig.chats.read() as db:
        assert chat.transcript(db, src.id)[-1].state == "failed"
    r_asst, r_after = rig.fork(src.id, "branch", after="u1"), rig.fork(src.id, "branch", after="a1")
    assert r_skip.state == r_asst.state == r_after.state == "ready"
    assert rig.clients[-1].forked == [(src.sdk_session_id, e) for e in ("u2", "a1", "u2")]


def test_a_bad_kind_or_event_makes_no_call(rig: _Rig) -> None:
    src, analyst1, answer1 = rig.send_turn(text="Turn 1")
    other, other_analyst, _ = rig.send_turn(text="Other")
    with rig.chats.write() as db:
        fresh = _new_s(db)
    before, calls_before = rig.counts(), len(rig.clients[-1].forked)
    s, o, f, a1, ans1, oa = src.id, other.id, fresh.id, analyst1.id, answer1.id, other_analyst.id
    bad: list[tuple[str, Any, int | None, str | None]] = [(s, "merge", a1, None)]
    bad += [(s, "edit", None, None), (s, "regenerate", None, None), (s, "edit", ans1, None)]
    bad += [(s, "edit", oa, None), (s, "branch", None, None), (s, "branch", None, "")]
    bad += [(s, "branch", None, "no-evt"), (s, "branch", None, "u1"), (o, "branch", None, "u1")]
    bad += [(f, "edit", a1, None), (s, "edit", 1 << 63, None), (s, "branch", None, "\ud800")]
    for sid, kind, mid, after in bad:
        with pytest.raises(forks.ForkError) as caught:
            rig.fork(sid, kind, msg_id=mid, after=after)
        assert caught.value.code == "bad_ask" and str(caught.value) == "bad_ask"
    with rig.chats.write() as db:
        chat.add_turn(db, src, text="Running", pins=(), raise_private=False, now=NOW)
    with pytest.raises(forks.ForkError, match="bad_ask"):
        rig.fork(src.id, msg_id=analyst1.id)
    assert rig.counts() == before and len(rig.clients[-1].forked) == calls_before


def test_a_failed_sdk_fork_offers_nothing(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    src, analyst, _ = rig.send_turn()
    other, _, _ = rig.send_turn(text="Other")
    bad: list[Any] = []
    orig = scripted.ScriptedClient.fork_session
    bad_sids = (RuntimeError("secret"), "", src.sdk_session_id or "", other.sdk_session_id or "")
    cases: Iterator[Any] = iter((*bad_sids, None))

    async def bad_fork(self: Any, sid: str, evt: str, **opts: Any) -> Any:
        if isinstance(override := next(cases), BaseException):
            raise override
        if override is None:
            assert forks.fail_pending(rig.deps.store, now=NOW) == 1
            return await orig(self, sid, evt, **opts)
        s = await orig(self, sid, evt, **opts)
        s.session_id = override
        bad.append(s)
        return s

    monkeypatch.setattr(scripted.ScriptedClient, "fork_session", bad_fork)
    for _ in range(5):
        with pytest.raises(forks.ForkError) as caught:
            rig.fork(src.id, msg_id=analyst.id)
        assert caught.value.code == "fork_failed" and str(caught.value) == "fork_failed"
        assert caught.value.__context__ is None and caught.value.__cause__ is None
    assert all(item.disconnected for item in bad) and len(bad) == 3
    monkeypatch.setattr(runtime, "resume_options", lambda *_a: _raise(RuntimeError("retired")))
    with pytest.raises(forks.ForkError, match="fork_failed"):
        rig.fork(src.id, msg_id=analyst.id)
    with rig.chats.read() as db:
        q = "SELECT target_session_id, state, error_code FROM forks ORDER BY id"
        rows = db.execute(q).fetchall()
        exp = ["fork_failed"] * 4 + ["start_up_interrupted", "fork_failed"]
        assert [(r[1], r[2]) for r in rows] == [("failed", c) for c in exp]
        offered = {s.id for s in forks.offered_sessions(db, 1)}
        assert all(chat.session(db, r[0]).sdk_session_id is None for r in rows)
        assert all(not forks.is_offered(db, r[0]) and r[0] not in offered for r in rows)


def test_a_pending_fork_is_failed_at_start_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert gates.ON == frozenset() and not gates.enabled("fork")
    factory = scripted.factory(lambda _t: scripted.Script([]))
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as base_name:
        root, web, folder = _setup_server_dirs(tmp_path / "srv", Path(base_name))
        chats = _open_fork_chats(folder)
        with chats.write() as db:
            src, tgt = (s := _new_s(db)), _new_s(db, s.id)
            analyst, ans = chat.add_turn(db, src, text="Q", pins=(), raise_private=False, now=NOW)
            chat.set_state(db, ans.id, "failed", cause="not sent", now=NOW)
            _insert_fork(db, 1, (src.id, tgt.id), "edit", analyst.id)
        ev: list[str] = []
        oe, orc, of = install.ensure, iq_runner.Runner.recover, forks.fail_pending
        srv_kw: dict[str, Any] = {"web": web, "environ": {}, "sign_in": True}
        srv_kw |= {"accounts_dir": folder, "iq_client_factory": factory}
        with monkeypatch.context() as p:
            p.setattr(install, "ensure", lambda d, f, **k: (ev.append(f.name), oe(d, f, **k))[1])
            p.setattr(iq_runner.Runner, "recover", lambda s: (ev.append("recover"), orc(s))[1])
            p.setattr(forks, "fail_pending", lambda s, *, now: (ev.append("fp"), of(s, now=now))[1])
            with react_frontend.make_server(root, **srv_kw):
                pass
        assert ev == [
            "chat",
            "iq1b",
            "iq1bfork",
            "iq1bqueue",
            "thesis",
            "iq2chat",
            "iq2workbench",
            "iq2stepholds",
            "iq2notes",
            "publications",
            "monitoring",
            "scenarios",
            "recover",
            "fp",
        ]
        with chats.read() as db:
            q = "SELECT state, error_code FROM forks WHERE id = 1"
            assert tuple(db.execute(q).fetchone()) == ("failed", "start_up_interrupted")
            assert not forks.is_offered(db, tgt.id) and tgt not in forks.offered_sessions(db, 1)
        writes: list[str] = []

        def _connect(*a: Any, **k: Any) -> sqlite3.Connection:
            c = _REAL_CONNECT(*a, **k)
            if iq_store.FILE in str(a[0]):
                c.set_trace_callback(
                    lambda s: writes.append(s) if s.lstrip().upper().startswith(_WRITES) else None
                )
            return c

        monkeypatch.setattr(sqlite3, "connect", _connect)
        assert forks.fail_pending(chats, now=NOW) == 0 and writes == []
        monkeypatch.setattr(forks, "fail_pending", lambda *_a, **_kw: _raise(AssertionError("hit")))
        _assert_partial_fork_starts_off(tmp_path / "refused", monkeypatch, factory)
        err = account_store.StoreError("bad")
        monkeypatch.setattr(react_frontend, "_open_iq", lambda *_a: _raise(err))
        with pytest.raises(account_store.StoreError), react_frontend.make_server(root, **srv_kw):
            pass


def test_the_label_and_drafts_are_copied(rig: _Rig) -> None:
    src, analyst, _ = rig.send_turn()
    d1, d2 = _draft(rig, src.id, "note.md", b"v1"), _draft(rig, src.id, "note.md", b"v2")
    rec = rig.fork(src.id, msg_id=analyst.id)
    with install.connect(rig.folder / iq_store.FILE) as db:
        q = "SELECT id, stored_in, replaces FROM drafts WHERE session_id = ? ORDER BY id"
        r0, r1 = db.execute(q, (rec.target_session_id,)).fetchall()
        assert (r0["stored_in"], r0["replaces"]) == (src.id, None)
        assert (r1["stored_in"], r1["replaces"]) == (src.id, r0["id"])
        tp = drafts.Place(db, lambda s: rig.folder / s, Turn(rec.target_session_id, None, "d2"))
        assert r0["id"] not in (d1.id, d2.id) and drafts.read(tp, r1["id"])[1] == b"v2"


def test_a_private_source_fork_is_private(rig: _Rig) -> None:
    src, analyst, _ = rig.send_turn()
    with rig.chats.write() as db:
        assert chat.raise_label(db, src.id, now=NOW) is True
    rec = rig.fork(src.id, msg_id=analyst.id)
    with rig.chats.read() as db:
        assert rec.source_label == chat.session(db, rec.target_session_id).label == "private"


def test_the_fork_holds_nothing_until_its_first_send(rig: _Rig) -> None:
    src, analyst, _ = rig.send_turn()
    bt, bh = rig.holds()
    rec = rig.fork(src.id, msg_id=analyst.id)
    assert rig.holds() == (bt, bh)
    fs, _, ans = rig.send_turn(rec.target_session_id, text="Edited Q")
    assert ans.state == "complete" and rig.clients[-1].resumed == 1
    assert fs.sdk_session_id is not None and rig.holds()[1] == bh + 1 and rig.holds()[0] > bt


def test_forks_rows_change_state_only_forwards(rig: _Rig) -> None:
    src, analyst, _ = rig.send_turn()
    rec = rig.fork(src.id, msg_id=analyst.id)
    with install.connect(rig.folder / iq_store.FILE) as db:
        _refuses_integrity(db, "UPDATE forks SET state = 'pending' WHERE id = ?", (rec.id,))
        q = "UPDATE forks SET state='failed', error_code='fork_failed' WHERE id=?"
        _refuses_integrity(db, q, (rec.id,))
        _refuses_integrity(db, "DELETE FROM forks WHERE id = ?", (rec.id,))


def test_another_owners_session_cannot_be_forked(rig: _Rig) -> None:
    src, analyst, _ = rig.send_turn()
    with rig.chats.write() as db:
        signal_carry.carry(db, Holder("session", src.id), (_carried(1),), now=NOW)
        chat.log_admin_read(db, 99, src.id, "audit", now=NOW)
    before, calls_before = rig.counts(), len(rig.clients[-1].forked)
    for bad_actor in (_account(2), _account(1, off=True), _account(99, role="admin")):
        with pytest.raises(chat.Missing):
            rig.fork(src.id, msg_id=analyst.id, actor=bad_actor)
    assert rig.counts() == before and len(rig.clients[-1].forked) == calls_before


def test_a_failed_copy_rolls_the_fork_back(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    src, analyst, _ = rig.send_turn()
    with rig.chats.write() as db:
        signal_carry.carry(db, Holder("session", src.id), (_carried(1),), now=NOW)
    before = rig.counts()
    monkeypatch.setattr(drafts, "copy_rows", lambda *_a, **_kw: _raise(drafts.DraftRefused("bad")))
    with pytest.raises(drafts.DraftRefused):
        rig.fork(src.id, msg_id=analyst.id)
    assert rig.counts() == before and rig.clients[-1].forked == []


def test_1b_6_the_fork_carries_every_record(rig: _Rig) -> None:
    src, analyst1, _, _ = rig.two_turns()
    c1, c2 = _carried(1), _carried(2)
    with rig.chats.write() as db:
        signal_carry.carry(db, Holder("session", src.id), (c1, c2), now=NOW)
    d1 = _draft(rig, src.id, "a.md", b"txt")
    rec = rig.fork(src.id, msg_id=analyst1.id)
    with rig.chats.read() as db:
        assert signal_carry.carried(db, (Holder("session", rec.target_session_id),)) == (c1, c2)
        q = "SELECT id FROM drafts WHERE session_id = ?"
        new_d = db.execute(q, (rec.target_session_id,)).fetchone()[0]
        assert new_d != d1.id and signal_carry.carried(db, (Holder("draft", new_d),)) == (c1, c2)


def test_a_closed_chat_cannot_be_forked(rig: _Rig) -> None:
    src, analyst, _ = rig.send_turn()
    archived, arch_analyst, _ = rig.send_turn()
    with rig.chats.write() as db:
        signal_carry.close(db, src.id, analyst.id, now=NOW)
        chat.archive(db, archived.id)
    before = rig.counts()
    for sid, mid in ((src.id, analyst.id), (archived.id, arch_analyst.id)):
        with pytest.raises(forks.ForkError, match="closed"):
            rig.fork(sid, msg_id=mid)
    assert rig.counts() == before and rig.clients[-1].forked == []


def test_runtime_fork_session_checks_and_wraps_sdk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ruling = tmp_path / "iq.md"
    txt = f"lifts: live-provider-pause\nby: user\ndate: 2026-12-18\nconfigs: {_MODEL}\n"
    ruling.write_text(txt, encoding="utf-8")
    monkeypatch.setattr(runtime, "IQ_RULING", ruling)
    (exe := tmp_path / "copilot-runtime").touch()
    fork_rpc = AsyncMock(return_value=SimpleNamespace(session_id="forked-1"))
    raw_forked = SimpleNamespace(session_id="forked-1", disconnect=AsyncMock())
    rpc = SimpleNamespace(sessions=SimpleNamespace(fork=fork_rpc))
    sdk = SimpleNamespace(_client=SimpleNamespace(on_close=Mock()), rpc=rpc, start=AsyncMock())
    sdk.stop, sdk.resume_session = AsyncMock(), AsyncMock(return_value=raw_forked)
    monkeypatch.setattr(copilot, "CopilotClient", Mock(return_value=sdk))
    env = {"COPILOT_GITHUB_TOKEN": "t", "COPILOT_CLI_PATH": str(exe)}
    client = runtime.real_client(runtime.ClientRequest(7, _MODEL, tmp_path, env))
    opts = runtime.session_options(_MODEL, (), "S", {}, lambda _e: None)
    permissive = {**opts, "enable_skills": True, "available_tools": ["*"]}

    async def probe() -> None:
        await client.start()
        sess = await client.fork_session("src-sdk", "u2", **permissive)
        arg = fork_rpc.call_args.args[0]
        assert (sess.session_id, arg.session_id, arg.to_event_id) == ("forked-1", "src-sdk", "u2")
        kw = sdk.resume_session.call_args.kwargs
        assert kw["continue_pending_work"] is False and "config_directory" in kw
        assert kw["available_tools"] == ["custom:*"] and not kw["enable_skills"]
        raw_bad = SimpleNamespace(session_id="other", disconnect=AsyncMock())
        for bad_id, bad_raw in ((" ", raw_forked), ("forked-2", raw_bad)):
            fork_rpc.return_value = SimpleNamespace(session_id=bad_id)
            sdk.resume_session.return_value = bad_raw
            with pytest.raises(ValueError):
                await client.fork_session("src-sdk", "u2", **opts)
        assert sdk.resume_session.call_count == 2 and raw_bad.disconnect.await_count == 1
        with pytest.raises(ValueError, match="mcp_servers"):
            await client.fork_session("src-sdk", "u2", **{**opts, "mcp_servers": {}})
        with pytest.raises(runtime.RuntimeUnavailable):
            await client.fork_session("src-sdk", "u2", **{**opts, "model": "other"})
        await client.stop()
        with pytest.raises(runtime.RuntimeDied):
            await client.fork_session("src-sdk", "u2", **opts)

    asyncio.run(probe())
