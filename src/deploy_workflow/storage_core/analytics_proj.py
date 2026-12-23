"""Operations metrics stored and aggregated in the host-private database."""

import json
from collections import Counter, defaultdict
from collections.abc import Mapping
from datetime import UTC, datetime
from sqlite3 import Connection
from typing import Any, NotRequired, TypedDict, Unpack

from deploy_workflow.storage_core.protocols import StoreError

_AXES = ("evidence", "grounding", "readiness")
_FAILURE_STATUSES = frozenset(
    {"capped", "error", "failed", "interrupted", "rejected", "refused", "timed_out", "timeout"}
)
_AGREEMENT = ("agrees", "differs")


class InvalidMetricTimestamp(ValueError):
    """The requested summary cutoff is not ISO 8601."""


class MetricEvent(TypedDict):
    event_kind: str
    issuer_id: str | None
    pathway: str | None
    duration_ms: int | None
    status: str
    trust_evidence: NotRequired[str | None]
    trust_grounding: NotRequired[str | None]
    trust_readiness: NotRequired[str | None]
    payload: NotRequired[Mapping[str, Any] | None]
    recorded_at: NotRequired[str]


def _utc_iso(value: str) -> str:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat(timespec="microseconds")


def record_metric_event(conn: Connection, **event: Unpack[MetricEvent]) -> int:
    """Append one projection event in the caller's transaction and return its row ID."""
    duration = event["duration_ms"]
    if duration is not None and duration < 0:
        raise ValueError("Duration in milliseconds must be nonnegative.")
    recorded_at = event.get("recorded_at")
    at = (
        datetime.now(UTC).isoformat(timespec="microseconds")
        if recorded_at is None
        else _utc_iso(recorded_at)
    )
    row = conn.execute(
        """
        INSERT INTO adm_metrics_proj (
            event_kind, issuer_id, pathway, duration_ms, status,
            trust_evidence, trust_grounding, trust_readiness, payload_json, recorded_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id
        """,
        (
            event["event_kind"],
            event["issuer_id"],
            event["pathway"],
            duration,
            event["status"],
            event.get("trust_evidence"),
            event.get("trust_grounding"),
            event.get("trust_readiness"),
            json.dumps(dict(event.get("payload") or {}), allow_nan=False),
            at,
        ),
    ).fetchone()
    if row is None:
        raise StoreError("Metric event insert returned no ID.")
    return int(row[0])


def _turnaround(durations: list[int]) -> dict[str, int | None]:
    ordered = sorted(durations)
    count = len(ordered)
    return {
        "count": count,
        "p50_ms": ordered[(count * 50 - 1) // 100] if count else None,
        "p95_ms": ordered[(count * 95 - 1) // 100] if count else None,
    }


def summarize_operations(conn: Connection, *, since_iso: str | None = None) -> dict[str, Any]:
    """Aggregate run durations by nearest rank, with missing durations excluded.

    Record one terminal `run` or `module` event per outcome and one
    `note_created` event per new Research Note. Blank proposal and agreement
    events carry `blank_proposal_cause` and `human_model_agreement` payload
    fields respectively. Trust bands are counted wherever recorded.
    """
    try:
        cutoff = None if since_iso is None else _utc_iso(since_iso)
    except (ValueError, OverflowError) as error:
        raise InvalidMetricTimestamp("Expected an ISO 8601 timestamp.") from error
    rows = conn.execute("""
        SELECT event_kind, pathway, duration_ms, status,
               trust_evidence, trust_grounding, trust_readiness, payload_json, recorded_at
        FROM adm_metrics_proj
    """)
    durations: list[int] = []
    by_pathway: defaultdict[str, list[int]] = defaultdict(list)
    failures: dict[str, Counter[str]] = {"run": Counter(), "module": Counter()}
    trust: dict[str, Counter[str]] = {axis: Counter() for axis in _AXES}
    blank: Counter[str] = Counter()
    agreement: Counter[str] = Counter(dict.fromkeys(_AGREEMENT, 0))
    notes = 0
    for kind, pathway, duration, status, evidence, grounding, readiness, payload_json, at in rows:
        if cutoff is not None and _utc_iso(at) < cutoff:
            continue
        if kind == "run" and duration is not None:
            durations.append(duration)
            if pathway is not None:
                by_pathway[pathway].append(duration)
        if kind in failures and status in _FAILURE_STATUSES:
            failures[kind][status] += 1
        for axis, band in zip(_AXES, (evidence, grounding, readiness), strict=True):
            if band is not None:
                trust[axis][band] += 1
        notes += kind == "note_created"
        payload = json.loads(payload_json)
        if isinstance(payload, dict):
            cause = payload.get("blank_proposal_cause")
            if isinstance(cause, str) and cause:
                blank[cause] += 1
            verdict = payload.get("human_model_agreement")
            if verdict in _AGREEMENT:
                agreement[verdict] += 1
    return {
        "turnaround": {
            "overall": _turnaround(durations),
            "by_pathway": {
                pathway: _turnaround(by_pathway[pathway]) for pathway in sorted(by_pathway)
            },
        },
        "failures_by_status": failures,
        "trust_mix": trust,
        "blank_proposal_causes": blank,
        "research_note_adoption_count": notes,
        "human_model_agreement": {**agreement, "count": agreement.total()},
    }
