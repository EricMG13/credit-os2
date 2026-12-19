"""SIGNAL-Q-003: `ingest --loop` survives a failing pass, as service.Loop does."""

import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from deploy_workflow.signal import cli
from deploy_workflow.signal.store import open_db, propose_source, set_source_state


def _stop_after(passes: list[int], count: int, monkeypatch: pytest.MonkeyPatch) -> None:
    def sleep(_seconds: float) -> None:
        if len(passes) >= count:
            raise KeyboardInterrupt

    monkeypatch.setattr(cli.time, "sleep", sleep)


def test_loop_goes_on_after_a_pass_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    db = open_db(tmp_path)
    passes: list[int] = []

    def run_due(_db: sqlite3.Connection, _now: datetime) -> list[tuple[int, bool, str]]:
        passes.append(1)
        if len(passes) == 2:
            raise sqlite3.OperationalError("database is locked")
        return []

    monkeypatch.setattr(cli, "run_due", run_due)
    _stop_after(passes, 3, monkeypatch)
    cli._ingest(db, True)
    assert len(passes) == 3
    err = capsys.readouterr().err
    assert "database is locked" in err


def test_a_source_that_appears_mid_pass_does_not_end_the_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    db = open_db(tmp_path)

    def run_due(d: sqlite3.Connection, _now: datetime) -> list[tuple[int, bool, str]]:
        new = propose_source(d, "Late", "news", "https://late.example/f", "x")
        set_source_state(d, new, "approved")
        return [(new, True, "1 new")]

    monkeypatch.setattr(cli, "run_due", run_due)
    cli._ingest(db, False)
    assert "ok: 1 new" in capsys.readouterr().out


def test_ctrl_c_still_stops_the_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = open_db(tmp_path)
    monkeypatch.setattr(cli, "run_due", lambda _db, _now: [])

    def sleep(_seconds: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.time, "sleep", sleep)
    cli._ingest(db, True)  # returns: "stopped"
