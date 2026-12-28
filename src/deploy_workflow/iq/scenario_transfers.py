"""Live scenario admission and recoverable transfers to the Snapshot store."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any
from uuid import uuid4

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from deploy_vii.live.schema import exact_json, payload_document
from deploy_workflow import credit_snapshot_html, library_index
from deploy_workflow.accounts import entitlements, store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.storage_core.publications import DelivRevisionDto

# Load checkpoint dependencies on demand because the checkpoint module re-exports this API.
if TYPE_CHECKING:
    from deploy_workflow.iq.scenario_checkpoints import (
        LiquiditySchedule,
        ScenarioStores,
        TransferRequest,
    )

INPUT_FILE = "dated_liquidity_inputs.json"
_LOG = logging.getLogger(__name__)
FOLDER = re.compile(r"[\w. -]+")
_SHA = r"^[0-9a-f]{64}$"
_MAX_VERSION = 2**63 - 2
_Text = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]
_Operation = Annotated[_Text, Field(max_length=128)]
_Edition = Annotated[int, Field(strict=True, ge=1, le=_MAX_VERSION)]
_Digest = Annotated[str, StringConstraints(strict=True, pattern=_SHA)]
_TRANSFER_BY_OPERATION = (
    "SELECT * FROM scenario_transfers WHERE checkpoint_id = ? AND operation_id = ?"
)


class ScenarioError(Exception):
    def __init__(self, status: int, code: str, **details: object) -> None:
        super().__init__(code)
        self.status = status
        self.payload = {"error": code, **details}


class _Document(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _BaselineRef(_Document):
    run_folder: _Text = Field(validation_alias=AliasChoices("run_folder", "runFolder"))
    edition: _Edition
    run_digest: _Digest = Field(validation_alias=AliasChoices("run_digest", "runDigest"))

    def wire(self) -> dict[str, object]:
        return {"runFolder": self.run_folder, "edition": self.edition, "runDigest": self.run_digest}


@dataclass(frozen=True)
class LiveBaseline:
    ref: _BaselineRef
    issuer_id: str
    schedule: LiquiditySchedule | None
    manifest_digest: str


def _schedule(run_dir: Path, verified: Mapping[str, Any]) -> LiquiditySchedule | None:
    from deploy_workflow.iq.scenario_checkpoints import LiquiditySchedule

    files = verified["files"]
    if INPUT_FILE not in files:
        return None
    relative = f"{verified['folder']}/{INPUT_FILE}"
    raw = library_index.read_pinned(run_dir, relative, files[INPUT_FILE])
    document = payload_document(raw.decode("utf-8"), exact=True)
    if document is None:
        raise library_index.Refused("the dated liquidity input is not a JSON object")
    return LiquiditySchedule.model_validate(document)


def resolve_live_baseline(layout: Layout, run_folder: str) -> LiveBaseline:
    """Read the admitted delivery seal and its receipt-listed schedule."""
    if run_folder in {".", ".."} or FOLDER.fullmatch(run_folder) is None:
        raise ScenarioError(404, "not_found")
    run_dir = layout.runs / run_folder
    if run_dir.is_symlink() or not run_dir.is_dir():
        raise ScenarioError(404, "not_found")
    try:
        completion = library_index.report_completion(run_dir)
        verified = library_index.verified_delivery(run_dir, completion)
        run = verified["manifest"].get("run")
        if not isinstance(run, dict):
            raise library_index.Refused("the delivery does not name its run")
        identity = library_index.run_identity(run)
        if verified["delivery_sha256"] is None:
            raise library_index.Refused("the delivery does not seal this run")
        library_index.same_identity(verified["view"].get("run"), identity, "the delivered report")
        _, _, workflow_run = library_index.workflow_run(run_dir)
        library_index.same_identity(workflow_run, identity, "workflow.json")
        edition = run.get("edition")
        ref = _BaselineRef(
            run_folder=run_folder,
            edition=edition if type(edition) is int and edition > 0 else 1,
            run_digest=completion["delivery_sha256"],
        )
        schedule = _schedule(run_dir, verified)
        return LiveBaseline(ref, identity["issuer_id"], schedule, verified["manifest_sha256"])
    except (library_index.Refused, OSError, UnicodeDecodeError, ValidationError) as error:
        raise ScenarioError(409, "baseline_unavailable") from error


def _json(value: object) -> str:
    return json.dumps(value, allow_nan=False, separators=(",", ":"), sort_keys=True)


def _stamp() -> str:
    return datetime.now(UTC).isoformat()


def _baseline_of(row: sqlite3.Row) -> _BaselineRef:
    return _BaselineRef(
        run_folder=row["baseline_run_folder"],
        edition=row["baseline_edition"],
        run_digest=row["baseline_digest"],
    )


def _for_run(revision: DelivRevisionDto, folder: str, issuer: str) -> bool:
    return revision.run_folder == folder and revision.issuer_id == issuer


def writable_snapshot(stores: ScenarioStores, baseline: LiveBaseline) -> dict[str, object] | None:
    if not stores.writable or stores.host_db is None:
        return None
    try:
        return _writable_head(stores, baseline)
    except sqlite3.DatabaseError as error:
        _log_host_read_failure(error)
        return None


def _writable_head(stores: ScenarioStores, baseline: LiveBaseline) -> dict[str, object] | None:
    row = stores.host.execute(
        """SELECT * FROM deliv_revisions WHERE issuer_id = ? AND run_folder = ?
           ORDER BY version DESC LIMIT 1""",
        (baseline.issuer_id, baseline.ref.run_folder),
    ).fetchone()
    if row is None:
        return None
    revision = DelivRevisionDto(*row)
    if revision.state != "draft" or not entitlements.can_write_private(
        stores.host, revision, stores.actor
    ):
        return None
    return {"id": revision.id, "version": revision.version, "runDigest": revision.run_digest}


def _destination(stores: ScenarioStores, row: sqlite3.Row, revision_id: str) -> DelivRevisionDto:
    revision = entitlements.get_revision(stores.host, revision_id)
    if (
        revision is None
        or revision.state == "withdrawn"
        or not _for_run(revision, row["baseline_run_folder"], row["issuer_id"])
    ):
        raise ScenarioError(404, "not_found")
    if not entitlements.can_write_private(stores.host, revision, stores.actor):
        raise ScenarioError(403, "forbidden")
    return revision


def _begin_transfer(
    stores: ScenarioStores, checkpoint: sqlite3.Row, request: TransferRequest
) -> sqlite3.Row:
    operation = (checkpoint["id"], request.operation_id)
    with stores.iq.read() as db:
        row: sqlite3.Row | None = db.execute(_TRANSFER_BY_OPERATION, operation).fetchone()
    if row is None:
        _destination(stores, checkpoint, request.source_snapshot_revision_id)
        row = _insert_transfer(stores, request, operation)
    if (
        row["actor_id"] != stores.actor
        or row["source_snapshot_revision_id"] != request.source_snapshot_revision_id
        or row["expected_snapshot_version"] != request.expected_snapshot_version
    ):
        raise ScenarioError(409, "operation_conflict")
    return row


def _insert_transfer(
    stores: ScenarioStores, request: TransferRequest, operation: tuple[str, str]
) -> sqlite3.Row:
    now = _stamp()
    with stores.iq.write() as db:
        db.execute(
            """INSERT INTO scenario_transfers
               (id, checkpoint_id, actor_id, operation_id, source_snapshot_revision_id,
                expected_snapshot_version, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 'checkpoint_only', ?, ?)
               ON CONFLICT(checkpoint_id, operation_id) DO NOTHING""",
            (
                uuid4().hex,
                operation[0],
                stores.actor,
                operation[1],
                request.source_snapshot_revision_id,
                request.expected_snapshot_version,
                now,
                now,
            ),
        )
        row: sqlite3.Row | None = db.execute(_TRANSFER_BY_OPERATION, operation).fetchone()
    if row is None:
        raise RuntimeError("The scenario transfer could not be read back.")
    return row


def _readable_revision(
    stores: ScenarioStores, checkpoint: sqlite3.Row, revision_id: str
) -> DelivRevisionDto | None:
    revision = entitlements.get_revision(stores.host, revision_id)
    if revision is None or revision.state == "withdrawn":
        return None
    if not _for_run(
        revision, checkpoint["baseline_run_folder"], checkpoint["issuer_id"]
    ) or not entitlements.can_read_private(stores.host, revision, stores.actor):
        return None
    return revision


def _stored_marker(revision: DelivRevisionDto) -> dict[str, Any] | None:
    state = json.loads(revision.analyst_state_json)
    marker = state.get("scenarioTransfer") if isinstance(state, dict) else None
    if not isinstance(marker, dict):
        return None
    baseline = marker.get("baseline")
    if not isinstance(baseline, dict) or baseline.get("runDigest") != revision.run_digest:
        return None
    return marker


def _matches_transfer(
    revision: DelivRevisionDto, checkpoint: sqlite3.Row, transfer: sqlite3.Row
) -> bool:
    marker = _stored_marker(revision)
    if (
        marker is None
        or revision.supersedes_id != transfer["source_snapshot_revision_id"]
        or revision.version != transfer["expected_snapshot_version"] + 1
    ):
        return False
    recorded = transfer["receipt_json"]
    if recorded is not None and marker == json.loads(recorded):
        return True
    # The transfer row ID is allocated before the host transaction and first exposed by its receipt.
    return bool(
        transfer["status"] == "checkpoint_only"
        and marker.get("transferId") == transfer["id"]
        and marker.get("operationId") == transfer["operation_id"]
        and marker.get("checkpointId") == checkpoint["id"]
        and marker.get("checkpointRevision") == checkpoint["revision"]
        and marker.get("assumptions") == json.loads(checkpoint["assumptions_json"])
    )


def _transfer_payload(
    row: sqlite3.Row, status: str, revision: DelivRevisionDto | None = None
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "operationId": row["operation_id"],
        "checkpointId": row["checkpoint_id"],
        "status": status,
    }
    if status in {"checkpoint_only", "transferred"}:
        payload.update(
            sourceSnapshotRevisionId=row["source_snapshot_revision_id"],
            expectedSnapshotVersion=row["expected_snapshot_version"],
        )
    if revision is not None:
        payload.update(
            committedSnapshotRevisionId=revision.id,
            committedSnapshotVersion=revision.version,
            receipt=_stored_marker(revision),
        )
    return payload


def _record_confirmation(
    stores: ScenarioStores, transfer: sqlite3.Row, verified: DelivRevisionDto
) -> dict[str, Any]:
    receipt = _json(_stored_marker(verified))
    with stores.iq.write() as db:
        db.execute(
            """UPDATE scenario_transfers
               SET status = 'transferred', committed_snapshot_revision_id = ?,
                   committed_snapshot_version = ?, receipt_json = ?, updated_at = ?
               WHERE id = ? AND status = 'checkpoint_only'""",
            (verified.id, verified.version, receipt, _stamp(), transfer["id"]),
        )
    return _transfer_payload(transfer, "transferred", verified)


def _log_host_read_failure(error: sqlite3.DatabaseError) -> None:
    if isinstance(error, sqlite3.ProgrammingError):
        raise error
    _LOG.warning("Snapshot store unavailable during scenario read (%s)", type(error).__name__)


def _successor_id(
    stores: ScenarioStores, checkpoint: sqlite3.Row, transfer: sqlite3.Row
) -> str | None:
    # Recover the exact successor even if another edit has advanced the head.
    row = stores.host.execute(
        """SELECT id FROM deliv_revisions
           WHERE issuer_id = ? AND run_folder = ? AND version = ?""",
        (
            checkpoint["issuer_id"],
            checkpoint["baseline_run_folder"],
            transfer["expected_snapshot_version"] + 1,
        ),
    ).fetchone()
    return None if row is None else str(row[0])


def _inspect_transfer(
    stores: ScenarioStores, checkpoint: sqlite3.Row, transfer: sqlite3.Row
) -> tuple[str, DelivRevisionDto | None]:
    recorded = transfer["status"] == "transferred"
    inaccessible = "unavailable" if recorded else "unconfirmed"
    if stores.host_db is None:
        return inaccessible, None
    try:
        if recorded:
            revision_id = transfer["committed_snapshot_revision_id"]
        else:
            source = _readable_revision(stores, checkpoint, transfer["source_snapshot_revision_id"])
            if source is None:
                return inaccessible, None
            revision_id = _successor_id(stores, checkpoint, transfer)
            if revision_id is None:
                return "checkpoint_only", None
        revision = _readable_revision(stores, checkpoint, revision_id)
    except sqlite3.DatabaseError as error:
        _log_host_read_failure(error)
        return inaccessible, None
    if revision is not None and _matches_transfer(revision, checkpoint, transfer):
        return "transferred", revision
    return (inaccessible if recorded or revision is None else "checkpoint_only"), None


def reconcile_pending_transfers(
    stores: ScenarioStores, checkpoint: sqlite3.Row, *, operation_id: str | None = None
) -> list[dict[str, Any]]:
    """Confirm transfers already committed to the Snapshot store before reporting their state."""
    with stores.iq.read() as db:
        transfers = db.execute(
            """SELECT * FROM scenario_transfers WHERE checkpoint_id = ? AND actor_id = ?
               AND (? IS NULL OR operation_id = ?) ORDER BY created_at, id""",
            (checkpoint["id"], stores.actor, operation_id, operation_id),
        ).fetchall()
    result = []
    for transfer in transfers:
        status, revision = _inspect_transfer(stores, checkpoint, transfer)
        if revision is not None and transfer["status"] != "transferred":
            result.append(_record_confirmation(stores, transfer, revision))
        else:
            result.append(_transfer_payload(transfer, status, revision))
    return result


def _transfer_marker(
    checkpoint: sqlite3.Row,
    live: LiveBaseline,
    source: DelivRevisionDto,
    request: TransferRequest,
    transfer_id: str,
) -> dict[str, Any]:
    previous = _baseline_of(checkpoint)
    comparison = {
        "datedLiquidity": json.loads(checkpoint["dated_liquidity_json"]),
        "outputs": json.loads(checkpoint["outputs_json"]),
        "blocked": None,
    }
    if live.ref != previous:
        comparison = _rebase(checkpoint, live, comparison["outputs"])
    _require_acceptance(previous, live.ref, source, request, comparison)
    dated = comparison["datedLiquidity"]
    minimum = None if dated is None else dated["datedMinimum"]
    marker = {
        "transferId": transfer_id,
        "operationId": request.operation_id,
        "checkpointId": checkpoint["id"],
        "checkpointRevision": checkpoint["revision"],
        "assumptions": json.loads(checkpoint["assumptions_json"]),
        "baseline": live.ref.wire(),
        "taxWcMode": checkpoint["tax_wc_mode"],
        "datedMinimum": _receipt_minimum(minimum),
        "datedLiquidity": dated,
        "outputs": comparison["outputs"],
    }
    if comparison.get("annualComparisonUnavailable"):
        marker["annualComparisonUnavailable"] = True
    return marker


def _require_acceptance(
    previous: _BaselineRef,
    current: _BaselineRef,
    source: DelivRevisionDto,
    request: TransferRequest,
    comparison: dict[str, Any],
) -> None:
    supplied = {"accepted_rebase_edition", "accepted_rebase_digest"} & request.model_fields_set
    must_accept = bool(supplied) or previous != current or source.run_digest != current.run_digest
    accepted = (request.accepted_rebase_edition, request.accepted_rebase_digest)
    if comparison["blocked"] or (must_accept and accepted != (current.edition, current.run_digest)):
        raise ScenarioError(
            409,
            "baseline_changed",
            checkpointBaseline=previous.wire(),
            currentBaseline=current.wire(),
            rebasedComparison=comparison,
        )


def _rebase(
    checkpoint: sqlite3.Row, live: LiveBaseline, prior_outputs: dict[str, Any]
) -> dict[str, Any]:
    from deploy_workflow.iq.scenario_checkpoints import (
        _Assumptions,
        _checkpoint_outputs,
        _comparison,
    )

    assumptions = _Assumptions.model_validate_json(checkpoint["assumptions_json"])
    blocked = None
    try:
        dated, rows = _comparison(live, assumptions)
    except ScenarioError as error:
        dated, rows = None, []
        blocked = str(
            error.payload.get("message", "The admitted dated liquidity inputs are missing.")
        )
    mode = checkpoint["tax_wc_mode"]
    tax = {"tax_wc": None} if mode == "combined" else {"cash_tax": None, "working_capital": None}
    # The admitted schedule carries dated inputs only. Old annual values belong to the checkpoint.
    if any(delta.amount for delta in assumptions.driver_deltas):
        blocked = "Annual scenario outputs cannot be recalculated against the new baseline."
    comparison: dict[str, Any] = {
        "datedLiquidity": dated,
        "outputs": _checkpoint_outputs(mode, tax) | {"datedCashComparison": rows},
        "blocked": blocked,
    }
    if assumptions.driver_deltas or any(
        prior_outputs.get(key) is not None for key in (*tax, "annualComparison")
    ):
        comparison["annualComparisonUnavailable"] = True
    return comparison


def _receipt_minimum(minimum: dict[str, Any] | None) -> dict[str, Any] | None:
    if minimum is None:
        return None
    return {
        **minimum,
        "availableLiquidity": minimum["projectedAvailableLiquidity"],
    }


def _save_snapshot(
    stores: ScenarioStores, checkpoint: sqlite3.Row, request: TransferRequest, transfer: sqlite3.Row
) -> tuple[DelivRevisionDto, dict[str, Any]]:
    with store.write_transaction(stores.host):
        source = _destination(stores, checkpoint, request.source_snapshot_revision_id)
        folder = checkpoint["baseline_run_folder"]
        live = resolve_live_baseline(stores.layout, folder)
        stores.check_run(folder, live.issuer_id)
        if not _for_run(source, folder, live.issuer_id):
            raise ScenarioError(404, "not_found")
        marker = _transfer_marker(checkpoint, live, source, request, transfer["id"])
        state = payload_document(source.analyst_state_json, exact=True)
        if state is None:
            raise ScenarioError(409, "invalid_analyst_state")
        state["scenarioTransfer"] = marker
        state_json = exact_json(state).translate(credit_snapshot_html._SCRIPT_ESCAPES)
        saved = entitlements.save_draft(
            stores.host,
            source,
            base_version=request.expected_snapshot_version,
            analyst_state_json=state_json,
            run_digest=live.ref.run_digest,
        )
        _require_live_seal(stores.layout, live)
        return saved, marker


def _require_live_seal(layout: Layout, baseline: LiveBaseline) -> None:
    try:
        completion = library_index.report_completion(layout.runs / baseline.ref.run_folder)
    except (library_index.Refused, OSError) as error:
        raise ScenarioError(409, "baseline_unavailable") from error
    if (
        completion.get("delivery_sha256") != baseline.ref.run_digest
        or completion.get("delivery_manifest_sha256") != baseline.manifest_digest
    ):
        # Roll back the inserted Snapshot revision. A retry recalculates on the new admission.
        raise ScenarioError(409, "baseline_moved_during_transfer")


def transfer_checkpoint(
    stores: ScenarioStores, checkpoint_id: str, request: TransferRequest
) -> dict[str, Any]:
    from deploy_workflow.iq.scenario_checkpoints import _owned_checkpoint

    if not stores.writable:
        raise ScenarioError(405, "read-only retained preview")
    checkpoint = _owned_checkpoint(stores, checkpoint_id)
    transfer = _begin_transfer(stores, checkpoint, request)
    operation_id = request.operation_id
    (recovered,) = reconcile_pending_transfers(stores, checkpoint, operation_id=operation_id)
    if recovered["status"] != "checkpoint_only":
        return recovered
    try:
        saved, marker = _save_snapshot(stores, checkpoint, request, transfer)
    except (entitlements.VersionConflict, ScenarioError) as error:
        # A simultaneous retry can commit after our first read, before we acquire the host lock.
        (recovered,) = reconcile_pending_transfers(stores, checkpoint, operation_id=operation_id)
        if recovered["status"] != "checkpoint_only":
            return recovered
        if isinstance(error, ScenarioError):
            raise
        raise ScenarioError(409, "version_conflict", manualReconciliationRequired=True) from error
    if saved.id is None:
        raise RuntimeError("The saved Snapshot has no revision ID.")
    verified = _readable_revision(stores, checkpoint, saved.id)
    if verified is None:
        return _transfer_payload(transfer, "unconfirmed")
    if _stored_marker(verified) != marker or not _matches_transfer(verified, checkpoint, transfer):
        raise RuntimeError("The saved scenario could not be verified in the Snapshot store.")
    return _record_confirmation(stores, transfer, verified)
