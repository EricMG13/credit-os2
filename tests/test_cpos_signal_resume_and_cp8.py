"""Causal tests for S1.3a-2b2: canonical 9-tuple Resume, sidecars, and Signal revocation."""

from __future__ import annotations

import hashlib
import json
import sys
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from inbox_fixtures import layout, pump, settings
from test_cpos_signal_authority_runtime import _seed, _upd
from test_run_fault_resume import (
    _make_stopped_run,
    _read_calls,
    _snapshot_tree,
    _write_test_launcher,
)

from deploy_workflow import handoff_contract
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.library_index import report_completion
from deploy_workflow.owners import cpos, cpos_history
from deploy_workflow.run_start import submissions
from deploy_workflow.signal import store

hc = handoff_contract
pytest_plugins = ["inbox_fixtures"]


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _admitted_item(ids: dict[str, int], sid: str) -> hc.AdmittedSignalSet:
    item = hc.AdmittedSignalItem(
        source_id=ids["v_ok"],
        source_kind="vendor_email",
        source_url="vendor-email://csmail.com",
        used_excerpt=True,
        ai_epoch=1,
        excerpt_epoch=1,
    )
    return hc.AdmittedSignalSet(signal_store_id=sid, items=(item,))


def _digest_for(tup: tuple[str, ...]) -> str:
    return submissions._resume_digest(
        submissions._ResumeDigestInput(
            "r",
            "e" * 64,
            (("a", "f" * 64),),
            ("CP-0",),
            30,
            "m",
            "h",
            "c",
            "none",
            "20",
            "",
            (tup,),
            (),
            (),
        )
    )


def test_resume_digest_binds_the_frozen_default_selection() -> None:
    data = submissions._ResumeDigestInput(
        "r",
        "e" * 64,
        (("a", "f" * 64),),
        (),
        30,
        "m",
        "h",
        "c",
        "none",
        "20",
        "",
        (),
        (),
        (),
    )
    pinned = replace(data, preset_modules=("CP-0", "CP-MODEL"))
    assert submissions._resume_digest(data) != submissions._resume_digest(pinned)


