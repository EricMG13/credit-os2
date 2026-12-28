"""Sweep ORCHESTRATION-Q-003: a failed repeat fetch keeps the earlier accepted file."""

import hashlib
from dataclasses import replace

import pytest
from public_filings_fixtures import (
    Q3_RESULTS,
    RELEASE,
    RELEASE_BODY,
    RELEASE_PATH,
    fetch_doc,
    new_submission,
    ok,
)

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


def test_failed_repeat_fetch_with_different_bytes_preserves_earlier_accepted_file(box, monkeypatch):
    sid = new_submission(box)
    first = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    assert first.status == 200
    name = first.json()["name"]
    files = submissions.files_folder(box.layout, sid)
    expected_sha = hashlib.sha256(RELEASE_BODY).hexdigest()
    assert (files / name).read_bytes() == RELEASE_BODY
    box.sec.table[("www.sec.gov", RELEASE_PATH)] = ok(
        b"<html><body>updated</body></html>", "text/html"
    )
    real = public_origin.write_atomic

    def boom(path, data):
        if path.name == public_sources.MANIFEST:
            raise OSError("disk full")
        return real(path, data)

    monkeypatch.setattr(public_origin, "write_atomic", boom)
    second = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    assert second.status == 400
    assert (files / name).read_bytes() == RELEASE_BODY
    assert public_sources.listed(box.layout, sid) == [
        {**first.json()["origin"], "name": name, "sha256": expected_sha}
    ]
    assert not list(files.parent.glob(".part-*"))


def test_failed_repeat_record_keeps_earlier_written_records_answers(box, monkeypatch):
    from test_run_start_public_origins import (
        RATES,
        _fixture_answers,
        _rates_submission,
        _written,
    )

    sid = _rates_submission(box)
    files = submissions.files_folder(box.layout, sid)
    answers = public_origin.submission_answers(files)
    shas = set(_fixture_answers())
    assert {p.name for p in answers.iterdir()} == shas
    real = public_origin.write_atomic

    def boom(path, data):
        if path.name == public_sources.MANIFEST:
            raise OSError("disk full")
        return real(path, data)

    monkeypatch.setattr(public_origin, "write_atomic", boom)
    with pytest.raises(submissions.Refused):
        public_sources.record(box.layout, sid, _written(), _fixture_answers())
    assert (files / RATES).exists()
    assert {p.name for p in answers.iterdir()} == shas, "earlier record's answers were removed"
    assert [r.name for r in public_origin.submission_records(files)] == [RATES]
    # _drop_failed also preserves the standing accepted file if a repeat carried a different hash.
    different = replace(_written(), sha256=hashlib.sha256(b"other").hexdigest())
    public_sources._drop_failed(files, different, (), different.sha256)
    assert (files / RATES).exists()
    assert {p.name for p in answers.iterdir()} == shas
