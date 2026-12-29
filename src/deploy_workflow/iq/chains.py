"""IQ Slice 2 chain execution, recovery, and thesis-drift tracking."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from typing import Any

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq import (
    chat,
    cohort_compare,
    readiness,
    skill_prompts,
    skills_catalog,
    spend,
    turn_prepare,
    typed_results,
    view_first,
)
from deploy_workflow.iq import workbench_schema as workbench
from deploy_workflow.iq.chains_plan import (
    AdvanceRequest,
    AdvanceResult,
    Chain,
    ChainMode,
    ChainRevisionConflict,
    ChainSpec,
    ChainStep,
    PlannedChain,
    PlannedStep,
    StartResult,
    ThesisDrift,
    _validate_plan,
    advance_to_dict,
    chain_to_dict,
    hold_percent_text,
    plan_chain,
    plan_to_dict,
)

__all__ = [
    "AdvanceRequest",
    "AdvanceResult",
    "Chain",
    "ChainMode",
    "ChainRevisionConflict",
    "ChainSpec",
    "ChainStep",
    "PlannedChain",
    "PlannedStep",
    "StartResult",
    "ThesisDrift",
    "advance_next_step",
    "advance_to_dict",
    "chain_to_dict",
    "hold_percent_text",
    "on_step_finished",
    "plan_chain",
    "plan_to_dict",
    "recover_interrupted",
    "start_chain",
    "thesis_status",
]

_STEP_ENDS = frozenset({"ready", "refused", *chat._ANSWER_ENDS})
_TERMINAL = frozenset({"ready", "failed"})
_ACTIVE_STEP = frozenset({"queued", "running", "needs_you", "stopped"})
_RUNNABLE = frozenset({"queued", "needs_you", "stopped"})
_UP_CH = "UPDATE iq_chains SET state = ?, rev = ?, updated_at = ? WHERE id = ?"
_UP_ST = "UPDATE iq_chain_steps SET state = ? WHERE chain_id = ? AND idx = ?"
_UP_ST_C = "UPDATE iq_chain_steps SET state = ?, cause = ? WHERE chain_id = ? AND idx = ?"


@contextmanager
def _tx(db: sqlite3.Connection) -> Iterator[None]:
    if db.in_transaction:
        with chat._savepoint(db):
            yield
        return
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        db.rollback()
        raise
    db.commit()


def _to_step(r: sqlite3.Row) -> ChainStep:
    c, i, s, tk, dp, rq, st, m, h, cs = r
    d, q = tuple(json.loads(str(dp))), tuple(json.loads(str(rq)))
    tk_s, cs_s = None if tk is None else str(tk), None if cs is None else str(cs)
    m_i, h_i = None if m is None else int(m), None if h is None else int(h)
    return ChainStep(str(c), int(i), str(s), tk_s, d, q, str(st), m_i, h_i, cs_s)


def _load_chain(db: sqlite3.Connection, chain_id: str) -> Chain:
    row = db.execute("SELECT * FROM iq_chains WHERE id = ?", (chain_id,)).fetchone()
    if row is None:
        raise LookupError("Not found.")
    q = "SELECT * FROM iq_chain_steps WHERE chain_id = ? ORDER BY idx"
    ss = tuple(_to_step(r) for r in db.execute(q, (chain_id,)).fetchall())
    a, b, c, d, e, f, g, h, i, j, k = row
    tv = None if f is None else int(f)
    return Chain(str(a), str(b), int(c), str(d), e, tv, g, str(h), int(i), str(j), str(k), ss)


def _find_active(db: sqlite3.Connection, sid: str, plan_key: str) -> Chain | None:
    row = db.execute(
        "SELECT id FROM iq_chains WHERE session_id = ? AND plan_key = ? "
        "AND state NOT IN ('ready', 'failed')",
        (sid, plan_key),
    ).fetchone()
    return None if row is None else _load_chain(db, str(row[0]))


def start_chain(
    db: sqlite3.Connection,
    *,
    session_id: str,
    owner_id: int,
    plan: PlannedChain,
    now: datetime,
) -> StartResult:
    """Create a chain row or return the active chain matching `(session_id, plan_key)`."""
    sid, oid = view_first._vtext(session_id, "session_id"), view_first._pint(owner_id, "owner_id")
    steps = _validate_plan(plan)
    cohort_members = _plan_cohort_members(steps)
    ts = utc_text(now)
    with _tx(db):
        view_first._check_scope(db, oid, sid, None, plan.thesis_version_id)
        if (existing := _find_active(db, sid, plan.plan_key)) is not None:
            return StartResult(existing, False)
        cid, p, jd = uuid.uuid4().hex, plan, json.dumps
        cv = (cid, sid, oid, p.plan_key, p.mode, p.thesis_version_id, p.evidence_outcome, ts, ts)
        rows = [
            (cid, s.idx, s.skill_id, s.topic_key, jd(s.depends_on), jd(s.required_points))
            for s in steps
        ]
        try:
            q_st = "INSERT INTO iq_chain_steps VALUES(?,?,?,?,?,?,'queued',NULL,NULL,NULL)"
            with chat._savepoint(db):
                db.execute("INSERT INTO iq_chains VALUES(?,?,?,?,?,?,?,'queued',1,?,?)", cv)
                db.executemany(q_st, rows)
                if cohort_members:
                    db.execute(
                        "INSERT INTO meta (key, value) VALUES (?, ?)",
                        (typed_results.cohort_members_key(cid), jd(sorted(cohort_members))),
                    )
        except sqlite3.IntegrityError:
            if (winner := _find_active(db, sid, plan.plan_key)) is not None:
                return StartResult(winner, False)
            raise
        return StartResult(_load_chain(db, cid), True)


def _plan_cohort_members(steps: tuple[PlannedStep, ...]) -> tuple[str, ...]:
    if steps[-1].skill_id != cohort_compare.JOINT_SKILL:
        return ()
    topics = {step.topic_key for step in steps if step.topic_key is not None}
    members = tuple(sorted(topics))
    if any(not key.startswith("id:") or len(key) <= 3 for key in members):
        raise ValueError("Invalid canonical cohort members.")
    if cohort_compare.contains_desk_text(json.dumps(members)):
        raise ValueError("Invalid canonical cohort members.")
    return members


def _next_runnable(steps: tuple[ChainStep, ...]) -> ChainStep | None:
    for st in steps:
        if st.state in _RUNNABLE and all(steps[d].state == "ready" for d in st.depends_on):
            return st
    return None


AUTO_CONSUMED = "auto_adv_consumed:"


def auto_completion_pending(db: sqlite3.Connection, sid: str) -> bool:
    """Keep queue admission behind the latest Auto step's completion callback."""
    if not workbench.has_table(db, "iq_chain_steps"):
        return False
    return (
        db.execute(
            """SELECT 1 FROM iq_chains AS c
           JOIN iq_chain_steps AS s ON s.chain_id = c.id
           JOIN messages AS m ON m.id = s.message_id
           WHERE c.session_id = ?1 AND c.mode = 'auto' AND c.state = 'queued'
             AND s.state = 'ready' AND m.state = 'complete'
             AND m.id = (SELECT max(id) FROM messages WHERE session_id = ?1 AND role = 'assistant')
             AND NOT EXISTS (SELECT 1 FROM meta WHERE key = ?2 || c.id || ':' || m.id)
             AND NOT EXISTS (SELECT 1 FROM iq_chain_steps AS later
                             WHERE later.chain_id = c.id AND later.idx > s.idx
                               AND later.message_id IS NOT NULL)""",
            (sid, AUTO_CONSUMED),
        ).fetchone()
        is not None
    )


