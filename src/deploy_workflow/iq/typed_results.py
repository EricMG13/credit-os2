"""Store versioned IQ results and mark source-dependent output for human review."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Container, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import uuid4

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq import chat
from deploy_workflow.iq.workbench_schema import has_typed_result_tables

NodeKind = Literal["step", "cell", "claim", "scenario", "note"]
SourceKind = Literal["run", "document", "file", "step", "cell", "claim", "result"]
ResultKind = Literal["step_output", "comparison", "analysis", "legacy_text"]
_RUN_FIELDS = (
    "folder",
    "digest",
    "as_of",
    "period",
    "scope",
    "event_id",
    "event_date",
    "instruments",
    "terms_version",
    "label",
)
_FILE_FIELDS = ("id", "mark", "state", "sha256")
_PENDING = "typed_result_pending:"
_STEP_CHANGED = "Source or upstream step changed during execution."


@dataclass(frozen=True)
class ResultInput:
    session_id: str
    kind: ResultKind
    payload: Mapping[str, Any]
    source_pins: Sequence[Mapping[str, Any]] = ()
    message_id: int | None = None
    chain_id: str | None = None
    step_id: str | None = None
    label: chat.Label = "public"


@dataclass(frozen=True)
class SourceEdge:
    node_kind: NodeKind
    node_id: str
    depends_on_kind: SourceKind
    depends_on_key: str
    pinned_version: str | None
    local_dependency: bool = False


@dataclass(frozen=True)
class SourceTransition:
    kind: SourceKind
    key: str
    version: str


@dataclass(frozen=True)
class FreshDecision:
    issuer: str
    fingerprint: str
    kinds: frozenset[str] = frozenset()
    run_key: str | None = None


@dataclass(frozen=True)
class StaleReport:
    advanced_results: tuple[str, ...] = ()
    marked_nodes: tuple[str, ...] = ()


class StaleInputError(ValueError):
    """An upstream result is missing or needs review."""


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def run_snapshot_fingerprint(run_meta: Mapping[str, Any]) -> str:
    """Fingerprint the shared run metadata, excluding session attachments."""
    state = {key: run_meta.get(key) for key in _RUN_FIELDS}
    return hashlib.sha256(_json(state).encode()).hexdigest()


def files_snapshot_fingerprint(files: Sequence[Mapping[str, Any]]) -> str:
    """Fingerprint the attachment state in a single session, in file ID order."""
    ordered = sorted(files, key=lambda file: file["id"])
    state = [{key: file[key] for key in _FILE_FIELDS} for file in ordered]
    return hashlib.sha256(_json(state).encode()).hexdigest()


def _notice(db: sqlite3.Connection, row: sqlite3.Row, at: str) -> None:
    reference = {
        "type": "typed_result_ref",
        "resultId": row["id"],
        "resultVersion": row["result_version"],
    }
    body = json.dumps(reference, separators=(",", ":"))
    chat._append_event(db, row["session_id"], (row["message_id"], "notice", body), at)


def record_result(
    db: sqlite3.Connection,
    result: ResultInput,
    *,
    edges: Sequence[SourceEdge],
    now: datetime,
    changes: Sequence[SourceTransition] = (),
) -> str:
    """Write the result, dependencies and initial notice under the caller's write lock."""
    rid, at = uuid4().hex, utc_text(now)
    fields = vars(result) | {
        "id": rid,
        "payload": _json(dict(result.payload)),
        "source_pins": _json([dict(pin) for pin in result.source_pins]),
        "at": at,
        "review": "needs_review" if changes else "current",
        "reason": _STEP_CHANGED if changes else None,
        "fresh": bool(changes),
    }
    observed = {(change.kind, change.key): change.version for change in changes}
    with chat._savepoint(db):
        row = db.execute(
            """INSERT INTO typed_results
                (id, session_id, message_id, chain_id, step_id, kind, payload_json,
                 source_pins_json, review_state, review_reason, requires_fresh_decision,
                 label, created_at, updated_at)
                SELECT :id, :session_id, :message_id, :chain_id, :step_id, :kind, :payload,
                       :source_pins, :review, :reason, :fresh, :label, :at, :at
                WHERE :message_id IS NULL OR EXISTS (
                    SELECT 1 FROM messages WHERE id = :message_id AND session_id = :session_id
                      AND role = 'assistant'
                ) RETURNING id, session_id, message_id, result_version""",
            fields,
        ).fetchone()
        if row is None:
            raise ValueError("The result must belong to an assistant message in its session.")
        db.executemany(
            """INSERT INTO result_source_edges
                (result_id, node_key, node_kind, node_id, depends_on_kind, depends_on_key,
                 pinned_version, observed_version, review_state, review_reason,
                 created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                (
                    rid,
                    f"{rid}:{edge.node_kind}:{edge.node_id}",
                    edge.node_kind,
                    edge.node_id,
                    edge.depends_on_kind,
                    f"{rid}:{edge.depends_on_kind}:{edge.depends_on_key}"
                    if edge.local_dependency
                    else edge.depends_on_key,
                    edge.pinned_version,
                    version,
                    "needs_review" if version is not None else "current",
                    _STEP_CHANGED if version is not None else None,
                    at,
                    at,
                )
                for edge in edges
                for version in (observed.get((edge.depends_on_kind, edge.depends_on_key)),)
            ),
        )
        for change in changes:
            _mark_pending(db, rid, change)
        _notice(db, row, at)
    return rid


def _mark_pending(db: sqlite3.Connection, rid: str, change: SourceTransition) -> None:
    db.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (f"{_PENDING}{rid}:{change.kind}:{change.key}", change.version),
    )


def _observed_key(kind: str, key: str) -> str:
    return f"source_observed:{kind}:{key}"


def _generation_key(kind: str, key: str) -> str:
    return f"source_generation:{kind}:{key}"


def _observe(db: sqlite3.Connection, kind: str, key: str, version: str) -> None:
    """Store the latest source version and count each transition."""
    changed = db.execute(
        """INSERT INTO meta (key, value) VALUES (?, ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value
           WHERE meta.value IS NOT excluded.value RETURNING 1""",
        (_observed_key(kind, key), version),
    ).fetchone()
    if changed is not None:
        db.execute(
            """INSERT INTO meta (key, value) VALUES (?, '1') ON CONFLICT(key) DO UPDATE
               SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT)""",
            (_generation_key(kind, key),),
        )


def observation_moved(db: sqlite3.Connection, kind: str, key: str, version: str) -> bool:
    """Report drift from the last observation or from pins predating observation metadata."""
    if not has_typed_result_tables(db):
        return False
    row = db.execute("SELECT value FROM meta WHERE key = ?", (_observed_key(kind, key),)).fetchone()
    if row is not None:
        return bool(row[0] != version)
    differs = db.execute(
        "SELECT 1 FROM result_source_edges WHERE depends_on_kind = ? AND depends_on_key = ? "
        "AND COALESCE(observed_version, pinned_version) IS NOT ? LIMIT 1",
        (kind, key, version),
    ).fetchone()
    if differs is not None:
        return True
    _observe(db, kind, key, version)
    return False


def source_generations(db: sqlite3.Connection, edges: Sequence[SourceEdge]) -> dict[str, int]:
    """Read the observation generation for each external source."""
    rows = {
        edge.depends_on_key: db.execute(
            "SELECT value FROM meta WHERE key = ?",
            (_generation_key(edge.depends_on_kind, edge.depends_on_key),),
        ).fetchone()
        for edge in edges
        if edge.depends_on_kind in ("run", "file")
    }
    return {key: int(row[0]) for key, row in rows.items() if row is not None}


def observed_source_changes(
    db: sqlite3.Connection, edges: Sequence[SourceEdge], since: Mapping[str, int | str]
) -> list[SourceTransition]:
    """Read each external source that changed version after the step's dispatch."""
    latest = source_generations(db, edges)
    changes = []
    for edge in edges:
        kind, key = edge.depends_on_kind, edge.depends_on_key
        baseline = since.get(key)
        if latest.get(key) == baseline:
            continue
        row = db.execute(
            "SELECT value FROM meta WHERE key = ?", (_observed_key(kind, key),)
        ).fetchone()
        # Steps already in flight may have stored a fingerprint instead of a generation.
        if row is not None and row[0] != baseline:
            changes.append(SourceTransition(kind, key, row[0]))
    return changes


def parent_result_edge(step_id: str, row: sqlite3.Row) -> SourceEdge:
    return SourceEdge(
        "step", step_id, "result", f"{row['id']}:step:{row['step_id']}", str(row["result_version"])
    )


def stale_parent_change(edge: SourceEdge, row: sqlite3.Row) -> SourceTransition | None:
    if row["review_state"] == "needs_review":
        return SourceTransition("result", edge.depends_on_key, str(row["result_version"]))
    return None


def record_pending_joint_dependency(
    db: sqlite3.Connection, session_id: str, chain_id: str, parents: Sequence[str], *, now: datetime
) -> str:
    """Record W-J's dependency on each upstream step under the caller's write lock."""
    if len(parents) != 3 or len(set(parents)) != 3:
        raise ValueError("The pending comparison requires exactly three distinct parents.")
    edges = []
    changes = []
    pins: list[Mapping[str, Any]] = []
    label: chat.Label = "public"
    for rid in parents:
        row = db.execute(
            "SELECT id, step_id, result_version, review_state, source_pins_json, label "
            "FROM typed_results WHERE id = ? AND session_id = ? AND chain_id = ? "
            "AND kind = 'step_output'",
            (rid, session_id, chain_id),
        ).fetchone()
        if row is None or row["step_id"] is None:
            raise StaleInputError("A joint input is unavailable.")
        edge = parent_result_edge("W-J", row)
        edges.append(edge)
        if (change := stale_parent_change(edge, row)) is not None:
            changes.append(change)
        pins.extend(json.loads(row["source_pins_json"]))
        if row["label"] == "private":
            label = "private"
    pending = ResultInput(
        session_id,
        "comparison",
        {"state": "pending"},
        pins,
        chain_id=chain_id,
        step_id="W-J",
        label=label,
    )
    return record_result(db, pending, edges=edges, now=now, changes=changes)


def propagate_source_change(
    db: sqlite3.Connection,
    *,
    source_kind: SourceKind,
    source_key: str,
    new_version: str,
    now: datetime,
) -> StaleReport:
    """Mark reachable edges and issue one notice per result in the caller's write transaction."""
    if not has_typed_result_tables(db):
        return StaleReport()
    reason = "Source changed."
    change = SourceTransition(source_kind, source_key, new_version)
    _observe(db, source_kind, source_key, new_version)
    # External source edges seed the traversal. Downstream edges can be reached by
    # several independent sources, so their observed version is not a traversal gate.
    rows = db.execute(
        """WITH RECURSIVE affected(id, result_id, node_key, node_kind) AS (
            SELECT id, result_id, node_key, node_kind FROM result_source_edges
            WHERE depends_on_kind = ? AND depends_on_key = ?
              AND COALESCE(observed_version, pinned_version) IS NOT ?
            UNION
            SELECT edge.id, edge.result_id, edge.node_key, edge.node_kind
            FROM affected JOIN result_source_edges edge
              ON edge.depends_on_key = affected.node_key
             AND edge.depends_on_kind IN (affected.node_kind, 'result')
        ) SELECT * FROM affected ORDER BY id""",
        (source_kind, source_key, new_version),
    ).fetchall()
    at = utc_text(now)
    db.executemany(
        """UPDATE result_source_edges SET observed_version = ?, review_state = 'needs_review',
            review_reason = ?, updated_at = ? WHERE id = ?""",
        ((new_version, reason, at, row["id"]) for row in rows),
    )
    results = tuple(dict.fromkeys(row["result_id"] for row in rows))
    for rid in results:
        row = db.execute(
            """UPDATE typed_results SET review_state = 'needs_review', review_reason = ?,
                updated_at = ?, result_version = result_version + 1
                WHERE id = ?
                RETURNING id, session_id, message_id, result_version, kind, source_pins_json""",
            (reason, at, rid),
        ).fetchone()
        if row["kind"] in ("step_output", "comparison") and not _accepted_transition(
            db, row, change
        ):
            db.execute("UPDATE typed_results SET requires_fresh_decision = 1 WHERE id = ?", (rid,))
            _mark_pending(db, rid, change)
        _notice(db, row, at)
    return StaleReport(results, tuple(dict.fromkeys(row["node_key"] for row in rows)))


def assert_inputs_current(db: sqlite3.Connection, result_ids: Sequence[str]) -> None:
    """Refuse a downstream calculation if any requested result is missing or stale."""
    if result_ids and not has_typed_result_tables(db):
        raise StaleInputError("An upstream result is unavailable.")
    for rid in result_ids:
        if (
            db.execute(
                "SELECT 1 FROM typed_results WHERE id = ? AND review_state = 'current'", (rid,)
            ).fetchone()
            is None
        ):
            raise StaleInputError("An upstream result is unavailable or needs review.")


def _withheld(pins: Sequence[object], entitled_issuers: Container[str] | None) -> bool:
    return entitled_issuers is not None and any(
        not isinstance(pin, dict)
        or (
            "issuerKey" in pin
            and (not isinstance(pin["issuerKey"], str) or pin["issuerKey"] not in entitled_issuers)
        )
        for pin in pins
    )


def project_for_actor(
    db: sqlite3.Connection,
    result_id: str,
    *,
    entitled_issuers: Container[str] | None,
    force_withheld: bool = False,
) -> dict[str, Any]:
    """Project one result, returning an empty mapping for an absent result."""
    if not has_typed_result_tables(db):
        return {}
    row = db.execute("SELECT * FROM typed_results WHERE id = ?", (result_id,)).fetchone()
    if row is None:
        return {}
    identity = {
        "schemaVersion": row["schema_version"],
        "resultId": row["id"],
        "resultVersion": row["result_version"],
    }
    pins = json.loads(row["source_pins_json"])
    if force_withheld or _withheld(pins, entitled_issuers):
        return {**identity, "available": False, "status": "unavailable"}
    return {
        **identity,
        "messageId": row["message_id"],
        "chainId": row["chain_id"],
        "stepId": row["step_id"],
        "kind": row["kind"],
        "reviewState": row["review_state"],
        "requiresFreshDecision": bool(row["requires_fresh_decision"]),
        "available": True,
        "sourcePins": pins,
        "payload": json.loads(row["payload_json"]),
    }


def withheld_result_rows(
    db: sqlite3.Connection,
    session_id: str,
    *,
    entitled_issuers: Container[str] | None,
    withheld_messages: frozenset[int] = frozenset(),
) -> tuple[sqlite3.Row, ...]:
    if entitled_issuers is None or not has_typed_result_tables(db):
        return ()
    rows = db.execute(
        "SELECT id, message_id, source_pins_json FROM typed_results "
        "WHERE session_id = ? ORDER BY id",
        (session_id,),
    ).fetchall()
    denied = {
        row["id"]
        for row in rows
        if _withheld(json.loads(row["source_pins_json"]), entitled_issuers)
    }
    messages = withheld_messages | {
        row["message_id"] for row in rows if row["id"] in denied and row["message_id"] is not None
    }
    return tuple(row for row in rows if row["id"] in denied or row["message_id"] in messages)


def withheld_result_ids_for_session(
    db: sqlite3.Connection, session_id: str, *, entitled_issuers: Container[str] | None
) -> tuple[str, ...]:
    return tuple(
        row["id"] for row in withheld_result_rows(db, session_id, entitled_issuers=entitled_issuers)
    )


def withheld_message_ids_for_session(
    db: sqlite3.Connection, session_id: str, *, entitled_issuers: Container[str] | None
) -> frozenset[int]:
    """Return withheld result messages. The transport also withholds paired chain prompts."""
    return frozenset(
        row["message_id"]
        for row in withheld_result_rows(db, session_id, entitled_issuers=entitled_issuers)
        if row["message_id"] is not None
    )


def _run_issuer(source: str) -> str:
    return source.removeprefix("run:").rpartition(":")[0]


def _pending_source(row: sqlite3.Row) -> tuple[str, str]:
    kind, _, source = (row["key"] or "").removeprefix(f"{_PENDING}{row['id']}:").partition(":")
    return kind or "run", source


def _pending_decisions(
    db: sqlite3.Connection, session_id: str, issuer_key: str
) -> Iterator[tuple[sqlite3.Row, str]]:
    if not has_typed_result_tables(db):
        return
    rows = db.execute(
        """SELECT r.id, r.source_pins_json, m.key, m.value FROM typed_results r LEFT JOIN meta m
           ON m.key GLOB ? || r.id || ':*'
           WHERE r.session_id = ? AND r.requires_fresh_decision = 1 ORDER BY r.id, m.key""",
        (_PENDING, session_id),
    )
    for row in rows:
        kind, source = _pending_source(row)
        if kind == "run" and source:
            if _run_issuer(source) == issuer_key:
                yield row, kind
        elif any(pin.get("issuerKey") == issuer_key for pin in json.loads(row["source_pins_json"])):
            yield row, kind


def _decision_key(session_id: str, issuer_key: str, fingerprint: str) -> str:
    return f"fresh_decision:{session_id}:{issuer_key}:{fingerprint}"


def _has_decision(
    db: sqlite3.Connection, session_id: str, issuer_key: str, fingerprint: str
) -> bool:
    return fingerprint != "unbound" and (
        db.execute(
            "SELECT 1 FROM meta WHERE key = ?",
            (_decision_key(session_id, issuer_key, fingerprint),),
        ).fetchone()
        is not None
    )


def _accepted_transition(
    db: sqlite3.Connection, row: sqlite3.Row, change: SourceTransition
) -> bool:
    if change.kind == "run":
        issuers = {_run_issuer(change.key)}
    elif change.kind == "file":
        issuers = {
            pin["issuerKey"] for pin in json.loads(row["source_pins_json"]) if "issuerKey" in pin
        }
    else:
        return False
    return bool(issuers) and all(
        _has_decision(db, row["session_id"], issuer, change.version) for issuer in issuers
    )


def needs_fresh_decision(
    db: sqlite3.Connection, session_id: str, issuer_key: str, fingerprint: str
) -> bool:
    """Require a decision for the active fingerprint while matching issuer review is pending."""
    return next(_pending_decisions(db, session_id, issuer_key), None) is not None and not (
        _has_decision(db, session_id, issuer_key, fingerprint)
    )


def fresh_decisions(
    db: sqlite3.Connection,
    session_id: str,
    issuer: str,
    *,
    fingerprints: Mapping[str, str],
    run_key: str | None = None,
) -> tuple[FreshDecision, ...]:
    by_fingerprint: dict[str, set[str]] = {}
    for _, kind in _pending_decisions(db, session_id, issuer):
        fp = fingerprints.get(kind, fingerprints["run"])
        by_fingerprint.setdefault(fp, set()).add(kind)
    return tuple(
        FreshDecision(issuer, fp, frozenset(kinds), run_key)
        for fp, kinds in by_fingerprint.items()
        if not _has_decision(db, session_id, issuer, fp)
    )


def _clear_pending(
    db: sqlite3.Connection,
    session_id: str,
    decision: FreshDecision,
    rows: list[sqlite3.Row],
    now: datetime,
) -> None:
    fingerprint = decision.fingerprint
    if fingerprint == "unbound":
        return
    at = utc_text(now)
    db.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (_decision_key(session_id, decision.issuer, fingerprint), at),
    )
    db.executemany("DELETE FROM meta WHERE key = ?", ((row["key"],) for row in rows))
    for rid in dict.fromkeys(row["id"] for row in rows):
        row = db.execute(
            """UPDATE typed_results SET requires_fresh_decision = 0, updated_at = ?,
                    result_version = result_version + 1
               WHERE id = ? AND requires_fresh_decision = 1
                 AND NOT EXISTS (SELECT 1 FROM meta WHERE key GLOB ?)
               RETURNING id, session_id, message_id, result_version""",
            (at, rid, f"{_PENDING}{rid}:*"),
        ).fetchone()
        if row is not None:
            _notice(db, row, at)


