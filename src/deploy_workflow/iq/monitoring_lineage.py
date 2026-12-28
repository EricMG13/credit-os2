"""Read durable edition lineage and validate new monitoring dispositions."""

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from sqlite3 import Connection as Db
from sqlite3 import Error
from typing import Final, Literal, NamedTuple

from deploy_workflow.iq import notes, outbound
from deploy_workflow.storage_core.external_authority import issuer_grant_key

_LOGGER = logging.getLogger(__name__)
_MAX_HOPS: Final = 1000
WRITES_ENABLED_KEY: Final = "iq_monitoring_writes_enabled"
type _LineageRow = tuple[int, int | None, int, str, int]


class MonitoringStorageUnavailable(RuntimeError):
    """IQ or host storage could not supply an authoritative monitoring read."""


@contextmanager
def _storage_read() -> Iterator[None]:
    try:
        yield
    except Error:
        _LOGGER.warning("Monitoring storage could not be read.")
        raise MonitoringStorageUnavailable("Monitoring storage is unavailable.") from None


def monitoring_writes_enabled(host: Db) -> bool:
    try:
        sql = "SELECT value_json FROM adm_settings WHERE key = ?"
        row = host.execute(sql, (WRITES_ENABLED_KEY,)).fetchone()
        enabled = row is None or json.loads(row[0])
        if isinstance(enabled, bool):
            return enabled
    except (Error, ValueError, TypeError, RecursionError):
        pass
    _LOGGER.warning("Monitoring writes disabled because the setting could not be verified.")
    return False


class FrozenDocPin(NamedTuple):
    doc_id: str
    issuer_id: str
    instrument_id: str
    role: Literal["current_basis", "historical_comparison"]
    claim_id: str | None


def parse_frozen_doc_pins(raw_json: str) -> tuple[FrozenDocPin, ...] | None:
    try:
        raw = json.loads(raw_json, object_pairs_hook=outbound.unique_json_object)
        pins = tuple(FrozenDocPin(**item) for item in raw) if isinstance(raw, list) else None
    except (ValueError, TypeError, RecursionError):
        return None
    if pins is None or not all(
        all(isinstance(value, str) and value for value in pin[:3])
        and pin.issuer_id == issuer_grant_key(pin.issuer_id)
        and pin.role in ("current_basis", "historical_comparison")
        and (pin.claim_id is None or isinstance(pin.claim_id, str) and pin.claim_id)
        for pin in pins
    ):
        return None
    doc_ids = {pin.doc_id for pin in pins}
    bases = [(pin.issuer_id, pin.instrument_id) for pin in pins if pin.role == "current_basis"]
    return pins if len(doc_ids) == len(pins) and len(set(bases)) == len(bases) else None


class DeliveredEdition(NamedTuple):
    note_id: int
    owner_id: int
    status: str
    version_created_at: str
    published_at: str


@_storage_read()
def _lineage(iq: Db, note_id: int, *, descendants: bool = False) -> list[_LineageRow]:
    sql = """WITH RECURSIVE path(id, parent, owner, status, depth) AS (
        SELECT idea_id, supersedes_id, owner_id, status, 0 FROM research_notes WHERE idea_id = ?1
        UNION ALL
        SELECT note.idea_id, note.supersedes_id, note.owner_id, note.status, path.depth + 1
        FROM path JOIN research_notes note ON CASE WHEN ?3 THEN note.supersedes_id = path.id
            ELSE note.idea_id = path.parent END WHERE path.depth < ?2
    ) SELECT id, parent, owner, status, depth = ?2 AND ?3 AND EXISTS (
        SELECT 1 FROM research_notes WHERE supersedes_id = path.id) FROM path ORDER BY depth, id"""
    rows: list[_LineageRow] = iq.execute(sql, (note_id, _MAX_HOPS, descendants)).fetchall()
    if any(row[4] for row in rows) or (rows and not descendants and rows[-1][1] is not None):
        raise ValueError("Invalid or excessively deep note lineage.")
    return rows


def lineage_root(iq: Db, note_id: int) -> int:
    if rows := _lineage(iq, note_id):
        return rows[-1][0]
    raise ValueError("Missing note in lineage.")


def is_ancestor(iq: Db, ancestor_id: int, descendant_id: int) -> bool:
    rows = _lineage(iq, descendant_id) if ancestor_id != descendant_id else ()
    return any(row[0] == ancestor_id for row in rows)


def _receipted_editions(iq: Db, host: Db, root_id: int) -> Iterator[DeliveredEdition]:
    versions = "SELECT created_at FROM thesis_versions WHERE idea_id = ? ORDER BY n DESC LIMIT 1"
    dates = "SELECT published_at FROM note_publications WHERE note_id = ?"
    live_states = ("published", "superseded", "withdrawn")
    with _storage_read():
        for note_id, _, owner, status, _ in _lineage(iq, root_id, descendants=True):
            if status not in live_states or not notes.has_publication_receipt(host, note_id):
                continue
            op = notes.publication_operation(iq, note_id)
            if op is not None and op["status"] == "delivery_withheld":
                continue
            version = iq.execute(versions, (note_id,)).fetchone()
            stamp = op["published_at"] if op else next(host.execute(dates, (note_id,)), (None,))[0]
            if version is None or stamp is None:
                raise ValueError("Incomplete edition records.")
            yield DeliveredEdition(note_id, owner, status, version[0], stamp)


def delivered_chain(iq: Db, host: Db, root_id: int) -> tuple[DeliveredEdition, ...]:
    return tuple(e for e in _receipted_editions(iq, host, root_id) if e.status != "withdrawn")


def effective_delivered_edition(iq: Db, host: Db, root_id: int) -> DeliveredEdition | None:
    editions = list(_receipted_editions(iq, host, root_id))
    return editions[-1] if editions and editions[-1].status != "withdrawn" else None


@dataclass(frozen=True)
class RevisionCheck:
    origin_note_id: int
    event_trigger: Literal["signal_spread", "executed_terms"]
    issuer_id: str
    instrument_id: str | None
    executed_doc_id: str | None
    preliminary_doc_id: str | None
    bound_claim_id: str | None
    successor_id: int
    actor_id: int


@_storage_read()
def _has_executed_basis(iq: Db, check: RevisionCheck) -> bool:
    sql = "SELECT doc_pins_json FROM monitoring_publish_ops WHERE note_id = ?"
    raw = next(iq.execute(sql, (check.successor_id,)), (None,))[0]
    pins = parse_frozen_doc_pins(raw) if isinstance(raw, str) else None
    basis = [pin for pin in pins or () if pin.role == "current_basis"]
    target = (check.executed_doc_id, issuer_grant_key(check.issuer_id), check.instrument_id)
    return not any(pin.doc_id == check.preliminary_doc_id for pin in basis) and any(
        pin[:3] == target and check.bound_claim_id in (None, pin.claim_id) for pin in basis
    )


def is_eligible_revised_successor(
    iq: Db, host: Db, check: RevisionCheck
) -> tuple[bool, str | None]:
    try:
        tip = effective_delivered_edition(iq, host, lineage_root(iq, check.origin_note_id))
        related = tip is not None and is_ancestor(iq, check.origin_note_id, tip.note_id)
    except ValueError:
        return False, "invalid_successor"
    if tip is None or tip.note_id != check.successor_id or not related:
        return False, "invalid_successor"
    if tip.owner_id != check.actor_id:
        return False, "author_confirmation_required"
    if check.event_trigger == "executed_terms" and not _has_executed_basis(iq, check):
        return False, "executed_basis_required"
    return True, None