def reconcile_auto_completions(db: sqlite3.Connection, *, now: datetime) -> None:
    """Consume completions whose callbacks cannot survive a restart."""
    db.execute(
        """INSERT OR IGNORE INTO meta (key, value)
           SELECT ? || c.id || ':' || s.message_id, ?
           FROM iq_chains AS c JOIN iq_chain_steps AS s ON s.chain_id = c.id
           WHERE c.mode = 'auto' AND s.state = 'ready' AND s.message_id IS NOT NULL""",
        (AUTO_CONSUMED, utc_text(now)),
    )


def _step_subject_key(ch: Chain, step: ChainStep) -> str | None:
    if step.skill_id == cohort_compare.JOINT_SKILL:
        return cohort_compare.JOINT_SUBJECT
    return step.topic_key if len({s.topic_key for s in ch.steps if s.topic_key}) > 1 else None


def _clear_step_prompt(db: sqlite3.Connection, chain_id: str) -> None:
    db.execute("DELETE FROM meta WHERE key = ?", (f"chain_step_prompt:{chain_id}",))


def _pause_result(
    db: sqlite3.Connection, ch: Chain, step: ChainStep, missing: tuple[str, ...], ts: str
) -> AdvanceResult:
    if step.state not in ("needs_you", "stopped"):
        db.execute(_UP_ST, ("needs_you", ch.id, step.idx))
    db.execute(_UP_CH, ("needs_you", ch.rev + 1, ts, ch.id))
    ch2 = _load_chain(db, ch.id)
    cause = "view_first" if missing else "confirm"
    return AdvanceResult("needs_you", ch2, ch2.steps[step.idx], missing, cause, None, None)


