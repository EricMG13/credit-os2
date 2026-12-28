"""ENGINE-Q-003: Execution.create leaves no half-built directory when a write fails."""

from __future__ import annotations

import logging
import os
import shutil
from datetime import date
from pathlib import Path
from typing import Any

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


def test_failed_cleanup_is_logged_and_the_original_error_is_raised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    directory = tmp_path / "exec"
    real_rmdir = os.rmdir

    def full_disk(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")

    def refuse_top(path: str | os.PathLike[str], *args: Any, **kwargs: Any) -> None:
        if Path(path).name == directory.name:
            raise PermissionError("denied")
        real_rmdir(path, *args, **kwargs)

    monkeypatch.setattr(execution, "_atomic_write", full_disk)
    monkeypatch.setattr(os, "rmdir", refuse_top)
    if real_rmdir in os.supports_dir_fd:
        monkeypatch.setattr(os, "supports_dir_fd", {*os.supports_dir_fd, refuse_top})
    with (
        caplog.at_level(logging.WARNING, logger="deploy_vii.execution"),
        pytest.raises(OSError, match="disk full"),
    ):
        Execution.create(directory, _pack())
    records = [r for r in caplog.records if r.name == "deploy_vii.execution"]
    assert any(r.levelno == logging.WARNING and str(directory) in r.getMessage() for r in records)


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="platform has no symlink support")
@pytest.mark.skipif(
    os.mkdir not in os.supports_dir_fd or not shutil.rmtree.avoids_symlink_attacks,
    reason="platform lacks dir_fd mkdir/rmtree, so cleanup stays path-based",
)
def test_cleanup_follows_the_parent_fd_not_a_swapped_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = tmp_path / "runs"
    keep = tmp_path / "decoy" / "exec" / "keep.txt"
    keep.parent.mkdir(parents=True)
    keep.write_text("outside")

    def swap_then_fail(_path: Path, _raw: bytes) -> None:
        runs.rename(tmp_path / "runs-moved")
        runs.symlink_to(tmp_path / "decoy", target_is_directory=True)
        raise OSError("disk full")

    monkeypatch.setattr(execution, "_atomic_write", swap_then_fail)
    with pytest.raises(OSError, match="disk full"):
        Execution.create(runs / "exec", _pack())
    assert keep.exists()
    assert not (tmp_path / "runs-moved" / "exec").exists()


_FD_ONLY = pytest.mark.skipif(
    not hasattr(os, "symlink")
    or os.mkdir not in os.supports_dir_fd
    or not shutil.rmtree.avoids_symlink_attacks,
    reason="platform lacks symlinks or dir_fd mkdir/rmtree, so create stays path-based",
)


def _swap_parent(tmp_path: Path) -> None:
    (tmp_path / "runs").rename(tmp_path / "runs-moved")
    (tmp_path / "runs").symlink_to(tmp_path / "decoy", target_is_directory=True)


@_FD_ONLY
def test_subdirectories_are_made_through_the_new_directory_not_the_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "decoy" / "exec").mkdir(parents=True)
    swapped: list[bool] = []
    real_path_mkdir = Path.mkdir
    real_os_mkdir = os.mkdir

    def swap_once() -> None:
        if not swapped:
            _swap_parent(tmp_path)
            swapped.append(True)

    def path_mkdir(self: Path, *args: Any, **kwargs: Any) -> None:
        if self.name == "snapshots":
            swap_once()
        real_path_mkdir(self, *args, **kwargs)

    def os_mkdir(path: Any, *args: Any, **kwargs: Any) -> None:
        if path == "snapshots":
            swap_once()
        real_os_mkdir(path, *args, **kwargs)

    def full_disk(_path: Path, _raw: bytes) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "mkdir", path_mkdir)
    monkeypatch.setattr(os, "mkdir", os_mkdir)
    monkeypatch.setattr(os, "supports_dir_fd", {*os.supports_dir_fd, os_mkdir})
    monkeypatch.setattr(execution, "_atomic_write", full_disk)
    with pytest.raises(OSError, match="disk full"):
        Execution.create(tmp_path / "runs" / "exec", _pack())
    assert swapped
    assert not (tmp_path / "decoy" / "exec" / "snapshots").exists()
    assert not (tmp_path / "decoy" / "exec" / "blobs").exists()
    assert not (tmp_path / "runs-moved" / "exec").exists()


