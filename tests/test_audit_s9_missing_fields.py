"""S9 L-a: a call-log line with no `attempt` and no `http_status` reads as missing, never 0."""

import json
from pathlib import Path

from library_fixtures import make_run

from deploy_workflow.credit_os import store


def test_call_line_without_attempt_or_status_reads_as_missing(tmp_path: Path) -> None:
    folder = make_run(tmp_path, "run-a")
    calls = folder / "live/calls.jsonl"
    lines = []
    for line in calls.read_text().splitlines():
        record = json.loads(line)
        record.pop("attempt")
        record.pop("http_status")
        lines.append(json.dumps(record))
    calls.write_text("".join(x + "\n" for x in lines))
    row = {"id": "run-a", "name": "run-a", "sector": "", "period": "", "artifacts": []}
    result = store.workspace_store(tmp_path, {"real": [row], "issues": []})
    got = [
        (c["attempt"], c["http_status"])
        for c in result["runs"]["run-a"]["evidence"]["record"]["calls"]
    ]
    assert got == [(None, None), (None, None)]
