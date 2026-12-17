"""Sweep ORCHESTRATION-Q-003: a failed repeat fetch keeps the earlier accepted file."""

from public_filings_fixtures import *  # noqa: F403
from public_filings_fixtures import Q3_RESULTS, RELEASE, fetch_doc, new_submission

from deploy_workflow import public_origin
from deploy_workflow.run_start import public_sources, submissions

pytest_plugins = ["inbox_fixtures", "public_filings_fixtures"]


def test_failed_repeat_fetch_keeps_earlier_accepted_file(box, monkeypatch):
    sid = new_submission(box)
    first = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    assert first.status == 200
    name = first.json()["name"]
    files = submissions.files_folder(box.layout, sid)
    assert (files / name).exists()
    real = public_origin.write_atomic

    def boom(path, data):
        if path.name == public_sources.MANIFEST:
            raise OSError("disk full")
        return real(path, data)

    monkeypatch.setattr(public_origin, "write_atomic", boom)
    fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    assert (files / name).exists(), "earlier accepted file removed by a failed repeat"
    assert [o["name"] for o in public_sources.listed(box.layout, sid)] == [name]
