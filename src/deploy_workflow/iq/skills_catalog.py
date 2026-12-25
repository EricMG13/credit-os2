"""Core v1 stage-skill catalog for IQ Slice 2."""

from __future__ import annotations

from typing import Final, Literal, NamedTuple

SkillMode = Literal["read", "draft_run", "files", "plan"]
TopicScope = Literal["one", "many"]
_M, _U = "Multi-topic skills arrive in Slice 3.", "Sub-agent skills arrive in Slice 3."
_S4, _S5, _OF = "Available in Slice 4.", "Available in Slice 5.", "Sign-off is switched off."
_D, _W = ("direction",), ("what_would_change",)
_DW, _DO = ("direction", "what_would_change"), ("direction", "order_of_names")
_ALL = ("direction", "call", "order_of_names", "what_would_change")
_DCW = ("direction", "call", "what_would_change")


class Skill(NamedTuple):
    id: str
    stage: int
    name: str
    blurb: str
    mode: SkillMode
    topic_scope: TopicScope
    requires_evidence_check: bool
    view_first_points: tuple[str, ...]
    available: bool
    slice: int
    unavailable_reason: str | None = None


_Row = tuple[str, int, str, SkillMode, TopicScope, bool, tuple[str, ...], int, str | None]
_RAW: tuple[_Row, ...] = (
    ("set-up-issuer", 0, "Draft issuer context.", "read", "one", False, (), 2, None),
    ("set-up-desk", 0, "Desk setup interview.", "plan", "many", False, (), 4, _S4),
    ("whats-changed", 1, "Spot changes vs prior.", "read", "one", True, (), 2, None),
    ("screen-coverage", 1, "Screen coverage.", "read", "many", False, (), 3, _M),
    ("theme-map", 1, "Map themes across names.", "read", "many", False, (), 3, _M),
    ("idea-from-news", 1, "Source ideas from news.", "read", "one", False, (), 4, _S4),
    ("frame-question", 2, "Frame the question.", "plan", "one", False, (), 2, None),
    ("check-evidence", 2, "Check run readiness.", "plan", "one", False, (), 2, None),
    ("draft-run", 2, "Draft a Start Run.", "draft_run", "one", False, (), 2, None),
    ("document-grid", 3, "Cross-doc cell grid.", "files", "many", False, (), 4, _S4),
    ("earnings-refresh", 3, "Refresh earnings view.", "read", "one", True, _DW, 2, None),
    ("earnings-quality", 3, "Check earnings quality.", "read", "one", True, _D, 2, None),
    ("liquidity", 3, "Check liquidity runway.", "read", "one", True, _D, 2, None),
    ("covenants", 3, "Review covenant tests.", "read", "one", True, _D, 2, None),
    ("relative-value", 3, "Compare peer spreads.", "read", "one", True, _DO, 2, None),
    ("compare-issuers", 3, "Compare peers.", "read", "many", True, _DO, 3, _M),
    ("bull-and-bear", 3, "Bull vs bear debate.", "read", "one", True, _DW, 3, _U),
    ("devils-advocate", 3, "Challenge the view.", "read", "one", True, _DW, 3, _U),
    ("doubt-check", 4, "Test evidence gaps.", "read", "one", True, _W, 2, None),
    ("check-numbers", 4, "Tie out figures.", "read", "one", False, (), 2, _OF),
    ("tear-sheet", 5, "One-page tear sheet.", "read", "one", True, _ALL, 2, None),
    ("theme-sheet", 5, "Multi-issuer sheet.", "read", "many", True, _ALL, 3, _M),
    ("committee-prep", 5, "Prepare IC note.", "read", "one", True, _DCW, 4, _S4),
    ("morning-note", 5, "Daily desk note.", "read", "many", False, (), 4, _S4),
    ("thesis-check", 6, "Check thesis updates.", "read", "one", False, _DW, 5, _S5),
    ("set-monitors", 6, "Define monitors.", "plan", "one", False, (), 5, _S5),
    ("event-impact", 6, "Assess event impact.", "read", "one", True, _DW, 5, _S5),
    ("catalyst-calendar", 6, "Track catalysts.", "read", "many", False, (), 5, _S5),
)
SKILLS: Final[tuple[Skill, ...]] = tuple(
    Skill(sid, st, sid.replace("-", " ").title(), bl, md, sc, ev, vf, rsn is None, sl, rsn)
    for sid, st, bl, md, sc, ev, vf, sl, rsn in _RAW
)


def get_skill(skill_id: str) -> Skill:
    found = next((s for s in SKILLS if s.id == skill_id), None)
    if found is None:
        raise LookupError(f"Unknown skill: {skill_id}")
    return found


def is_direct_send_eligible(skill: Skill) -> bool:
    return (
        skill.available
        and skill.mode in ("read", "plan")
        and not skill.requires_evidence_check
        and len(skill.view_first_points) == 0
    )


def filter_skills(stage: int | None = None, query: str = "") -> tuple[Skill, ...]:
    if stage is not None and not isinstance(stage, int):
        raise TypeError("Stage must be an integer.")
    if stage is not None and (stage is True or stage is False or not 0 <= stage <= 6):
        raise ValueError("Stage must be between 0 and 6.")
    if not isinstance(query, str):
        raise TypeError("Query must be a string.")
    q = query.strip().casefold()
    return tuple(
        s
        for s in SKILLS
        if (stage is None or s.stage == stage)
        and (not q or q in s.id or q in s.name.casefold() or q in s.blurb.casefold())
    )
