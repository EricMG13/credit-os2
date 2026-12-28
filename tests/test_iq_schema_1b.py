"""Frozen schema and safe-log comparisons for IQ slice 1b Task 1s."""

import inspect
import io
import logging
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing, redirect_stderr
from typing import NoReturn

import pytest
from iq_1b_fixtures import iq_db, sid

from deploy_workflow.iq import safelog, schema_1b

SESSION = sid(10)
OTHER = sid(11)
_NOW = "2026-12-17T09:00:00+00:00"
_ROWS: dict[str, dict[str, str | int | None]] = {
    "outbound_log": {
        "id": 1,
        "session_id": SESSION,
        "message_id": 12,
        "call_key": "call-1",
        "tool": "web_search",
        "tool_name": "web_search",
        "server_id": None,
        "label": "public",
        "query": "Example P covenant",
        "outcome": "allowed",
        "notice_kind": "web_search",
        "shown": "Web search: Example P covenant",
        "at": _NOW,
    },
    "outbound_notice": {
        "id": 1,
        "outbound_log_id": 1,
        "session_id": SESSION,
        "sentence": "Web search: Example P covenant",
        "at": _NOW,
    },
    "signal_carry": {
        "holder_kind": "session",
        "holder_id": SESSION,
        "source_id": 1,
        "source_kind": "public_web",
        "source_url": "https://news.example.test/one",
        "used_excerpt": 0,
        "ai_epoch": 0,
        "excerpt_epoch": 0,
        "store_id": "0123456789abcdef",
        "at": _NOW,
    },
    "signal_closed": {"session_id": SESSION, "message_id": 12, "at": _NOW},
    "memory_revs": {
        "memory_id": 1,
        "rev": 1,
        "owner_id": 2,
        "label": "public",
        "text": "Example P covenant",
        "state": "active",
        "written_in_session": SESSION,
        "created_at": _NOW,
        "changed_at": _NOW,
    },
    "sec_files": {"id": 1, "session_id": SESSION, "origin": '{"name":"example-10k.htm"}'},
    "mcp_servers": {
        "id": 1,
        "name": "Example tools",
        "url": "https://mcp.example.test/tools",
        "host": "mcp.example.test",
        "label": "public",
        "state": "approved",
        "rev": 1,
        "approved_by": 2,
        "approved_at": _NOW,
        "removed_by": None,
        "removed_at": None,
        "removed_reason": None,
    },
    "drafts": {
        "id": 1,
        "session_id": SESSION,
        "name": "example.txt",
        "sha256": "0" * 64,
        "stored_in": SESSION,
        "label": "public",
        "origin": "model",
        "replaces": None,
        "made_at": _NOW,
    },
}


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    with iq_db() as connection:
        yield connection


def _tables(db: sqlite3.Connection) -> set[str]:
    sql = "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT GLOB 'sqlite_*'"
    return {row[0] for row in db.execute(sql)}


def _insert(
    db: sqlite3.Connection,
    table: str,
    row: Mapping[str, bytes | str | int | None],
    *,
    replace: bool = False,
) -> None:
    columns = ", ".join(row)
    placeholders = ", ".join("?" for _ in row)
    insert = "INSERT OR REPLACE" if replace else "INSERT"
    db.execute(f"{insert} INTO {table} ({columns}) VALUES ({placeholders})", tuple(row.values()))


def test_create_all_makes_the_eight_tables_once(db: sqlite3.Connection) -> None:
    expected = {
        "outbound_log",
        "outbound_notice",
        "signal_carry",
        "signal_closed",
        "memory_revs",
        "sec_files",
        "mcp_servers",
        "drafts",
    }
    assert _tables(db) - {"sessions"} == expected
    assert set(schema_1b.TABLES) == expected
    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        schema_1b.create_all(db)
    for table, row in _ROWS.items():
        _insert(db, table, row)
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(f"DELETE FROM {table}")
        assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 1


