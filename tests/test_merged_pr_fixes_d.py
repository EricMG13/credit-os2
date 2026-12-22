"""Group D regression tests for the merged-PR code review."""

from __future__ import annotations

import io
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
    with pytest.raises(OSError, match="sealed"):
        submissions.carry(layout, sid, src)
    assert _held(layout, sid) == {}


def test_carry_cleans_up_placed_file_and_empty_dir_when_identity_raises_keyboard_interrupt(
    layout, tmp_path, monkeypatch
):
    src = _source(tmp_path, **{"a.txt": b"one", "newdir/b.txt": b"two"})
    sid = new(layout)
    real = submissions._identity

    def interrupt_on_second(path):
        if path.name == "b.txt":
            raise KeyboardInterrupt("stop")
        return real(path)

    monkeypatch.setattr(submissions, "_identity", interrupt_on_second)
    with pytest.raises(KeyboardInterrupt, match="stop"):
        submissions.carry(layout, sid, src)
    assert _held(layout, sid) == {}
    assert not (submissions.files_folder(layout, sid) / "newdir").exists()


def test_carry_rolls_back_legacy_folder_using_stored_name(layout, tmp_path, monkeypatch):
    stem = "Annual Report and Consolidated Financial Statements for the year ended 31 December "
    raw_folder = f"{stem}2023 - Final"
    legacy = submissions.safe_name(raw_folder)
    sid = new(layout)
    submissions.add_file(layout, sid, f"{legacy}/existing.txt", io.BytesIO(b"keep"), 4)
    src = _source(tmp_path, **{f"{raw_folder}/results.txt": b"NEW"})

    def failing_touch(_folder):
        raise OSError("disk read-only")

    monkeypatch.setattr(submissions, "_touch", failing_touch)
    with pytest.raises(OSError, match="disk read-only"):
        submissions.carry(layout, sid, src)
    assert _held(layout, sid) == {f"{legacy}/existing.txt": 4}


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
    monkeypatch,
    events: list[tuple[str, int, int]],
    *children: _FakeChild,
    on_killpg=None,
) -> None:
    from tools import host_codex_driver as driver

    def fake_killpg(pgid, sig):
        events.append(("killpg", pgid, sig))
        if on_killpg is not None:
            on_killpg(pgid, sig)

    monkeypatch.setattr(driver.os, "killpg", fake_killpg)
    state = driver.Driver.__new__(driver.Driver)
    state._lock, state._children = driver.Lock(), set(children)
    state._interrupt()


def test_interrupt_kills_the_codex_childs_own_group_never_the_drivers(monkeypatch):
    # #18: Codex leads its own session; an interrupt must reach its descendants too.
    events: list[tuple[str, int, int]] = []
    child = _FakeChild(pid=os.getpid() + 100000, events=events)
    shell = _FakeChild(pid=os.getpgrp(), events=events)
    reaped = _FakeChild(pid=os.getpid() + 100003, events=events, returncode=0)
    _interrupt_children(monkeypatch, events, child, shell, reaped)
    assert [(p, s) for k, p, s in events if k == "killpg"] == [(child.pid, signal.SIGKILL)]
    assert child.killed == 1 and shell.killed == 1 and reaped.killed == 0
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


def test_interrupt_continues_killing_remaining_children_when_killpg_raises_oserror(
    monkeypatch, capsys
):
    failing = _FakeChild(pid=os.getpid() + 100001)
    survivor = _FakeChild(pid=os.getpid() + 100002)
    events: list[tuple[str, int, int]] = []

    def fail_first_killpg(pgid, _sig):
        if pgid == failing.pid:
            raise OSError("unexpected group error")

    _interrupt_children(monkeypatch, events, failing, survivor, on_killpg=fail_first_killpg)
    assert failing.killed == 1 and survivor.killed == 1
    assert ("killpg", survivor.pid, signal.SIGKILL) in events
    assert "unexpected group error" in capsys.readouterr().err


def test_interrupt_ignores_broken_stderr_pipe_during_shutdown_warnings(monkeypatch):
    from tools import host_codex_driver as driver

    class _BrokenStderr:
        def write(self, _text: str) -> int:
            raise BrokenPipeError("broken pipe")

    refused = _FakeChild(pid=os.getpid() + 100001)
    failing = _FakeChild(pid=os.getpid() + 100002, kill_error=OSError("already exited"))
    survivor = _FakeChild(pid=os.getpid() + 100003)
    events: list[tuple[str, int, int]] = []

    def refuse_killpg(pgid, _sig):
        if pgid == refused.pid:
            raise PermissionError("zombie group")

    monkeypatch.setattr(driver.sys, "stderr", _BrokenStderr())
    _interrupt_children(monkeypatch, events, refused, failing, survivor, on_killpg=refuse_killpg)
    assert refused.killed == 1 and failing.killed == 1 and survivor.killed == 1
    assert ("killpg", survivor.pid, signal.SIGKILL) in events
