"""Project IQ result notices and saved output with the same entitlement rules."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Container, Iterator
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
    all_by_message_id: dict[int, list[dict[str, Any]]] = field(default_factory=dict)

    @property
    def has_withholding(self) -> bool:
        return bool(self.withheld_result_ids or self.withheld_message_ids)

    @property
    def withheld_message_ids(self) -> frozenset[int]:
        return self.withheld_assistant_ids | self.withheld_prompt_ids


def project_event(
    db: sqlite3.Connection,
    event: chat.Event,
    *,
    entitled_issuers: Container[str] | None,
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
                    db,
                    rid,
                    entitled_issuers=entitled_issuers,
                    force_withheld=event.message_id in withheld_message_ids,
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


def _decode_meta_dict(db: sqlite3.Connection, key: str) -> tuple[bool, dict[str, object]]:
    if not workbench_schema.has_table(db, "meta"):
        return True, {}
    row = db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    if row is None:
        return True, {}
    try:
        decoded = json.loads(row[0])
    except (ValueError, TypeError, RecursionError):
        return False, {}
    return (True, decoded) if isinstance(decoded, dict) else (False, {})


def chain_binding_issuers(db: sqlite3.Connection, chain_id: str) -> frozenset[str] | None:
    """Return issuer keys bound to a chain, or None when binding metadata is unreadable."""
    ok_pins, pins = _decode_meta_dict(db, f"chain_readiness_pins:{chain_id}")
    ok_members, members = _decode_meta_dict(db, f"chain_topic_members:{chain_id}")
    if not ok_pins or not ok_members:
        return None
    keys = {key for key in pins if isinstance(key, str)}
    for refs in members.values():
        if not isinstance(refs, list) or any(not isinstance(key, str) for key in refs):
            return None
        keys.update(refs)
    return frozenset(keys)


def _chain_message_topics(db: sqlite3.Connection, session_id: str) -> Iterator[sqlite3.Row]:
    if not workbench_schema.has_table(db, "iq_chain_steps"):
        return
    yield from db.execute(
        """SELECT s.message_id, s.topic_key, s.chain_id FROM iq_chain_steps s
           JOIN iq_chains c ON c.id = s.chain_id
           WHERE c.session_id = ? AND s.message_id IS NOT NULL""",
        (session_id,),
    )
    if workbench_schema.has_workbench_tables(db):
        # A retry may replace the step's message ID. Retained prompts still bind to that step.
        yield from db.execute(
            """SELECT t.message_id, s.topic_key, s.chain_id FROM turn_inputs t
               JOIN messages m ON m.id = t.message_id
               JOIN iq_chain_steps s ON t.chain_step_ref = s.chain_id || ':' || s.idx
               JOIN iq_chains c ON c.id = s.chain_id AND c.session_id = m.session_id
               WHERE c.session_id = ?""",
            (session_id,),
        )


def _withheld_pinned_messages(
    db: sqlite3.Connection, session_id: str, entitled: Container[str]
) -> frozenset[int]:
    messages = {
        mid
        for mid, pins in db.execute(
            "SELECT id, pins FROM messages WHERE session_id = ? AND pins <> '[]'",
            (session_id,),
        )
        if any(pin.key not in entitled for pin in chat._pins(pins))
    }
    cache: dict[str, frozenset[str] | None] = {}
    for mid, topic, chain_id in _chain_message_topics(db, session_id):
        if chain_id not in cache:
            cache[chain_id] = chain_binding_issuers(db, chain_id)
        bound = cache[chain_id]
        is_issuer = bool(topic) and (
            topic[:3].casefold() == "id:" or topic[:5].casefold() == "name:"
        )
        if (
            (is_issuer and topic not in entitled)
            or bound is None
            or any(key not in entitled for key in bound)
        ):
            messages.add(mid)
    return frozenset(messages)


def session_entitlement_view(
    db: sqlite3.Connection,
    session_id: str,
    *,
    entitled_issuers: Container[str] | None,
    include_results: bool = True,
) -> SessionEntitlementView:
    pinned = (
        _withheld_pinned_messages(db, session_id, entitled_issuers)
        if entitled_issuers is not None
        else frozenset()
    )
    rows = typed_results.withheld_result_rows(
        db, session_id, entitled_issuers=entitled_issuers, withheld_messages=pinned
    )
    withheld = tuple(row["id"] for row in rows)
    assistants = pinned | {row["message_id"] for row in rows if row["message_id"] is not None}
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
        denied = frozenset(withheld)
        for rid, mid in db.execute(
            "SELECT id, message_id FROM typed_results WHERE session_id = ? ORDER BY created_at, id",
            (session_id,),
        ):
            projected = typed_results.project_for_actor(
                db, rid, entitled_issuers=entitled_issuers, force_withheld=rid in denied
            )
            if mid is None:
                view.pending_results.append(projected)
                continue
            primary = view.by_message_id.get(mid)
            if primary is not None:
                view.all_by_message_id.setdefault(mid, [primary]).append(projected)
            if primary is None or primary["available"] or not projected["available"]:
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
