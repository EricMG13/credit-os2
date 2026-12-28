"""Sweep ORCHESTRATION-Q-004: a failing carry's rollback removes only the files it created."""

import io
import tempfile
from pathlib import Path

import pytest

from deploy_workflow.inbox.layout import ensure_layout
from deploy_workflow.run_start import submissions


def test_rollback_keeps_same_length_replacement(monkeypatch):
    with tempfile.TemporaryDirectory(prefix="ib", dir="/tmp") as short:
        layout = ensure_layout(Path(short))
        src = Path(short) / "src"
        src.mkdir()
        (src / "a.txt").write_bytes(b"AAAA")
        (src / "b.txt").write_bytes(b"BBBB")
        sid = submissions.new(layout)
        real = submissions.add_file
        calls: list[str] = []

        def wrapped(layout_, sid_, name, body, length):
            calls.append(name)
            if len(calls) == 1:
                return real(layout_, sid_, name, body, length)
            # the analyst uploads a same-length replacement of the carried file meanwhile
            real(layout_, sid_, "a.txt", io.BytesIO(b"ZZZZ"), 4)
            raise submissions.Refused("simulated failure on second copy")

        monkeypatch.setattr(submissions, "add_file", wrapped)
        with pytest.raises(submissions.Refused):
            submissions.carry(layout, sid, src)
        kept = submissions.files_folder(layout, sid) / "a.txt"
        assert kept.read_bytes() == b"ZZZZ", "the replacement upload was deleted by the rollback"