@_FD_ONLY
def test_a_directory_swapped_during_the_store_write_fails_the_create(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for child in ("snapshots", "blobs"):
        (tmp_path / "decoy" / "exec" / child).mkdir(parents=True)
    (tmp_path / "runs").mkdir()
    real = execution._atomic_write
    swapped: list[bool] = []

    def swap_then_write(path: Path, raw: bytes) -> None:
        if not swapped:
            _swap_parent(tmp_path)
            swapped.append(True)
        real(path, raw)

    monkeypatch.setattr(execution, "_atomic_write", swap_then_write)
    with pytest.raises(OSError, match="execution directory changed during create"):
        Execution.create(tmp_path / "runs" / "exec", _pack())
    assert swapped
    assert not list((tmp_path / "decoy" / "exec" / "blobs").iterdir())
    assert not list((tmp_path / "decoy" / "exec" / "snapshots").iterdir())
    assert not (tmp_path / "decoy" / "exec" / "current").exists()
    assert not (tmp_path / "runs-moved" / "exec").exists()


@_FD_ONLY
def test_swapped_child_directory_is_not_deleted_by_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    runs = tmp_path / "runs"
    runs.mkdir()
    directory = runs / "exec"
    real = execution._atomic_write
    swapped: list[bool] = []

    def swap_child_then_write(path: Path, raw: bytes) -> None:
        if not swapped:
            directory.rename(runs / "exec-moved")
            directory.mkdir()
            (directory / "keep.txt").write_text("mine", encoding="utf-8")
            swapped.append(True)
        real(path, raw)

    monkeypatch.setattr(execution, "_atomic_write", swap_child_then_write)
    with (
        caplog.at_level(logging.WARNING, logger="deploy_vii.execution"),
        pytest.raises(OSError, match="execution directory changed during create"),
    ):
        Execution.create(directory, _pack())
    assert swapped
    assert (directory / "keep.txt").read_text(encoding="utf-8") == "mine"
    assert any("replaced during create" in r.getMessage() for r in caplog.records)


@_FD_ONLY
def test_swapped_child_between_cleanup_stat_and_rmdir_is_not_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    runs = tmp_path / "runs"
    runs.mkdir()
    directory = runs / "exec"
    real_subdir = execution._cleanup_subdir
    swapped: list[bool] = []

    def full_disk(_path: Path, _raw: bytes) -> None:
        raise OSError("disk full")

    def swap_after_first_stat(
        dir_fd: int, child: str, captured_fd: int | None, target: Path
    ) -> None:
        if not swapped:
            swapped.append(True)
            directory.rename(runs / "exec-moved")
            directory.mkdir()
            (directory / "keep.txt").write_text("mine", encoding="utf-8")
        real_subdir(dir_fd, child, captured_fd, target)

    monkeypatch.setattr(execution, "_atomic_write", full_disk)
    monkeypatch.setattr(execution, "_cleanup_subdir", swap_after_first_stat)
    with (
        caplog.at_level(logging.WARNING, logger="deploy_vii.execution"),
        pytest.raises(OSError, match="disk full"),
    ):
        Execution.create(directory, _pack())
    assert swapped
    assert (directory / "keep.txt").read_text(encoding="utf-8") == "mine"
    assert (runs / "exec-moved").is_dir()
    assert not list((runs / "exec-moved").iterdir())
    assert any("replaced during create" in r.getMessage() for r in caplog.records)


@_FD_ONLY
def test_swapped_directory_with_preexisting_snapshots_is_not_cleaned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = tmp_path / "runs"
    runs.mkdir()
    directory = runs / "exec"
    preexisting = tmp_path / "preexisting"
    (preexisting / "snapshots").mkdir(parents=True)
    (preexisting / "snapshots" / "keep.txt").write_text("mine", encoding="utf-8")
    (preexisting / "current").write_text("keep-current", encoding="utf-8")
    (preexisting / ".tmp-keep").write_text("keep-tmp", encoding="utf-8")
    real_open_child = execution._open_child_dir
    swapped: list[bool] = []

    def swap_before_open(parent_fd: int, name: str) -> int:
        if name == "exec" and not swapped:
            swapped.append(True)
            directory.rename(runs / "exec-made")
            preexisting.rename(directory)
        return real_open_child(parent_fd, name)

    monkeypatch.setattr(execution, "_open_child_dir", swap_before_open)
    with pytest.raises(FileExistsError):
        Execution.create(directory, _pack())
    assert swapped
    assert (directory / "snapshots" / "keep.txt").read_text(encoding="utf-8") == "mine"
    assert (directory / "current").read_text(encoding="utf-8") == "keep-current"
    assert (directory / ".tmp-keep").read_text(encoding="utf-8") == "keep-tmp"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="platform has no mkfifo")
