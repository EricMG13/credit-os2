"""P15 R-004: `digests._run_one` records a failed run and holds or leaves it due in one handler.

Behaviour pins (three outcomes) and a structural guard. SYNTHETIC: fault injection only; no model
call is made. Expected values are written by hand.
"""

from __future__ import annotations

import ast
import inspect
import sqlite3
import textwrap
from pathlib import Path
from typing import Any

import pytest
from test_signal_digest import at, count, make, source, story

from deploy_workflow.signal import digests, store

NOW = "2026-11-27 07:00"


@pytest.fixture
def db(tmp_path: Path) -> Any:
    held = store.open_db(tmp_path)
    yield held
    held.close()


def _operational(code: int, text: str) -> sqlite3.OperationalError:
    error = sqlite3.OperationalError(text)
    error.sqlite_errorcode = code  # type: ignore[attr-defined]
    return error


def _failing_writer(error: Exception) -> Any:
    class Writer:
        def clock(self) -> Any:
            return at(NOW)

        def blocked(self, owner: str) -> None:
            return None

        def draft(self, scope: digests.Scope) -> object:
            raise error

        def store(self, db: Any, scope: digests.Scope, draft: object, now: Any) -> int:
            raise AssertionError("not reached")

    return Writer()


def _raiser(error: Exception) -> Any:
    def fail(*args: object) -> Any:
        raise error

    return fail


def test_a_busy_database_leaves_the_digest_due_and_records_no_failure(db, monkeypatch):
    ident = make(db)
    monkeypatch.setattr(digests, "_plan", _raiser(_operational(5, "database is locked")))
    ran = digests.run_due(db, at(NOW))
    assert ran.left_due == [ident] and ran.held == [] and list(ran) == []
    assert count(db, "digest_runs") == 0


def test_a_lasting_database_fault_after_a_scope_is_planned_is_held_when_unrecordable(
    db, monkeypatch
):
    story(db, source(db), "Plant closure", at("2026-11-26 09:00"))
    ident = make(db)
    monkeypatch.setattr(digests, "_record_failure", _raiser(_operational(1, "cannot record")))
    writer = _failing_writer(_operational(1, "no such table: x"))
    ran = digests.run_due(db, at(NOW), writer)
    assert ran.held == [ident] and ran.left_due == [] and list(ran) == []


def test_a_lasting_database_fault_is_recorded_when_recordable(db, monkeypatch):
    ident = make(db)
    monkeypatch.setattr(digests, "_plan", _raiser(_operational(1, "no such column: why")))
    ran = digests.run_due(db, at(NOW))
    assert ran.held == [] and ran.left_due == []
    row = db.execute("SELECT outcome, reason FROM digest_runs").fetchone()
    assert tuple(row) == ("skipped", "the run failed (OperationalError); see the log")
    assert digests.owned(db, "Mara L", ident).next_run_at == at("2026-12-04 07:00")


def test_another_fault_with_no_planned_scope_is_left_due_when_unrecordable(db, monkeypatch):
    ident = make(db)
    monkeypatch.setattr(digests, "_plan", _raiser(RuntimeError("boom before a scope")))
    monkeypatch.setattr(digests, "_record_failure", _raiser(_operational(1, "cannot record")))
    ran = digests.run_due(db, at(NOW))
    assert ran.left_due == [ident] and ran.held == [] and list(ran) == []


def test_another_fault_is_recorded_when_recordable(db, monkeypatch):
    make(db)
    monkeypatch.setattr(digests, "_plan", _raiser(RuntimeError("boom before a scope")))
    ran = digests.run_due(db, at(NOW))
    assert ran.held == [] and ran.left_due == []
    row = db.execute("SELECT outcome, reason FROM digest_runs").fetchone()
    assert tuple(row) == ("skipped", "the run failed (RuntimeError); see the log")


def test_run_one_has_one_handler_that_holds_or_leaves_due_after_a_failed_record():
    tree = ast.parse(textwrap.dedent(inspect.getsource(digests._run_one)))
    handlers = [node for node in ast.walk(tree) if isinstance(node, ast.ExceptHandler)]

    def appends_after_fail(handler: ast.ExceptHandler) -> bool:
        text = "\n".join(ast.unparse(statement) for statement in handler.body)
        return "_fail(" in text and (".held" in text or "left_due" in text) and "append" in text

    assert sum(appends_after_fail(handler) for handler in handlers) == 1
