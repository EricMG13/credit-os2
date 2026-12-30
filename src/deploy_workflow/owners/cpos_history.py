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
from deploy_workflow.handoff_contract import (
    SIGNAL_AUTHORITY_NOTE,
    AdmittedSignalSet,
    LegacySignalOrigin,
    SignalAuthorityRevoked,
    SignalAuthorityVerifier,
    verify_admitted_signal,
)
from deploy_workflow.library_index import (
    Refused,
    completion_records,
    delivery_folder,
    json_object,
    read_inside,
    read_pinned,
    report_completion,
)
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


def _receipt_signal_authority(receipt: Mapping[str, Any], label: str) -> AdmittedSignalSet:
    files, handoffs = receipt.get("files"), receipt.get("handoffs")
    has_cp_news = (
        isinstance(files, Mapping) and ("CP-NEWS.md" in files or "news_pack_sealed.json" in files)
    ) or (isinstance(handoffs, Mapping) and "CP-NEWS" in handoffs)
    if "signal_authority" not in receipt and "signal_authority_schema" not in receipt:
        if has_cp_news:
            raise SignalAuthorityRevoked(f"signal_authority_missing: {label}")
        return AdmittedSignalSet()
    raw = receipt.get("signal_authority")
    if receipt.get("signal_authority_schema") != "signal_authority/1" or not isinstance(
        raw, Mapping
    ):
        raise SignalAuthorityRevoked(f"signal_authority_manifest_invalid: {label}")
    return AdmittedSignalSet.from_dict(raw)


def verify_legacy_attempt(
    folder: Path, mod_id: str, response: str, origin: LegacySignalOrigin
) -> None:
    """Verify the selected handoff against the approved pre-seal attempt."""
    attempt = f"requests/{mod_id}/{origin.fingerprint}/1"
    if mod_id == "CP-NEWS" or response != f"{attempt}.response.md":
        raise SignalAuthorityRevoked(f"signal_authority_legacy_origin_invalid: {mod_id}")
    try:
        read_pinned(folder, f"{attempt}.request.json", origin.request_sha256)
        read_pinned(folder, f"{attempt}.response.md", origin.response_sha256)
        review = json_object(
            read_pinned(folder, f"{attempt}.review.json", origin.review_sha256), mod_id
        )
    except (OSError, ValueError) as exc:
        raise SignalAuthorityRevoked(f"signal_authority_legacy_origin_invalid: {mod_id}") from exc
    if (
        review.get("issues") != []
        or review.get("response_sha256") != origin.response_sha256
        or "signal_authority_sha256" in review
        or (folder / f"{attempt}{SIGNAL_AUTHORITY_NOTE}").is_file()
    ):
        raise SignalAuthorityRevoked(f"signal_authority_legacy_origin_invalid: {mod_id}")


def _read_attempt_signal_bytes(folder: Path, rel_path: str, digest: str | None = None) -> bytes:
    try:
        return (
            read_inside(folder, rel_path)
            if digest is None
            else read_pinned(folder, rel_path, digest)
        )
    except (Refused, OSError) as exc:
        raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc


def _read_request_attempt_signal(
    folder: Path, mod_id: str, fp_dir: Path, attempt: str
) -> tuple[AdmittedSignalSet, bool]:
    """Read only the Signal evidence belonging to this numbered attempt."""
    rel_dir = fp_dir.relative_to(folder).as_posix()
    review_path = fp_dir / f"{attempt}.review.json"
    auth_path = fp_dir / f"{attempt}{SIGNAL_AUTHORITY_NOTE}"
    if review_path.is_symlink() or auth_path.is_symlink():
        raise SignalAuthorityRevoked("signal_authority_symlink")
    if review_path.exists():
        try:
            rev = json_object(read_inside(folder, f"{rel_dir}/{review_path.name}"), mod_id)
        except (Refused, OSError) as exc:
            raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc
        if "signal_authority_sha256" in rev:
            sig_sha = rev["signal_authority_sha256"]
            if not isinstance(sig_sha, str) or not auth_path.is_file():
                raise SignalAuthorityRevoked("signal_authority_missing")
            return AdmittedSignalSet.from_bytes(
                _read_attempt_signal_bytes(folder, f"{rel_dir}/{auth_path.name}", sig_sha)
            ), True
        if auth_path.exists():
            raise SignalAuthorityRevoked("signal_authority_spurious")
        return AdmittedSignalSet(), False
    if auth_path.exists():
        return AdmittedSignalSet.from_bytes(
            _read_attempt_signal_bytes(folder, f"{rel_dir}/{auth_path.name}")
        ), True
    return AdmittedSignalSet(), False