def clear_fresh_decision_for_fingerprint(
    db: sqlite3.Connection, session_id: str, issuer_key: str, fingerprint: str, now: datetime
) -> None:
    """Accept a decision for an observed fingerprint, retaining stale output."""
    rows = [
        row
        for row, _ in _pending_decisions(db, session_id, issuer_key)
        if row["value"] == fingerprint
    ]
    if rows:
        _clear_pending(db, session_id, FreshDecision(issuer_key, fingerprint), rows, now)


def _covered(db: sqlite3.Connection, decision: FreshDecision, row: sqlite3.Row, kind: str) -> bool:
    """Limit clearance to the files or run folder that the decision verified."""
    source = _pending_source(row)[1]
    if kind not in decision.kinds:
        return False
    if kind == "file" or not source:
        return True
    if kind == "run":
        return source == decision.run_key
    pins = row["source_pins_json"]
    if kind == "result":
        parent = db.execute(
            "SELECT source_pins_json FROM typed_results WHERE id = ?", (source.partition(":")[0],)
        ).fetchone()
        pins = parent[0] if parent is not None else "[]"
    folders = [p.get("folder") for p in json.loads(pins) if p.get("issuerKey") == decision.issuer]
    return any(
        decision.run_key == (None if folder is None else f"run:{decision.issuer}:{folder}")
        for folder in folders
    )


def accept_dispatched_decision(
    db: sqlite3.Connection, session_id: str, decision: FreshDecision, now: datetime
) -> None:
    """Clear pending sources covered by the decision for the successfully dispatched step."""
    rows = [
        row
        for row, kind in _pending_decisions(db, session_id, decision.issuer)
        if _covered(db, decision, row, kind)
    ]
    _clear_pending(db, session_id, decision, rows, now)
