"""Check the platform-independent contracts of the Windows rehearsal."""

import json
from pathlib import Path

import pytest

from tools import windows_release_rehearsal as rehearsal


def test_revision_sources(tmp_path: Path) -> None:
    pair = tmp_path / "pair.txt"
    choose = rehearsal.choose_revisions
    assert choose("push", "", "", pair) == ("HEAD^1", "HEAD")
    pair.write_bytes("previous-tag\r\nnew-tag\r\n".encode("utf-8-sig"))
    assert choose("push", "", "", pair) == ("previous-tag", "new-tag")
    assert choose("workflow_dispatch", " old ", "new", pair) == ("old", "new")
    with pytest.raises(ValueError, match="two nonempty revision lines"):
        choose("workflow_dispatch", "", "new", pair)
    pair.write_bytes(b"one\n\nthree\n")
    with pytest.raises(ValueError, match="two nonempty revision lines"):
        choose("push", "", "", pair)


def test_redaction(tmp_path: Path) -> None:
    evidence = rehearsal.Evidence(tmp_path)
    evidence.secrets.extend(("test-passcode", "TEST-INVITE"))
    with pytest.raises(RuntimeError), evidence.record("TEST-INVITE", ("test-passcode",)) as row:
        row["evidence"] = {"value": "TEST-INVITE"}
        raise RuntimeError("Rejected test-passcode")
    saved = (tmp_path / "rehearsal.json").read_text(encoding="utf-8")
    assert all(secret not in saved for secret in evidence.secrets)
    assert json.loads(saved)[0]["failure"] == "Rejected [redacted]"


def test_timeout_records_type_and_step(tmp_path: Path) -> None:
    evidence = rehearsal.Evidence(tmp_path)
    step = "A1 Install, start and review offline"
    with pytest.raises(TimeoutError), evidence.record(step):
        raise TimeoutError()
    row = json.loads((tmp_path / "rehearsal.json").read_text(encoding="utf-8"))[0]
    assert row["step"] == step
    assert row["failure_type"] == row["failure"] == "TimeoutError"
    assert row["seconds"] >= 0


def test_waited_for_messages_are_in_windows_source() -> None:
    root = rehearsal.ROOT
    paths = [*(root / "windows").rglob("*.py"), root / "react_frontend/windows_entry.py"]
    source = "\n".join(path.read_text(encoding="utf-8") for path in paths)
    for name in ("ACTIVATED", "ALREADY_ACTIVE", "BAD_ARCHIVE", "BUSY", "WATCHER"):
        assert getattr(rehearsal, name) in source
