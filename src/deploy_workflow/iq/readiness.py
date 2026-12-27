"""Host-issued evidence receipts for planning and starting IQ chains."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import datetime
from typing import Any, cast
from uuid import uuid4

from deploy_workflow.iq import evidence
from deploy_workflow.iq.chat import Session

QUERY_FIELDS = {
    "event": "event",
    "period": "period",
    "instrument": "instrument",
    "termsVersion": "terms_version",
    "eventDate": "event_date",
    "scope": "scope",
    "eventId": "event_id",
}
CHAIN_FIELDS = ("event", "period", "instrument", "termsVersion", "eventDate")
_OUTCOMES: tuple[evidence.EvidenceOutcome, ...] = (
    "draft_run",
    "use_files",
    "use_run_with_gap",
    "use_run",
)
_PREFIX = "readiness_receipt:"


class Refused(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _invalid() -> Refused:
    return Refused("readiness_invalid", "Check evidence again for the selected issuers.")


def issue(
    db: sqlite3.Connection,
    session: Session,
    query: dict[str, str | None],
    result: evidence.EvidenceResult,
    now: datetime,
) -> str:
    """Store the host's evidence decision in the session transaction."""
    rid = uuid4().hex
    receipt = {
        "receiptId": rid,
        "sessionId": session.id,
        "ownerId": session.owner_id,
        "issuerKey": query["issuerKey"],
        "query": query,
        "runFolder": result.run_folder,
        "runDigest": result.run_digest,
        "outcome": result.outcome,
        "gaps": [asdict(gap) for gap in result.gaps],
        "dimensions": result.dimensions,
        "issuedAt": now.isoformat(),
    }
    db.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (_PREFIX + rid, json.dumps(receipt)))
    return rid


def _supplied_ids(
    body: Mapping[str, object], issuers: Sequence[str]
) -> list[tuple[str | None, object]]:
    single, many = body.get("readinessReceiptId"), body.get("readinessReceiptIds")
    if single is not None:
        if many is not None or len(issuers) != 1:
            raise _invalid()
        return [(issuers[0], single)]
    if isinstance(many, dict):
        if many.keys() - set(issuers):
            raise _invalid()
        return list(many.items())
    if isinstance(many, list):
        return [(None, rid) for rid in many]
    if many is not None:
        raise _invalid()
    return []


def _load(db: sqlite3.Connection, session: Session, rid: object) -> dict[str, Any]:
    if not isinstance(rid, str) or len(rid) != 32:
        raise _invalid()
    row = db.execute("SELECT value FROM meta WHERE key = ?", (_PREFIX + rid,)).fetchone()
    if row is None:
        raise _invalid()
    try:
        receipt: object = json.loads(row[0])
    except (ValueError, TypeError, RecursionError):
        raise _invalid() from None
    match receipt:
        case {
            "receiptId": str() as stored,
            "sessionId": str() as sid,
            "ownerId": int() as owner,
            "issuerKey": str() as issuer,
            "query": {"issuerKey": str() as queried},
            "runFolder": str() | None,
            "runDigest": str() | None,
            "outcome": str() as outcome,
            "gaps": list(),
            "dimensions": dict(),
            "issuedAt": str(),
        } if (stored, sid, owner, queried) == (
            rid,
            session.id,
            session.owner_id,
            issuer,
        ) and outcome in _OUTCOMES:
            return cast("dict[str, Any]", receipt)
    raise _invalid()


def bound_receipts(
    db: sqlite3.Connection, session: Session, issuers: Sequence[str], body: Mapping[str, object]
) -> dict[str, dict[str, Any]]:
    """Verify identity and require exactly one receipt for each resolved issuer."""
    bound: dict[str, dict[str, Any]] = {}
    for claimed, rid in _supplied_ids(body, issuers):
        receipt = _load(db, session, rid)
        issuer = receipt["issuerKey"]
        if issuer not in issuers or issuer in bound or claimed not in (None, issuer):
            raise _invalid()
        bound[issuer] = receipt
    if not issuers or len(bound) != len(issuers):
        raise Refused("readiness_required", "Check evidence for every selected issuer to continue.")
    return {issuer: bound[issuer] for issuer in issuers}


def _check_dimensions(
    receipt: dict[str, Any],
    query: Mapping[str, str | None],
    run: evidence.EvidenceRun | None,
    terms_required: bool,
) -> None:
    bound, dimensions = receipt["query"], receipt["dimensions"]
    terms = query.get("termsVersion")
    if terms_required and (
        not terms
        or terms != bound.get("termsVersion")
        or dimensions.get("terms_version") != "verified"
    ):
        actual = run.terms_version if run else None
        raise Refused(
            "readiness_terms_gap",
            f"Requested terms version: {terms or 'not supplied'}. "
            f"Run terms version: {actual or 'not recorded'}.",
        )
    for field in CHAIN_FIELDS:
        asked = query.get(field)
        if asked is None or field == "termsVersion":
            continue
        status = dimensions.get(QUERY_FIELDS[field])
        if field == "event":
            # Event text is descriptive. The recorded ID or date supplies the evidence.
            keys = ("event_date", "event_id")
            recorded = [dimensions.get(k) for k in keys if dimensions.get(k) != "not_supplied"]
            status = "verified" if recorded and all(v == "verified" for v in recorded) else None
        if asked != bound.get(field) or status != "verified":
            raise Refused(
                "readiness_dimension_mismatch", f"The evidence receipt does not verify {field}."
            )


def verify(
    receipts: Mapping[str, dict[str, Any]],
    runs: Mapping[str, evidence.EvidenceRun | None],
    query: Mapping[str, str | None],
    *,
    terms_required: bool,
) -> evidence.EvidenceOutcome:
    """Revalidate retained evidence and derive the most conservative host outcome."""
    outcomes = set()
    for issuer, receipt in receipts.items():
        run = runs[issuer]
        if (receipt["runFolder"], receipt["runDigest"]) != (
            (run.folder, run.digest) if run else (None, None)
        ):
            raise Refused("readiness_stale", "The retained run changed. Check evidence again.")
        _check_dimensions(receipt, query, run, terms_required)
        outcomes.add(receipt["outcome"])
    return next(outcome for outcome in _OUTCOMES if outcome in outcomes)
