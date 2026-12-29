"""Persist separately authorized delivery and withdrawal records for note editions."""

import json
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from deploy_workflow.accounts.store import utc_text, write_transaction
from deploy_workflow.iq import connector_observations as observations
from deploy_workflow.iq import doc_versions, edition_export_html, edition_rights, notes
from deploy_workflow.iq import monitoring_lineage as lineage
from deploy_workflow.iq import publication_authority as authority
from deploy_workflow.iq import publication_service as publication
from deploy_workflow.iq.connectors import ConnectorRights

type Channel = Literal["edition_link", "offline_html"]
type Viewer = Callable[[int], publication.Edition | None]
type AuthorBackfill = Callable[[int, str, str], str]

_EXPORT_USES = ("retention", "display", "export")


@dataclass(frozen=True)
class Distribution:
    rights: edition_rights.RightsContext
    venue: publication.Venue
    actor_id: int
    viewer: Viewer
    admin: bool = False

    @property
    def iq(self) -> sqlite3.Connection:
        return self.rights.iq

    def manages(self, edition: publication.Edition) -> bool:
        return self.actor_id == edition.note.owner_id or self.admin


@contextmanager
def _delivery_transaction(ctx: Distribution) -> Iterator[None]:
    # Keep the host entitlement lock until delivery records are durable in IQ.
    with ExitStack() as locks, write_transaction(ctx.iq):
        locks.enter_context(write_transaction(ctx.rights.host))
        yield


@dataclass(frozen=True)
class DeliveryRequest:
    operation_id: str
    channel: Channel
    recipients: tuple[int, ...]
    acknowledged: bool

    def identity(self, actor_id: int, note_id: int) -> tuple[str, str]:
        return f"{actor_id}:{self.operation_id}", publication._digest(
            {
                "note_id": note_id,
                "channel": self.channel,
                "recipients": self.recipients,
                "recall_limit_acknowledged": self.acknowledged,
            }
        )


def _operation_id(payload: Mapping[str, object]) -> str:
    value = payload.get("operation_id")
    if not isinstance(value, str) or publication._OPERATION_ID.fullmatch(value) is None:
        raise publication.Refused(400, "invalid_request")
    return value


def _link_request(payload: Mapping[str, object]) -> DeliveryRequest:
    if payload.get("channel", "edition_link") != "edition_link":
        raise publication.Refused(400, "invalid_request")
    try:
        recipients = authority.audience_ids(payload.get("recipients"))
    except authority.ActivationRefused:
        raise publication.Refused(400, "invalid_request") from None
    return DeliveryRequest(_operation_id(payload), "edition_link", recipients, False)


def _export_request(payload: Mapping[str, object], actor_id: int) -> DeliveryRequest:
    if payload.get("format", "html") != "html":
        raise publication.Refused(400, "unsupported_export_format")
    return DeliveryRequest(
        _operation_id(payload),
        "offline_html",
        (actor_id,),
        payload.get("recall_limit_acknowledged") is True,
    )


def _require_edition(
    ctx: Distribution, note_id: int, *, live: bool = False, manager: bool = False
) -> tuple[publication.Edition, sqlite3.Row]:
    edition = ctx.viewer(note_id)
    if edition is None or (manager and not ctx.manages(edition)):
        raise publication.Refused(404, "not_found")
    operation = notes.publication_operation(ctx.iq, note_id)
    if operation is None or (
        live
        and (
            edition.note.status != "published"
            or notes.publication_delivery(ctx.rights.host, note_id, operation) != "published"
        )
    ):
        if ctx.manages(edition):
            raise publication.Refused(409, "revision_conflict")
        raise publication.Refused(404, "not_found")
    _connector_access(ctx, note_id, ctx.actor_id, *observations.RETAINED_READ)
    return edition, operation


def _connector_access(ctx: Distribution, note: int, actor: int, *uses: str) -> ConnectorRights:
    return doc_versions.connector_rights(
        (ctx.iq, ctx.rights.host), note, actor, ctx.venue.evidence.outside, ctx.venue.clock(), *uses
    )


