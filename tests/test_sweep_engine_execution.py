"""ENGINE-Q-003: Execution.create leaves no half-built directory when a write fails."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from deploy_vii import execution
from deploy_vii.contracts import Run
from deploy_vii.execution import Execution
from deploy_vii.preparation import PreparedPack


def _pack() -> PreparedPack:
    run = Run(
        run_id="r1",
        issuer_id="acme",
        issuer_name="Acme",
        as_of=date(2026, 6, 30),
        case_kind="synthetic",
    )
    return PreparedPack(run=run, sources=())


def test_failed_create_removes_the_half_built_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / "exec"
    real = execution._atomic_write

    def full_disk(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(execution, "_atomic_write", full_disk)
    with pytest.raises(OSError, match="disk full"):
        Execution.create(directory, _pack())
    assert not directory.exists()

    monkeypatch.setattr(execution, "_atomic_write", real)
    store = Execution.create(directory, _pack())
    assert store.read().run.run_id == "r1"


def test_create_never_removes_a_directory_it_did_not_create(tmp_path: Path) -> None:
    directory = tmp_path / "exec"
    directory.mkdir()
    keep = directory / "keep.txt"
    keep.write_text("mine")
    with pytest.raises(FileExistsError):
        Execution.create(directory, _pack())
    assert keep.read_text() == "mine"
    assert sorted(p.name for p in directory.iterdir()) == ["keep.txt"]