def _step_display(name: str, chat_label: chat.Label, topic: str | None, req: AdvanceRequest) -> str:
    private = req.private_pick or any(p.label != "public" for p in req.pins)
    label = None if chat_label == "public" and private else topic
    return req.step_prompt or (f"{name} — {label}" if label else name)


def _joint_order(db: sqlite3.Connection, ch: Chain) -> dict[str, Any]:
    row = db.execute(
        """SELECT id, text FROM iq_view_first
           WHERE owner_id = ? AND session_id = ? AND chain_id = ? AND thesis_version_id IS ?
             AND subject_key = ? AND point = 'order_of_names' ORDER BY id DESC LIMIT 1""",
        (ch.owner_id, ch.session_id, ch.id, ch.thesis_version_id, cohort_compare.JOINT_SUBJECT),
    ).fetchone()
    if row is None or cohort_compare.contains_desk_text(row["text"]):
        raise cohort_compare.CohortOrderingError("Invalid cohort order of names.")
    return {"entryId": row["id"], "text": row["text"]}


def _joint_prompt(
    db: sqlite3.Connection, ch: Chain, step: ChainStep, req: AdvanceRequest
) -> tuple[turn_prepare.TurnPrompt, typed_results.JointAttempt]:
    order = _joint_order(db, ch)
    rows = typed_results.joint_parent_rows(db, ch.session_id, ch.id, step.depends_on)
    if tuple(row["idx"] for row in rows) != step.depends_on or any(
        row["step_id"] != f"step-{row['idx']}" for row in rows
    ):
        raise typed_results.StaleInputError("Cohort requires exactly one result per parent step.")
    parents = tuple(typed_results.JointParent.from_row(row) for row in rows)
    live = tuple(parent.pair() for parent in parents)
    expected = req.expected_parents
    if expected is not None and (len(expected) != len(live) or set(expected) != set(live)):
        raise typed_results.StaleInputError("Cohort parent inputs changed.")
    typed_results.assert_parent_versions_current(db, live)
    upstream = [pin.to_payload() for pin in parents]
    members = typed_results.chain_cohort_members(db, ch.id)
    if not members:
        raise typed_results.StaleInputError("Cohort members are unavailable.")
    typed_results.validate_joint_sources(members, rows)
    comparison = typed_results.joint_verified_comparison(parents, members)
    prompt = cohort_compare.build_joint_step_prompt(sorted(members), upstream, order, comparison)
    return (
        turn_prepare.TurnPrompt(
            "Compare issuers",
            prompt,
            (step.skill_id,),
            f"{ch.id}:{step.idx}",
            cos_enabled=False,
            web_enabled=False,
        ),
        typed_results.JointAttempt(parents, order),
    )


