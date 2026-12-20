"""ENGINE-Q-001: regular_open must not leak its descriptor when the first fstat raises."""

from __future__ import annotations

import errno
import os
from pathlib import Path

import pytest

from deploy_vii import platform_io


def _record_opens(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    opened: list[int] = []
    real_open = os.open

    def recording_open(*args: object, **kwargs: object) -> int:
        fd = real_open(*args, **kwargs)  # type: ignore[arg-type]
        opened.append(fd)
        return fd

    monkeypatch.setattr(platform_io.os, "open", recording_open)
    return opened


def _assert_closed(fd: int) -> None:
    with pytest.raises(OSError) as info:
        os.fstat(fd)
    assert info.value.errno == errno.EBADF


def test_fstat_failure_closes_descriptor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "file.bin"
    target.write_bytes(b"x")
    opened = _record_opens(monkeypatch)

    def failing_fstat(fd: int) -> os.stat_result:
        raise OSError(errno.EIO, "simulated fstat failure")

    monkeypatch.setattr(platform_io.os, "fstat", failing_fstat)
    with pytest.raises(OSError, match="simulated fstat failure"):
        platform_io.regular_open(target, os.O_RDONLY)
    monkeypatch.undo()
    assert len(opened) == 1
    _assert_closed(opened[0])


def test_regular_file_opens(tmp_path: Path) -> None:
    target = tmp_path / "file.bin"
    target.write_bytes(b"abc")
    fd = platform_io.regular_open(target, os.O_RDONLY)
    try:
        assert os.read(fd, 3) == b"abc"
    finally:
        os.close(fd)


def test_directory_refused_and_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opened = _record_opens(monkeypatch)
    with pytest.raises(OSError, match="not a regular file"):
        platform_io.regular_open(tmp_path, os.O_RDONLY)
    monkeypatch.undo()
    assert len(opened) == 1
    _assert_closed(opened[0])


def test_final_symlink_is_refused(tmp_path: Path) -> None:
    """ENGINE-Q-004: a final symlink to a regular file is refused on POSIX."""
    target = tmp_path / "real.bin"
    target.write_bytes(b"x")
    link = tmp_path / "link.bin"
    link.symlink_to(target)
    with pytest.raises(OSError):
        platform_io.regular_open(link, os.O_RDONLY)


def test_regular_file_still_opens(tmp_path: Path) -> None:
    target = tmp_path / "real.bin"
    target.write_bytes(b"payload")
    fd = platform_io.regular_open(target, os.O_RDONLY)
    try:
        assert os.read(fd, 16) == b"payload"
    finally:
        os.close(fd)


def test_symlink_in_parent_component_is_not_refused(tmp_path: Path) -> None:
    """O_NOFOLLOW covers only the final component."""
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    (real_dir / "file.bin").write_bytes(b"payload")
    (tmp_path / "linkdir").symlink_to(real_dir, target_is_directory=True)
    fd = platform_io.regular_open(tmp_path / "linkdir" / "file.bin", os.O_RDONLY)
    try:
        assert os.read(fd, 16) == b"payload"
    finally:
        os.close(fd)
