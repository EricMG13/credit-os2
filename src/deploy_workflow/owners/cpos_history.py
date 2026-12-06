"""CP-OS's frozen comparison inputs, shared by review, launch and resume."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import Field, model_validator

from deploy_vii.contracts import Contract, Run
from deploy_workflow import rv_history_pin
from deploy_workflow.changes import (
    COMPARED_AWAY,
    PRIOR_PREFIX,
    PriorRun,
    describe,
    history_snapshot,
    pack_builder,
    prior_sources,
)
from deploy_workflow.library_index import json_object, read_pinned, report_completion
from deploy_workflow.rv_history_pin import RvSnapshotPin
from deploy_workflow.workflow import _put

if TYPE_CHECKING:
    from deploy_workflow.owners.cpos import HandoffPlan


class HistoryPin(PriorRun):
    """Identity, original hashes and the projection CP-8 may see from this run."""

    snapshot: dict[str, Any]

    def eligible_for(self, run: Run) -> bool:
        if (
            self.case_kind != run.case_kind
            or (self.issuer_id or "").casefold() != run.issuer_id.casefold()
            or self.as_of > run.as_of.isoformat()
        ):
            return False
        if run.pathway != "custom":
            return self.pathway != "custom"
        return (
            self.pathway == "custom"
            and set(self.modules) - COMPARED_AWAY == set(run.requested_modules) - COMPARED_AWAY
            and self.phase_selection == run.phase_selection
        )

    @model_validator(mode="after")
    def matching_identity(self) -> HistoryPin:
        summary = self.snapshot.get("summary")
        if not isinstance(summary, dict) or (
            summary.get("run"),
            summary.get("as_of"),
            summary.get("pathway"),
        ) != (
            self.folder,
            self.as_of,
            self.pathway,
        ):
            raise ValueError("cpos_prior: snapshot does not name its frozen run")
        if (
            not self.workflow_sha256
            or not self.manifest_sha256
            or set(self.handoff_sha256) != set(self.modules)
        ):
            raise ValueError("cpos_prior: the frozen run must pin its delivery and every handoff")
        return self


class EarlierInputs(Contract):
    prior: PriorRun | None = None
    note: str | None = None
    runs: tuple[HistoryPin, ...] = Field(default=(), max_length=25)
    overflow_count: int = Field(default=0, ge=0)
    handoffs: dict[str, bytes] = Field(default_factory=dict)
    rv_snapshot_pins: tuple[RvSnapshotPin, ...] = Field(default=(), exclude_if=lambda v: not v)


def comparison_builder(
    prior: PriorRun,
    run: Run,
    selection: str | None,
    pins: Sequence[HistoryPin],
    overflow_count: int,
) -> Callable[[Mapping[str, bytes], Mapping[str, bytes]], bytes]:
    """The same pack specification for reservation, dispatch and resume fingerprinting."""
    return pack_builder(
        prior,
        run.as_of.isoformat(),
        run.pathway,
        selection,
        history=[pin.snapshot for pin in pins] if pins else None,
        overflow_count=overflow_count,
        current_run=run.run_id,
        issuer_id=run.issuer_id,
        case_kind=run.case_kind,
        phase_selection=run.phase_selection,
    )


def selected(
    found: Sequence[tuple[PriorRun, Mapping[str, bytes]]], overflow: int, note: str
) -> EarlierInputs:
    prior, immediate = found[-1]
    return EarlierInputs(
        prior=prior,
        note=note,
        runs=tuple(
            HistoryPin(**run.model_dump(), snapshot=history_snapshot(run, handoffs))
            for run, handoffs in found
        ),
        overflow_count=overflow,
        handoffs={f"{PRIOR_PREFIX}{module}.md": raw for module, raw in immediate.items()},
    )


def from_plan(directory: Path, plan: HandoffPlan) -> EarlierInputs:
    if plan.rv_snapshot_pins:
        rv_history_pin.verify_pinned_rv_snapshots(directory, plan.rv_snapshot_pins)
    copies: dict[str, bytes] = {}
    for name in prior_sources(plan.prior) if plan.prior else ():
        try:
            raw = read_pinned(directory, name, plan.sources[name].sha256)
        except ValueError as exc:
            raise ValueError(
                f"--out {directory}: the pinned earlier handoff {name} changed"
            ) from exc
        copies[name] = raw
    return EarlierInputs(
        prior=plan.prior,
        note=plan.changes_note,
        runs=plan.prior_runs,
        overflow_count=plan.overflow_count,
        handoffs=copies,
        rv_snapshot_pins=plan.rv_snapshot_pins,
    )


# A colon cannot appear in a run folder accepted by --prior. The inbox binds this
# content address into the reviewed digest and passes it separately at launch.
APPROVED_SET = re.compile(r"history:([0-9a-f]{64})")


class Approval(Contract):
    context_sha256: str
    inputs: EarlierInputs
    handoff_sha256: dict[str, str]


def store_approved(workspace: Path, directory: Path, plan: HandoffPlan, context_sha: str) -> str:
    if plan.prior is None and plan.changes_note == describe(None):
        return "none"
    inputs = from_plan(directory, plan)
    # A comparison approval may launch into another directory. RV paths belong to this run.
    raw = Approval(
        context_sha256=context_sha,
        inputs=inputs.model_copy(update={"handoffs": {}, "rv_snapshot_pins": ()}),
        handoff_sha256={name: plan.sources[name].sha256 for name in inputs.handoffs},
    ).model_dump_json()
    encoded = raw.encode()
    digest = hashlib.sha256(encoded).hexdigest()
    _put(workspace / "comparison-approvals" / digest, encoded)
    return f"history:{digest}"


def _approved_handoffs(workspace: Path, approval: Approval) -> dict[str, bytes]:
    """Verify only the pinned run receipts. Read raw handoffs only for the immediate run."""
    inputs = approval.inputs
    if inputs.prior is None:
        return {}
    raw: dict[str, bytes] = {}
    for pin in inputs.runs or (inputs.prior,):
        folder = workspace / "runs" / pin.folder
        if (
            folder.name != pin.folder
            or pin.folder.startswith(".")
            or not folder.is_dir()
            or folder.is_symlink()
        ):
            raise ValueError("A reviewed earlier run is no longer available.")
        if pin.workflow_sha256:
            read_pinned(folder, "workflow.json", pin.workflow_sha256)
        completion = report_completion(folder)
        sha = completion.get("delivery_manifest_sha256")
        if pin.manifest_sha256 is not None and sha != pin.manifest_sha256:
            raise ValueError("A reviewed earlier delivery changed. Review the run again.")
        name = f"delivery-{sha}.json"
        manifest = json_object(read_pinned(folder, name, sha), name)
        if pin.folder == inputs.prior.folder:
            for module in pin.modules:
                name = f"{PRIOR_PREFIX}{module}.md"
                data = read_pinned(
                    folder, manifest["handoffs"][module]["path"], approval.handoff_sha256[name]
                )
                raw[name] = data
    return raw


def load_approved(workspace: Path, reference: str, context_sha: str) -> EarlierInputs:
    if reference == "none":
        return EarlierInputs(note=describe(None))
    match = APPROVED_SET.fullmatch(reference)
    if match is None:
        raise ValueError("Invalid reviewed comparison reference.")
    digest = match[1]
    try:
        raw = (workspace / "comparison-approvals" / digest).read_bytes()
    except OSError as exc:
        raise ValueError("The reviewed comparison is unavailable. Review the run again.") from exc
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("The reviewed comparison changed. Review the run again.")
    approved = Approval.model_validate_json(raw)
    if approved.context_sha256 != context_sha:
        raise ValueError("The reviewed comparison belongs to a different run context.")
    try:
        handoffs = _approved_handoffs(workspace, approved)
    except (OSError, KeyError, ValueError) as exc:
        raise ValueError(
            "A reviewed earlier delivery changed or is missing. Review the run again."
        ) from exc
    return approved.inputs.model_copy(update={"handoffs": handoffs})