def test_read_existing_fd_refuses_fifo_without_blocking(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "pipe")
    fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with pytest.raises(OSError, match="not a regular file"):
            execution._read_existing_fd(fd, "pipe")
    finally:
        os.close(fd)


@pytest.mark.skipif(
    not hasattr(os, "O_DIRECTORY")
    or not hasattr(os, "O_NOFOLLOW")
    or os.mkdir not in os.supports_dir_fd
    or os.open not in os.supports_dir_fd
    or os.rename not in os.supports_dir_fd
    or os.unlink not in os.supports_dir_fd
    or os.stat not in os.supports_dir_fd
    or os.rmdir not in os.supports_dir_fd
    or os.listdir not in os.supports_fd,
    reason="platform lacks dir_fd/fd support required for Execution.create by_fd path",
)
def test_create_uses_dir_fd_mkdir_when_rename_is_supported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / "runs" / "exec"
    real_os_mkdir = os.mkdir
    real_path_mkdir = Path.mkdir
    fd_mkdir_calls: list[tuple[str, int]] = []
    path_mkdir_calls: list[Path] = []

    def tracked_os_mkdir(
        path: str | os.PathLike[str], mode: int = 0o777, *, dir_fd: int | None = None
    ) -> None:
        if dir_fd is not None:
            fd_mkdir_calls.append((os.fspath(path), dir_fd))
            real_os_mkdir(path, mode, dir_fd=dir_fd)
        else:
            real_os_mkdir(path, mode)

    def tracked_path_mkdir(
        self: Path, mode: int = 0o777, parents: bool = False, exist_ok: bool = False
    ) -> None:
        path_mkdir_calls.append(self)
        real_path_mkdir(self, mode=mode, parents=parents, exist_ok=exist_ok)

    monkeypatch.setattr(os, "mkdir", tracked_os_mkdir)
    monkeypatch.setattr(Path, "mkdir", tracked_path_mkdir)
    monkeypatch.setattr(
        os, "supports_dir_fd", (os.supports_dir_fd - {os.replace}) | {tracked_os_mkdir}
    )

    store = Execution.create(directory, _pack())

    assert store.read().run.run_id == "r1"
    assert [name for name, _ in fd_mkdir_calls] == ["exec", "snapshots", "blobs"]
    assert fd_mkdir_calls[1][1] == fd_mkdir_calls[2][1]
    assert fd_mkdir_calls[1][1] != fd_mkdir_calls[0][1]
    assert {directory, directory / "snapshots", directory / "blobs"}.isdisjoint(path_mkdir_calls)
