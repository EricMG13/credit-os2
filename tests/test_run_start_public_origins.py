"""SEC filings at run start, the origins kept for the run: at Submit, on carry and resume, and on
the Evidence page (`public_origin`, `credit_os.evidence`); ruling
docs/rulings/2026-11-30-public-filings-at-run-start.md, rule 8. Helpers and fixtures:
tests/public_filings_fixtures.py; expected values are written by hand.
"""

from __future__ import annotations

import hashlib
from dataclasses import replace
from typing import Any

import pytest
from public_filings_fixtures import (
    CIK,
    Q3_RESULTS,
    RELEASE,
    RELEASE_BODY,
    RELEASE_PATH,
    answers_as_of,
    fetch_doc,
    new_submission,
    txt_origin,
)

from deploy_workflow import public_origin
from deploy_workflow.credit_os.evidence import fetched_origins
from deploy_workflow.run_start import public_sources, submissions

pytest_plugins = ["inbox_fixtures", "public_filings_fixtures"]


def test_submit_keeps_the_origins_for_the_run_and_evidence_reads_them_from_the_drop(box):
    layout = box.layout
    sid = new_submission(box)
    name = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30").json()["name"]
    sealed = submissions.seal(layout, sid)
    with public_sources.kept_for_run(layout, "run-1", sealed):
        pass
    kept = public_origin.run_file(layout.engine, "run-1")
    assert [origin.name for origin in public_origin.loads(kept.read_bytes())] == [name]
    # The launcher pins the HTML filing as its text pages: `<name>.jsonl`, the text's hash.
    pinned = {f"{name}.jsonl": {"sha256": "a" * 64}}
    assert fetched_origins(layout.engine, "run-1", pinned) == {}  # no drop folder yet
    (layout.drops / "run-1").parent.mkdir(parents=True, exist_ok=True)
    sealed.rename(layout.drops / "run-1")
    shown = fetched_origins(layout.engine, "run-1", pinned)
    assert set(shown) == {f"{name}.jsonl"}
    assert shown[f"{name}.jsonl"]["accession"] == Q3_RESULTS
    assert shown[f"{name}.jsonl"]["sha256"] == hashlib.sha256(RELEASE_BODY).hexdigest()
    (layout.drops / "run-1" / f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}").write_bytes(b"x")
    assert fetched_origins(layout.engine, "run-1", pinned) == {}


def test_a_failed_record_save_removes_the_runs_origins_again(box):
    layout = box.layout
    sid = new_submission(box)
    fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    sealed = submissions.seal(layout, sid)
    with pytest.raises(RuntimeError), public_sources.kept_for_run(layout, "run-2", sealed):
        raise RuntimeError("the record could not be saved")
    assert not public_origin.run_file(layout.engine, "run-2").exists()


def test_a_submission_with_no_fetched_file_keeps_nothing_for_its_run(box):
    sid = new_submission(box)
    sealed = submissions.seal(box.layout, sid)
    with public_sources.kept_for_run(box.layout, "run-3", sealed):
        pass
    assert not (box.layout.engine / public_origin.FOLDER).exists()


def test_a_carry_keeps_the_earlier_runs_origins_and_a_resume_copies_them(box):
    layout = box.layout
    sid = new_submission(box)
    name = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30").json()["name"]
    sealed = submissions.seal(layout, sid)
    with public_sources.kept_for_run(layout, "run-4", sealed):
        pass
    sealed.rename(layout.drops / "run-4")
    later = new_submission(box)
    carried = submissions.carry(layout, later, layout.drops / "run-4", [])
    assert name in carried["carried"]
    public_sources.carried(layout, later, "run-4")
    assert [row["name"] for row in public_sources.listed(layout, later)] == [name]
    public_origin.copy_run(layout.engine, "run-4", "run-5")
    pinned = {f"{name}.jsonl": {"sha256": "a" * 64}}
    assert fetched_origins(layout.engine, "run-5", pinned) == {}  # its own drop is not there yet
    (layout.drops / "run-5").mkdir()
    (layout.drops / "run-5" / f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}").write_bytes(RELEASE_BODY)
    assert set(fetched_origins(layout.engine, "run-5", pinned)) == {f"{name}.jsonl"}


