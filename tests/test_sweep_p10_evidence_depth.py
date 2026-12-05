"""P10 Q-08: a deeply nested run JSON file is named in issues, not a crash (fail-open)."""

import hashlib
from pathlib import Path

from deploy_workflow.credit_os import evidence

DEEP = "[" * 200000 + "]" * 200000


def test_run_json_names_a_deeply_nested_file(tmp_path: Path) -> None:
    (tmp_path / "x.json").write_text(DEEP)
    issues: list[str] = []
    assert evidence.run_json(tmp_path / "x.json", issues, "x.json") is None
    assert len(issues) == 1
    assert issues[0].startswith("x.json could not be read")


def test_run_calls_names_a_deeply_nested_line(tmp_path: Path) -> None:
    (tmp_path / "live").mkdir()
    (tmp_path / "live" / "calls.jsonl").write_text(DEEP + "\n")
    issues: list[str] = []
    assert evidence.run_calls(tmp_path, "f", issues) == []
    assert issues == ["f: live/calls.jsonl line 1 is not a call record"]


def test_completed_responses_names_a_deeply_nested_completion_record(tmp_path: Path) -> None:
    raw = DEEP.encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    (tmp_path / f"completed-{digest}.json").write_bytes(raw)
    issues: list[str] = []
    assert evidence.completed_responses(tmp_path, "f", issues) is None
    assert len(issues) == 1
    assert "completion record could not be read" in issues[0]
