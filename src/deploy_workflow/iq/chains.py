"""IQ Slice 2 chain planning, execution, recovery, and thesis-drift tracking."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from typing import Any, Literal, NamedTuple

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq import chat, skills_catalog, spend, view_first
from deploy_workflow.iq.evidence import EvidenceOutcome

ChainMode = Literal["auto", "guided", "grill"]
_MODES = frozenset({"auto", "guided", "grill"})
_OUTCOMES = frozenset({"use_run", "use_run_with_gap", "use_files", "draft_run"})
_TERMINAL = frozenset({"ready", "failed"})
_ACTIVE_STEP = frozenset({"queued", "running", "needs_you", "stopped"})
_RUNNABLE = frozenset({"queued", "needs_you", "stopped"})
_UP_CH = "UPDATE iq_chains SET state = ?, rev = ?, updated_at = ? WHERE id = ?"
_UP_ST = "UPDATE iq_chain_steps SET state = ? WHERE chain_id = ? AND idx = ?"
_UP_ST_C = "UPDATE iq_chain_steps SET state = ?, cause = ? WHERE chain_id = ? AND idx = ?"
_SEL_CH = (
    "SELECT id, session_id, owner_id, plan_key, mode, thesis_version_id, "
    "evidence_outcome, state, rev, created_at, updated_at FROM iq_chains WHERE id = ?"
)
_SEL_ST = (
    "SELECT chain_id, idx, skill_id, topic_key, depends_on, required_points, "
    "state, message_id, hold_id, cause FROM iq_chain_steps WHERE chain_id = ? ORDER BY idx"
)
_INS_CH = (
    "INSERT INTO iq_chains (id, session_id, owner_id, plan_key, mode, thesis_version_id, "
    "evidence_outcome, state, rev, created_at, updated_at) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', 1, ?, ?)"
)
_INS_ST = (
    "INSERT INTO iq_chain_steps (chain_id, idx, skill_id, topic_key, depends_on, "
    "required_points, state, message_id, hold_id, cause) "
    "VALUES (?, ?, ?, ?, ?, ?, 'queued', NULL, NULL, NULL)"
)
_P_KEYS = "planKey,mode,thesisVersionId,evidenceOutcome,holdPercent,fitsBudget".split(",")
_C_KEYS = (
    "id,sessionId,ownerId,planKey,mode,thesisVersionId,"
    "evidenceOutcome,state,rev,createdAt,updatedAt"
).split(",")
_D_KEYS = "pinnedN,latestN,stale,label".split(",")
_S_KEYS = "idx,skillId,topicKey,dependsOn,requiredPoints".split(",")
_A_KEYS = "status,chain,stepIdx,missingPoints,cause,messageId,holdId".split(",")


class ChainRevisionConflict(ValueError):
    """Raised when a caller supplies a stale chain revision."""

    def __init__(self, rev: int) -> None:
        super().__init__(f"Revision conflict; current revision is {rev}.")
        self.rev = rev


class PlannedStep(NamedTuple):
    idx: int
    skill_id: str
    topic_key: str
    depends_on: tuple[int, ...]
    required_points: tuple[str, ...]
    step_hold_percent: str | None


class PlannedChain(NamedTuple):
    plan_key: str
    mode: ChainMode
    thesis_version_id: int | None
    evidence_outcome: EvidenceOutcome
    steps: tuple[PlannedStep, ...]
    hold_percent: str | None
    fits_budget: bool


class ChainStep(NamedTuple):
    chain_id: str
    idx: int
    skill_id: str
    topic_key: str | None
    depends_on: tuple[int, ...]
    required_points: tuple[str, ...]
    state: str
    message_id: int | None
    hold_id: int | None
    cause: str | None


class Chain(NamedTuple):
    id: str
    session_id: str
    owner_id: int
    plan_key: str
    mode: ChainMode
    thesis_version_id: int | None
    evidence_outcome: EvidenceOutcome
    state: str
    rev: int
    created_at: str
    updated_at: str
    steps: tuple[ChainStep, ...]


StartResult = NamedTuple("StartResult", [("chain", Chain), ("created", bool)])
ThesisDrift = NamedTuple(
    "ThesisDrift", [("pinned_n", int), ("latest_n", int), ("stale", bool), ("label", str | None)]
)


class AdvanceResult(NamedTuple):
    status: str
    chain: Chain
    step: ChainStep | None
    missing_points: tuple[str, ...]
    cause: str | None
    message_id: int | None
    hold_id: int | None


@dataclass(frozen=True)
class ChainSpec:
    skill_ids: Sequence[str]
    topics: Sequence[str]
    mode: ChainMode
    per_step_usd: Decimal
    budget_usd: Decimal | None
    thesis_version_id: int | None = None
    evidence_outcome: EvidenceOutcome = "use_run"


@dataclass(frozen=True)
class AdvanceRequest:
    chain_id: str
    owner_id: int
    rev: int
    pins: Sequence[chat.Pin] = ()
    private_pick: bool = False
    accept_private: bool = False
    seat_tokens: int | None = None
    confirm_step_idx: int | None = None
    step_prompt: str | None = None


def hold_percent_text(planned_usd: Decimal, budget_usd: Decimal | None) -> str | None:
    """Format exact ceiling hold percentage to 0.1%, or None if no positive budget."""
    if not isinstance(planned_usd, Decimal):
        raise TypeError("Planned amount must be a Decimal.")
    if not planned_usd.is_finite() or planned_usd < 0:
        raise ValueError("Planned amount must be finite and non-negative.")
    if budget_usd is not None and not isinstance(budget_usd, Decimal):
        raise TypeError("Budget amount must be a Decimal or None.")
    if budget_usd is None or not budget_usd.is_finite() or budget_usd <= 0:
        return None
    tenths = math.ceil(Fraction(planned_usd) * 1000 / Fraction(budget_usd))
    return f"{tenths // 10}.{tenths % 10}%"


def _expand_steps(
    skill_ids: Sequence[str], clean_topics: tuple[str, ...], step_pct: str | None
) -> tuple[PlannedStep, ...]:
    steps: list[PlannedStep] = []
    prev_all: tuple[int, ...] = ()
    prev_by_topic: dict[str, int] = {}
    for raw_sid in skill_ids:
        sid = view_first._vtext(raw_sid, "skill_id")
        try:
            sk = skills_catalog.get_skill(sid)
        except (KeyError, LookupError) as exc:
            raise ValueError(f"Unknown skill: {sid}") from exc
        if not sk.available or sk.topic_scope == "many":
            raise ValueError(sk.unavailable_reason or f"Unavailable skill: {sid}")
        if sk.topic_scope == "one" and not clean_topics:
            raise ValueError("At least one topic is required for per-topic skills.")
        targets = clean_topics if sk.topic_scope == "one" else ("*",)
        cur_idxs: list[int] = []
        next_by_topic: dict[str, int] = {}
        for topic in targets:
            idx = len(steps)
            deps = (prev_by_topic[topic],) if topic in prev_by_topic else prev_all
            steps.append(PlannedStep(idx, sid, topic, deps, sk.view_first_points, step_pct))
            cur_idxs.append(idx)
            next_by_topic[topic] = idx
        prev_all, prev_by_topic = tuple(cur_idxs), next_by_topic
    return tuple(steps)


def plan_chain(spec: ChainSpec) -> PlannedChain:
    """Validate and deterministically expand skills and topics into a chain plan."""
    if spec.mode not in _MODES or spec.evidence_outcome not in _OUTCOMES or not spec.skill_ids:
        raise ValueError("Invalid chain mode, evidence outcome, or empty skills.")
    tv_id = (
        None
        if spec.thesis_version_id is None
        else view_first._pint(spec.thesis_version_id, "thesis_version_id")
    )
    topics = tuple(dict.fromkeys(view_first._vtext(t, "topic") for t in spec.topics))
    step_pct = hold_percent_text(spec.per_step_usd, spec.budget_usd)
    steps = _expand_steps(spec.skill_ids, topics, step_pct)
    total_usd = spec.per_step_usd * len(steps)
    hold_pct = hold_percent_text(total_usd, spec.budget_usd)
    fits = spec.budget_usd is None or (
        spec.budget_usd.is_finite() and spec.budget_usd > 0 and total_usd <= spec.budget_usd
    )
    canon_obj = {
        "skills": [s.skill_id for s in steps],
        "topics": list(topics),
        "mode": spec.mode,
        "thesis_version_id": tv_id,
        "evidence_outcome": spec.evidence_outcome,
    }
    key = hashlib.sha256(
        json.dumps(canon_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return PlannedChain(key, spec.mode, tv_id, spec.evidence_outcome, steps, hold_pct, fits)


def _step_base(s: PlannedStep | ChainStep) -> dict[str, Any]:
    vals = (s.idx, s.skill_id, s.topic_key, list(s.depends_on), list(s.required_points))
    return dict(zip(_S_KEYS, vals, strict=True))


def plan_to_dict(plan: PlannedChain) -> dict[str, Any]:
    """Serialize a chain plan without any USD/currency fields."""
    out: dict[str, Any] = dict(zip(_P_KEYS, plan[:2] + plan[2:4] + plan[5:7], strict=True))
    out["steps"] = [_step_base(s) | {"stepHoldPercent": s.step_hold_percent} for s in plan.steps]
    return out


def chain_to_dict(chain: Chain, *, drift: ThesisDrift | None = None) -> dict[str, Any]:
    """Serialize a persisted chain status payload without any USD/currency fields."""
    out: dict[str, Any] = dict(zip(_C_KEYS, chain[:11], strict=True))
    out["steps"] = [
        _step_base(s)
        | {"state": s.state, "messageId": s.message_id, "holdId": s.hold_id, "cause": s.cause}
        for s in chain.steps
    ]
    if drift is not None:
        out["thesisDrift"] = dict(zip(_D_KEYS, drift, strict=True))
    return out


def advance_to_dict(r: AdvanceResult) -> dict[str, Any]:
    """Serialize a step-advance outcome without any USD/currency fields."""
    cd, si = chain_to_dict(r.chain), None if r.step is None else r.step.idx
    vals = (r.status, cd, si, list(r.missing_points), r.cause, r.message_id, r.hold_id)
    return dict(zip(_A_KEYS, vals, strict=True))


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


def _oi(v: Any) -> int | None:
    return None if v is None else int(v)


def _os(v: Any) -> str | None:
    return None if v is None else str(v)


def _to_step(r: sqlite3.Row) -> ChainStep:
    c, i, s, tk, dp, rq, st, m, h, cs = r
    d, q = tuple(json.loads(str(dp))), tuple(json.loads(str(rq)))
    return ChainStep(str(c), int(i), str(s), _os(tk), d, q, str(st), _oi(m), _oi(h), _os(cs))


def _load_chain(db: sqlite3.Connection, chain_id: str) -> Chain:
    row = db.execute(_SEL_CH, (chain_id,)).fetchone()
    if row is None:
        raise LookupError("Not found.")
    ss = tuple(_to_step(r) for r in db.execute(_SEL_ST, (chain_id,)).fetchall())
    a, b, c, d, e, f, g, h, i, j, k = row
    return Chain(str(a), str(b), int(c), str(d), e, _oi(f), g, str(h), int(i), str(j), str(k), ss)


def _load_for_owner(db: sqlite3.Connection, chain_id: str, owner_id: int) -> Chain:
    cid, oid = view_first._vtext(chain_id, "chain_id"), view_first._pint(owner_id, "owner_id")
    ch = _load_chain(db, cid)
    if ch.owner_id != oid:
        raise LookupError("Not found.")
    return ch


def start_chain(
    db: sqlite3.Connection, *, session_id: str, owner_id: int, plan: PlannedChain, now: datetime
) -> StartResult:
    """Create a chain row or return the active chain matching `(session_id, plan_key)`."""
    sid, oid = view_first._vtext(session_id, "session_id"), view_first._pint(owner_id, "owner_id")
    ts = utc_text(now)
    with _tx(db):
        srow = db.execute("SELECT owner_id FROM sessions WHERE id = ?", (sid,)).fetchone()
        if srow is None or int(srow[0]) != oid:
            raise LookupError("Not found.")
        if plan.thesis_version_id is not None:
            view_first._check_scope(db, oid, None, None, plan.thesis_version_id)
        existing = db.execute(
            "SELECT id FROM iq_chains WHERE session_id = ? AND plan_key = ? "
            "AND state NOT IN ('ready', 'failed')",
            (sid, plan.plan_key),
        ).fetchone()
        if existing is not None:
            return StartResult(_load_chain(db, str(existing[0])), False)
        cid, p, jd = uuid.uuid4().hex, plan, json.dumps
        cv = (cid, sid, oid, p.plan_key, p.mode, p.thesis_version_id, p.evidence_outcome, ts, ts)
        db.execute(_INS_CH, cv)
        rows = [
            (cid, s.idx, s.skill_id, s.topic_key, jd(s.depends_on), jd(s.required_points))
            for s in p.steps
        ]
        db.executemany(_INS_ST, rows)
        return StartResult(_load_chain(db, cid), True)


def _next_runnable(steps: tuple[ChainStep, ...]) -> ChainStep | None:
    for st in steps:
        if st.state in _RUNNABLE and all(steps[d].state == "ready" for d in st.depends_on):
            return st
    return None


def _pause_result(
    db: sqlite3.Connection, ch: Chain, step: ChainStep, missing: tuple[str, ...], ts: str
) -> AdvanceResult:
    if step.state != "needs_you":
        db.execute(_UP_ST, ("needs_you", ch.id, step.idx))
    db.execute(_UP_CH, ("needs_you", ch.rev + 1, ts, ch.id))
    ch2 = _load_chain(db, ch.id)
    cause = "view_first" if missing else "confirm"
    return AdvanceResult("needs_you", ch2, ch2.steps[step.idx], missing, cause, None, None)


def _send_step(
    db: sqlite3.Connection,
    sp: spend.Spend,
    ctx: tuple[Chain, ChainStep],
    req: AdvanceRequest,
    now: datetime,
) -> AdvanceResult:
    ch, step = ctx
    ts, sess = utc_text(now), chat.session(db, ch.session_id)
    prompt = req.step_prompt or f"/{step.skill_id} {step.topic_key or ''}".strip()
    sent = sp.send(
        db,
        sess,
        rev=sess.rev,
        text=prompt,
        pins=req.pins,
        private_pick=req.private_pick,
        accept_private=req.accept_private,
        seat_tokens=req.seat_tokens,
        now=now,
    )
    if isinstance(sent, spend.Refused):
        if step.state != "stopped":
            db.execute(_UP_ST_C, ("stopped", sent.cause, ch.id, step.idx))
        db.execute(_UP_CH, ("stopped", ch.rev + 1, ts, ch.id))
        ch2 = _load_chain(db, ch.id)
        return AdvanceResult("refused", ch2, ch2.steps[step.idx], (), sent.cause, None, None)
    db.execute(
        "UPDATE iq_chain_steps SET state = 'running', message_id = ?, hold_id = ?, "
        "cause = NULL WHERE chain_id = ? AND idx = ?",
        (sent.answer.id, sent.hold.id, ch.id, step.idx),
    )
    db.execute(_UP_CH, ("running", ch.rev + 1, ts, ch.id))
    ch2 = _load_chain(db, ch.id)
    st2 = ch2.steps[step.idx]
    return AdvanceResult("running", ch2, st2, (), None, sent.answer.id, sent.hold.id)


def advance_next_step(
    db: sqlite3.Connection, sp: spend.Spend, req: AdvanceRequest, *, now: datetime
) -> AdvanceResult:
    """Validate preconditions and advance at most one runnable step with one hold."""
    if isinstance(req.rev, bool) or not isinstance(req.rev, int) or req.rev < 1:
        raise ValueError("Revision must be a positive integer.")
    ts = utc_text(now)
    with _tx(db):
        ch = _load_for_owner(db, req.chain_id, req.owner_id)
        if ch.rev != req.rev:
            raise ChainRevisionConflict(ch.rev)
        if ch.state in _TERMINAL or any(s.state == "running" for s in ch.steps):
            return AdvanceResult(ch.state, ch, None, (), None, None, None)
        step = _next_runnable(ch.steps)
        if step is None:
            return AdvanceResult(ch.state, ch, None, (), None, None, None)
        missing = view_first.missing_points(
            db,
            owner_id=ch.owner_id,
            required=step.required_points,
            session_id=ch.session_id,
            chain_id=ch.id,
            thesis_version_id=ch.thesis_version_id,
        )
        if missing:
            return _pause_result(db, ch, step, missing, ts)
        if ch.mode == "grill" and req.confirm_step_idx != step.idx:
            return _pause_result(db, ch, step, (), ts)
        return _send_step(db, sp, (ch, step), req, now)


def _aggregate_state(mode: ChainMode, steps: tuple[ChainStep, ...]) -> str:
    if all(s.state == "ready" for s in steps):
        return "ready"
    if any(s.state == "failed" for s in steps) and not any(s.state in _ACTIVE_STEP for s in steps):
        return "failed"
    if any(s.state == "running" for s in steps):
        return "running"
    if any(s.state == "stopped" for s in steps):
        return "stopped"
    if mode == "guided" and _next_runnable(steps) is not None:
        return "needs_you"
    return "needs_you" if any(s.state == "needs_you" for s in steps) else "queued"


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


def on_step_finished(
    db: sqlite3.Connection, message_id: int, end_state: str, *, now: datetime
) -> Chain | None:
    """Record step completion/failure, block dependents on failure, and update chain."""
    mid = view_first._pint(message_id, "message_id")
    if end_state not in _TERMINAL:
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
        cause = None
        if end_state == "failed":
            mrow = db.execute("SELECT cause FROM messages WHERE id = ?", (mid,)).fetchone()
            cause = None if mrow is None else _os(mrow[0])
        db.execute(_UP_ST_C, (end_state, cause, cid, idx))
        ch = _load_chain(db, cid)
        if end_state == "failed":
            _block_dependents(db, cid, idx, ch.steps)
            ch = _load_chain(db, cid)
        db.execute(_UP_CH, (_aggregate_state(ch.mode, ch.steps), ch.rev + 1, ts, cid))
        return _load_chain(db, cid)


def recover_interrupted(
    db: sqlite3.Connection, message_ids: Sequence[int], *, now: datetime
) -> tuple[Chain, ...]:
    """Mark interrupted running steps `'stopped'` with `cause='interrupted'`."""
    mids = tuple(view_first._pint(m, "message_id") for m in message_ids)
    ts, touched = utc_text(now), []
    with _tx(db):
        for mid in mids:
            row = db.execute(
                "SELECT chain_id, idx FROM iq_chain_steps "
                "WHERE message_id = ? AND state = 'running'",
                (mid,),
            ).fetchone()
            if row is None:
                continue
            cid, idx = str(row[0]), int(row[1])
            db.execute(_UP_ST_C, ("stopped", "interrupted", cid, idx))
            if cid not in touched:
                touched.append(cid)
        for cid in touched:
            ch = _load_chain(db, cid)
            if ch.state not in _TERMINAL:
                db.execute(_UP_CH, ("stopped", ch.rev + 1, ts, cid))
        return tuple(_load_chain(db, cid) for cid in touched)


def thesis_status(db: sqlite3.Connection, chain: Chain) -> ThesisDrift | None:
    """Compare a chain's pinned thesis version against the latest version of that idea."""
    if chain.thesis_version_id is None:
        return None
    row = db.execute(
        "SELECT idea_id, n FROM thesis_versions WHERE id = ?", (chain.thesis_version_id,)
    ).fetchone()
    if row is None:
        return None
    idea_id, pinned_n = int(row[0]), int(row[1])
    (latest_raw,) = db.execute(
        "SELECT max(n) FROM thesis_versions WHERE idea_id = ?", (idea_id,)
    ).fetchone()
    latest_n = pinned_n if latest_raw is None else int(latest_raw)
    stale = latest_n > pinned_n
    lbl = f"written against version {pinned_n}" if stale else None
    return ThesisDrift(pinned_n, latest_n, stale, lbl)
