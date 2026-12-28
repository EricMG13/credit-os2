"""Harness-ops sweep: dev_dispatch refusals that no existing test pins (HARNESS-Q-021)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from tests.test_dev_dispatch import dispatch_case, run_dispatch_cli  # noqa: F401
from tools import dev_dispatch

NOW = 1_800_000_000


def _set_option(case: object, option: str, value: str) -> None:
    argv = case.argv  # type: ignore[attr-defined]
    argv[argv.index(f"--{option}") + 1] = value


def _refusal(case, monkeypatch, capsys) -> str:  # type: ignore[no-untyped-def]
    returncode, output = run_dispatch_cli(case, monkeypatch, capsys)
    assert returncode == 2
    return str(output["error"])


def test_dispatch_refuses_base_differing_from_the_approved_run_base(
    dispatch_case,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    case = dispatch_case("b_luna")
    # The worker's --base is origin/main (what the worktree check accepts); the run's
    # approved integration base is a different commit.
    with closing(sqlite3.connect(case.db)) as db, db:
        db.execute("UPDATE runs SET base_sha=? WHERE id='run'", ("b" * 40,))
    assert (
        _refusal(case, monkeypatch, capsys)
        == "worker base differs from the approved integration base"
    )


def test_dispatch_refuses_nonzero_reserve_on_unmetered_route(
    dispatch_case,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    case = dispatch_case("b_luna")
    _set_option(case, "reserve", "1")
    with closing(sqlite3.connect(case.db)) as db, db:
        db.execute("UPDATE runs SET cap=5 WHERE id='run'")  # reserve 1 is inside the cap
    assert (
        _refusal(case, monkeypatch, capsys)
        == "only an explicitly approved unmetered native route is supported"
    )


def test_dispatch_refuses_registry_on_a_different_database(
    dispatch_case,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    case = dispatch_case("b_luna")
    _set_option(case, "registry", str(tmp_path / "other-registry.sqlite"))
    assert (
        _refusal(case, monkeypatch, capsys)
        == "route registry and coordinator ledger must share one database"
    )


def test_dispatch_refuses_deadline_expiring_exactly_now(
    dispatch_case,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    case = dispatch_case("b_luna")
    with closing(sqlite3.connect(case.db)) as db, db:
        db.execute("INSERT INTO deadlines VALUES ('run', ?)", (NOW,))
    monkeypatch.setattr(dev_dispatch.time, "time", lambda: float(NOW))
    assert _refusal(case, monkeypatch, capsys) == "approved run deadline has elapsed"
