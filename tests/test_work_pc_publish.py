"""Publisher-specific checks alongside the frozen end-to-end Git probes."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import work_pc_publish as publisher

REPO = "EricMG13/credit-os2"
COMMIT = "a" * 40


def test_tip_record_rejects_duplicate_fields() -> None:
    ambiguous = (
        '{"base": null, "next": {"commit": "' + COMMIT + '", "start": false, "start": true}}'
    )
    assert publisher.parse_record(ambiguous.encode()) is None


@pytest.mark.parametrize("archive_member", ["tip.json", "nested/tip.json"])
def test_github_reads_selected_artifact_by_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archive_member: str
) -> None:
    calls: list[str] = []

    def artifact(identifier: int, run_id: int) -> dict[str, object]:
        return {
            "id": identifier,
            "name": "work-pc-pack-tip",
            "expired": False,
            "created_at": f"2026-12-01T00:00:0{identifier}Z",
            "workflow_run": {"id": run_id},
        }

    prefix = f"repos/{REPO}/actions"
    page_one = f"{prefix}/artifacts?name=work-pc-pack-tip&per_page=1&page=1"
    page_two = page_one[:-1] + "2"
    run_endpoint = f"{prefix}/runs/21"
    archive_endpoint = f"{prefix}/artifacts/2/zip"
    responses = {
        page_one: {"artifacts": [artifact(1, 20)], "total_count": 2},
        page_two: {"artifacts": [artifact(2, 21)], "total_count": 2},
        run_endpoint: {
            "path": ".github/workflows/work-pc-pack.yml",
            "event": "workflow_dispatch",
            "head_branch": "main",
            "head_repository": {"full_name": REPO},
            "conclusion": "failure",
        },
    }
    record = {"base": None, "next": {"commit": COMMIT, "start": True}}
    archive_bytes = io.BytesIO()
    with ZipFile(archive_bytes, "w") as archive:
        archive.writestr(archive_member, json.dumps(record))

    def run(root: Path, tool: str, command: str, endpoint: str) -> bytes:
        assert root == tmp_path
        assert (tool, command) == ("gh", "api")
        calls.append(endpoint)
        if endpoint == archive_endpoint:
            return archive_bytes.getvalue()
        return json.dumps(responses[endpoint]).encode()

    monkeypatch.setattr(publisher, "PAGE_SIZE", 1)
    monkeypatch.setattr(publisher, "run", run)
    observed = publisher.github_record(tmp_path, REPO)
    assert calls == [page_one, page_two, run_endpoint, archive_endpoint]
    if archive_member == "tip.json":
        assert observed == publisher.TipRecord(None, publisher.State(COMMIT, True))
    else:
        assert observed == "invalid record: tip.json"