_ATTEMPT_EVIDENCE = re.compile(
    rf"([1-9][0-9]*)(?:\.review\.json|{re.escape(SIGNAL_AUTHORITY_NOTE)})"
)


def _read_fingerprint_signal(
    folder: Path, mod_id: str, fp_dir: Path
) -> tuple[AdmittedSignalSet, bool]:
    attempts = set()
    for path in fp_dir.iterdir():
        if match := _ATTEMPT_EVIDENCE.fullmatch(path.name):
            attempts.add(match[1])
        elif path.name.endswith(SIGNAL_AUTHORITY_NOTE):
            if path.is_symlink():
                raise SignalAuthorityRevoked("signal_authority_symlink")
            raise SignalAuthorityRevoked("signal_authority_spurious")

    admitted = AdmittedSignalSet()
    sealed = False
    for attempt in sorted(attempts):
        attempt_set, attempt_sealed = _read_request_attempt_signal(folder, mod_id, fp_dir, attempt)
        admitted = admitted.union(attempt_set)
        sealed = sealed or attempt_sealed
    return admitted, sealed


def requests_signal_authority(folder: Path) -> tuple[AdmittedSignalSet, bool]:
    """Scan ``requests/*/*/`` sidecars for Signal sealing and extract admitted sets."""
    if folder.is_symlink():
        raise SignalAuthorityRevoked("signal_authority_symlink")
    req_root = folder / "requests"
    if req_root.is_symlink():
        raise SignalAuthorityRevoked("signal_authority_symlink")
    if not req_root.exists():
        return AdmittedSignalSet(), False
    if not req_root.is_dir():
        raise SignalAuthorityRevoked("signal_authority_manifest_invalid")
    acc = AdmittedSignalSet()
    sealed = (req_root / "CP-NEWS").exists()
    for mod_dir in sorted(req_root.iterdir()):
        if mod_dir.is_symlink():
            raise SignalAuthorityRevoked("signal_authority_symlink")
        if not mod_dir.is_dir():
            continue
        for fp_dir in sorted(mod_dir.iterdir()):
            if fp_dir.is_symlink():
                raise SignalAuthorityRevoked("signal_authority_symlink")
            if not fp_dir.is_dir():
                continue
            item_set, item_sealed = _read_fingerprint_signal(folder, mod_dir.name, fp_dir)
            acc = acc.union(item_set)
            sealed = sealed or item_sealed
    return acc, sealed


def _matching_delivery_json(
    folder: Path, completion: Mapping[str, Any], require_sealed: bool
) -> bytes | None:
    deliv_id = completion.get("delivery_id")
    if isinstance(deliv_id, str):
        deliveries = folder / "deliveries"
        deliv_dir = deliveries / deliv_id
        deliv_file = deliv_dir / "delivery.json"
        if deliveries.is_symlink() or deliv_dir.is_symlink() or deliv_file.is_symlink():
            raise SignalAuthorityRevoked("signal_authority_symlink")
        if deliv_file.is_file():
            return read_inside(folder, f"deliveries/{deliv_id}/delivery.json")
        if require_sealed:
            raise SignalAuthorityRevoked("signal_authority_manifest_invalid: delivery missing")
        return None
    deliv_sha = completion.get("delivery_sha256")
    if isinstance(deliv_sha, str) and deliv_sha:
        try:
            deliv_rel, _ = delivery_folder(folder, deliv_sha, receipt_hash=True)
        except (Refused, OSError) as exc:
            raise SignalAuthorityRevoked(
                "signal_authority_manifest_invalid: delivery mismatch"
            ) from exc
        return read_inside(folder, f"{deliv_rel}/delivery.json")
    return None


