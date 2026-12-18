"""SIGNAL-Q-003 / Q-004 fix round 1: a bad drop folder ends `ingest --loop`."""

from pathlib import Path

import pytest

from deploy_workflow.signal import cli


def test_loop_with_a_missing_drop_folder_exits_2_without_sleeping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        raise KeyboardInterrupt  # ends a loop that wrongly reaches its sleep

    monkeypatch.setattr(cli.time, "sleep", sleep)
    missing = str(tmp_path / "nope")
    code = cli.main(["--root", str(tmp_path), "ingest", "--loop", "--email-drop-dir", missing])
    assert code == 2
    assert slept == []
    assert "drop" in capsys.readouterr().err.lower()
