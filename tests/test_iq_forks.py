"""Independent answer key for IQ slice 1b fork schema family and helpers."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4

import pytest

import react_frontend
from deploy_workflow.accounts import store as account_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, chat_schema, forks, gates, install, schema_1b
from deploy_workflow.iq import runner as iq_runner
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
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
    (web / "index.html").write_text("<html><body></body></html>", encoding="utf-8")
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
