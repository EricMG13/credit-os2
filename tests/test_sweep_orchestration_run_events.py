"""read_events keeps the newest events and older state/review markers (ORCHESTRATION-Q-007)."""

import json
from pathlib import Path

from deploy_workflow.owners.cpos_launch_review import _dropped_value_lines
from deploy_workflow.run_events import EVENTS, progress, read_events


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


def test_oversize_log_preserves_launch_started_and_review_markers(tmp_path: Path) -> None:
    pad = "x" * 1000
    with (tmp_path / EVENTS).open("w", encoding="utf-8") as handle:
        handle.write(json.dumps({"event": "launch_started", "modules_at_once": 2}) + "\n")
        handle.write(json.dumps({"event": "module_started", "module": "CP-0"}) + "\n")
        handle.write(
            json.dumps(
                {
                    "event": "values_dropped_on_repair",
                    "module": "CP-0",
                    "count": 2,
                }
            )
            + "\n"
        )
        handle.write(
            json.dumps(
                {
                    "event": "module_accepted",
                    "module": "CP-0",
                    "written_after_compaction": True,
                }
            )
            + "\n"
        )
        for i in range(300):
            handle.write(json.dumps({"event": "note", "i": i, "p": pad}) + "\n")
        handle.write(json.dumps({"event": "module_started", "module": "CP-1"}) + "\n")
        handle.write(json.dumps({"event": "module_started", "module": "CP-2"}) + "\n")

    events = read_events(tmp_path / EVENTS, limit=50_000)
    state = progress(events)
    assert state.modules == {"CP-0": "done", "CP-1": "running", "CP-2": "running"}
    assert state.stop is None
    accepted = [e for e in events if e.get("event") == "module_accepted"]
    assert len(accepted) == 1 and accepted[0].get("written_after_compaction") is True
    assert len(_dropped_value_lines(events)) == 1


def test_small_log_is_read_whole(tmp_path: Path) -> None:
    (tmp_path / EVENTS).write_text('{"event":"a"}\n{"event":"b"}\n')
    assert [e["event"] for e in read_events(tmp_path / EVENTS)] == ["a", "b"]
