"""P09-Q13: the source-text reader refuses a FIFO, a link and an oversize file."""

from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path

import pytest

from deploy_workflow import credit_os_chips, library_index
from deploy_workflow.credit_os_chips import Pages, source_bytes


def run_with_timeout(path: Path) -> tuple[bytes | None, str | None, str | None]:
    out: list[tuple[bytes | None, str | None, str | None]] = []
    worker = threading.Thread(target=lambda: out.append(source_bytes(path)), daemon=True)
    worker.start()
    worker.join(10)
    assert not worker.is_alive(), "source_bytes blocked"
    return out[0]


def test_fifo_is_refused_without_blocking(tmp_path: Path) -> None:
    fifo = tmp_path / "a.md"
    os.mkfifo(fifo)
    raw, digest, reason = run_with_timeout(fifo)
    assert raw is None
    assert digest is None
    assert reason is not None
    assert "source text unreadable" in reason
    assert "not a regular file" in reason


def test_symlink_is_refused_and_outside_text_not_published(tmp_path: Path) -> None:
    outside = tmp_path / "outside.md"
    outside.write_bytes(b"OUTSIDE-SECRET-TEXT")
    folder = tmp_path / "run" / "source-text"
    folder.mkdir(parents=True)
    (folder / "a.md").symlink_to(outside)
    raw, digest, reason = source_bytes(folder / "a.md")
    assert (raw, digest) == (None, None)
    assert reason is not None
    assert "a link" in reason
    pages, sha, problem = Pages(tmp_path / "run", {}).get("a.md")
    assert pages == {}
    assert sha is None
    assert problem is not None
    assert "OUTSIDE-SECRET-TEXT" not in repr((pages, sha, problem))


def test_linked_folder_is_refused(tmp_path: Path) -> None:
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "a.md").write_bytes(b"OUTSIDE-SECRET-TEXT")
    run = tmp_path / "run"
    run.mkdir()
    (run / "source-text").symlink_to(outside, target_is_directory=True)
    pages, sha, problem = Pages(run, {}).get("a.md")
    assert (pages, sha) == ({}, None)
    assert problem == "source text unreadable: a link"


def test_plain_file_bytes_and_hash(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_bytes(b"hello\n")
    raw, digest, reason = source_bytes(path)
    assert raw == b"hello\n"
    assert digest == "5891b5b522d5df086d0ff0b110fbd9d21bb4fc7163af34d08286a2e846f6be03"
    assert reason is None
    assert digest == hashlib.sha256(b"hello\n").hexdigest()


def test_missing_file_reason_unchanged(tmp_path: Path) -> None:
    assert source_bytes(tmp_path / "none.md") == (None, None, "source text file not found")


def test_size_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(library_index, "MAX_FILE_BYTES", 16)
    path = tmp_path / "a.md"
    path.write_bytes(b"x" * 17)
    raw, digest, reason = source_bytes(path)
    assert (raw, digest) == (None, None)
    assert reason == "source text unreadable: over the size limit"
    path.write_bytes(b"x" * 16)
    assert source_bytes(path)[0] == b"x" * 16
    assert credit_os_chips.source_bytes is source_bytes


def test_junction_folder_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows junction semantics: the OS follows it, is_symlink() is False, is_junction() True."""
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "a.md").write_bytes(b"OUTSIDE-SECRET")
    run = tmp_path / "run"
    run.mkdir()
    junction = run / "source-text"
    junction.symlink_to(outside, target_is_directory=True)
    real_is_symlink = Path.is_symlink
    monkeypatch.setattr(
        Path, "is_symlink", lambda self: False if self == junction else real_is_symlink(self)
    )
    monkeypatch.setattr(Path, "is_junction", lambda self: self == junction, raising=False)
    result = source_bytes(junction / "a.md")
    assert result == (None, None, "source text unreadable: a link")
    assert b"OUTSIDE-SECRET" not in repr(result).encode()
