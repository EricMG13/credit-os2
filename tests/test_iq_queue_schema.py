"""Independent answer key for IQ slice 1b queued_messages schema family."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

import react_frontend
from deploy_workflow.accounts import store as account_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, chat_schema, forks, install, queue_schema, schema_1b
from deploy_workflow.iq import runner as iq_runner
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import iq as iq_routes

DIGEST = "13ce3dcf11cb94abfeedd5304d0768770e2a37d732b24db7b68c02a2bbf3c264"
NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
_REAL_CONNECT = sqlite3.connect
_WRITES = ("INSERT", "UPDATE", "CREATE", "REPLACE", "DELETE", "DROP", "ALTER", "BEGIN IMMEDIATE")

_EXPECTED_NAMES = frozenset(
    {
        "queued_messages",
        "queued_messages_by_message",
        "queued_messages_by_session_state",
        "queued_messages_guard_update",
        "queued_messages_no_delete",
        "queued_messages_no_replacement",
        "queued_messages_positive_rowid",
        "sqlite_autoindex_queued_messages_1",
    }
)

# Literal object name sets from origin/gemini/iq-s4-1c-4a (R15-L-B).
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

_INSERT_SQL = (
    "INSERT INTO queued_messages (id, session_id, owner_id, position, body, topic_ids, "
    "accept_private, state, message_id, error_code, created_at, updated_at) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)


def _private_folder(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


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
        forks.FAMILY.names,
        _ALERTS_NAMES,
        _VERIFICATIONS_NAMES,
    ):
        assert queue_schema.FAMILY.names.isdisjoint(other)


def _refuses_integrity(db: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> None:
    with pytest.raises(sqlite3.IntegrityError), db:
        db.execute(sql, params)


def _insert_queued(
    db: sqlite3.Connection,
    row_id: int,
    session_id: str,
    position: int,
    *,
    topic_ids: str = "[]",
) -> None:
    at = NOW.isoformat()
    row = (row_id, session_id, 1, position, "Follow-up", topic_ids, 0, "queued", None, None, at, at)
    with db:
        db.execute(_INSERT_SQL, row)


def _assert_column_checks(db: sqlite3.Connection, sid: str) -> None:
    at = NOW.isoformat()
    bad_rows: tuple[tuple[Any, ...], ...] = (
        (10, "0" * 32, 1, 1, "ok", "[]", 0, "queued", None, None, at, at),
        (11, "not-hex", 1, 1, "ok", "[]", 0, "queued", None, None, at, at),
        (12, sid, 0, 1, "ok", "[]", 0, "queued", None, None, at, at),
        (13, sid, 1, 0, "ok", "[]", 0, "queued", None, None, at, at),
        (14, sid, 1, 1, "", "[]", 0, "queued", None, None, at, at),
        (15, sid, 1, 1, "x" * 32001, "[]", 0, "queued", None, None, at, at),
        (16, sid, 1, 1, "bad\x00body", "[]", 0, "queued", None, None, at, at),
        (17, sid, 1, 1, "ok", "{}", 0, "queued", None, None, at, at),
        (18, sid, 1, 1, "ok", "not-json", 0, "queued", None, None, at, at),
        (19, sid, 1, 1, "ok", "123", 0, "queued", None, None, at, at),
        (20, sid, 1, 1, "ok", '["id:p"]\x00', 0, "queued", None, None, at, at),
        (21, sid, 1, 1, "ok", "[]", 2, "queued", None, None, at, at),
    )
    for params in bad_rows:
        _refuses_integrity(db, _INSERT_SQL, params)

    _insert_queued(db, 22, sid, 1, topic_ids="[]")
    _insert_queued(db, 23, sid, 2, topic_ids='["id:p"]')
    with db:
        db.execute(
            _INSERT_SQL,
            (24, sid, 1, 3, "x" * 32000, "[]", 1, "queued", None, None, at, at),
        )


def _assert_state_checks(db: sqlite3.Connection, sid: str, msg_id: int) -> None:
    at = NOW.isoformat()
    bad_states: tuple[tuple[Any, ...], ...] = (
        (30, sid, 1, 10, "ok", "[]", 0, "refused", None, None, at, at),
        (31, sid, 1, 11, "ok", "[]", 0, "refused", None, "", at, at),
        (32, sid, 1, 12, "ok", "[]", 0, "refused", None, "e" * 65, at, at),
        (33, sid, 1, 13, "ok", "[]", 0, "refused", None, "bad\x00err", at, at),
        (34, sid, 1, 14, "ok", "[]", 0, "queued", None, "monthly_budget", at, at),
        (35, sid, 1, 15, "ok", "[]", 0, "queued", msg_id, None, at, at),
        (36, sid, 1, 16, "ok", "[]", 0, "dispatched", None, None, at, at),
        (37, sid, 1, 17, "ok", "[]", 0, "dispatched", msg_id, "err", at, at),
        (38, sid, 1, 18, "ok", "[]", 0, "cancelled", msg_id, None, at, at),
        (39, sid, 1, 19, "ok", "[]", 0, "cancelled", None, "err", at, at),
        (40, sid, 1, 20, "ok", "[]", 0, "other", None, None, at, at),
        (41, sid, 1, 21, "ok", "[]", 0, "dispatched", msg_id, None, at, at),
        (42, sid, 1, 22, "ok", "[]", 0, "refused", None, "monthly_budget", at, at),
        (43, sid, 1, 23, "ok", "[]", 0, "refused", msg_id, "monthly_budget", at, at),
        (44, sid, 1, 24, "ok", "[]", 0, "cancelled", None, None, at, at),
        (45, sid, 2, 25, "ok", "[]", 0, "queued", None, None, at, at),
    )
    for params in bad_states:
        _refuses_integrity(db, _INSERT_SQL, params)


def _assert_message_binding(
    db: sqlite3.Connection, sid: str, msg_id: int, other_msg_id: int, second_msg_id: int
) -> None:
    for offset, state in enumerate(("dispatched", "refused")):
        row_id = 110 + offset
        extra = "" if state == "dispatched" else ", error_code = 'monthly_budget'"
        _insert_queued(db, row_id, sid, row_id)
        for bad_msg_id in (999_999, 0, -1, other_msg_id, msg_id):
            for verb in ("UPDATE", "UPDATE OR REPLACE"):
                sql = (
                    f"{verb} queued_messages SET state = '{state}', "
                    f"message_id = ?{extra} WHERE id = ?"
                )
                _refuses_integrity(db, sql, (bad_msg_id, row_id))

    _insert_queued(db, 112, sid, 112)
    with db:
        db.execute(
            "UPDATE queued_messages SET state = 'refused', message_id = ?, "
            "error_code = 'monthly_budget' WHERE id = 112",
            (second_msg_id,),
        )
    row = db.execute(
        "SELECT state, message_id, error_code FROM queued_messages WHERE id = 112"
    ).fetchone()
    assert tuple(row) == ("refused", second_msg_id, "monthly_budget")


def _assert_triggers(db: sqlite3.Connection, sid: str, other_sid: str, msg_id: int) -> None:
    at = NOW.isoformat()
    _insert_queued(db, 101, sid, 101)
    _refuses_integrity(
        db,
        _INSERT_SQL,
        (102, sid, 1, 101, "Dup pos", "[]", 0, "queued", None, None, at, at),
    )
    repl = "INSERT OR REPLACE " + _INSERT_SQL.removeprefix("INSERT ")
    _refuses_integrity(
        db, repl, (101, sid, 1, 102, "Repl id", "[]", 0, "queued", None, None, at, at)
    )
    _refuses_integrity(
        db, repl, (103, sid, 1, 101, "Repl pos", "[]", 0, "queued", None, None, at, at)
    )
    _refuses_integrity(
        db, _INSERT_SQL, (0, sid, 1, 104, "Bad id", "[]", 0, "queued", None, None, at, at)
    )

    for col, bad_val in (
        ("id", 999),
        ("session_id", other_sid),
        ("owner_id", 2),
        ("position", 999),
        ("body", "Mutated"),
        ("topic_ids", '["id:x"]'),
        ("accept_private", 1),
        ("created_at", "2026-12-20T10:00:00+00:00"),
    ):
        sql = f"UPDATE queued_messages SET state = 'cancelled', {col} = ? WHERE id = 101"
        _refuses_integrity(db, sql, (bad_val,))

    _refuses_integrity(db, "UPDATE queued_messages SET state = 'queued' WHERE id = 101")
    with db:
        db.execute(
            "UPDATE queued_messages SET state = 'dispatched', message_id = ? WHERE id = 101",
            (msg_id,),
        )
    _refuses_integrity(
        db, "UPDATE queued_messages SET state = 'cancelled', message_id = NULL WHERE id = 101"
    )
    _refuses_integrity(db, "DELETE FROM queued_messages WHERE id = 101")

    _insert_queued(db, 105, sid, 105)
    with db:
        db.execute(
            "UPDATE queued_messages SET state = 'refused', "
            "error_code = 'monthly_budget' WHERE id = 105"
        )
    _refuses_integrity(
        db, "UPDATE queued_messages SET state = 'cancelled', error_code = NULL WHERE id = 105"
    )

    _insert_queued(db, 106, sid, 106)
    with db:
        db.execute("UPDATE queued_messages SET state = 'cancelled' WHERE id = 106")
    _refuses_integrity(
        db,
        "UPDATE queued_messages SET state = 'dispatched', message_id = ? WHERE id = 106",
        (msg_id,),
    )
    ign = "INSERT OR IGNORE " + _INSERT_SQL.removeprefix("INSERT ")
    _refuses_integrity(db, ign, (101, sid, 1, 999, "Ign id", "[]", 0, "queued", None, None, at, at))
    _refuses_integrity(
        db,
        _INSERT_SQL + " ON CONFLICT(id) DO UPDATE SET state = 'cancelled'",
        (101, sid, 1, 999, "Upsert", "[]", 0, "queued", None, None, at, at),
    )


def _setup_server_dirs(tmp_path: Path, base: Path) -> tuple[Path, Path, Path]:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" '
        "content=\"connect-src 'none'\"></head><body></body></html>",
        encoding="utf-8",
    )
    folder = tmp_path / f"accounts-{base.name}"
    with closing(account_store.open_db(folder)):
        pass
    iq_seed.publish(Layout(base), "base")
    return base, web, folder


def _assert_partial_queue_starts_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, factory: Any
) -> None:
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as base_name:
        root, web, partial_folder = _setup_server_dirs(tmp_path, Path(base_name))
        iq_store.Store(partial_folder)
        ChatStore(partial_folder)
        install.ensure(partial_folder, schema_1b.FAMILY)
        install.ensure(partial_folder, forks.FAMILY)
        iq_path = partial_folder / iq_store.FILE
        with closing(sqlite3.connect(iq_path)) as db, db:
            db.execute("CREATE TABLE queued_messages (id INTEGER)")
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


def test_iq1bqueue_family_pin_and_disjoint_names(tmp_path: Path) -> None:
    assert len(queue_schema.DDL) == 7
    assert queue_schema.FAMILY.name == "iq1bqueue" and queue_schema.FAMILY.version == 1
    assert queue_schema.FAMILY.sha256 == DIGEST
    assert queue_schema.FAMILY.tables == frozenset({"queued_messages"})
    assert len(queue_schema.FAMILY.names) == 8 and queue_schema.FAMILY.names == _EXPECTED_NAMES
    assert queue_schema.FAMILY.backup == "iq.db.before-iq1bqueue-1"
    assert queue_schema.FAMILY.version_key == "iq1bqueue_schema_version"
    assert queue_schema.FAMILY.hash_key == "iq1bqueue_schema_sha256"
    _assert_disjoint_names()

    folder = _private_folder(tmp_path / "accounts")
    iq_store.Store(folder)
    ChatStore(folder)
    install.ensure(folder, schema_1b.FAMILY)
    install.ensure(folder, forks.FAMILY)
    install.ensure(folder, queue_schema.FAMILY)
    assert (folder / "iq.db.before-iq1bqueue-1").is_file()

    with install.connect(folder / iq_store.FILE) as db:
        meta = dict(
            db.execute(
                "SELECT key, value FROM meta WHERE key IN (?, ?)",
                ("iq1bqueue_schema_version", "iq1bqueue_schema_sha256"),
            )
        )
        assert meta == {"iq1bqueue_schema_version": "1", "iq1bqueue_schema_sha256": DIGEST}
        names = {
            name
            for (name,) in db.execute(
                "SELECT name FROM main.sqlite_master WHERE tbl_name = 'queued_messages'"
            )
        }
        assert len(names) == 8 and names == _EXPECTED_NAMES


def test_queued_messages_triggers_and_checks(tmp_path: Path) -> None:
    folder = _private_folder(tmp_path / "accounts")
    iq_store.Store(folder)
    chats = ChatStore(folder)
    install.ensure(folder, schema_1b.FAMILY)
    install.ensure(folder, forks.FAMILY)
    install.ensure(folder, queue_schema.FAMILY)

    with chats.write() as db:
        session = chat.new_session(db, 1, "copilot-luna-xhigh", context_bytes=0, now=NOW)
        other = chat.new_session(db, 1, "copilot-luna-xhigh", context_bytes=0, now=NOW)
        analyst, assistant = chat.add_turn(
            db, session, text="Question", pins=(), raise_private=False, now=NOW
        )
        other_msg, _ = chat.add_turn(db, other, text="Other", pins=(), raise_private=False, now=NOW)

    with install.connect(folder / iq_store.FILE) as db:
        _assert_column_checks(db, session.id)
        _assert_state_checks(db, session.id, analyst.id)
        _assert_triggers(db, session.id, other.id, analyst.id)
        _assert_message_binding(db, session.id, analyst.id, other_msg.id, assistant.id)


def _assert_startup_timeline(timeline: list[tuple[str, str]]) -> None:
    ensure_done = [(i, n) for i, (k, n) in enumerate(timeline) if k == "ensure_done"]
    ensure_start = [(i, n) for i, (k, n) in enumerate(timeline) if k == "ensure_start"]
    recover_at = [i for i, (k, _) in enumerate(timeline) if k == "recover"]
    families = [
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
    ]
    assert [n for _, n in ensure_start] == [n for _, n in ensure_done] == families
    assert len(recover_at) == 1
    assert all(done_idx < recover_at[0] for done_idx, _ in ensure_done)
    queue_start = timeline.index(("ensure_start", "iq1bqueue"))
    queue_done = timeline.index(("ensure_done", "iq1bqueue"))
    backup = timeline.index(("backup_done", "iq1bqueue"))
    assert queue_start < backup < queue_done
    # The installer locks the database and checks writability with a zero-row DELETE.
    assert [sql for kind, sql in timeline[queue_start:backup] if kind == "sql_write"] == [
        "BEGIN IMMEDIATE",
        "DELETE FROM main.meta WHERE 0",
    ]
    gaps = [
        timeline[ensure_done[i][0] + 1 : ensure_start[i + 1][0]]
        for i in range(len(ensure_done) - 1)
    ] + [timeline[ensure_done[-1][0] + 1 : recover_at[0]]]
    assert [item for gap in gaps for item in gap if item[0] == "sql_write"] == []


def test_open_iq_installs_iq1bqueue_before_recover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    timeline: list[tuple[str, str]] = []
    original_ensure = install.ensure
    original_backup = install._acquire_backup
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

    def tracked_backup(
        live: Path, family: install.Family, copy: Callable[[Path], Path] | None
    ) -> None:
        original_backup(live, family, copy)
        timeline.append(("backup_done", family.name))

    factory = scripted.factory(lambda _text: scripted.Script([]))
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as base_name:
        root, web, folder = _setup_server_dirs(tmp_path, Path(base_name))
        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", tracked_connect)
            patch.setattr(install, "ensure", tracked_ensure)
            patch.setattr(install, "_acquire_backup", tracked_backup)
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

    _assert_startup_timeline(timeline)
    _assert_partial_queue_starts_off(tmp_path / "partial", monkeypatch, factory)
