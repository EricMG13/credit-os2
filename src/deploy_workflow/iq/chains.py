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
_STEP_ENDS = frozenset({"ready", *chat._ANSWER_ENDS})
_TERMINAL = frozenset({"ready", "failed"})
_ACTIVE_STEP = frozenset({"queued", "running", "needs_you", "stopped"})
_RUNNABLE = frozenset({"queued", "needs_you", "stopped"})
_UP_CH = "UPDATE iq_chains SET state = ?, rev = ?, updated_at = ? WHERE id = ?"
_UP_ST = "UPDATE iq_chain_steps SET state = ? WHERE chain_id = ? AND idx = ?"
_UP_ST_C = "UPDATE iq_chain_steps SET state = ?, cause = ? WHERE chain_id = ? AND idx = ?"
_P_KEYS = ("planKey", "mode", "thesisVersionId", "evidenceOutcome", "holdPercent", "fitsBudget")
_C_PREFIX = ("id", "sessionId", "ownerId", "planKey", "mode", "thesisVersionId")
_C_KEYS = (*_C_PREFIX, "evidenceOutcome", "state", "rev", "createdAt", "updatedAt")
_D_KEYS = ("pinnedN", "latestN", "stale", "label")
_S_KEYS = ("idx", "skillId", "topicKey", "dependsOn", "requiredPoints")
_SS_KEYS = ("state", "messageId", "holdId", "cause")
_A_KEYS = ("status", "chain", "stepIdx", "missingPoints", "cause", "messageId", "holdId")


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


class StartResult(NamedTuple):
    chain: Chain
    created: bool


class ThesisDrift(NamedTuple):
    pinned_n: int
    latest_n: int
    stale: bool
    label: str | None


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


def _check_dec(value: object, label: str) -> Decimal:
    if not isinstance(value, Decimal):
        raise TypeError(f"{label} must be a Decimal.")
    if not value.is_finite() or abs(value.adjusted()) > spend._MAX_BUDGET_ADJUSTED:
        raise ValueError(f"{label} must be finite with bounded exponent.")
    tup = value.as_tuple()
    if len(tup.digits) > 250 or not isinstance(tup.exponent, int) or abs(tup.exponent) > 250:
        raise ValueError(f"{label} exceeds precision bounds.")
    return value


def _pct_from_frac(planned: Fraction, budget_usd: Decimal) -> str:
    tenths = math.ceil(planned * 1000 / Fraction(budget_usd))
    if tenths >= 10**500:
        raise ValueError("Hold percentage exceeds supported range.")
    return f"{tenths // 10}.{tenths % 10}%"


def hold_percent_text(planned_usd: Decimal, budget_usd: Decimal | None) -> str | None:
    """Format exact ceiling hold percentage to 0.1%, or None if no positive budget."""
    if _check_dec(planned_usd, "Planned amount") < 0:
        raise ValueError("Planned amount must be finite and non-negative.")
    if budget_usd is None or _check_dec(budget_usd, "Budget amount") <= 0:
        return None
    return _pct_from_frac(Fraction(planned_usd), budget_usd)


def _require_skill(sid: str) -> skills_catalog.Skill:
    try:
        sk = skills_catalog.get_skill(sid)
    except (KeyError, LookupError) as exc:
        raise ValueError(f"Unknown skill: {sid}") from exc
    if not sk.available or sk.topic_scope != "one":
        raise ValueError(sk.unavailable_reason or f"Unavailable skill: {sid}")
    return sk


def _expand_steps(
    skill_ids: Sequence[str], clean_topics: tuple[str, ...], step_pct: str | None
) -> tuple[PlannedStep, ...]:
    if not clean_topics:
        raise ValueError("At least one topic is required for per-topic skills.")
    steps: list[PlannedStep] = []
    prev_all: tuple[int, ...] = ()
    prev_by_topic: dict[str, int] = {}
    for raw_sid in skill_ids:
        sk = _require_skill(view_first._vtext(raw_sid, "skill_id"))
        next_by_topic: dict[str, int] = {}
        for topic in clean_topics:
            idx = len(steps)
            deps = (prev_by_topic[topic],) if topic in prev_by_topic else prev_all
            steps.append(PlannedStep(idx, sk.id, topic, deps, sk.view_first_points, step_pct))
            next_by_topic[topic] = idx
        prev_all, prev_by_topic = tuple(next_by_topic.values()), next_by_topic
    return tuple(steps)


