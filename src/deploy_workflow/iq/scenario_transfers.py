"""Live scenario admission and recoverable transfers to the Snapshot store."""

from __future__ import annotations

import json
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
        _Assumptions,
    )

INPUT_FILE = "dated_liquidity_inputs.json"
FOLDER = re.compile(r"[\w. -]+")
_SHA = r"^[0-9a-f]{64}$"
_MAX_VERSION = 2**63 - 2
_Text = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]
_Operation = Annotated[_Text, Field(max_length=128)]
_Edition = Annotated[int, Field(strict=True, ge=1, le=_MAX_VERSION)]
_Digest = Annotated[str, StringConstraints(strict=True, pattern=_SHA)]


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
    if not stores.writable:
        return None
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
    if revision is None or not _for_run(revision, row["baseline_run_folder"], row["issuer_id"]):
        raise ScenarioError(404, "not_found")
    if not entitlements.can_write_private(stores.host, revision, stores.actor):
        raise ScenarioError(403, "forbidden")
    return revision


def _begin_transfer(
    stores: ScenarioStores, checkpoint: sqlite3.Row, request: TransferRequest
) -> sqlite3.Row:
    operation = (checkpoint["id"], request.operation_id)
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
                checkpoint["id"],
                stores.actor,
                request.operation_id,
                request.source_snapshot_revision_id,
                request.expected_snapshot_version,
                now,
                now,
            ),
        )
        row: sqlite3.Row | None = db.execute(
            "SELECT * FROM scenario_transfers WHERE checkpoint_id = ? AND operation_id = ?",
            operation,
        ).fetchone()
    if row is None:
        raise RuntimeError("The scenario transfer could not be read back.")
    if (
        row["actor_id"] != stores.actor
        or row["source_snapshot_revision_id"] != request.source_snapshot_revision_id
        or row["expected_snapshot_version"] != request.expected_snapshot_version
    ):
        raise ScenarioError(409, "operation_conflict")
    return row


def _readable_destination(
    stores: ScenarioStores, transfer: sqlite3.Row, revision_id: str
) -> DelivRevisionDto | None:
    revision = entitlements.get_revision(stores.host, revision_id)
    if revision is None or revision.state == "withdrawn":
        return None
    if (
        revision.supersedes_id != transfer["source_snapshot_revision_id"]
        or revision.version != transfer["expected_snapshot_version"] + 1
        or not entitlements.can_read_private(stores.host, revision, stores.actor)
    ):
        return None
    return revision


def _confirmed_revision(
    stores: ScenarioStores, checkpoint: sqlite3.Row, transfer: sqlite3.Row
) -> DelivRevisionDto | None:
    if transfer["receipt_json"] is None:
        return None
    # A committed operation is the exact successor of the source. It remains recoverable
    # if a different edit advanced the head before this request could record confirmation.
    row = stores.host.execute(
        """SELECT id FROM deliv_revisions
           WHERE issuer_id = ? AND run_folder = ? AND version = ?""",
        (
            checkpoint["issuer_id"],
            checkpoint["baseline_run_folder"],
            transfer["expected_snapshot_version"] + 1,
        ),
    ).fetchone()
    if row is None:
        return None
    revision = _readable_destination(stores, transfer, row[0])
    marker = json.loads(transfer["receipt_json"])
    return revision if revision is not None and _matches_marker(revision, marker) else None


def _matches_marker(revision: DelivRevisionDto, marker: dict[str, Any]) -> bool:
    state = json.loads(revision.analyst_state_json)
    return (
        isinstance(state, dict)
        and marker == state.get("scenarioTransfer")
        and revision.run_digest == marker["baseline"]["runDigest"]
    )


def _transfer_payload(row: sqlite3.Row, revision: DelivRevisionDto | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "operationId": row["operation_id"],
        "checkpointId": row["checkpoint_id"],
        "sourceSnapshotRevisionId": row["source_snapshot_revision_id"],
        "expectedSnapshotVersion": row["expected_snapshot_version"],
        "status": "checkpoint_only",
    }
    if revision is not None:
        payload.update(
            status="transferred",
            committedSnapshotRevisionId=revision.id,
            committedSnapshotVersion=revision.version,
            receipt=json.loads(revision.analyst_state_json)["scenarioTransfer"],
        )
    return payload


def _record_confirmation(
    stores: ScenarioStores, transfer: sqlite3.Row, verified: DelivRevisionDto
) -> dict[str, Any]:
    with stores.iq.write() as db:
        db.execute(
            """UPDATE scenario_transfers
               SET status = 'transferred', committed_snapshot_revision_id = ?,
                   committed_snapshot_version = ?, updated_at = ?
               WHERE id = ? AND status = 'checkpoint_only'""",
            (verified.id, verified.version, _stamp(), transfer["id"]),
        )
    return _transfer_payload(transfer, verified)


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
    if stores.host_db is None and transfers:
        raise ScenarioError(503, "snapshot_store_unavailable")
    for transfer in transfers:
        if transfer["status"] == "transferred":
            revision = _readable_destination(
                stores, transfer, transfer["committed_snapshot_revision_id"]
            )
            if revision is not None:
                result.append(_transfer_payload(transfer, revision))
        elif (revision := _confirmed_revision(stores, checkpoint, transfer)) is not None:
            result.append(_record_confirmation(stores, transfer, revision))
        else:
            result.append(_transfer_payload(transfer))
    return result