def _step_prompt(
    db: sqlite3.Connection, ch: Chain, step: ChainStep, req: AdvanceRequest, label: chat.Label
) -> tuple[turn_prepare.TurnPrompt, typed_results.JointAttempt | None]:
    if step.skill_id == cohort_compare.JOINT_SKILL:
        return _joint_prompt(db, ch, step, req)
    skill = skills_catalog.get_skill(step.skill_id)
    if workbench.has_workbench_tables(db):
        display = _step_display(skill.name, label, req.topic_label or step.topic_key, req)
        prompt = skill_prompts.prompt_for(skill.id, step.topic_key, user_text=req.step_prompt)
    else:
        display = prompt = req.step_prompt or f"/{step.skill_id} {step.topic_key or ''}".strip()
    return turn_prepare.TurnPrompt(display, prompt, (skill.id,), f"{ch.id}:{step.idx}"), None


def _send_step(
    db: sqlite3.Connection,
    ctx: tuple[spend.Spend, Chain, ChainStep],
    req: AdvanceRequest,
    now: datetime,
) -> AdvanceResult:
    sp, ch, step = ctx
    ts, sess = utc_text(now), chat.session(db, ch.session_id)
    prompt, joint = _step_prompt(db, ch, step, req, sess.label)
    prepared = turn_prepare.prepare_turn(
        db,
        sess,
        prompt,
        include_memory=joint is None,
        current_system=req.system,
        current_base_bytes=req.base_bytes,
        memory_allowed=req.memory_allowed,
    )
    sent = sp.send(
        db,
        sess,
        rev=sess.rev,
        text=prepared.prompt.display_text,
        pins=req.pins,
        private_pick=req.private_pick,
        accept_private=req.accept_private,
        seat_tokens=req.seat_tokens,
        flags=req.flags,
        now=now,
        prepared_bytes=prepared.prepared_bytes,
    )
    if isinstance(sent, spend.Refused):
        _clear_step_prompt(db, ch.id)
        can_refresh = (
            step.cause != "interrupted" and sent.cause != "interrupted" and step.cause != sent.cause
        )
        if step.state != "stopped" or can_refresh:
            db.execute(_UP_ST_C, ("stopped", sent.cause, ch.id, step.idx))
        ch_st, res_st, cause, a_id, h_id = "stopped", "refused", sent.cause, None, None
    else:
        turn_prepare.commit_prepared_in_tx(db, ch.session_id, sent.answer.id, prepared, now=now)
        if workbench.has_typed_result_tables(db):
            _remember_step_sources(db, ch, step, sent.answer)
        if joint is not None:
            joint.persist(db, ch.id, step.idx, sent.answer.id)
        if step.message_id is not None and step.message_id != sent.answer.id:
            turn_prepare.preserve_chain_step(
                db, step.message_id, step.skill_id, f"{ch.id}:{step.idx}", now=now
            )
        db.execute(
            "UPDATE iq_chain_steps SET state = 'running', message_id = ?, hold_id = ?, "
            "cause = NULL WHERE chain_id = ? AND idx = ?",
            (sent.answer.id, sent.hold.id, ch.id, step.idx),
        )
        ch_st, res_st, cause, a_id, h_id = "running", "running", None, sent.answer.id, sent.hold.id
    db.execute(_UP_CH, (ch_st, ch.rev + 1, ts, ch.id))
    ch2 = _load_chain(db, ch.id)
    return AdvanceResult(res_st, ch2, ch2.steps[step.idx], (), cause, a_id, h_id)