def narrow_connector_rights(
    rights: edition_rights.ComponentRights, connector: ConnectorRights
) -> edition_rights.ComponentRights:
    parts: list[edition_rights.Rights] = [rights, *rights["components"]]
    for part in parts:
        part["display"] &= connector.display and connector.retention
        part["process"] &= connector.model_processing
        part["quote"] &= connector.quote
        part["redistribute"] &= connector.onward_distribution
        part["export"] &= connector.export and connector.retention
    return rights


def _receipt(row: sqlite3.Row, labels: Mapping[int, str]) -> dict[str, object]:
    delivered = row["status"] == "delivered"
    link = delivered and row["channel"] == "edition_link"
    return {
        "deliveryId": row["delivery_id"],
        "operationId": row["operation_id"].partition(":")[2],
        "noteId": row["note_id"],
        "actorId": row["actor_id"],
        "recipientId": row["recipient_id"],
        "recipientLabel": labels.get(row["recipient_id"], "Named reader"),
        "channel": row["channel"],
        "status": row["status"],
        "editionUrl": f"/iq?mode=note&noteId={row['note_id']}" if link else None,
        "rights": json.loads(row["rights_json"]),
        "exportSha256": row["export_sha256"],
        "recallLimitAcknowledged": bool(row["recall_limit_acknowledged"]),
        "deliveredAt": row["delivered_at"],
    }


def _receipts(venue: publication.Venue, rows: list[sqlite3.Row]) -> list[dict[str, object]]:
    if not rows:
        return []
    labels = publication.account_labels(venue, sorted({row["recipient_id"] for row in rows}))
    return [_receipt(row, labels) for row in rows]


def _operation_rows(ctx: Distribution, request: DeliveryRequest, note_id: int) -> list[sqlite3.Row]:
    key, digest = request.identity(ctx.actor_id, note_id)
    rows = ctx.iq.execute(
        "SELECT * FROM pub_deliveries WHERE actor_id=? AND operation_id=? ORDER BY recipient_id",
        (ctx.actor_id, key),
    ).fetchall()
    if any(row["payload_digest"] != digest for row in rows):
        raise publication.Refused(409, "operation_conflict")
    return rows


