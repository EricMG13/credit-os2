"""IQ Slice 2 chain planning, canonical validation, and serialization."""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Any, Literal, NamedTuple

from deploy_workflow.iq import chat, skills_catalog, spend, view_first
from deploy_workflow.iq.cohort_compare import JOINT_POINTS, JOINT_SKILL
from deploy_workflow.iq.evidence import EvidenceOutcome

ChainMode = Literal["auto", "guided", "grill"]
_MODES = frozenset({"auto", "guided", "grill"})
_OUTCOMES = frozenset({"use_run", "use_run_with_gap", "use_files", "draft_run"})
_BAD_C = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
_PCT_RE = re.compile(r"(?:0|[1-9][0-9]{0,498})\.[0-9]%")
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
    topic_key: str | None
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
    include_cohort_step: bool = False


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
    flags: tuple[str, ...] = ()
    system: str | None = None
    base_bytes: int | None = None
    topic_label: str | None = None
    memory_allowed: Callable[[str], bool] | None = None
    expected_parents: tuple[tuple[str, int], ...] | None = None


def _check_dec(value: object, label: str) -> Decimal:
    if not isinstance(value, Decimal) or type(value) is not Decimal:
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


def _vtopic(raw: object) -> str:
    if type(raw) is not str:
        raise TypeError("topic must be a string.")
    text = view_first._vtext(raw, "topic")
    if any(unicodedata.category(ch) in _BAD_C for ch in text):
        raise ValueError("topic contains control or separator characters.")
    return text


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
        if type(raw_sid) is not str:
            raise TypeError("skill_id must be a string.")
        sk = _require_skill(view_first._vtext(raw_sid, "skill_id"))
        next_by_topic: dict[str, int] = {}
        for topic in clean_topics:
            idx = len(steps)
            deps = (prev_by_topic[topic],) if topic in prev_by_topic else prev_all
            steps.append(PlannedStep(idx, sk.id, topic, deps, sk.view_first_points, step_pct))
            next_by_topic[topic] = idx
        prev_all, prev_by_topic = tuple(next_by_topic.values()), next_by_topic
    return tuple(steps)


def cohort_skills(
    skills: tuple[str, ...], topics: Sequence[str], include_cohort_step: bool
) -> tuple[tuple[str, ...], bool]:
    if type(include_cohort_step) is not bool:
        raise ValueError("includeCohortStep must be a boolean.")
    trailing = bool(skills and skills[-1] == JOINT_SKILL)
    per_topic = skills[:-1] if trailing else skills
    wants_cohort = trailing or include_cohort_step
    if JOINT_SKILL in per_topic or (
        wants_cohort and (not per_topic or len(topics) < 2 or len(set(topics)) != len(topics))
    ):
        raise ValueError("Invalid cohort plan.")
    return per_topic, wants_cohort


def _with_cohort_step(
    steps: tuple[PlannedStep, ...], width: int, step_pct: str | None
) -> tuple[PlannedStep, ...]:
    idx = len(steps)
    return (
        *steps,
        PlannedStep(idx, JOINT_SKILL, None, tuple(range(idx - width, idx)), JOINT_POINTS, step_pct),
    )


