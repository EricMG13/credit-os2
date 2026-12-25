"""Check the platform-independent contracts of the Windows rehearsal."""

import json
from pathlib import Path

import pytest

from tools import windows_release_rehearsal as rehearsal


@pytest.mark.parametrize("invite", ("TEST-INVITE", "TEST-INVITE TESTINVITE test-invite testinvite"))
def test_redaction(tmp_path: Path, invite: str) -> None:
    evidence = rehearsal.Evidence(tmp_path)
    evidence.secrets.append("test-passcode")
    evidence.protect_invite("TEST-INVITE")
    with pytest.raises(RuntimeError), evidence.record(invite, ("test-passcode",)) as row:
        row["evidence"] = {"value": invite}
        raise RuntimeError("Rejected test-passcode")
    saved = (tmp_path / "rehearsal.json").read_text(encoding="utf-8")
    assert all(secret not in saved for secret in ("test-passcode", *invite.split()))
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