def _record(
    ctx: Distribution,
    request: DeliveryRequest,
    note_id: int,
    decisions: Mapping[int, edition_rights.ComponentRights],
    *,
    export_sha256: str | None = None,
) -> list[sqlite3.Row]:
    key, digest = request.identity(ctx.actor_id, note_id)
    stamp = utc_text(ctx.venue.clock())
    ctx.iq.executemany(
        """INSERT INTO pub_deliveries (
            delivery_id, operation_id, payload_digest, note_id, actor_id, recipient_id,
            channel, rights_json, status, export_sha256, recall_limit_acknowledged,
            delivered_at, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (
                uuid4().hex,
                key,
                digest,
                note_id,
                ctx.actor_id,
                recipient,
                request.channel,
                authority.canonical_json(rights),
                "delivered" if rights["display"] else "withheld",
                export_sha256,
                int(request.acknowledged),
                stamp,
                stamp,
            )
            for recipient, rights in decisions.items()
        ],
    )
    return _operation_rows(ctx, request, note_id)


def deliver_edition(
    ctx: Distribution, note_id: int, payload: Mapping[str, object]
) -> dict[str, object]:
    with _delivery_transaction(ctx):
        edition, operation = _require_edition(ctx, note_id, live=True, manager=True)
        request = _link_request(payload)
        rows = _operation_rows(ctx, request, note_id)
        audience = set(json.loads(operation["audience_json"]))
        if not audience.issuperset(request.recipients):
            raise publication.Refused(422, "recipient_not_in_audience")
        connectors = {
            recipient: _connector_access(
                ctx, note_id, recipient, "retention", "display", "onward_distribution"
            )
            for recipient in dict.fromkeys((ctx.actor_id, *request.recipients))
        }
        replayed = bool(rows)
        if not rows:
            decisions = {
                recipient: narrow_connector_rights(
                    edition_rights.evaluate_rights(
                        ctx.rights, edition, operation, recipient_id=recipient
                    ),
                    connectors[recipient],
                )
                for recipient in request.recipients
            }
            if not any(rights["display"] for rights in decisions.values()):
                raise publication.Refused(
                    403,
                    "delivery_rights_denied",
                    deliveries=[
                        {"recipientId": recipient, "status": "withheld", "rights": rights}
                        for recipient, rights in decisions.items()
                    ],
                )
            rows = _record(ctx, request, note_id, decisions)
        return {"replayed": replayed, "deliveries": _receipts(ctx.venue, rows)}


def list_deliveries(ctx: Distribution, note_id: int) -> dict[str, object]:
    edition, _ = _require_edition(ctx, note_id)
    rows = ctx.iq.execute(
        """SELECT * FROM pub_deliveries WHERE note_id=? AND (? OR recipient_id=?)
           ORDER BY delivered_at, operation_id, recipient_id""",
        (note_id, ctx.manages(edition), ctx.actor_id),
    ).fetchall()
    return {"deliveries": _receipts(ctx.venue, rows)}


def freeze_author_label(iq: sqlite3.Connection, note_id: int, label: str, stamp: str) -> str:
    iq.execute(
        "INSERT INTO pub_edition_meta (note_id, author_label, created_at) VALUES (?, ?, ?) "
        "ON CONFLICT(note_id) DO NOTHING",
        (note_id, label, stamp),
    )
    saved = edition_rights.frozen_author_label(iq, note_id)
    if saved is None:
        raise RuntimeError("The frozen edition author label was not stored.")
    return saved


def author_label(
    iq: sqlite3.Connection,
    edition: publication.Edition,
    operation: sqlite3.Row,
    venue: publication.Venue,
    *,
    backfill: AuthorBackfill | None = None,
) -> str:
    note_id = edition.note.idea_id
    saved = edition_rights.frozen_author_label(iq, note_id)
    if saved is not None:
        return saved
    label = publication.account_label(venue, edition.note.owner_id, default="Author")
    stamp = operation["published_at"]
    if backfill is not None:
        return backfill(note_id, label, stamp)
    return freeze_author_label(iq, note_id, label, stamp)


def _render(
    ctx: Distribution,
    edition: publication.Edition,
    operation: sqlite3.Row,
    rights: edition_rights.ComponentRights,
) -> edition_export_html.OfflineHtml:
    content = edition_rights.edition_content(
        ctx.iq, edition, operation, author_label(ctx.iq, edition, operation, ctx.venue)
    )
    try:
        return edition_export_html.render(edition, content, dict(operation), rights)
    except (ValueError, TypeError):
        raise publication.Refused(422, "non_portable_edition") from None


def export_edition(
    ctx: Distribution, note_id: int, payload: Mapping[str, object]
) -> dict[str, object]:
    with _delivery_transaction(ctx):
        edition, operation = _require_edition(ctx, note_id, live=True)
        request = _export_request(payload, ctx.actor_id)
        rows = _operation_rows(ctx, request, note_id)
        if not request.acknowledged:
            raise publication.Refused(422, "recall_limit_unacknowledged")
        rights = edition_rights.evaluate_rights(
            ctx.rights, edition, operation, recipient_id=ctx.actor_id
        )
        connector = _connector_access(ctx, note_id, ctx.actor_id, *_EXPORT_USES)
        narrow_connector_rights(rights, connector)
        if not rights["display"]:
            raise publication.Refused(404, "not_found")
        if not rights["export"]:
            raise publication.Refused(403, "export_not_permitted", rights=rights)
        replayed = bool(rows)
        recorded = json.loads(rows[0]["rights_json"]) if replayed else rights
        narrow_connector_rights(recorded, connector)
        if replayed and authority.canonical_json(recorded) != rows[0]["rights_json"]:
            raise publication.Refused(409, "export_content_conflict")
        rendered = _render(ctx, edition, operation, recorded)
        if replayed and rows[0]["export_sha256"] != rendered.export_sha256:
            raise publication.Refused(409, "export_content_conflict")
        if not replayed:
            rows = _record(
                ctx, request, note_id, {ctx.actor_id: rights}, export_sha256=rendered.export_sha256
            )
        return {
            "replayed": replayed,
            "filename": f"edition-{note_id}.html",
            "exportSha256": rendered.export_sha256,
            "payloadSha256": rendered.payload_sha256,
            "delivery": _receipts(ctx.venue, rows)[0],
            "html": rendered.html,
        }


def withdrawal_row(iq: sqlite3.Connection, note_id: int) -> sqlite3.Row | None:
    row: sqlite3.Row | None = iq.execute(
        "SELECT * FROM pub_withdrawals WHERE note_id=?", (note_id,)
    ).fetchone()
    return row


def _successor(iq: sqlite3.Connection, note_id: int) -> int | None:
    row = iq.execute(
        """SELECT idea_id FROM research_notes
           WHERE supersedes_id=? AND status IN ('published', 'superseded', 'withdrawn')
           ORDER BY idea_id DESC LIMIT 1""",
        (note_id,),
    ).fetchone()
    return int(row[0]) if row is not None else None


def edition_lineage(
    iq: sqlite3.Connection,
    edition: publication.Edition,
    viewer: Viewer,
    withdrawal: sqlite3.Row | None,
) -> dict[str, object]:
    note = edition.note
    successor_id = (
        withdrawal["successor_note_id"] if withdrawal is not None else None
    ) or _successor(iq, note.idea_id)
    result: dict[str, object] = {}
    for prefix, note_id in (("prior", note.supersedes_id), ("successor", successor_id)):
        linked = viewer(note_id) if note_id is not None else None
        result[f"{prefix}EditionId"] = linked.note.idea_id if linked else None
        result[f"{prefix}EditionTitle"] = linked.idea.title if linked else None
        result[f"{prefix}EditionStatus"] = linked.note.status if linked else None
    return result


@dataclass(frozen=True)
class Withdrawal:
    actor_id: int
    reason: str
    successor_id: int | None
    stamp: str


def record_withdrawal(
    iq: sqlite3.Connection, edition: publication.Edition, request: Withdrawal, viewer: Viewer | None
) -> None:
    """Validate the successor and update the edition under the caller's write lock."""
    note_id = edition.note.idea_id
    if (successor_id := request.successor_id) is not None:
        successor = viewer(successor_id) if viewer is not None and successor_id != note_id else None
        if (
            successor is None
            or successor.note.status != "published"
            or successor.note.owner_id != edition.note.owner_id
            or not publication.is_withdrawal_successor(iq, note_id, successor_id)
        ):
            raise publication.Refused(422, "invalid_successor")
    iq.execute(
        "INSERT INTO pub_withdrawals VALUES (?, ?, ?, ?, ?)",
        (note_id, request.actor_id, request.reason, request.successor_id, request.stamp),
    )
    notes._set_status(iq, note_id, "withdrawn", request.stamp)


def withdraw_edition(
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    request: Withdrawal,
    load: Callable[[], publication.Edition],
    viewer: Viewer | None = None,
) -> None:
    iq, host = stores
    with ExitStack() as host_lock:
        with write_transaction(iq):
            host_lock.enter_context(write_transaction(host))
            edition = load()
            root = lineage.lineage_root(iq, edition.note.idea_id)
            if not publication.repair_withdrawal_order(iq, host, root):
                raise publication.Refused(409, "lineage_reconciliation_required")
            if edition.note.status == "withdrawn":
                return
            record_withdrawal(iq, edition, request, viewer)
        publication.record_withdrawal_order(host, root, edition.note.idea_id, request.stamp)
