"""Group D regression tests for the merged-PR code review."""

from __future__ import annotations

import os
import signal
from dataclasses import dataclass

import pytest
from test_run_start_submissions import _held, _source
from test_run_start_submissions import layout as _layout_fixture  # noqa: F401

from deploy_workflow.run_start import submissions
from deploy_workflow.run_start.submissions import Refused, new


@pytest.fixture(name="layout")
def _layout(_layout_fixture):  # noqa: F811
    return _layout_fixture


def test_carry_reads_identity_under_lock_and_refuses_missing_identity(
    layout, tmp_path, monkeypatch
):
    src = _source(tmp_path, **{"a.txt": b"one", "b.txt": b"two"})
    sid = new(layout)
    real_identity = submissions._identity
    locked_on_place: list[tuple[str, bool]] = []

    def spy_identity(path):
        locked_on_place.append((path.name, submissions._LOCK.locked()))
        return real_identity(path)

    monkeypatch.setattr(submissions, "_identity", spy_identity)
    assert submissions.carry(layout, sid, src)["carried"] == ["a.txt", "b.txt"]
    assert locked_on_place == [("a.txt", True), ("b.txt", True)]

    sid2 = new(layout)
    real_add = submissions.add_file

    def skip_place(lay, s, name, body, length):
        if name == "b.txt":
            return "b.txt"
        return real_add(lay, s, name, body, length)

    monkeypatch.setattr(submissions, "add_file", skip_place)
    with pytest.raises(Refused, match="without its identity"):
        submissions.carry(layout, sid2, src)
    assert _held(layout, sid2) == {}


def test_carry_rolls_back_a_file_whose_identity_read_fails(layout, tmp_path, monkeypatch):
    # #17: the identity read of the just-placed b.txt fails (OSError); the copy must not stay.
    src = _source(tmp_path, **{"a.txt": b"one", "b.txt": b"two"})
    sid = new(layout)
    real = submissions._identity
    calls = []

    def failing(path):
        calls.append(path.name)
        if path.name == "b.txt" and calls.count("b.txt") == 1:
            raise OSError("sealed")
        return real(path)

    monkeypatch.setattr(submissions, "_identity", failing)
    with pytest.raises((Refused, OSError)):
        submissions.carry(layout, sid, src)
    assert _held(layout, sid) == {}


@pytest.mark.parametrize("exc", [OSError("disk read-only"), KeyboardInterrupt("stop")])
def test_carry_rolls_back_newly_placed_file_when_touch_fails(layout, tmp_path, monkeypatch, exc):
    src = _source(tmp_path, **{"a.txt": b"one", "b.txt": b"two"})
    sid = new(layout)
    real_touch, touches = submissions._touch, 0

    def failing_touch(folder):
        nonlocal touches
        touches += 1
        if touches >= 2:
            raise exc
        real_touch(folder)

    monkeypatch.setattr(submissions, "_touch", failing_touch)
    with pytest.raises(type(exc)):
        submissions.carry(layout, sid, src)
    assert _held(layout, sid) == {}


@dataclass(eq=False)
class _FakeChild:
    pid: int
    kill_error: OSError | None = None
    events: list[tuple[str, int, int]] | None = None
    returncode: int | None = None
    killed: int = 0

    def kill(self) -> None:
        self.killed += 1
        if self.events is not None:
            self.events.append(("kill", self.pid, 0))
        if self.kill_error is not None:
            raise self.kill_error


def _interrupt_children(
    monkeypatch, events: list[tuple[str, int, int]], *children: _FakeChild
) -> None:
    from tools import host_codex_driver as driver

    monkeypatch.setattr(
        driver.os,
        "killpg",
        lambda pgid, sig: events.append(("killpg", pgid, sig)),
    )
    state = driver.Driver.__new__(driver.Driver)
    state._lock, state._children = driver.Lock(), set(children)
    state._interrupt()


def test_interrupt_kills_the_codex_childs_own_group_never_the_drivers(monkeypatch):
    # #18: Codex leads its own session; an interrupt must reach its descendants too.
    events: list[tuple[str, int, int]] = []
    child = _FakeChild(pid=os.getpid() + 100000, events=events)
    shell = _FakeChild(pid=os.getpgrp(), events=events)
    _interrupt_children(monkeypatch, events, child, shell)
    assert [(p, s) for k, p, s in events if k == "killpg"] == [(child.pid, signal.SIGKILL)]
    assert child.killed == 1 and shell.killed == 1
    killpg_idx = events.index(("killpg", child.pid, signal.SIGKILL))
    assert killpg_idx < events.index(("kill", child.pid, 0))


def test_interrupt_continues_killing_remaining_children_on_oserror(monkeypatch, capsys):
    failing = _FakeChild(pid=os.getpid() + 100001, kill_error=OSError("already exited"))
    survivor = _FakeChild(pid=os.getpid() + 100002)
    events: list[tuple[str, int, int]] = []
    _interrupt_children(monkeypatch, events, failing, survivor)
    assert failing.killed == 1 and survivor.killed == 1
    assert set(events) == {
        ("killpg", failing.pid, signal.SIGKILL),
        ("killpg", survivor.pid, signal.SIGKILL),
    }
    assert "already exited" in capsys.readouterr().err