def test_identity_and_label_columns_are_not_null(db: sqlite3.Connection) -> None:
    required = {
        "outbound_log": (
            "session_id",
            "call_key",
            "tool",
            "tool_name",
            "label",
            "query",
            "outcome",
            "notice_kind",
            "shown",
        ),
        "outbound_notice": ("outbound_log_id", "session_id", "sentence"),
        "signal_carry": ("holder_kind", "holder_id", "source_id", "store_id"),
        "signal_closed": ("session_id",),
        "memory_revs": ("memory_id", "rev", "owner_id", "label"),
        "sec_files": ("session_id", "origin"),
        "mcp_servers": ("name", "url", "host", "label", "state", "rev"),
        "drafts": ("session_id", "name", "sha256", "stored_in", "label", "origin"),
    }
    for table, columns in required.items():
        declared = {
            row["name"] for row in db.execute(f"PRAGMA table_info({table})") if row["notnull"]
        }
        assert declared.issuperset(columns)
        for column in columns:
            with pytest.raises(sqlite3.IntegrityError, match="NOT NULL constraint failed"):
                _insert(db, table, {**_ROWS[table], column: None})


def test_a_replacing_insert_keeps_the_first_row(db: sqlite3.Connection) -> None:
    assert db.execute("PRAGMA recursive_triggers").fetchone()[0] == 0
    replacements: dict[str, tuple[dict[str, str | int], ...]] = {
        "memory_revs": ({"text": "new text"},),
        "outbound_log": ({"call_key": "call-2"}, {"id": 2, "query": "new query"}),
        "signal_closed": ({"message_id": 13},),
        "mcp_servers": ({"id": 2, "label": "private"},),
    }
    for table, changes in replacements.items():
        first = _ROWS[table]
        _insert(db, table, first)
        for change in changes:
            with pytest.raises(sqlite3.IntegrityError):
                _insert(db, table, {**first, **change}, replace=True)
            assert [dict(row) for row in db.execute(f"SELECT * FROM {table}")] == [first]
    assert all("ON CONFLICT" not in ddl.upper() for ddl in schema_1b.TABLES.values())


def test_create_all_runs_in_the_callers_transaction() -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("BEGIN")
        schema_1b.create_all(db)
        assert "outbound_log" in _tables(db)
        db.execute("ROLLBACK")
        assert _tables(db) == set()
    assert "executescript" not in inspect.getsource(schema_1b)


def test_sec_files_origin_is_json_and_unique_by_name(db: sqlite3.Connection) -> None:
    first = _ROWS["sec_files"]
    for origin in ("not JSON", '{"form":"10-K"}', '{"name":null}', "[]", b'{"name":"a.htm"}'):
        with pytest.raises(sqlite3.IntegrityError):
            _insert(db, "sec_files", {**first, "origin": origin})
    _insert(db, "sec_files", first)
    other = {**first, "id": 2, "origin": '{"name":"example-10k.htm","form":"10-K"}'}
    with pytest.raises(sqlite3.IntegrityError):
        _insert(db, "sec_files", other)
    _insert(db, "sec_files", {**other, "session_id": OTHER})
    rows = db.execute("SELECT id, session_id FROM sec_files ORDER BY id")
    assert [tuple(row) for row in rows] == [(1, SESSION), (2, OTHER)]


@pytest.mark.parametrize(
    "origin",
    ['{"name":"one.htm","name":"two.htm"}', '{"name":"a.htm"}\x00junk'],
    ids=["duplicate-name", "nul-tail"],
)
def test_sec_files_rejects_ambiguous_origin(db: sqlite3.Connection, origin: str) -> None:
    first = _ROWS["sec_files"]
    with pytest.raises(sqlite3.IntegrityError):
        _insert(db, "sec_files", {**first, "origin": origin})
    _insert(db, "sec_files", {**first, "origin": '{"name":"a.htm"}'})
    assert db.execute("SELECT origin FROM sec_files").fetchone()[0] == '{"name":"a.htm"}'


@pytest.mark.parametrize("audited", [False, True], ids=["no-audit", "complete-audit"])
def test_mcp_server_cannot_be_inserted_removed(db: sqlite3.Connection, audited: bool) -> None:
    first = _ROWS["mcp_servers"]
    removed = {**first, "state": "removed"}
    if audited:
        removed.update(removed_by=3, removed_at=_NOW, removed_reason="Example reason")
    with pytest.raises(sqlite3.IntegrityError):
        _insert(db, "mcp_servers", removed)
    assert db.execute("SELECT * FROM mcp_servers").fetchone() is None