def _handoff_attempt_authority(
    folder: Path, mod_id: str, entry: Mapping[str, Any], require_sealed: bool
) -> AdmittedSignalSet:
    resp_rel = entry.get("path")
    if not isinstance(resp_rel, str):
        raise SignalAuthorityRevoked(f"signal_authority_manifest_invalid: {mod_id}")
    resp_path = (folder / resp_rel).resolve()
    try:
        rel_dir = resp_path.parent.relative_to(folder.resolve()).as_posix()
    except ValueError as exc:
        raise SignalAuthorityRevoked(f"signal_authority_manifest_invalid: {mod_id}") from exc
    attempt = resp_path.name.removesuffix(".response.md")
    review_path, auth_path = (
        resp_path.with_name(f"{attempt}.review.json"),
        resp_path.with_name(f"{attempt}{SIGNAL_AUTHORITY_NOTE}"),
    )
    if review_path.is_symlink() or auth_path.is_symlink():
        raise SignalAuthorityRevoked("signal_authority_symlink")
    if review_path.exists():
        try:
            rev = json_object(read_inside(folder, f"{rel_dir}/{review_path.name}"), mod_id)
        except (Refused, OSError) as exc:
            raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc
        if "signal_authority_sha256" in rev:
            sig_sha = rev["signal_authority_sha256"]
            if not isinstance(sig_sha, str) or not auth_path.is_file():
                raise SignalAuthorityRevoked("signal_authority_missing")
            try:
                raw_auth = read_pinned(folder, f"{rel_dir}/{auth_path.name}", sig_sha)
            except (Refused, OSError) as exc:
                raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc
            return AdmittedSignalSet.from_bytes(raw_auth)
        if auth_path.exists():
            raise SignalAuthorityRevoked("signal_authority_spurious")
    elif auth_path.is_file():
        try:
            raw_auth = read_inside(folder, f"{rel_dir}/{auth_path.name}")
        except (Refused, OSError) as exc:
            raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc
        return AdmittedSignalSet.from_bytes(raw_auth)
    if mod_id == "CP-NEWS" or require_sealed:
        raise SignalAuthorityRevoked("signal_authority_missing")
    return AdmittedSignalSet()


def _legacy_manifest_origins(
    manifest: Mapping[str, Any], modules: set[str]
) -> dict[str, LegacySignalOrigin]:
    raw = manifest.get("legacy_signal_origins", {})
    if not isinstance(raw, Mapping) or not raw.keys() <= modules:
        raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid")
    try:
        return {module: LegacySignalOrigin.model_validate(value) for module, value in raw.items()}
    except ValueError as exc:
        raise SignalAuthorityRevoked("signal_authority_legacy_origin_invalid") from exc


def _selected_handoff_authority(
    folder: Path, manifest: Mapping[str, Any], require_sealed: bool, completion: Mapping[str, Any]
) -> AdmittedSignalSet:
    """Verify each selected handoff against either its seal or its approved legacy attempt."""
    handoffs = manifest.get("handoffs")
    if not isinstance(handoffs, Mapping):
        return AdmittedSignalSet()
    modules = _snapshot_modules(manifest, completion, handoffs)
    origins = _legacy_manifest_origins(manifest, handoffs.keys() | modules.keys())
    for module in origins.keys() - handoffs.keys():
        response = modules[module]
        if not isinstance(response, str):
            raise SignalAuthorityRevoked(f"signal_authority_legacy_origin_invalid: {module}")
        verify_legacy_attempt(folder, module, response, origins[module])
    admitted = AdmittedSignalSet()
    for module, entry in handoffs.items():
        if not isinstance(module, str) or not isinstance(entry, Mapping):
            continue
        if origin := origins.get(module):
            response = entry.get("path")
            if not isinstance(response, str) or entry.get("sha256") != origin.response_sha256:
                raise SignalAuthorityRevoked(f"signal_authority_legacy_origin_invalid: {module}")
            verify_legacy_attempt(folder, module, response, origin)
        else:
            admitted = admitted.union(
                _handoff_attempt_authority(folder, module, entry, require_sealed)
            )
    return admitted


def _snapshot_modules(
    manifest: Mapping[str, Any], completion: Mapping[str, Any], handoffs: Mapping[str, Any]
) -> Mapping[str, Any]:
    modules = completion.get("modules")
    if (
        manifest.get("layout") is not None
        or completion.get("kind") != "cpos-handoff-snapshot/1"
        or not isinstance(modules, Mapping)
    ):
        return {}
    return modules if handoffs.keys() <= modules.keys() else {}


def _read_completion_and_manifest(
    folder: Path, manifest_sha: str | None
) -> tuple[dict[str, Any], dict[str, Any], str]:
    if manifest_sha is None:
        completion: dict[str, Any] = report_completion(folder)
    else:
        completion = next(
            (
                rec
                for _, rec in completion_records(folder)
                if rec.get("delivery_manifest_sha256") == manifest_sha
            ),
            {},
        )
    sha = manifest_sha or completion.get("delivery_manifest_sha256")
    if not isinstance(sha, str) or not sha:
        raise SignalAuthorityRevoked("signal_authority_missing: delivery manifest")
    man_name = f"delivery-{sha}.json"
    manifest = json_object(read_pinned(folder, man_name, sha), man_name)
    return completion, manifest, man_name