def _plan_key(
    steps: Sequence[PlannedStep], mode: ChainMode, tv_id: int | None, outcome: EvidenceOutcome
) -> str:
    canon = {
        "skills": [s.skill_id for s in steps],
        "topics": list(dict.fromkeys(s.topic_key for s in steps)),
        "mode": mode,
        "thesis_version_id": tv_id,
        "evidence_outcome": outcome,
    }
    raw = json.dumps(canon, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def plan_chain(spec: ChainSpec) -> PlannedChain:
    """Validate and deterministically expand skills and topics into a chain plan."""
    if any(isinstance(x, str | bytes | bytearray) for x in (spec.skill_ids, spec.topics)):
        raise TypeError("skill_ids and topics must be sequences of strings.")
    if spec.mode not in _MODES or spec.evidence_outcome not in _OUTCOMES or not spec.skill_ids:
        raise ValueError("Invalid chain mode, evidence outcome, or empty skills.")
    tv_raw = spec.thesis_version_id
    tv_id = None if tv_raw is None else view_first._pint(tv_raw, "thesis_version_id")
    topics = tuple(dict.fromkeys(view_first._vtext(t, "topic") for t in spec.topics))
    step_pct = hold_percent_text(spec.per_step_usd, spec.budget_usd)
    steps = _expand_steps(spec.skill_ids, topics, step_pct)
    tot, bgt = Fraction(spec.per_step_usd) * len(steps), spec.budget_usd
    hold_pct = _pct_from_frac(tot, bgt) if bgt is not None and bgt > 0 else None
    fits = bgt is not None and bgt > 0 and tot <= Fraction(bgt)
    key = _plan_key(steps, spec.mode, tv_id, spec.evidence_outcome)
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
    out["steps"] = [_step_base(s) | dict(zip(_SS_KEYS, s[6:], strict=True)) for s in chain.steps]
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


def _validate_step(pos: int, st: PlannedStep) -> None:
    if not isinstance(st, PlannedStep):
        raise TypeError("Each step must be a PlannedStep.")
    if not all(isinstance(x, tuple | list) for x in (st.depends_on, st.required_points)):
        raise TypeError("Step depends_on and required_points must be sequences.")
    if type(st.idx) is not int or st.idx != pos:
        raise ValueError("Invalid step index.")
    if any(type(d) is not int or not 0 <= d < pos for d in st.depends_on):
        raise ValueError("Invalid step dependency.")
    if any(not isinstance(pt, str) for pt in st.required_points):
        raise TypeError("required_points entries must be strings.")
    pts = set(st.required_points)
    sk = _require_skill(st.skill_id)
    view_first._vtext(st.topic_key, "topic")
    if not pts <= set(view_first.POINTS) or not set(sk.view_first_points) <= pts:
        raise ValueError("Invalid or missing required view-first points.")


def _validate_plan(plan: PlannedChain) -> None:
    if not isinstance(plan, PlannedChain) or not isinstance(plan.steps, tuple | list):
        raise TypeError("plan must be a PlannedChain with sequence steps.")
    if plan.mode not in _MODES or plan.evidence_outcome not in _OUTCOMES or not plan.steps:
        raise ValueError("Invalid chain plan.")
    if plan.thesis_version_id is not None:
        view_first._pint(plan.thesis_version_id, "thesis_version_id")
    for pos, st in enumerate(plan.steps):
        _validate_step(pos, st)
    expected = _plan_key(plan.steps, plan.mode, plan.thesis_version_id, plan.evidence_outcome)
    if not isinstance(plan.plan_key, str) or plan.plan_key != expected:
        raise ValueError("Invalid plan key.")


def start_chain(
    db: sqlite3.Connection, *, session_id: str, owner_id: int, plan: PlannedChain, now: datetime
) -> StartResult:
    """Create a chain row or return the active chain matching `(session_id, plan_key)`."""
    sid, oid = view_first._vtext(session_id, "session_id"), view_first._pint(owner_id, "owner_id")
    _validate_plan(plan)
    ts = utc_text(now)
    with _tx(db):
        view_first._check_scope(db, oid, sid, None, plan.thesis_version_id)
        if (existing := _find_active(db, sid, plan.plan_key)) is not None:
            return StartResult(existing, False)
        cid, p, jd = uuid.uuid4().hex, plan, json.dumps
        cv = (cid, sid, oid, p.plan_key, p.mode, p.thesis_version_id, p.evidence_outcome, ts, ts)
        rows = [
            (cid, s.idx, s.skill_id, s.topic_key, jd(s.depends_on), jd(s.required_points))
            for s in p.steps
        ]
        try:
            q_st = "INSERT INTO iq_chain_steps VALUES(?,?,?,?,?,?,'queued',NULL,NULL,NULL)"
            with chat._savepoint(db):
                db.execute("INSERT INTO iq_chains VALUES(?,?,?,?,?,?,?,'queued',1,?,?)", cv)
                db.executemany(q_st, rows)
        except sqlite3.IntegrityError:
            if (winner := _find_active(db, sid, plan.plan_key)) is not None:
                return StartResult(winner, False)
            raise
        return StartResult(_load_chain(db, cid), True)


def _next_runnable(steps: tuple[ChainStep, ...]) -> ChainStep | None:
    for st in steps:
        if st.state in _RUNNABLE and all(steps[d].state == "ready" for d in st.depends_on):
            return st
    return None


def _pause_result(
    db: sqlite3.Connection, ch: Chain, step: ChainStep, missing: tuple[str, ...], ts: str
) -> AdvanceResult:
    if step.state not in ("needs_you", "stopped"):
        db.execute(_UP_ST, ("needs_you", ch.id, step.idx))
    db.execute(_UP_CH, ("needs_you", ch.rev + 1, ts, ch.id))
    ch2 = _load_chain(db, ch.id)
    cause = "view_first" if missing else "confirm"
    return AdvanceResult("needs_you", ch2, ch2.steps[step.idx], missing, cause, None, None)


def _send_step(
    db: sqlite3.Connection,
    ctx: tuple[spend.Spend, Chain, ChainStep],
    req: AdvanceRequest,
    now: datetime,
) -> AdvanceResult:
    sp, ch, step = ctx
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
        ch_st, res_st, cause, a_id, h_id = "stopped", "refused", sent.cause, None, None
    else:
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
    if type(req.rev) is not int or req.rev < 1:
        raise ValueError("Revision must be a positive integer.")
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


def on_step_finished(
    db: sqlite3.Connection, message_id: int, end_state: str, *, now: datetime
) -> Chain | None:
    """Record step completion/failure/stop, block dependents on failure, and update chain."""
    mid = view_first._pint(message_id, "message_id")
    if not isinstance(end_state, str) or end_state not in _STEP_ENDS:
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
        if end_state in ("ready", "complete"):
            step_state, cause = "ready", None
        elif end_state == "interrupted":
            step_state, cause = "stopped", "interrupted"
        else:
            mrow = db.execute("SELECT cause FROM messages WHERE id = ?", (mid,)).fetchone()
            mc = None if mrow is None else mrow[0]
            step_state = "failed"
            cause = str(mc) if mc is not None else (None if end_state == "failed" else end_state)
        db.execute(_UP_ST_C, (step_state, cause, cid, idx))
        ch = _load_chain(db, cid)
        if step_state == "failed":
            _block_dependents(db, cid, idx, ch.steps)
            ch = _load_chain(db, cid)
        db.execute(_UP_CH, (_aggregate_state(ch.mode, ch.steps), ch.rev + 1, ts, cid))
        return _load_chain(db, cid)


def recover_interrupted(
    db: sqlite3.Connection, message_ids: Sequence[int], *, now: datetime
) -> tuple[Chain, ...]:
    """Mark interrupted running steps `'stopped'` with `cause='interrupted'`."""
    mids = tuple(view_first._pint(m, "message_id") for m in message_ids)
    ts, touched = utc_text(now), dict[str, None]()
    with _tx(db):
        for mid in mids:
            row = db.execute(
                "SELECT chain_id,idx FROM iq_chain_steps WHERE message_id=? AND state='running'",
                (mid,),
            ).fetchone()
            if row is not None:
                cid, idx = str(row[0]), int(row[1])
                db.execute(_UP_ST_C, ("stopped", "interrupted", cid, idx))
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
