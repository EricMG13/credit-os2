"""read_events keeps the newest events of an oversize log (ORCHESTRATION-Q-007)."""

import json
from pathlib import Path

from deploy_workflow.run_events import EVENTS, read_events


def test_oversize_log_keeps_the_final_stopped_event(tmp_path: Path) -> None:
    pad = "x" * 1000
    with (tmp_path / EVENTS).open("w") as handle:
        for i in range(500):
            handle.write(json.dumps({"event": "note", "i": i, "p": pad}) + "\n")
        handle.write(json.dumps({"event": "stopped"}) + "\n")
    events = read_events(tmp_path / EVENTS, limit=100_000)
    assert events[-1] == {"event": "stopped"}
    assert 0 < len(events) < 501
    assert all(isinstance(e, dict) and e["event"] in {"note", "stopped"} for e in events)
    assert events[0]["i"] > 0  # the cut line is dropped, not parsed


def test_small_log_is_read_whole(tmp_path: Path) -> None:
    (tmp_path / EVENTS).write_text('{"event":"a"}\n{"event":"b"}\n')
    assert [e["event"] for e in read_events(tmp_path / EVENTS)] == ["a", "b"]