def advance_next_step(
    db: sqlite3.Connection, sp: spend.Spend, req: AdvanceRequest, *, now: datetime
) -> AdvanceResult:
    """Validate preconditions and advance at most one runnable step with one hold."""
    view_first._pint(req.rev, "rev")
    if req.confirm_step_idx is not None and type(req.confirm_step_idx) is not int:
        raise TypeError("confirm_step_idx must be an integer.")
    if req.step_prompt is not None:
        view_first._vtext(req.step_prompt, field="step_prompt")
    cid = view_first._vtext(req.chain_id, "chain_id")
    oid = view_first._pint(req.owner_id, "owner_id")
    ts = utc_text(now)
    with _tx(db):
        ch = _load_chain(db, cid)
        if ch.owner_id != oid:
            raise LookupError("Not found.")
        if ch.rev != req.rev:
            raise ChainRevisionConflict(ch.rev)
        busy = ch.state in _TERMINAL or any(s.state == "running" for s in ch.steps)
        if busy or (step := _next_runnable(ch.steps)) is None:
            return AdvanceResult(ch.state, ch, None, (), None, None, None)
        missing = view_first.missing_points(
            db,
            owner_id=ch.owner_id,
            required=step.required_points,
            session_id=ch.session_id,
            chain_id=ch.id,
            thesis_version_id=ch.thesis_version_id,
            subject_key=_step_subject_key(ch, step),
        )
        if missing or (ch.mode == "grill" and req.confirm_step_idx != step.idx):
            return _pause_result(db, ch, step, missing, ts)
        return _send_step(db, (sp, ch, step), req, now)


def _aggregate_state(mode: ChainMode, steps: tuple[ChainStep, ...]) -> str:
    if all(s.state == "ready" for s in steps):
        return "ready"
    if any(s.state == "failed" for s in steps) and not any(s.state in _ACTIVE_STEP for s in steps):
        return "failed"
    for st in ("running", "stopped", "needs_you"):
        if any(s.state == st for s in steps):
            return st
    return "needs_you" if mode == "guided" and _next_runnable(steps) else "queued"


def _block_dependents(
    db: sqlite3.Connection, chain_id: str, failed_idx: int, steps: tuple[ChainStep, ...]
) -> None:
    blocked, changed = {failed_idx}, True
    while changed:
        changed = False
        for s in steps:
            hit = any(d in blocked for d in s.depends_on)
            if s.idx not in blocked and s.state in _RUNNABLE and hit:
                blocked.add(s.idx)
                db.execute(_UP_ST, ("blocked", chain_id, s.idx))
                changed = True


def step_parent_results(
    db: sqlite3.Connection, chain: Chain, step: ChainStep
) -> Iterator[sqlite3.Row]:
    if not step.depends_on or not workbench.has_typed_result_tables(db):
        return
    yield from db.execute(
        """SELECT r.id, r.step_id, r.result_version, r.review_state FROM typed_results r
           JOIN iq_chain_steps s ON s.chain_id = r.chain_id AND s.message_id = r.message_id
           WHERE s.chain_id = ? AND s.idx IN (SELECT value FROM json_each(?))
             AND r.kind = 'step_output' ORDER BY s.idx, r.created_at, r.id""",
        (chain.id, json.dumps(step.depends_on)),
    )


def _step_sources(
    db: sqlite3.Connection, chain: Chain, step: ChainStep, pins: tuple[chat.Pin, ...]
) -> dict[str, dict[str, Any]]:
    cid = chain.id
    bindings = readiness._read_meta(db, f"chain_readiness_pins:{cid}") or {}
    receipts = readiness._read_meta(db, f"chain_readiness_receipts:{cid}") or {}
    members = readiness._read_meta(db, f"chain_topic_members:{cid}") or {}
    topic = step.topic_key
    if topic is None:
        keys = sorted(typed_results.chain_cohort_members(db, cid))
    else:
        own_issuer = (
            topic in bindings or topic[:3].casefold() == "id:" or topic[:5].casefold() == "name:"
        )
        keys = members.get(topic, [topic] if own_issuer else [p.key for p in pins])
    by_key = {p.key: p for p in pins}
    return {
        key: (readiness.load_snapshot(db, receipts[key]) if key in receipts else None)
        or (dict(bindings[key]) if key in bindings else {})
        | (
            {"folder": pin.run, "digest": pin.digest, "label": pin.label}
            if (pin := by_key.get(key)) is not None
            else {}
        )
        for key in keys
    }