def _transfer_marker(
    checkpoint: sqlite3.Row, live: LiveBaseline, request: TransferRequest
) -> dict[str, Any]:
    from deploy_workflow.iq.scenario_checkpoints import _Assumptions

    previous = _baseline_of(checkpoint)
    assumptions = json.loads(checkpoint["assumptions_json"])
    dated = json.loads(checkpoint["dated_liquidity_json"])
    outputs = json.loads(checkpoint["outputs_json"])
    if live.ref != previous:
        edits = _Assumptions.model_validate(assumptions)
        dated, outputs = _rebase(checkpoint, live, request, edits)
    minimum = None if dated is None else dated["datedMinimum"]
    return {
        "operationId": request.operation_id,
        "checkpointId": checkpoint["id"],
        "checkpointRevision": checkpoint["revision"],
        "assumptions": assumptions,
        "baseline": live.ref.wire(),
        "taxWcMode": checkpoint["tax_wc_mode"],
        "datedMinimum": _receipt_minimum(minimum),
        "datedLiquidity": dated,
        "outputs": outputs,
    }


def _rebase(
    checkpoint: sqlite3.Row,
    live: LiveBaseline,
    request: TransferRequest,
    assumptions: _Assumptions,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    from deploy_workflow.iq.scenario_checkpoints import _checkpoint_outputs, _comparison

    blocked: str | None
    try:
        dated, rows = _comparison(live, assumptions)
    except ScenarioError as error:
        dated, rows = None, []
        blocked = str(error)
    else:
        blocked = None
    mode = checkpoint["tax_wc_mode"]
    tax = {"tax_wc": None} if mode == "combined" else {"cash_tax": None, "working_capital": None}
    outputs = _checkpoint_outputs(mode, tax) | {
        "datedCashComparison": rows,
        "annualComparisonUnavailable": "The admitted dated schedule supplies no annual inputs.",
    }
    accepted = (request.accepted_rebase_edition, request.accepted_rebase_digest)
    if blocked or accepted != (live.ref.edition, live.ref.run_digest):
        raise ScenarioError(
            409,
            "baseline_changed",
            checkpointBaseline=_baseline_of(checkpoint).wire(),
            currentBaseline=live.ref.wire(),
            rebasedComparison={"datedLiquidity": dated, "outputs": outputs, "blocked": blocked},
        )
    return dated, outputs


def _receipt_minimum(minimum: dict[str, Any] | None) -> dict[str, Any] | None:
    if minimum is None:
        return None
    return {
        **minimum,
        "availableLiquidity": minimum["projectedAvailableLiquidity"],
    }


def _lock_transfer(
    stores: ScenarioStores, checkpoint: sqlite3.Row, request: TransferRequest, transfer: sqlite3.Row
) -> DelivRevisionDto:
    with store.write_transaction(stores.host):
        source = _destination(stores, checkpoint, request.source_snapshot_revision_id)
        with stores.iq.read() as db:
            transfer = db.execute(
                "SELECT * FROM scenario_transfers WHERE id = ?", (transfer["id"],)
            ).fetchone()
        # The prior request may have finished after our first reconciliation.
        recovered = _confirmed_revision(stores, checkpoint, transfer)
        if recovered is not None:
            return recovered
        folder = checkpoint["baseline_run_folder"]
        live = resolve_live_baseline(stores.layout, folder)
        stores.check_run(folder, live.issuer_id)
        if not _for_run(source, folder, live.issuer_id):
            raise ScenarioError(404, "not_found")
        marker = _transfer_marker(checkpoint, live, request)
        entitlements.current_draft(stores.host, source, request.expected_snapshot_version)
        state = payload_document(source.analyst_state_json, exact=True)
        if state is None:
            raise ScenarioError(409, "invalid_analyst_state")
        state["scenarioTransfer"] = marker
        state_json = exact_json(state).translate(credit_snapshot_html._SCRIPT_ESCAPES)
        with stores.iq.write() as db:
            db.execute(
                """UPDATE scenario_transfers SET receipt_json = ?, updated_at = ?
                   WHERE id = ? AND status = 'checkpoint_only'""",
                (_json(marker), _stamp(), transfer["id"]),
            )
        saved = entitlements.save_draft(
            stores.host,
            source,
            base_version=request.expected_snapshot_version,
            analyst_state_json=state_json,
            run_digest=live.ref.run_digest,
        )
        _require_live_seal(stores.layout, live)
        return saved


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
    _destination(stores, checkpoint, request.source_snapshot_revision_id)
    transfer = _begin_transfer(stores, checkpoint, request)
    recovered = reconcile_pending_transfers(stores, checkpoint, operation_id=request.operation_id)
    if recovered and recovered[0]["status"] == "transferred":
        return recovered[0]
    try:
        saved = _lock_transfer(stores, checkpoint, request, transfer)
    except entitlements.VersionConflict as error:
        raise ScenarioError(409, "version_conflict", manualReconciliationRequired=True) from error
    if saved.id is None:
        raise RuntimeError("The saved Snapshot has no revision ID.")
    verified = _readable_destination(stores, transfer, saved.id)
    with stores.iq.read() as db:
        row = db.execute(
            "SELECT receipt_json FROM scenario_transfers WHERE id = ?", (transfer["id"],)
        ).fetchone()
        marker = json.loads(row[0])
    if verified is None or not _matches_marker(verified, marker):
        raise RuntimeError("The saved scenario could not be verified in the Snapshot store.")
    return _record_confirmation(stores, transfer, verified)
