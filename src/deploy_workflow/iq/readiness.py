"""Host-issued evidence receipts for planning and starting IQ chains."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import datetime
from typing import Any
from uuid import uuid4

from deploy_workflow.iq import evidence, files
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
CHAIN_FIELDS = tuple(QUERY_FIELDS)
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


def stale() -> Refused:
    return Refused("readiness_stale", "The retained run changed. Check evidence again.")


def session_files(db: sqlite3.Connection, sid: str) -> list[evidence.EvidenceFile]:
    return [
        evidence.EvidenceFile(f.id, f.name, f.mark, f.state, f.sha256)
        for f in files.files_of(db, sid)
    ]


def _snapshot(
    run: evidence.EvidenceRun | None, attached: Sequence[evidence.EvidenceFile]
) -> dict[str, Any]:
    record = (
        asdict(run) if run is not None else dict.fromkeys(evidence.EvidenceRun.__dataclass_fields__)
    )
    if run is not None and run.instruments is not None:
        record["instruments"] = list(run.instruments)
    record["files"] = [
        {"id": f.id, "mark": f.mark, "state": f.state, "sha256": f.sha256}
        for f in sorted(attached, key=lambda f: f.id)
    ]
    return record


def _read_meta(db: sqlite3.Connection, key: str) -> dict[str, Any] | None:
    found = db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    if found is None:
        return None
    try:
        record: object = json.loads(found[0])
    except (ValueError, TypeError, RecursionError):
        raise _invalid() from None
    if not isinstance(record, dict):
        raise _invalid()
    return record


def load_snapshot(db: sqlite3.Connection, rid: str) -> dict[str, Any] | None:
    return _read_meta(db, "readiness_snapshot:" + rid)


def issue(
    db: sqlite3.Connection,
    session: Session,
    query: dict[str, str | None],
    run: evidence.EvidenceRun | None,
    now: datetime,
) -> tuple[evidence.EvidenceResult, str]:
    """Store the host's evidence decision in the session transaction."""
    attached = session_files(db, session.id)
    result = evidence.check_evidence(evidence_query(query), run, attached)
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
    db.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?)",
        ("readiness_snapshot:" + rid, json.dumps(_snapshot(run, attached))),
    )
    return result, rid


def _supplied_ids(
    body: Mapping[str, object], issuers: Sequence[str]
) -> list[tuple[str | None, object]]:
    single, many = body.get("readinessReceiptId"), body.get("readinessReceiptIds")
    if single is not None:
        if many is not None or len(issuers) != 1:
            raise _invalid()
        return [(issuers[0], single)]
    if isinstance(many, dict):
        return list(many.items())
    if isinstance(many, list):
        return [(None, rid) for rid in many]
    if many is not None:
        raise _invalid()
    return []


def _load(db: sqlite3.Connection, session: Session, rid: object) -> dict[str, Any]:
    if not isinstance(rid, str) or len(rid) != 32:
        raise _invalid()
    receipt = _read_meta(db, _PREFIX + rid)
    if receipt is None:
        raise _invalid()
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
            if (snapshot := load_snapshot(db, rid)) is not None:
                _check_issuance(receipt, snapshot)
                receipt["snapshot"] = snapshot
            return receipt
    raise _invalid()


def bound_receipts(
    db: sqlite3.Connection,
    session: Session,
    issuers: Sequence[str],
    body: Mapping[str, object],
    aliases: Mapping[str, str],
) -> dict[str, dict[str, Any]]:
    """Verify identity and require exactly one receipt for each resolved issuer."""
    canonical = {alias: key for key, alias in aliases.items()} | {key: key for key in issuers}
    bound: dict[str, dict[str, Any]] = {}
    for claimed, rid in _supplied_ids(body, issuers):
        receipt = _load(db, session, rid)
        issuer = canonical.get(receipt["issuerKey"])
        if (
            issuer is None
            or issuer in bound
            or (claimed is not None and canonical.get(claimed) != issuer)
        ):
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


def evidence_query(query: Mapping[str, str | None]) -> evidence.EvidenceQuery:
    return evidence.EvidenceQuery(
        query["event"] or "",
        query["period"],
        query["instrument"],
        query["termsVersion"],
        query["eventDate"],
        query["scope"],
        query["eventId"],
    )


def _check_decision(
    receipt: dict[str, Any],
    run: evidence.EvidenceRun | None,
    files: Sequence[evidence.EvidenceFile],
) -> None:
    query = receipt["query"]
    if any(
        key not in query or (query[key] is not None and not isinstance(query[key], str))
        for key in QUERY_FIELDS
    ):
        raise _invalid()
    expected = evidence.check_evidence(evidence_query(query), run, files)
    if (receipt["outcome"], receipt["dimensions"], receipt["gaps"]) != (
        expected.outcome,
        expected.dimensions,
        [asdict(gap) for gap in expected.gaps],
    ):
        raise _invalid()


def _check_issuance(receipt: dict[str, Any], snapshot: dict[str, Any]) -> None:
    if (receipt["runFolder"], receipt["runDigest"]) != (
        snapshot.get("folder"),
        snapshot.get("digest"),
    ):
        raise _invalid()
    try:
        run_fields = {k: v for k, v in snapshot.items() if k != "files"}
        run = evidence.EvidenceRun(**run_fields) if snapshot["folder"] is not None else None
        attached = [evidence.EvidenceFile(name="", **f) for f in snapshot["files"]]
        _check_decision(receipt, run, attached)
    except (AttributeError, KeyError, TypeError):
        raise _invalid() from None


def verify_source(
    receipt: dict[str, Any],
    run: evidence.EvidenceRun | None,
    attached: Sequence[evidence.EvidenceFile],
) -> None:
    if (snapshot := receipt.get("snapshot")) is not None:
        if snapshot != _snapshot(run, attached):
            raise stale()
        return
    if (receipt["runFolder"], receipt["runDigest"]) != (
        (run.folder, run.digest) if run else (None, None)
    ):
        raise stale()
    _check_decision(receipt, run, attached)


def verify(
    receipts: Mapping[str, dict[str, Any]],
    runs: Mapping[str, evidence.EvidenceRun | None],
    query: Mapping[str, str | None],
    files: Sequence[evidence.EvidenceFile],
    *,
    terms_required: bool,
) -> evidence.EvidenceOutcome:
    """Revalidate retained evidence and derive the most conservative host outcome."""
    outcomes = set()
    for issuer, receipt in receipts.items():
        run = runs[issuer]
        verify_source(receipt, run, files)
        _check_dimensions(receipt, query, run, terms_required)
        outcomes.add(receipt["outcome"])
    return next(outcome for outcome in _OUTCOMES if outcome in outcomes)
