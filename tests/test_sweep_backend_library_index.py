"""Sweep backend lows: library index path refusal."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from deploy_workflow import library_index
from deploy_workflow.library_index import Refused, read_inside


def test_read_inside_refuses_nul_in_path(tmp_path: Path) -> None:
    with pytest.raises(Refused):
        read_inside(tmp_path, "a\x00b")


@pytest.mark.parametrize(
    "relative", [chr(0xD800), "x/" + chr(0xDBFF) + ".md", chr(0xDCFF), "a\x00b"]
)
def test_read_inside_refuses_lone_surrogates_and_nul(tmp_path: Path, relative: str) -> None:
    (tmp_path / "x").mkdir()
    with pytest.raises(Refused):
        read_inside(tmp_path, relative)


def test_read_inside_uses_o_nofollow_and_fstat_against_symlink_swap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not hasattr(os, "O_NOFOLLOW"):
        pytest.skip("platform lacks O_NOFOLLOW")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    target = tmp_path / "note.txt"
    target.write_text("ok", encoding="utf-8")
    real_lstat = os.lstat
    swapped = False

    def swap_after_lstat(path: Path | str, *args: object, **kwargs: object) -> os.stat_result:
        nonlocal swapped
        st = real_lstat(path, *args, **kwargs)
        if Path(path) == target and not swapped:
            swapped = True
            target.unlink()
            target.symlink_to(outside)
        return st

    monkeypatch.setattr(os, "lstat", swap_after_lstat)
    with pytest.raises(Refused, match="is a link"):
        read_inside(tmp_path, "note.txt")
    assert swapped


def test_read_inside_checks_fstat_size_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "big.txt"
    target.write_text("x", encoding="utf-8")
    monkeypatch.setattr(
        os,
        "fstat",
        lambda _fd: SimpleNamespace(
            st_mode=stat.S_IFREG | 0o644,
            st_size=library_index.MAX_FILE_BYTES + 1,
        ),
    )
    with pytest.raises(Refused, match="larger than 64 MiB"):
        read_inside(tmp_path, "big.txt")


def test_read_inside_refuses_intermediate_directory_swapped_to_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        pytest.skip("platform lacks O_NOFOLLOW or dir_fd open")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "view.json").write_text("secret", encoding="utf-8")
    folder = tmp_path / "run"
    mid = folder / "deliveries" / "d1"
    mid.mkdir(parents=True)
    (mid / "view.json").write_text("ok", encoding="utf-8")
    real_lstat = os.lstat
    swapped = False

    def swap_mid_after_lstat(path: Path | str, *args: object, **kwargs: object) -> os.stat_result:
        nonlocal swapped
        st = real_lstat(path, *args, **kwargs)
        if Path(path) == mid and not swapped:
            swapped = True
            (mid / "view.json").unlink()
            mid.rmdir()
            mid.symlink_to(outside)
        return st

    monkeypatch.setattr(os, "lstat", swap_mid_after_lstat)
    with pytest.raises(Refused, match="is a link"):
        read_inside(folder, "deliveries/d1/view.json")
    assert swapped


def test_read_inside_refuses_run_folder_swapped_to_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        pytest.skip("platform lacks O_NOFOLLOW or dir_fd open")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "workflow.json").write_text("{}", encoding="utf-8")
    folder = tmp_path / "run"
    folder.mkdir()
    target = folder / "workflow.json"
    target.write_text('{"ok": true}', encoding="utf-8")
    real_lstat = os.lstat
    swapped = False

    def swap_folder_after_lstat(
        path: Path | str, *args: object, **kwargs: object
    ) -> os.stat_result:
        nonlocal swapped
        st = real_lstat(path, *args, **kwargs)
        if Path(path) == target and not swapped:
            swapped = True
            target.unlink()
            folder.rmdir()
            folder.symlink_to(outside)
        return st

    monkeypatch.setattr(os, "lstat", swap_folder_after_lstat)
    with pytest.raises(Refused, match="is a link"):
        read_inside(folder, "workflow.json")
    assert swapped
