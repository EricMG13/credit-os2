"""Project IQ result notices and saved output with the same entitlement rules."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from typing import Any

from deploy_workflow.iq import chat, typed_results, workbench_schema


@dataclass
class SessionEntitlementView:
    withheld_result_ids: tuple[str, ...] = ()
    withheld_assistant_ids: frozenset[int] = frozenset()
    withheld_prompt_ids: frozenset[int] = frozenset()
    by_message_id: dict[int, dict[str, Any]] = field(default_factory=dict)
    pending_results: list[dict[str, Any]] = field(default_factory=list)

    @property
    def withheld_message_ids(self) -> frozenset[int]:
        return self.withheld_assistant_ids | self.withheld_prompt_ids


def project_event(
    db: sqlite3.Connection,
    event: chat.Event,
    *,
    entitled_issuers: frozenset[str] | None,
    replayed: bool,
    withheld_message_ids: frozenset[int],
) -> dict[str, Any]:
    body = event.body
    if event.kind == "notice" and body.lstrip().startswith("{"):
        try:
            ref = json.loads(body)
        except (ValueError, RecursionError):
            ref = None
        match ref:
            case {"type": "typed_result_ref", "resultId": str(rid), "resultVersion": int(v)} if (
                type(v) is int
            ):
                projected = typed_results.project_for_actor(
                    db, rid, entitled_issuers=entitled_issuers
                )
                if not projected:
                    projected = {
                        "schemaVersion": 1,
                        "resultId": rid,
                        "resultVersion": v,
                        "available": False,
                        "status": "unavailable",
                    }
                return {
                    "seq": event.seq,
                    "messageId": event.message_id,
                    "kind": "typed_result",
                    "replayed": replayed,
                    "body": json.dumps(projected, separators=(",", ":"), sort_keys=True),
                }
    if event.kind == "delta" and event.message_id in withheld_message_ids:
        body = ""
    return {"seq": event.seq, "messageId": event.message_id, "kind": event.kind, "body": body}


def session_entitlement_view(
    db: sqlite3.Connection,
    session_id: str,
    *,
    entitled_issuers: frozenset[str] | None,
    include_results: bool = True,
) -> SessionEntitlementView:
    kwargs = {"entitled_issuers": entitled_issuers}
    withheld = typed_results.withheld_result_ids_for_session(db, session_id, **kwargs)
    assistants = typed_results.withheld_message_ids_for_session(db, session_id, **kwargs)
    prompts: frozenset[int] = frozenset()
    if assistants and workbench_schema.has_workbench_tables(db):
        prompts = frozenset(
            row["prompt_id"]
            for row in db.execute(
                """SELECT a.id AS answer_id, p.id AS prompt_id
                   FROM turn_inputs t JOIN messages a ON a.id = t.message_id
                   JOIN messages p ON p.session_id = a.session_id AND p.seq = a.seq - 1
                   WHERE a.session_id = ? AND p.role = 'analyst'
                     AND t.chain_step_ref IS NOT NULL""",
                (session_id,),
            )
            if row["answer_id"] in assistants
        )
    view = SessionEntitlementView(withheld, assistants, prompts)
    if include_results and workbench_schema.has_typed_result_tables(db):
        for rid, mid in db.execute(
            "SELECT id, message_id FROM typed_results WHERE session_id = ? ORDER BY created_at, id",
            (session_id,),
        ):
            projected = typed_results.project_for_actor(db, rid, **kwargs)
            if mid is None:
                view.pending_results.append(projected)
            elif (
                view.by_message_id.get(mid, {}).get("available", True) or not projected["available"]
            ):
                view.by_message_id[mid] = projected
    return view


def redact_title_if_withheld(
    db: sqlite3.Connection, session_id: str, title: str | None, *, has_withheld_results: bool
) -> str | None:
    if has_withheld_results and title_source(db, session_id) == "auto":
        return "Unavailable"
    return title


def title_source(db: sqlite3.Connection, session_id: str) -> str | None:
    if not workbench_schema.has_workbench_tables(db):
        return None
    row = db.execute(
        "SELECT source FROM session_titles WHERE session_id = ?", (session_id,)
    ).fetchone()
    return str(row[0]) if row is not None else None
