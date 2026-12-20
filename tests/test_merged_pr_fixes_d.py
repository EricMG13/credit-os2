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


def test_carry_rolls_back_newly_placed_file_when_touch_raises_oserror(
    layout, tmp_path, monkeypatch
):
    src = _source(tmp_path, **{"a.txt": b"one", "b.txt": b"two"})
    sid = new(layout)
    real_touch = submissions._touch
    touches = 0

    def failing_touch(folder):
        nonlocal touches
        touches += 1
        if touches >= 2:
            raise OSError("disk read-only")
        real_touch(folder)

    monkeypatch.setattr(submissions, "_touch", failing_touch)
    with pytest.raises(OSError, match="disk read-only"):
        submissions.carry(layout, sid, src)
    assert _held(layout, sid) == {}


def test_carry_rolls_back_newly_placed_file_on_interrupt_after_place(
    layout, tmp_path, monkeypatch
):
    src = _source(tmp_path, **{"a.txt": b"one", "b.txt": b"two"})
    sid = new(layout)
    real_touch = submissions._touch
    touches = 0

    def interrupted_touch(folder):
        nonlocal touches
        touches += 1
        if touches == 2:
            raise KeyboardInterrupt("stop")
        real_touch(folder)

    monkeypatch.setattr(submissions, "_touch", interrupted_touch)
    with pytest.raises(KeyboardInterrupt):
        submissions.carry(layout, sid, src)
    assert _held(layout, sid) == {}


@dataclass(eq=False)
class _FakeChild:
    pid: int
    returncode: int | None = None
    killed: int = 0
    kill_error: OSError | None = None
    events: list[tuple[str, int]] | None = None

    def kill(self) -> None:
        self.killed += 1
        if self.events is not None:
            self.events.append(("kill", self.pid))
        if self.kill_error is not None:
            raise self.kill_error


def test_interrupt_kills_the_codex_childs_own_group_never_the_drivers(monkeypatch):
    # #18: Codex leads its own session; an interrupt must reach its descendants too.
    from tools import host_codex_driver as driver

    events: list[tuple[str, int]] = []
    child = _FakeChild(pid=os.getpid() + 100000, events=events)
    shell = _FakeChild(pid=os.getpgrp(), events=events)
    groups: list[tuple[int, int]] = []

    def fake_killpg(pgid: int, sig: int) -> None:
        events.append(("killpg", pgid))
        groups.append((pgid, sig))

    monkeypatch.setattr(driver.os, "killpg", fake_killpg)
    state = driver.Driver.__new__(driver.Driver)
    state._lock = driver.Lock()
    state._children = {child, shell}
    state._interrupt()
    assert groups == [(child.pid, signal.SIGKILL)]
    assert child.killed == 1
    assert shell.killed == 1
    assert events.index(("killpg", child.pid)) < events.index(("kill", child.pid))


def test_interrupt_continues_killing_remaining_children_on_oserror(monkeypatch, capsys):
    from tools import host_codex_driver as driver

    failing = _FakeChild(pid=os.getpid() + 100001, kill_error=OSError("already exited"))
    survivor = _FakeChild(pid=os.getpid() + 100002)
    groups: list[tuple[int, int]] = []
    monkeypatch.setattr(driver.os, "killpg", lambda pgid, sig: groups.append((pgid, sig)))
    state = driver.Driver.__new__(driver.Driver)
    state._lock = driver.Lock()
    state._children = {failing, survivor}
    state._interrupt()
    assert failing.killed == 1
    assert survivor.killed == 1
    assert set(groups) == {(failing.pid, signal.SIGKILL), (survivor.pid, signal.SIGKILL)}
    assert "already exited" in capsys.readouterr().err
