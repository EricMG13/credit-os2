"""Signal exchange-home cleanup on platforms without POSIX directory flags."""

from __future__ import annotations

import os
import runpy
from inspect import getfile
from pathlib import Path

import pytest

from deploy_workflow.signal import ai_call


def test_import_without_posix_directory_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(os, "O_DIRECTORY", raising=False)
    monkeypatch.delattr(os, "O_NOFOLLOW", raising=False)

    imported = runpy.run_path(getfile(ai_call))

    assert imported["_DIR"] == os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)


def test_windows_cleanup_removes_home_and_empty_digest(tmp_path: Path) -> None:
    base = tmp_path / ai_call.HOMES
    digest = base / "digest"
    home = digest / "exchange"
    home.mkdir(parents=True)
    (home / "session.json").write_text("{}", encoding="utf-8")

    ai_call._remove_one_by_path(base, home)

    assert not home.exists()
    assert not digest.exists()


@pytest.mark.parametrize("level", [0, 1, 2], ids=["base", "digest", "home"])
def test_windows_cleanup_refuses_directory_symlinks(tmp_path: Path, level: int) -> None:
    base = tmp_path / ai_call.HOMES
    digest = base / "digest"
    home = digest / "exchange"
    link = (base, digest, home)[level]
    outside = tmp_path / "outside"
    target = outside / home.relative_to(link)
    target.mkdir(parents=True)
    kept = target / "keep.txt"
    kept.write_text("keep me", encoding="utf-8")
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            pytest.skip("Windows runner does not have permission to create symlinks")
        raise

    ai_call._remove_one_by_path(base, home)

    assert link.is_symlink()
    assert kept.read_text(encoding="utf-8") == "keep me"