def test_resume_canonical_9tuple_digest_and_revocation_checks(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Legacy 7/8-element digest byte-parity vs non-empty 9th signal_authority sha
    leg_base = ("CP-0", "fp", "a" * 64, "b" * 64, "c" * 64, "", "d" * 64, "", "")
    assert _digest_for(leg_base) == _digest_for(leg_base[:8])
    assert _digest_for((*leg_base[:7], "9" * 64, "")) == _digest_for((*leg_base[:7], "9" * 64))
    assert _digest_for((*leg_base[:8], "7" * 64)) != _digest_for(leg_base)

    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    lay = layout(root)
    p1 = scheduler.issue_resume_preview(old.id)
    rec = scheduler.resume(old.id, str(p1["digest"]), submitted_by="Alex M")
    assert submissions.resume_digest_for_staged(lay, rec, lay.drops / rec.id) == p1["digest"]

    (fp_st,) = (lay.runs / rec.id / "requests" / "CP-0").iterdir()
    orig_sa = (fp_st / "1.signal_authority.json").read_bytes()
    (fp_st / "1.signal_authority.json").write_bytes(orig_sa + b" ")
    assert scheduler._approval_digest(rec, lay.drops / rec.id) == ""
    (fp_st / "1.signal_authority.json").unlink()
    assert scheduler._approval_digest(rec, lay.drops / rec.id) == ""
    (fp_st / "1.signal_authority.json").write_bytes(orig_sa)
    assert scheduler._approval_digest(rec, lay.drops / rec.id) == p1["digest"]

    (lay.state / f"{rec.id}.json").unlink()
    scheduler._records.pop(rec.id, None)
    submissions.cleanup_staged_resume(lay, rec.id)
    db, ids, sid = _seed(lay.root)
    sig_set = _admitted_item(ids, sid).to_bytes()
    (fp_old,) = (lay.runs / old.id / "requests" / "CP-0").iterdir()
    rev_old = json.loads((fp_old / "1.review.json").read_text())
    rev_old["signal_authority_sha256"] = _sha(sig_set)
    (fp_old / "1.signal_authority.json").write_bytes(sig_set)
    (fp_old / "1.review.json").write_bytes(json.dumps(rev_old, sort_keys=True, indent=2).encode())
    # Crash after 1.response.md before 1.review.json on downstream CP-1 leaves only CP-0 reusable
    fp_cp1 = lay.runs / old.id / "requests" / "CP-1" / ("z" * 64)
    fp_cp1.mkdir(parents=True, exist_ok=True)
    (fp_cp1 / "1.response.md").write_bytes(b"partial")
    p2 = scheduler.issue_resume_preview(old.id)
    assert p2["accepted_modules"] == ["CP-0"]
    rec2 = scheduler.resume(old.id, str(p2["digest"]), submitted_by="Alex M")
    assert scheduler._approval_digest(rec2, lay.drops / rec2.id) == p2["digest"]

    # Revoking Signal source after staging fails scheduler._approval_digest AND preview
    _upd(db, "UPDATE sources SET ai_permitted=0 WHERE id=?", ids["v_ok"])
    assert scheduler._approval_digest(rec2, lay.drops / rec2.id) == ""
    (lay.state / f"{rec2.id}.json").unlink()
    scheduler._records.pop(rec2.id, None)
    submissions.cleanup_staged_resume(lay, rec2.id)
    with pytest.raises(submissions.Refused):
        scheduler.issue_resume_preview(old.id)

    # Spurious sidecar & unsealed review fail closed when signal.db exists
    del rev_old["signal_authority_sha256"]
    (fp_old / "1.review.json").write_bytes(json.dumps(rev_old, sort_keys=True, indent=2).encode())
    with pytest.raises(submissions.Refused):
        scheduler.issue_resume_preview(old.id)
    (fp_old / "1.signal_authority.json").unlink()
    with pytest.raises(submissions.Refused):
        scheduler.issue_resume_preview(old.id)


def test_pre_seal_handoff_remains_a_verified_prior_after_chained_resume(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The D-PR-16 example, also exercised with a genuine pre-upgrade scheduler."""
    # They test resuming a run made one module at a time.
    monkeypatch.setenv("CREDIT_OS_PARALLEL_MODULES", "1")
    legacy_scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    legacy_scheduler.close()
    lay = layout(root)
    original = lay.runs / old.id
    (fp,) = (original / "requests" / "CP-0").iterdir()
    note = fp / "1.signal_authority.json"
    assert hc.AdmittedSignalSet.from_bytes(note.read_bytes()) == hc.AdmittedSignalSet()
    note.unlink()
    verdict = fp / "1.review.json"
    legacy = json.loads(verdict.read_bytes())
    del legacy["signal_authority_sha256"]
    verdict.write_text(json.dumps(legacy, sort_keys=True, indent=2), encoding="utf-8")
    runs.save(lay, replace(old, signal_authority_required=False))
    original_snapshot = _snapshot_tree(original)
    with closing(store.open_db(root)):
        pass
    scheduler = Scheduler(settings(root, launcher=(sys.executable, _write_test_launcher(root))))
    calls = root / "resume-provider-calls.log"

    preview = scheduler.issue_resume_preview(old.id)
    assert preview["accepted_modules"] == ["CP-0"]
    monkeypatch.setenv(
        "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls), "fail_on": "CP-1A"})
    )
    first = scheduler.resume(old.id, preview["digest"], submitted_by="Synthetic A")
    pump(
        scheduler,
        lambda: any(r.id == first.id and r.status == "failed" for r in runs.load_all(lay)),
        limit=120,
    )
    assert _read_calls(calls) == ["CP-1", "CP-1A"]

    preview = scheduler.issue_resume_preview(first.id)
    assert preview["accepted_modules"] == ["CP-0", "CP-1"]
    calls.unlink()
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls)}))
    final = scheduler.resume(first.id, preview["digest"], submitted_by="Synthetic A")
    pump(
        scheduler,
        lambda: any(r.id == final.id and r.status == "finished" for r in runs.load_all(lay)),
        limit=120,
    )
    assert _read_calls(calls) == preview["remaining_modules"]
    delivered = lay.runs / final.id
    manifest_sha = report_completion(delivered)["delivery_manifest_sha256"]
    manifest = json.loads((delivered / f"delivery-{manifest_sha}.json").read_bytes())
    assert manifest["legacy_signal_origins"] == {
        "CP-0": {
            "run_id": old.id,
            "fingerprint": fp.name,
            "request_sha256": _sha(original_snapshot[f"requests/CP-0/{fp.name}/1.request.json"]),
            "response_sha256": _sha(original_snapshot[f"requests/CP-0/{fp.name}/1.response.md"]),
            "review_sha256": _sha(original_snapshot[f"requests/CP-0/{fp.name}/1.review.json"]),
        }
    }
    assert cpos_history.run_signal_authority(delivered) == hc.AdmittedSignalSet()
    assert _snapshot_tree(original) == original_snapshot


def test_staged_legacy_cash_bridge_resume_digest_roundtrip(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # They test resuming a run made one module at a time.
    monkeypatch.setenv("CREDIT_OS_PARALLEL_MODULES", "1")
    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    lay = layout(root)
    runs.save(lay, replace(old, signal_authority_required=False))
    fp_old = next((lay.runs / old.id / "requests" / "CP-0").iterdir())
    rev_obj = json.loads((fp_old / "1.review.json").read_text())
    rev_obj.pop("signal_authority_sha256", None)
    (fp_old / "1.review.json").write_bytes(json.dumps(rev_obj, sort_keys=True, indent=2).encode())
    (fp_old / "1.signal_authority.json").unlink(missing_ok=True)
    (fp_old / f"1{cpos.CASH_BRIDGE_NOTE}").write_bytes(json.dumps({"legacy": True}).encode())
    prev = scheduler.issue_resume_preview(old.id)
    rec2 = scheduler.resume(old.id, str(prev["digest"]), submitted_by="Alex M")
    assert submissions.resume_digest_for_staged(lay, rec2, lay.drops / rec2.id) == prev["digest"]
    assert scheduler._approval_digest(rec2, lay.drops / rec2.id) == prev["digest"]
