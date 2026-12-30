"""Review pending issuer identities without binding ambiguous names."""

import json
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, NamedTuple, NotRequired, TypedDict, Unpack

from deploy_vii.inputs.portfolio_export import FIGI


@dataclass(frozen=True)
class VerifiedInstrument:
    """Authoritative instrument data supplied by the host, keyed by exact FIGI."""

    issuer_id: str
    asset_class: Literal["loan", "bond"]
    seniority_bucket: str
    currency: str
    isin: str | None = None
    ticker: str | None = None


class BatchApproval(TypedDict):
    actor_id: int
    reason: str
    now_iso: str
    verified_instruments: NotRequired[Mapping[str, VerifiedInstrument]]


class _Candidate(NamedTuple):
    issuer_id: str | None
    figi: str | None
    match_kind: str
    state: str


class _CandidateIssuer(TypedDict, total=False):
    candidate_issuer_id: str | None
    canonical_name: str | None
    sector: str | None
    bics_code: str | None


def record_identity_candidate(
    conn: sqlite3.Connection,
    *,
    raw_name: str,
    match_kind: Literal["exact_figi", "name_candidate", "unmatched"],
    now_iso: str,
    figi: str | None = None,
    **issuer: Unpack[_CandidateIssuer],
) -> int:
    """Queue a pending identity in the caller's catalog transaction."""
    if not raw_name.strip() or datetime.fromisoformat(now_iso).tzinfo is None:
        raise ValueError("A raw name and timezone-aware timestamp are required.")
    if match_kind not in ("exact_figi", "name_candidate", "unmatched"):
        raise ValueError("Invalid identity match kind.")
    issuer_id, name = issuer.get("candidate_issuer_id"), issuer.get("canonical_name")
    blank_issuer = issuer_id is not None and not issuer_id.strip()
    blank_name = name is not None and not name.strip()
    if blank_issuer or blank_name:
        raise ValueError("Issuer IDs and canonical names cannot be blank.")
    if match_kind == "exact_figi" and (
        not isinstance(figi, str) or not FIGI.fullmatch(figi) or not (issuer_id or "").strip()
    ):
        raise ValueError("An exact match requires an issuer ID and a valid FIGI.")
    normalized_name = " ".join(raw_name.strip().lower().split())
    if issuer_id and name:
        conn.execute(
            """INSERT OR IGNORE INTO issuers
               (issuer_id, canonical_name, sector, bics_code, updated_at) VALUES (?, ?, ?, ?, ?)""",
            (issuer_id, name, issuer.get("sector"), issuer.get("bics_code"), now_iso),
        )
    row = conn.execute(
        """INSERT INTO issuer_identity_candidates
               (raw_name, normalized_name, candidate_issuer_id, figi, match_kind, state,
                reviewed_by, updated_at)
           VALUES (?, ?, ?, ?, ?, 'pending', NULL, ?) RETURNING id""",
        (raw_name, normalized_name, issuer_id, figi, match_kind, now_iso),
    ).fetchone()
    return int(row[0])


