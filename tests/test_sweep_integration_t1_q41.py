"""T1-Q41: a note cannot carry a redirect, so superseded work stays unacceptable."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

LEDGER = Path(__file__).resolve().parents[1] / "tools" / "dev_ledger.py"


def run_ledger(db: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(LEDGER), "--db", str(db), *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def settled_run(tmp_path: Path) -> Path:
    db = tmp_path / "l.sqlite"
    steps = (
        ("start", "r1", "s", "p", "1000", "4"),
        ("decision", "r1", "D-05", "1", '{"kind":"owner","choice":"calendar periods"}'),
        ("launch", "r1", "a1", "2", "10", "s", "p", "--role", "builder"),
    )
    for step in steps:
        assert run_ledger(db, *step).returncode == 0, step
    return db


@pytest.mark.parametrize(
    "payload",
    [
        {"kind": "applied", "choice": "fiscal", "supersedes": "D-05"},
        {"kind": "applied", "supersedes": "D-05"},
    ],
)
def test_note_superseding_a_decision_is_refused_and_work_stays_acceptable(
    tmp_path: Path, payload: dict[str, str]
) -> None:
    db = settled_run(tmp_path)
    result = run_ledger(db, "note", "r1", "D-06", "2", json.dumps(payload))
    assert result.returncode != 0
    assert "decision command" in result.stderr
    assert run_ledger(db, "settle", "r1", "a1", "5").returncode == 0
    assert run_ledger(db, "accept", "r1", "a1", "2").returncode == 0


def test_redirect_as_decision_supersedes_the_work(tmp_path: Path) -> None:
    db = settled_run(tmp_path)
    payload = '{"kind":"applied","choice":"fiscal","supersedes":"D-05"}'
    assert run_ledger(db, "decision", "r1", "D-06", "2", payload).returncode == 0
    assert run_ledger(db, "settle", "r1", "a1", "5").returncode == 0
    assert run_ledger(db, "accept", "r1", "a1", "2").returncode != 0
    assert run_ledger(db, "accept", "r1", "a1", "3").returncode != 0


def test_plain_note_still_preserves_the_revision(tmp_path: Path) -> None:
    db = settled_run(tmp_path)
    payload = '{"kind":"verified","summary":"checked periods"}'
    result = run_ledger(db, "note", "r1", "D-06", "2", payload)
    assert result.returncode == 0
    assert json.loads(result.stdout)["revision"] == 2


def test_note_resolving_an_open_question_is_recorded_and_work_stays_acceptable(
    tmp_path: Path,
) -> None:
    db = settled_run(tmp_path)
    question = '{"kind":"owner","summary":"Which period basis?"}'
    assert run_ledger(db, "note", "r1", "D-06", "2", question).returncode == 0
    answer = '{"kind":"resolved","summary":"fiscal","supersedes":"D-06"}'
    result = run_ledger(db, "note", "r1", "D-07", "2", answer)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["revision"] == 2
    assert run_ledger(db, "settle", "r1", "a1", "5").returncode == 0
    assert run_ledger(db, "accept", "r1", "a1", "2").returncode == 0


def test_note_superseding_a_note_and_choice_only_note_are_recorded(tmp_path: Path) -> None:
    db = settled_run(tmp_path)
    q = '{"kind":"owner","choice":"recommend matching fiscal periods","summary":"Which?"}'
    first = run_ledger(db, "note", "r1", "D-06", "2", q)
    assert first.returncode == 0, first.stderr
    again = run_ledger(db, "note", "r1", "D-07", "2", '{"kind":"applied","supersedes":"D-06"}')
    assert again.returncode == 0, again.stderr
    assert run_ledger(db, "settle", "r1", "a1", "5").returncode == 0
    assert run_ledger(db, "accept", "r1", "a1", "2").returncode == 0
