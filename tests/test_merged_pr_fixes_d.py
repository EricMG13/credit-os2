"""Group D regression tests for the merged-PR code review."""

from __future__ import annotations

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


def test_interrupt_kills_the_codex_childs_own_group_never_the_drivers(monkeypatch):
    # #18: Codex leads its own session; an interrupt must reach its descendants too.
    import os
    from types import SimpleNamespace

    from tools import host_codex_driver as driver

    child = SimpleNamespace(pid=os.getpid() + 100000, returncode=None, kill=lambda: None)
    shell = SimpleNamespace(pid=os.getpgrp(), returncode=None, kill=lambda: None)
    groups = []
    monkeypatch.setattr(driver.os, "killpg", lambda pgid, sig: groups.append(pgid))
    state = driver.Driver.__new__(driver.Driver)
    state._lock = driver.Lock()
    state._children = [child, shell]  # SimpleNamespace is unhashable; _interrupt only iterates
    state._interrupt()
    assert groups == [child.pid]
