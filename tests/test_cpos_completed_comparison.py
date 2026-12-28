"""Completed CP-8 comparison folders are terminal, with pinned replay still checked."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Literal

import pytest
from test_cp8_comparison import ALL_DIMENSIONS
from test_cp8_comparison import answer as cp8_answer
from test_cpos_signal_authority_runtime import _seed
from test_cpos_signal_history_and_comparison import _admitted_item, _make_bundle
from test_cpos_signal_provenance_purge import _snapshot

from deploy_vii.contracts import Run
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.owners import cpos
from deploy_workflow.workflow import _put as workflow_put


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _case(
    root: Path, *, execution: Literal["synthetic", "retained-response-replay"] = "synthetic"
) -> tuple[Path, Path, cpos.ComparisonPlan, Path]:
    sig_root = root / "signal"
    _db, ids, sid = _seed(sig_root)
    admitted = _admitted_item(ids, sid)
    base = root / "bundles"
    prior_run = Run(
        run_id="prior",
        issuer_id="NBH",
        issuer_name="Northbridge",
        as_of=date(2025, 4, 1),
        case_kind="public",
        pathway="credit_snapshot",
        requested_modules=("CP-8",),
    )
    current_run = prior_run.model_copy(update={"run_id": "current", "as_of": date(2025, 5, 10)})
    prior = _make_bundle(base / "prior", prior_run, admitted)
    current = _make_bundle(base / "current", current_run, admitted)
    instruction_path = base / "cp8.md"
    instruction_path.parent.mkdir(parents=True, exist_ok=True)
    instruction_path.write_bytes(b"Compare the two ordinary public bundles.\n")
    plan = cpos.ComparisonPlan(
        run=current_run.model_copy(update={"run_id": "cmp"}),
        prior=prior,
        current=current,
        instructions=HandoffInput(path="cp8.md", sha256=_sha(instruction_path.read_bytes())),
        execution=execution,
    )
    manifest = base / "comparison.json"
    manifest.write_text(plan.model_dump_json())
    return sig_root, manifest, plan, instruction_path


def _run_comparison(
    manifest: Path,
    out: Path,
    sig_root: Path,
    execute: Callable[[HandoffTask], bytes],
    check: Callable[[HandoffTask, bytes], tuple[str, ...]] | None = None,
) -> Path:
    return cpos.run_comparison(
        manifest,
        out,
        execute=execute,
        check=check or (lambda _task, _raw: ()),
        signal_authority_verifier=cpos.make_signal_authority_verifier(sig_root),
    )


def test_same_completed_comparison_is_read_only_on_exact_relaunch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sig_root, manifest, _plan, _instructions = _case(tmp_path)
    out = tmp_path / "comparison-state"
    response = cp8_answer(ALL_DIMENSIONS)
    first_calls: list[str] = []

    def first_execute(task: HandoffTask) -> bytes:
        first_calls.append(task.module_id)
        return response

    receipt = _run_comparison(
        manifest,
        out,
        sig_root,
        first_execute,
    )
    assert first_calls == ["CP-8"]
    completion_paths = sorted(out.glob("completed-*.json"))
    assert len(completion_paths) == 1
    completion_path = completion_paths[0]
    completion = json.loads(completion_path.read_bytes())
    receipt_bytes = receipt.read_bytes()
    assert completion["kind"] == "cpos-deliverable-comparison/1"
    assert completion["delivery_sha256"] == _sha(receipt_bytes)
    assert completion["delivery_id"] == receipt.parent.name
    before = _snapshot(out)

    put_attempts: list[str] = []
    original_put: Callable[[Path, bytes], None] = workflow_put

    def observe_put(path: Path, raw: bytes) -> None:
        put_attempts.append(path.relative_to(out).as_posix())
        original_put(path, raw)

    monkeypatch.setattr(cpos, "_put", observe_put)
    second_calls: list[str] = []

    def second_execute(task: HandoffTask) -> bytes:
        second_calls.append(task.module_id)
        return response

    same_receipt = _run_comparison(
        manifest,
        out,
        sig_root,
        second_execute,
    )
    assert second_calls == []
    assert same_receipt.read_bytes() == receipt_bytes
    assert json.loads(completion_path.read_bytes()) == completion
    assert _snapshot(out) == before
    assert put_attempts == []


def test_completed_comparison_refuses_changed_instruction_and_preserves_receipt(
    tmp_path: Path,
) -> None:
    sig_root, manifest, plan, instruction_path = _case(tmp_path)
    out = tmp_path / "comparison-state"
    response = cp8_answer(ALL_DIMENSIONS)
    receipt = _run_comparison(manifest, out, sig_root, lambda _task: response)
    receipt_bytes = receipt.read_bytes()
    completion_before = sorted(p.read_bytes() for p in out.glob("completed-*.json"))

    instruction_path.write_bytes(b"Compare the two public bundles as of the next day.\n")
    changed_plan = plan.model_copy(
        update={
            "instructions": HandoffInput(path="cp8.md", sha256=_sha(instruction_path.read_bytes()))
        }
    )
    changed_manifest = instruction_path.parent / "comparison-changed.json"
    changed_manifest.write_text(changed_plan.model_dump_json())
    calls: list[str] = []
    refused = False

    def changed_execute(task: HandoffTask) -> bytes:
        calls.append(task.module_id)
        return response

    try:
        _run_comparison(
            changed_manifest,
            out,
            sig_root,
            changed_execute,
        )
    except ValueError:
        refused = True
    assert receipt.read_bytes() == receipt_bytes
    completed_after = [p.read_bytes() for p in out.glob("completed-*.json")]
    assert all(raw in completed_after for raw in completion_before)
    assert refused, f"completed comparison accepted changed inputs; CP-8 calls: {calls}"
    assert calls == []


def test_retained_response_replay_rechecks_the_pinned_answer_on_relaunch(
    tmp_path: Path,
) -> None:
    sig_root, manifest, _plan, _instructions = _case(tmp_path, execution="retained-response-replay")
    out = tmp_path / "comparison-replay"
    pinned_answer = cp8_answer(ALL_DIMENSIONS)
    execute_calls: list[str] = []
    checks: list[bytes] = []

    def execute(task: HandoffTask) -> bytes:
        execute_calls.append(task.module_id)
        return pinned_answer

    def compare_to_pin(_task: HandoffTask, response: bytes) -> tuple[str, ...]:
        checks.append(response)
        return () if response == pinned_answer else ("Replay bytes differ.",)

    _run_comparison(manifest, out, sig_root, execute, compare_to_pin)

    def fail_if_dispatched(_task: HandoffTask) -> bytes:
        pytest.fail("retained replay dispatched its executor again")

    _run_comparison(manifest, out, sig_root, fail_if_dispatched, compare_to_pin)
    assert execute_calls == ["CP-8"]
    assert checks == [pinned_answer, pinned_answer]