def _source_edges(
    sid: str, step_id: str, sources: dict[str, dict[str, Any]]
) -> list[typed_results.SourceEdge]:
    edges = []
    files_bound = False
    for issuer, source in sources.items():
        if (folder := source.get("folder")) is not None:
            edges.append(
                typed_results.SourceEdge(
                    "step",
                    step_id,
                    "run",
                    f"run:{issuer}:{folder}",
                    typed_results.run_snapshot_fingerprint(source),
                )
            )
        if not files_bound and "files" in source:
            edges.append(
                typed_results.SourceEdge(
                    "step",
                    step_id,
                    "file",
                    f"session_files:{sid}",
                    typed_results.files_snapshot_fingerprint(source["files"]),
                )
            )
            files_bound = True
    return edges


def _step_source_key(mid: int) -> str:
    return f"typed_result_step_start:{mid}"


def _remember_step_sources(
    db: sqlite3.Connection, chain: Chain, step: ChainStep, answer: chat.Message
) -> None:
    sources = _step_sources(db, chain, step, answer.pins)
    edges = _source_edges(chain.session_id, f"step-{step.idx}", sources)
    observed = typed_results.source_generations(db, edges)
    parents = {
        row["id"]: str(row["result_version"]) for row in step_parent_results(db, chain, step)
    }
    if observed or parents:
        db.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            (_step_source_key(answer.id), json.dumps({"observed": observed, "parents": parents})),
        )


def _readiness_dimensions(
    db: sqlite3.Connection, receipt_ids: Mapping[str, str]
) -> dict[str, dict[str, str]]:
    by_issuer: dict[str, dict[str, str]] = {}
    for issuer, rid in receipt_ids.items():
        if (receipt := readiness._read_meta(db, readiness._PREFIX + rid)) is None:
            continue
        query = receipt["query"]
        dimensions = {
            field: value
            for field in ("period", "event", "eventDate", "termsVersion", "instrument")
            if (value := query.get(field)) is not None
        }
        if dimensions:
            by_issuer[issuer] = dimensions
    return by_issuer


def _record_step_result(
    db: sqlite3.Connection, chain: Chain, step: ChainStep, mid: int, now: datetime
) -> None:
    answer = db.execute("SELECT body, pins FROM messages WHERE id = ?", (mid,)).fetchone()
    label = chat.session(db, chain.session_id).label
    step_id = f"step-{step.idx}"
    sources = _step_sources(db, chain, step, chat._pins(answer["pins"]))
    pins = [
        {
            "issuerKey": issuer,
            "folder": source.get("folder"),
            "digest": source.get("digest"),
            "label": source.get("label") or label,
            "asOf": source.get("as_of"),
            "termsVersion": source.get("terms_version"),
        }
        for issuer, source in sources.items()
    ]
    edges = _source_edges(chain.session_id, step_id, sources)
    at_start = readiness._read_meta(db, _step_source_key(mid)) or {}
    changes = typed_results.observed_source_changes(db, edges, at_start.get("observed", {}))
    parents = at_start.get("parents", {})
    for row in step_parent_results(db, chain, step):
        edge = typed_results.parent_result_edge(step_id, row)
        edges.append(replace(edge, pinned_version=parents.get(row["id"], edge.pinned_version)))
        if (change := typed_results.stale_parent_change(edge, row)) is not None:
            changes.append(change)
    payload = {"body": answer["body"]}
    receipts = readiness._read_meta(db, f"chain_readiness_receipts:{chain.id}") or {}
    by_issuer = _readiness_dimensions(
        db, {key: receipts[key] for key in sources if key in receipts}
    )
    if by_issuer:
        # Aggregate steps can have different checked dimensions for each issuer.
        payload["dimensions"] = next(iter(by_issuer.values())) if len(sources) == 1 else by_issuer
    result = typed_results.ResultInput(
        chain.session_id,
        "step_output",
        payload,
        pins,
        message_id=mid,
        chain_id=chain.id,
        step_id=step_id,
        label=label,
    )
    typed_results.record_result(db, result, edges=edges, now=now, changes=changes)


