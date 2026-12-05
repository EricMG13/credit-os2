"""Quality loop F-DLV2-006: a relaunch after a torn line keeps the run's event log readable."""

from __future__ import annotations

from pathlib import Path

from deploy_workflow.run_events import EVENTS, append_event, read_events


def test_append_after_torn_line_stays_readable(tmp_path: Path) -> None:
    append_event(tmp_path, "module_started", module="CP-0")
    with (tmp_path / EVENTS).open("ab") as handle:  # a launch killed half way through a line
        handle.write(b'{"at": "2026-03-31T09:00:00Z", "event": "modu')
    append_event(tmp_path, "launch_started", modules_at_once=1)
    events = read_events(tmp_path / EVENTS)
    assert [e["event"] for e in events] == ["module_started", "launch_started"]
