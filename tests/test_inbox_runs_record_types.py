"""A run record with a field of the wrong type is unreadable, never a crash later."""

from __future__ import annotations

import errno
import json
import os
import signal
import tempfile
from dataclasses import asdict
from pathlib import Path

import pytest

from deploy_workflow.inbox.layout import ensure_layout
from deploy_workflow.inbox.runs import Record, Status, load_all, load_readable, save

pytest_plugins = ["inbox_fixtures"]

RID = "20261109-000001-01"


def _write(root, **change):
    lay = ensure_layout(root)
    data = asdict(Record(RID, "earnings_update", "a", "running", "t1"))
    data.update(change)
    (lay.state / f"{RID}.json").write_text(json.dumps(data), encoding="utf-8")
    return lay


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("pid", "abc"),
        ("pid", True),
        ("pid", 1.5),
        ("started_at", 5),
        ("ended_at", None),
        ("reason", 3),
        ("name_differs", "no"),
        ("prepared", 1),
        ("max_turns", "32"),
        ("max_turns", False),
        ("claimed_at", None),
        ("id", 7),
        ("files", [1]),
        ("modules", ["CP-0", 2]),
        ("cap", 20),
        ("config", ["x"]),
    ],
)
def test_a_wrong_typed_field_is_unreadable(root, field, value):
    lay = _write(root, **{field: value})
    with pytest.raises(ValueError, match="unreadable run record"):
        load_all(lay)
    assert load_readable(lay) == ([], [f"{RID}.json"])


def test_a_populated_record_round_trips(root):
    lay = ensure_layout(root)
    record = Record(
        RID,
        "credit_snapshot",
        "Acme",
        "finished",
        "t0",
        issuer_id="acme",
        issuer_name="Acme",
        as_of="2026-11-09",
        files=("a.txt", "b/c.txt"),
        started_at="t1",
        ended_at="t2",
        pid=9,
        reason="r",
        report="x/y",
        name_differs=True,
        prepared=True,
        submission="s",
        modules=("CP-0",),
        max_turns=16,
        level="basic",
        model="claude",
        effort="high",
        submitted_by="Ana",
        digest="d",
        prior="none",
        cap="20",
        approved_summary_limits=[
            {"id": "i", "scope": "s", "outcome": "gap", "reason": "r", "fix": "f"}
        ],
        newest_document_date="2026-11-01",
        config="copilot-opus-high",
    )
    save(lay, record)
    assert load_all(lay) == [record]


def _exercise_kill_leftovers(
    monkeypatch: pytest.MonkeyPatch,
    status: Status,
    *,
    kill_error: BaseException | None = None,
) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Run ``_kill_leftovers`` on a synthetic record with ``os.kill`` and ``os.waitpid`` patched."""
    from inbox_fixtures import _kill_leftovers

    kill_calls: list[tuple[int, int]] = []
    wait_calls: list[tuple[int, int]] = []

    def fake_kill(pid: int, sig: int) -> None:
        kill_calls.append((pid, sig))
        if kill_error is not None:
            raise kill_error

    monkeypatch.setattr(os, "kill", fake_kill)
    monkeypatch.setattr(os, "waitpid", lambda pid, opts: wait_calls.append((pid, opts)) or (pid, 0))

    with tempfile.TemporaryDirectory(prefix="ib", dir="/tmp") as short:
        lay = ensure_layout(Path(short))
        save(lay, Record(RID, "credit_snapshot", "Acme", status, "t0", pid=9))
        _kill_leftovers(lay)

    return kill_calls, wait_calls


def test_kill_leftovers_skips_finished_record(monkeypatch: pytest.MonkeyPatch) -> None:
    kill_calls, wait_calls = _exercise_kill_leftovers(monkeypatch, "finished")
    assert kill_calls == []
    assert wait_calls == []


def test_kill_leftovers_tolerates_permission_error_on_running_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kill_calls, wait_calls = _exercise_kill_leftovers(
        monkeypatch,
        "running",
        kill_error=PermissionError(errno.EPERM, "Operation not permitted"),
    )
    assert kill_calls == [(9, signal.SIGKILL)]
    assert wait_calls == []