def _joint_second_stage(steps: tuple[ChainStep, ...]) -> tuple[ChainStep, ...]:
    first = {step.topic_key: step.idx for step in steps if not step.depends_on}
    second = tuple(step for step in steps if step.depends_on)
    if (
        len(steps) == 6
        and len(first) == 3
        and None not in first
        and {step.topic_key for step in second} == first.keys()
        and all(step.depends_on == (first[step.topic_key],) for step in second)
    ):
        return second
    return ()


def _record_chain_joint(db: sqlite3.Connection, chain: Chain, now: datetime) -> None:
    second = _joint_second_stage(chain.steps)
    if not second:
        return
    if (
        db.execute(
            "SELECT 1 FROM typed_results WHERE chain_id = ? AND step_id = 'W-J'", (chain.id,)
        ).fetchone()
        is not None
    ):
        return
    rows = db.execute(
        """SELECT message_id, id FROM typed_results
           WHERE chain_id = ? AND kind = 'step_output'
             AND message_id IN (SELECT value FROM json_each(?))
           ORDER BY created_at, id""",
        (chain.id, json.dumps([step.message_id for step in second])),
    )
    results = dict(rows)
    if len(results) == 3:
        parents = [results[step.message_id] for step in second]
        typed_results.record_pending_joint_dependency(
            db, chain.session_id, chain.id, parents, now=now
        )


def _complete_joint(
    db: sqlite3.Connection, chain: Chain, step: ChainStep, mid: int, now: datetime
) -> bool:
    try:
        answer = db.execute("SELECT body, pins FROM messages WHERE id = ?", (mid,)).fetchone()
        sources = _step_sources(db, chain, step, chat._pins(answer["pins"]))
        label = chat.session(db, chain.session_id).label
        pins = [
            {
                "issuerKey": issuer,
                "folder": source.get("folder"),
                "digest": source.get("digest"),
                "label": source.get("label") or label,
            }
            for issuer, source in sources.items()
        ]
        step_id = cohort_compare.JOINT_STEP
        result = typed_results.ResultInput(
            chain.session_id,
            "comparison",
            {"answer": answer["body"]},
            pins,
            message_id=mid,
            chain_id=chain.id,
            step_id=step_id,
            label=label,
        )
        edges = _source_edges(chain.session_id, step_id, sources)
        observed = (readiness._read_meta(db, _step_source_key(mid)) or {}).get("observed", {})
        if not isinstance(observed, dict):
            raise typed_results.StaleInputError("Invalid joint source metadata.")
        changes = typed_results.observed_source_changes(db, edges, observed)
        typed_results.record_joint_comparison(
            db,
            result,
            step,
            now=now,
            sources=typed_results.JointSources(edges, changes),
        )
    except (ValueError, TypeError, KeyError, RecursionError):
        # Attempt metadata can be invalid independently of the settled turn.
        return False
    return True


def _finish_step_state(
    db: sqlite3.Connection, chain: Chain, step: ChainStep, end_state: str, now: datetime
) -> tuple[str, str | None]:
    mid = step.message_id
    if end_state in ("ready", "complete"):
        if step.skill_id == cohort_compare.JOINT_SKILL and (
            mid is None or not _complete_joint(db, chain, step, mid, now)
        ):
            return "failed", "invalid_parent_pins"
        return "ready", None
    if end_state == "interrupted":
        return "stopped", "interrupted"
    row = db.execute("SELECT cause FROM messages WHERE id = ?", (mid,)).fetchone()
    cause = row[0] if row is not None else None
    return "failed", str(cause) if cause is not None else (
        None if end_state == "failed" else end_state
    )