def _plan_key(
    steps: Sequence[PlannedStep], mode: ChainMode, tv_id: int | None, outcome: EvidenceOutcome
) -> str:
    rows = [[s[0], s[1], s[2], list(s[3]), list(s[4])] for s in steps]
    canon = {"steps": rows, "mode": mode, "thesis_version_id": tv_id, "evidence_outcome": outcome}
    raw = json.dumps(canon, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _check_meta(mode: object, outcome: object, tv_id: object) -> int | None:
    if type(mode) is not str or mode not in _MODES:
        raise ValueError("Invalid chain mode.")
    if type(outcome) is not str or outcome not in _OUTCOMES:
        raise ValueError("Invalid evidence outcome.")
    return None if tv_id is None else view_first._pint(tv_id, "thesis_version_id")


def plan_chain(spec: ChainSpec) -> PlannedChain:
    """Validate and deterministically expand skills and topics into a chain plan."""
    if not all(type(x) in (tuple, list) for x in (spec.skill_ids, spec.topics)):
        raise TypeError("skill_ids and topics must be tuples or lists of strings.")
    raw_skills, raw_topics = tuple(spec.skill_ids), tuple(spec.topics)
    if not raw_skills:
        raise ValueError("At least one skill is required.")
    tv_id = _check_meta(spec.mode, spec.evidence_outcome, spec.thesis_version_id)
    clean_topics = tuple(_vtopic(t) for t in raw_topics)
    per_topic, cohort = cohort_skills(raw_skills, clean_topics, spec.include_cohort_step)
    topics = tuple(sorted(clean_topics)) if cohort else tuple(dict.fromkeys(clean_topics))
    step_pct = hold_percent_text(spec.per_step_usd, spec.budget_usd)
    steps = _expand_steps(per_topic, topics, step_pct)
    if cohort:
        steps = _with_cohort_step(steps, len(topics), step_pct)
    tot, bgt = Fraction(spec.per_step_usd) * len(steps), spec.budget_usd
    hold_pct = _pct_from_frac(tot, bgt) if bgt is not None and bgt > 0 else None
    fits = bgt is not None and bgt > 0 and tot <= Fraction(bgt)
    key = _plan_key(steps, spec.mode, tv_id, spec.evidence_outcome)
    return PlannedChain(key, spec.mode, tv_id, spec.evidence_outcome, steps, hold_pct, fits)


def _pct_tenths(raw: object) -> int | None:
    if raw is None:
        return None
    if not isinstance(raw, str) or type(raw) is not str or not _PCT_RE.fullmatch(raw):
        raise ValueError("Invalid hold percent.")
    return int(raw[:-3]) * 10 + int(raw[-2])


def _check_budget_fit(plan: PlannedChain, step_pct: str | None, n_steps: int) -> None:
    h_t, s_t = _pct_tenths(plan.hold_percent), _pct_tenths(step_pct)
    if (h_t is None) != (s_t is None):
        raise ValueError("Inconsistent hold percent.")
    if h_t is None or s_t is None:
        if plan.fits_budget:
            raise ValueError("Inconsistent fits_budget.")
        return
    lo = 0 if s_t == 0 else n_steps * (s_t - 1) + 1
    hi = 0 if s_t == 0 else n_steps * s_t
    if not lo <= h_t <= hi or plan.fits_budget is not (h_t <= 1000):
        raise ValueError("Inconsistent hold percent or fits_budget.")


def _validate_step(pos: int, st: object) -> PlannedStep:
    if not isinstance(st, PlannedStep) or type(st) is not PlannedStep:
        raise TypeError("Each step must be a PlannedStep.")
    if not all(type(x) in (tuple, list) for x in (st.depends_on, st.required_points)):
        raise TypeError("Step depends_on and required_points must be tuples or lists.")
    deps, pts = tuple(st.depends_on), tuple(st.required_points)
    if type(st.idx) is not int or st.idx != pos:
        raise ValueError("Invalid step index.")
    if any(type(d) is not int or not 0 <= d < pos for d in deps):
        raise ValueError("Invalid step dependency.")
    if type(st.skill_id) is not str:
        raise TypeError("skill_id must be a string.")
    if any(type(pt) is not str for pt in pts):
        raise TypeError("required_points entries must be strings.")
    _pct_tenths(st.step_hold_percent)
    if st.skill_id != JOINT_SKILL or st.topic_key is not None:
        _require_skill(view_first._vtext(st.skill_id, "skill_id"))
        _vtopic(st.topic_key)
    return PlannedStep(st.idx, st.skill_id, st.topic_key, deps, pts, st.step_hold_percent)


def _canonical_steps(
    steps: tuple[PlannedStep, ...], step_pct: str | None
) -> tuple[PlannedStep, ...]:
    joint = steps[-1].skill_id == JOINT_SKILL
    prefix = steps[:-1] if joint else steps
    topics = tuple(dict.fromkeys(s.topic_key for s in prefix if s.topic_key is not None))
    width = len(topics)
    if not width or len(prefix) % width or (joint and width < 2):
        raise ValueError("Steps do not form a complete skill-topic matrix.")
    if joint:
        topics = tuple(sorted(topics))
    expanded = _expand_steps(tuple(s.skill_id for s in prefix[::width]), topics, step_pct)
    return _with_cohort_step(expanded, width, step_pct) if joint else expanded


def _validate_plan(plan: PlannedChain) -> tuple[PlannedStep, ...]:
    if not isinstance(plan, PlannedChain) or type(plan) is not PlannedChain:
        raise TypeError("plan must be a PlannedChain.")
    if type(plan.steps) not in (tuple, list):
        raise TypeError("plan.steps must be a tuple or list.")
    raw_steps = tuple(plan.steps)
    if not raw_steps or type(plan.fits_budget) is not bool:
        raise ValueError("Invalid chain plan.")
    _check_meta(plan.mode, plan.evidence_outcome, plan.thesis_version_id)
    steps = tuple(_validate_step(pos, st) for pos, st in enumerate(raw_steps))
    step_pct = steps[0].step_hold_percent
    _check_budget_fit(plan, step_pct, len(steps))
    if steps != _canonical_steps(steps, step_pct):
        raise ValueError("Steps do not match canonical expansion.")
    expected = _plan_key(steps, plan.mode, plan.thesis_version_id, plan.evidence_outcome)
    if type(plan.plan_key) is not str or plan.plan_key != expected:
        raise ValueError("Invalid plan key.")
    return steps


def _step_base(s: PlannedStep | ChainStep) -> dict[str, Any]:
    vals = (s.idx, s.skill_id, s.topic_key, list(s.depends_on), list(s.required_points))
    return dict(zip(_S_KEYS, vals, strict=True))


def plan_to_dict(plan: PlannedChain) -> dict[str, Any]:
    """Serialize a validated chain plan without any USD/currency fields."""
    steps = _validate_plan(plan)
    meta = (
        plan.plan_key,
        plan.mode,
        plan.thesis_version_id,
        plan.evidence_outcome,
        plan.hold_percent,
        plan.fits_budget,
    )
    out: dict[str, Any] = dict(zip(_P_KEYS, meta, strict=True))
    out["steps"] = [_step_base(s) | {"stepHoldPercent": s.step_hold_percent} for s in steps]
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