def list_unmatched_candidates(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """List pending candidates by match quality, oldest candidate first within each rank."""
    cursor = conn.cursor()
    cursor.row_factory = sqlite3.Row
    cursor.execute("""
        SELECT id, raw_name, normalized_name, candidate_issuer_id, figi, match_kind,
               state, reviewed_by, updated_at
        FROM issuer_identity_candidates
        WHERE state = 'pending'
        ORDER BY CASE match_kind WHEN 'exact_figi' THEN 0 WHEN 'name_candidate' THEN 1 ELSE 2 END,
                 id
    """)
    return [dict(row) for row in cursor]


def _bind(
    catalog: sqlite3.Connection,
    candidate: _Candidate,
    verified: Mapping[str, VerifiedInstrument],
    now_iso: str,
) -> str | None:
    figi, issuer_id = candidate.figi, candidate.issuer_id
    if (
        candidate.match_kind != "exact_figi"
        or not isinstance(figi, str)
        or FIGI.fullmatch(figi) is None
    ):
        return "exact_figi_required"
    if not issuer_id:
        return "issuer_required"
    bound = catalog.execute(
        "SELECT issuer_id FROM instrument_figi_map WHERE figi = ?", (figi,)
    ).fetchone()
    if bound is not None:
        return None if bound[0] == issuer_id else "figi_conflict"

    instrument = verified.get(figi)
    if instrument is None or not (
        instrument.seniority_bucket.strip() and instrument.currency.strip()
    ):
        return "instrument_metadata_required"
    if instrument.issuer_id != issuer_id:
        return "figi_conflict"
    catalog.execute(
        """
        INSERT INTO instrument_figi_map
            (figi, issuer_id, isin, ticker, asset_class, seniority_bucket, currency, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            figi,
            issuer_id,
            instrument.isin,
            instrument.ticker,
            instrument.asset_class,
            instrument.seniority_bucket,
            instrument.currency,
            now_iso,
        ),
    )
    return None


def _approve_one(
    catalog: sqlite3.Connection,
    private: sqlite3.Connection,
    candidate_id: int,
    approval: BatchApproval,
) -> str | None:
    row = catalog.execute(
        """
        SELECT candidate_issuer_id, figi, match_kind, state
        FROM issuer_identity_candidates WHERE id = ?
        """,
        (candidate_id,),
    ).fetchone()
    if row is None:
        return "candidate_not_found"
    candidate = _Candidate(*row)
    if candidate.state != "pending":
        return "candidate_not_pending"
    at = approval["now_iso"]
    rejection = _bind(catalog, candidate, approval.get("verified_instruments", {}), at)
    if rejection is not None:
        return rejection
    actor_id = approval["actor_id"]
    catalog.execute(
        """
        UPDATE issuer_identity_candidates SET state = 'approved', reviewed_by = ?, updated_at = ?
        WHERE id = ?
        """,
        (actor_id, at, candidate_id),
    )
    private.execute(
        """
        INSERT INTO adm_audit_log (actor_id, action, target, before_json, after_json, reason,
                                   created_at)
        VALUES (?, 'authorize_exact_figi', ?, ?, ?, ?, ?)
        """,
        (
            actor_id,
            f"issuer_identity_candidates/{candidate_id}",
            json.dumps({"state": candidate.state}),
            json.dumps({"issuer_id": candidate.issuer_id, "figi": candidate.figi}),
            approval["reason"],
            at,
        ),
    )
    return None


@contextmanager
def _write_transaction(conn: sqlite3.Connection) -> Iterator[None]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.execute("COMMIT")
    finally:
        if conn.in_transaction:
            conn.execute("ROLLBACK")


def batch_approve_exact_figi(
    catalog_conn: sqlite3.Connection,
    private_conn: sqlite3.Connection,
    candidate_ids: Sequence[int],
    **approval: Unpack[BatchApproval],
) -> dict[str, Any]:
    """Commit approvals on idle connections, with audit authorization before visibility.

    WAL provides a separate commit for each store. The audit records the Admin's authorization.
    If the catalog commit fails after the audit commits, the candidate stays pending and can
    be retried. The catalog is authoritative for whether the binding was applied.
    """
    if not approval["reason"].strip():
        raise ValueError("An approval reason is required.")
    if catalog_conn.in_transaction or private_conn.in_transaction:
        raise ValueError("Approval requires connections outside a transaction.")
    approved: list[int] = []
    rejected: dict[int, str] = {}
    with _write_transaction(catalog_conn), _write_transaction(private_conn):
        for candidate_id in dict.fromkeys(candidate_ids):
            rejection = _approve_one(catalog_conn, private_conn, candidate_id, approval)
            if rejection is None:
                approved.append(candidate_id)
            else:
                rejected[candidate_id] = rejection
    return {"approved": approved, "rejected": rejected}
