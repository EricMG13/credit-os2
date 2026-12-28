"""Observe the real successful counter write paths. No dispatch or simulated crash."""

import os
from pathlib import Path

import pytest

from deploy_workflow.research.weblookup import init_search_counts, reserve_search_slot


def test_initial_and_incremented_search_counts_sync_web_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name == "nt":
        pytest.skip("This platform does not support directory fsync")
    synced: list[tuple[int, int]] = []
    fsync = os.fsync

    def record_fsync(fd: int) -> None:
        status = os.fstat(fd)
        fsync(fd)
        synced.append((status.st_dev, status.st_ino))

    monkeypatch.setattr(os, "fsync", record_fsync)
    assert init_search_counts(tmp_path, ("CP-DR",)) == {"CP-DR": 0}
    status = (tmp_path / "web").stat()
    web_inode = (status.st_dev, status.st_ino)
    initial_synced = web_inode in synced
    synced.clear()
    assert reserve_search_slot(tmp_path, "CP-DR", max_searches=16) == 1
    increment_synced = web_inode in synced
    assert (initial_synced, increment_synced) == (True, True)