def run_signal_authority(folder: Path, manifest_sha: str | None = None) -> AdmittedSignalSet:
    """Read-only extraction and integrity check of a historical run's sealed Signal authority."""
    if folder.is_symlink() or not folder.is_dir():
        raise SignalAuthorityRevoked("signal_authority_missing: historical folder")
    try:
        completion, manifest, man_name = _read_completion_and_manifest(folder, manifest_sha)
        deliv_set = _receipt_signal_authority(manifest, man_name)
        sealed = "signal_authority" in manifest or "signal_authority_schema" in manifest
        _, req_sealed = requests_signal_authority(folder)
        require_sealed = sealed or req_sealed
        if require_sealed and not sealed:
            raise SignalAuthorityRevoked("signal_authority_missing: delivery manifest unsealed")
        mod_acc = _selected_handoff_authority(folder, manifest, require_sealed, completion)
        if (inner_raw := _matching_delivery_json(folder, completion, require_sealed)) is not None:
            inner_set = _receipt_signal_authority(
                json_object(inner_raw, "delivery.json"), "delivery.json"
            )
            if require_sealed and inner_set != deliv_set:
                raise SignalAuthorityRevoked("signal_authority_manifest_invalid: delivery mismatch")
            deliv_set = deliv_set.union(inner_set)
    except (Refused, OSError) as exc:
        raise SignalAuthorityRevoked("signal_authority_manifest_invalid") from exc
    if require_sealed and not set(mod_acc.items).issubset(set(deliv_set.items)):
        raise SignalAuthorityRevoked("signal_authority_manifest_invalid: omitted module item")
    return deliv_set.union(mod_acc)


def historical_signal_authority(
    base: Path, prior: PriorRun | None, runs: Sequence[HistoryPin]
) -> AdmittedSignalSet:
    """Read-only union of Signal authority across historical runs in a workspace or runs dir."""
    if base.is_symlink() or not base.is_dir():
        raise SignalAuthorityRevoked(
            "signal_authority_symlink"
            if base.is_symlink()
            else "signal_authority_missing: historical folder"
        )
    sub = base / "runs"
    if base.name != "runs" and sub.is_symlink():
        raise SignalAuthorityRevoked("signal_authority_symlink")
    runs_dir = sub if base.name != "runs" and sub.is_dir() else base
    seen: set[str] = set()
    acc = AdmittedSignalSet()
    for pin in (*runs, *(() if prior is None else (prior,))):
        if pin.folder in seen:
            continue
        seen.add(pin.folder)
        folder = runs_dir / pin.folder
        if folder.name != pin.folder or pin.folder.startswith("."):
            raise SignalAuthorityRevoked("signal_authority_missing: invalid prior folder")
        acc = acc.union(run_signal_authority(folder, pin.manifest_sha256))
    return acc


def comparison_builder(
    prior: PriorRun | None,
    run: Run,
    selection: str | None,
    frozen_history: tuple[Sequence[HistoryPin], int],
    direction_comparison: bool = False,
) -> Callable[[Mapping[str, bytes], Mapping[str, bytes]], bytes]:
    """The same pack specification for reservation, dispatch and resume fingerprinting."""
    if prior is None:
        raise ValueError("cpos_prior: CP-8 needs the pinned earlier run")
    pins, overflow_count = frozen_history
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
        direction_comparison=direction_comparison,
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
        except (ValueError, OSError) as exc:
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


def _approved_handoffs(
    workspace: Path,
    approval: Approval,
    *,
    signal_authority_verifier: SignalAuthorityVerifier | None = None,
) -> dict[str, bytes]:
    """Verify only the pinned run receipts. Read raw handoffs only for the immediate run."""
    inputs = approval.inputs
    if inputs.prior is None:
        return {}
    raw: dict[str, bytes] = {}
    admitted = AdmittedSignalSet()
    if workspace.is_symlink() or (workspace / "runs").is_symlink():
        raise SignalAuthorityRevoked("signal_authority_symlink")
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
        admitted = admitted.union(run_signal_authority(folder, sha))
        if pin.folder == inputs.prior.folder:
            for module in pin.modules:
                name = f"{PRIOR_PREFIX}{module}.md"
                data = read_pinned(
                    folder, manifest["handoffs"][module]["path"], approval.handoff_sha256[name]
                )
                raw[name] = data
    if signal_authority_verifier is not None:
        verify_admitted_signal(admitted, signal_authority_verifier)
    return raw


def load_approved(
    workspace: Path,
    reference: str,
    context_sha: str,
    *,
    signal_authority_verifier: SignalAuthorityVerifier | None = None,
) -> EarlierInputs:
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
        handoffs = _approved_handoffs(
            workspace, approved, signal_authority_verifier=signal_authority_verifier
        )
    except SignalAuthorityRevoked:
        raise
    except (OSError, KeyError, ValueError) as exc:
        raise ValueError(
            "A reviewed earlier delivery changed or is missing. Review the run again."
        ) from exc
    return approved.inputs.model_copy(update={"handoffs": handoffs})