def test_mcp_server_allows_only_an_audited_removal(db: sqlite3.Connection) -> None:
    first = _ROWS["mcp_servers"]
    with pytest.raises(sqlite3.IntegrityError):
        _insert(db, "mcp_servers", {**first, "removed_reason": "Example reason"})
    _insert(db, "mcp_servers", first)
    audit = "removed_by = 3, removed_at = :now, removed_reason = 'Example reason'"
    removal = f"state = 'removed', rev = 2, {audit}"
    for assignment in (
        f"{removal}, host = 'other.example.test'",
        f"{removal}, approved_by = 3",
        f"{removal}, approved_at = '2026-12-17T09:01:00+00:00'",
        f"state = 'removed', rev = 0, {audit}",
        "state = 'removed', rev = 2",
        "state = 'removed', rev = 2, removed_by = 3, removed_at = :now",
    ):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(f"UPDATE mcp_servers SET {assignment} WHERE id = 1", {"now": _NOW})
        assert dict(db.execute("SELECT * FROM mcp_servers").fetchone()) == first

    db.execute(f"UPDATE mcp_servers SET {removal} WHERE id = 1", {"now": _NOW})
    removed = {
        **first,
        "state": "removed",
        "rev": 2,
        "removed_by": 3,
        "removed_at": _NOW,
        "removed_reason": "Example reason",
    }
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(
            "UPDATE mcp_servers SET removed_by = 4, removed_reason = 'Rewritten' WHERE id = 1"
        )
    assert dict(db.execute("SELECT * FROM mcp_servers").fetchone()) == removed


def _raise_with_query(cause: ValueError) -> NoReturn:
    raise RuntimeError("Example P https://user:pw@mcp.example.test/x?q=Example%20P") from cause


@pytest.fixture(autouse=True)
def _restore_isolated_loggers() -> Iterator[None]:
    yield
    for name in _ISOLATED_LOGGERS:
        logger = logging.getLogger(name)
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
        logger.propagate = True


_ISOLATED_LOGGERS = (
    "iq-test-error-frames-logs-type",
    "iq-test-error-frames-handler-fails",
)


def _isolated_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.propagate = False
    return logger


def test_error_frames_logs_type_and_frames_only() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    logger = _isolated_logger("iq-test-error-frames-logs-type")
    logger.addHandler(handler)
    url = "https://user:pw@mcp.example.test/x?q=Example%20P"
    try:
        try:
            raise ValueError(f"chained cause {url}")
        except ValueError as cause:
            caller_line = inspect.stack(context=0)[0].lineno + 1
            _raise_with_query(cause)
    except RuntimeError as error:
        safelog.error_frames(logger, "outbound write", error)

    [record] = stream.getvalue().splitlines()
    assert record.startswith("ERROR ")
    assert "outbound write" in record
    assert "RuntimeError" in record
    line = inspect.getsourcelines(_raise_with_query)[1] + 1
    assert f"{__file__}:{line} in _raise_with_query" in record
    assert f"{__file__}:{caller_line} in test_error_frames_logs_type_and_frames_only" in record
    assert url not in record
    assert "Example" not in record
    assert "chained cause" not in record
    assert "ValueError" not in record


def test_error_frames_hides_the_error_when_a_handler_fails() -> None:
    stream = io.StringIO()
    stream.close()
    logger = _isolated_logger("iq-test-error-frames-handler-fails")
    logger.addHandler(logging.StreamHandler(stream))
    stderr = io.StringIO()
    previous_raise_exceptions = logging.raiseExceptions
    try:
        logging.raiseExceptions = True
        with redirect_stderr(stderr):
            try:
                raise ValueError("Example P https://user:pw@x.example.test/?q=1") from OSError(
                    2, "missing", "/Users/example/Example P"
                )
            except ValueError as error:
                safelog.error_frames(logger, "outbound write", error)
    finally:
        logging.raiseExceptions = previous_raise_exceptions

    diagnostic = stderr.getvalue()
    assert "--- Logging error ---" in diagnostic
    assert "closed file" in diagnostic
    assert "ValueError" in diagnostic
    assert "Example P" not in diagnostic
    assert "x.example.test" not in diagnostic
    assert "/Users/example" not in diagnostic