def on_step_finished(
    db: sqlite3.Connection, message_id: int, end_state: str, *, now: datetime
) -> Chain | None:
    """Record step completion/failure/stop, block dependents on failure, and update chain."""
    mid = view_first._pint(message_id, "message_id")
    if not isinstance(end_state, str):
        raise TypeError("end_state must be a string.")
    if end_state not in _STEP_ENDS:
        raise ValueError(f"Unsupported step end state: {end_state}")
    ts = utc_text(now)
    with _tx(db):
        row = db.execute(
            "SELECT chain_id, idx, state FROM iq_chain_steps WHERE message_id = ?", (mid,)
        ).fetchone()
        if row is None:
            return None
        cid, idx, cur = str(row[0]), int(row[1]), str(row[2])
        if cur != "running":
            return _load_chain(db, cid)
        before = _load_chain(db, cid)
        step = before.steps[idx]
        step_state, cause = _finish_step_state(db, before, step, end_state, now)
        db.execute(_UP_ST_C, (step_state, cause, cid, idx))
        ch = _load_chain(db, cid)
        if step_state == "failed":
            _clear_step_prompt(db, cid)
            _block_dependents(db, cid, idx, ch.steps)
            ch = _load_chain(db, cid)
        state = _aggregate_state(ch.mode, ch.steps)
        if (
            step_state == "ready"
            and step.skill_id != cohort_compare.JOINT_SKILL
            and workbench.has_typed_result_tables(db)
        ):
            _record_step_result(db, ch, ch.steps[idx], mid, now)
            if state == "ready":
                _record_chain_joint(db, ch, now)
        if state == "ready":
            _clear_step_prompt(db, cid)
        # Interrupted attempts retain their own pins across retries.
        if step.skill_id == cohort_compare.JOINT_SKILL and step_state != "stopped":
            typed_results.JointAttempt.discard(db, cid, idx, mid)
        db.execute("DELETE FROM meta WHERE key = ?", (_step_source_key(mid),))
        db.execute(_UP_CH, (state, ch.rev + 1, ts, cid))
        return _load_chain(db, cid)


def recover_interrupted(
    db: sqlite3.Connection, message_ids: Sequence[int], *, now: datetime
) -> tuple[Chain, ...]:
    """Mark interrupted running steps `'stopped'` with `cause='interrupted'`."""
    if isinstance(message_ids, str | bytes | bytearray | memoryview):
        raise TypeError("message_ids must be a sequence of integers.")
    mids = tuple(view_first._pint(m, "message_id") for m in message_ids)
    ts = utc_text(now)
    touched: dict[str, None] = {}
    with _tx(db):
        for mid in mids:
            row = db.execute(
                "SELECT chain_id,idx FROM iq_chain_steps WHERE message_id=? AND state='running'",
                (mid,),
            ).fetchone()
            if row is not None:
                cid, idx = str(row[0]), int(row[1])
                db.execute(_UP_ST_C, ("stopped", "interrupted", cid, idx))
                db.execute("DELETE FROM meta WHERE key = ?", (_step_source_key(mid),))
                touched[cid] = None
        for cid in touched:
            ch = _load_chain(db, cid)
            if ch.state not in _TERMINAL:
                db.execute(_UP_CH, ("stopped", ch.rev + 1, ts, cid))
        return tuple(_load_chain(db, cid) for cid in touched)


def thesis_status(db: sqlite3.Connection, chain: Chain) -> ThesisDrift | None:
    """Compare a chain's pinned thesis version against the latest version of that idea."""
    oid = view_first._pint(chain.owner_id, "owner_id")
    if chain.thesis_version_id is None:
        return None
    tv_id = view_first._pint(chain.thesis_version_id, "thesis_version_id")
    row = db.execute(
        "SELECT tv.n,(SELECT max(n) FROM thesis_versions WHERE idea_id=tv.idea_id) "
        "FROM thesis_versions tv JOIN ideas i ON i.id=tv.idea_id WHERE tv.id=? AND i.owner_id=?",
        (tv_id, oid),
    ).fetchone()
    if row is None:
        return None
    pn = int(row[0])
    ln = pn if row[1] is None else int(row[1])
    return ThesisDrift(pn, ln, ln > pn, f"written against version {pn}" if ln > pn else None)
