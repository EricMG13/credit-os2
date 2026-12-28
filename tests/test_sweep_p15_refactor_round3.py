"""P15 refactoring batch, round 3 (R-009, R-010, R-011): structural guards and behaviour pins.

SYNTHETIC: offline fake fetch and FakeModel only; no network, no paid call. Expected values are
written by hand.
"""

from __future__ import annotations

import ast
import inspect
import logging
import sqlite3
import textwrap
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from signal_ai_fakes import FakeModel, guard
from test_signal_digest import at, make
from test_signal_market import BODIES, NOW, Fred, _approved

from deploy_workflow.model.adapter import AdapterReply
from deploy_workflow.signal import ai_call, ai_ledger, digests, market, store

SIGNAL = Path(__file__).resolve().parents[1] / "src" / "deploy_workflow" / "signal"
DUE = "2026-11-27 07:00"


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    held = store.open_db(tmp_path)
    yield held
    held.close()


# R-009 market: one source for the "written already" refusal


def test_r009_the_refusal_text_is_written_once():
    assert (SIGNAL / "market.py").read_text().count("post is written already:") == 1


def test_r009_a_second_scheduled_attempt_the_same_day_says_it_is_written_already(db):
    _approved(db)
    first = market.attempt(db, NOW, Fred(BODIES))
    assert first.story_id == 1
    again = market.attempt(db, NOW + timedelta(hours=9), Fred(BODIES))
    assert (again.story_id, again.ok) == (None, True)
    assert again.reason == "today's market post is written already: story 1"


# R-010 ledger: one limit for an outcome's text


def test_r010_no_bare_80_slice_remains_and_the_limit_is_80():
    for name in ("ai_call.py", "ai_ledger.py"):
        assert "[:80]" not in (SIGNAL / name).read_text()
    assert getattr(ai_ledger, "OUTCOME_MAX", None) == 80


def test_r010_a_long_unsent_outcome_is_cut_to_its_first_80_characters():
    reply = AdapterReply("sent_unknown", None, None, None, "X" * 200, None, None, None)
    out = ai_call._outcome(reply)
    assert out == "sent_unknown: " + "X" * 66
    assert len(out) == 80


def test_r010_relabel_keeps_the_first_80_characters(db):
    now = datetime(2026, 11, 27, 7, 0, tzinfo=UTC)
    ruled = Decimal(15)
    ai_ledger.set_cap(db, ruled, now)
    call = ai_ledger.reserve(
        db, "stories", "copilot-luna-xhigh", Decimal("0.3585"), now, ruled_cap=ruled
    )
    ai_ledger.settle(db, call, None, "sent_unknown: OverallTimeout", now)
    ai_ledger.relabel(db, call, "Y" * 200)
    stored = db.execute("SELECT outcome FROM ai_usage WHERE id=?", (call,)).fetchone()[0]
    assert stored == "Y" * 80


def test_r010_a_raised_call_with_a_long_error_name_keeps_80_characters(db, tmp_path):
    class Boom(Exception):
        pass

    Boom.__name__ = "E" * 120

    def answer(request: Any) -> AdapterReply:
        raise Boom("no")

    now = at(DUE)
    ai_ledger.set_cap(db, Decimal(15), now)
    prompt = ai_call.Prompt("system", "user", 1000)
    result = ai_call.call(db, FakeModel(answer=answer), guard(tmp_path, now), "stories", prompt)
    assert result.outcome == "raised"
    stored = db.execute("SELECT outcome FROM ai_usage").fetchone()[0]
    assert stored == ("raised: " + "E" * 120)[:80]
    assert len(stored) == 80


# R-011 digests: _run_one tests the database error once


def test_r011_run_one_tests_operational_error_once():
    tree = ast.parse(textwrap.dedent(inspect.getsource(digests._run_one)))
    tests = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "isinstance"
        and ast.unparse(node.args[1]) == "sqlite3.OperationalError"
    ]
    assert len(tests) == 1


def _operational(code: int, text: str) -> sqlite3.OperationalError:
    error = sqlite3.OperationalError(text)
    error.sqlite_errorcode = code  # type: ignore[attr-defined]
    return error


def _raiser(error: Exception) -> Any:
    def fail(*args: object) -> Any:
        raise error

    return fail


def _messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (
            _operational(5, "database is locked"),
            "digest {} could not run now (database busy or locked)",
        ),
        (_operational(1, "no such column: why"), "digest {} failed (a lasting database fault)"),
        (RuntimeError("boom"), "digest {} failed"),
    ],
)
def test_r011_each_fault_path_logs_its_own_line(db, monkeypatch, caplog, error, text):
    ident = make(db)
    monkeypatch.setattr(digests, "_plan", _raiser(error))
    with caplog.at_level(logging.ERROR, logger=digests.log.name):
        digests.run_due(db, at(DUE))
    assert _messages(caplog) == [text.format(ident)]