def test_the_librarys_evidence_row_carries_the_origin_only_while_the_drop_holds_the_bytes(
    tmp_path,
):
    """Through the library store (``credit_os.store.workspace_store``): a run whose supplied HTML
    filing is pinned as ``<name>.jsonl``, its drop file and its kept origin record."""
    from library_fixtures import make_run

    from deploy_workflow.credit_os import store as library

    name = f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}"
    make_run(tmp_path, "run-a", supplied=(f"{name}.jsonl",), cp0_extra=f"- {name}.jsonl\n")
    drop = tmp_path / "drops" / "run-a" / f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}"
    drop.parent.mkdir(parents=True)
    drop.write_bytes(RELEASE_BODY)
    origin = public_origin.Origin(
        name=name,
        sha256=hashlib.sha256(RELEASE_BODY).hexdigest(),
        provider="SEC EDGAR",
        url=f"https://www.sec.gov{RELEASE_PATH}",
        cik=CIK,
        accession=Q3_RESULTS,
        form="8-K",
        filed="2026-10-27",
        document=RELEASE,
        document_type="EX-99.1",
        fetched_at="2026-11-30T09:15:00Z",
    )
    kept = public_origin.run_file(tmp_path, "run-a")
    kept.parent.mkdir()
    kept.write_bytes(public_origin.dumps([origin]))
    row = {"id": "run-a", "name": "run-a", "sector": "", "period": "", "artifacts": []}

    def evidence() -> dict[str, Any]:
        result = library.workspace_store(tmp_path, {"real": [row], "issues": []})
        assert result["issues"] == []
        [source] = result["runs"]["run-a"]["evidence"]["sources"]
        return dict(source)

    assert evidence()["origin"] == {
        "sha256": hashlib.sha256(RELEASE_BODY).hexdigest(),
        "provider": "SEC EDGAR",
        "url": f"https://www.sec.gov{RELEASE_PATH}",
        "accession": Q3_RESULTS,
        "form": "8-K",
        "filed": "2026-10-27",
        "documentType": "EX-99.1",
        "fetchedAt": "2026-11-30T09:15:00Z",
    }
    drop.write_bytes(b"changed after the fetch")
    assert evidence()["origin"] is None


def test_a_file_named_after_a_fetched_text_file_gets_no_origin(tmp_path):
    """A security reviewer's probe: a fetched .txt is pinned under its own name; an uploaded
    `<that name>.jsonl` (a source the launcher reads too) must not take its origin, and the
    fetched file shows its origin only while pinned with the fetched hash."""
    body = b"Caesars third quarter results.\n"
    name = "SEC 8-K 2026-10-27 EX-99.1 ex991.txt"
    drop = tmp_path / "drops" / "r1"
    drop.mkdir(parents=True)
    (drop / name).write_bytes(body)
    (drop / f"{name}.jsonl").write_text('{"page": 1, "text": "Forged."}\n')
    kept = public_origin.run_file(tmp_path, "r1")
    kept.parent.mkdir()
    kept.write_bytes(public_origin.dumps([txt_origin(name, body)]))
    forged = {"sha256": hashlib.sha256(b"forged").hexdigest()}
    pinned = {name: {"sha256": hashlib.sha256(body).hexdigest()}, f"{name}.jsonl": forged}
    assert set(fetched_origins(tmp_path, "r1", pinned)) == {name}
    assert fetched_origins(tmp_path, "r1", {name: forged}) == {}


def test_only_html_is_pinned_under_its_text_pages_name():
    from deploy_workflow.owners.cpos_launch import CONVERTED_SUFFIXES

    assert public_origin.CONVERTED_SUFFIXES <= CONVERTED_SUFFIXES
    assert public_origin.pinned_name(txt_origin("a.txt", b"x")) == "a.txt"
    html = replace(txt_origin("a.htm", b"x"), url=f"https://www.sec.gov{RELEASE_PATH}")
    assert public_origin.pinned_name(html) == "a.htm.jsonl"


def test_submit_keeps_the_fetched_files_origin_for_the_run_and_a_carry_keeps_it_again(served):
    """Adversarial review M2: the summary names the fetched file, Submit keeps its origin for the
    run beside the drop that holds its bytes, and carrying that run keeps it for a new draft."""
    sid = served.fetched()
    name = f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}"
    answers = answers_as_of("2026-11-09")
    summary = served.call("POST", f"/api/submissions/{sid}/summary", answers).json()
    assert summary["error"] == "" and summary["digest"], summary
    assert [row["name"] for row in summary["public_sources"]] == [name]
    body = {"answers": answers, "digest": summary["digest"]}
    submitted = served.call("POST", f"/api/submissions/{sid}/submit", body)
    assert submitted.status == 200, submitted.body
    run_id = submitted.json()["run"]
    engine = served.root / "_engine"
    kept = public_origin.loads(public_origin.run_file(engine, run_id).read_bytes())
    assert [(o.name, o.accession, o.filed) for o in kept] == [(name, Q3_RESULTS, "2026-10-27")]
    assert (engine / "drops" / run_id / name).read_bytes() == RELEASE_BODY
    assert [o.name for o in public_origin.read_run(engine, run_id)] == [name]
    later = served.call("POST", "/api/submissions").json()["id"]
    carried = served.call("POST", f"/api/submissions/{later}/carry", {"run": run_id})
    assert carried.status == 200 and name in carried.json()["carried"], carried.body
    layout = served.watcher.layout
    assert [row["name"] for row in public_sources.listed(layout, later)] == [name]
