"""Resolve the availability and verification of code-defined IQ plugins."""

import logging
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal

from deploy_workflow import method_scripts
from deploy_workflow.iq import third_party
from deploy_workflow.iq.method_skills import (
    EvidenceRefused,
    MethodRefused,
    Pair,
    SkillRefused,
    Status,
    Verification,
    decide,
    method_digest,
    skill_digest,
)

SKILLS = Path(__file__).resolve().parent / "skills"
Withheld = Literal[
    "no_text", "skill_refused", "text_not_registered", "register_refused", "method_refused"
]
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class MethodSkill:
    name: str
    method: str | None = None
    texts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Plugin:
    id: str
    name: str
    skills: tuple[MethodSkill, ...] = ()


LEVERAGED_LOANS = Plugin(
    "leveraged-loans",
    "Leveraged Loans",
    skills=(
        MethodSkill("loan-terms", "cp-4-legal-covenant-interpreter"),
        MethodSkill("amendment-check", "cp-4-legal-covenant-interpreter"),
        MethodSkill("sponsor-profile"),
        MethodSkill("loan-relative-value", "cp-3-relative-value-security-selection"),
    ),
)
PLUGINS: tuple[Plugin, ...] = (LEVERAGED_LOANS,)


@dataclass(frozen=True)
class Item:
    name: str
    withheld: Withheld | None
    status: Status | None
    texts: tuple[str, ...]

    @property
    def label(self) -> Literal["verified", "unverified"] | None:
        if self.status is None:
            return None
        return "verified" if self.status == "verified" else "unverified"


@dataclass(frozen=True)
class PluginState:
    plugin: str
    available: bool
    skills: tuple[Item, ...]
    reasons: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Sources:
    root: Path
    skills: Path
    texts: Path
    approvals: Mapping[str, tuple[str, str]]


SOURCES = Sources(method_scripts.ROOT, SKILLS, third_party.FOLDER, third_party.APPROVALS)


def _pair_for_skill(
    skill_id: str,
    skill: MethodSkill,
    sources: Sources,
    read_register: Callable[[], third_party.Register | None],
) -> Pair | Withheld:
    found = 0

    def text_hashes() -> Iterator[tuple[str, str]]:
        # skill_digest asks for these only after finding and checking the skill's own files.
        nonlocal found
        if not skill.texts or (register := read_register()) is None:
            return
        for text_id in skill.texts:
            text = register.get(text_id)
            if text is None:
                return
            found += 1
            yield text_id, text.entry.sha256

    try:
        skill_hash = skill_digest(sources.skills, skill_id, text_hashes())
    except SkillRefused as exc:
        _LOG.warning("IQ skill %s refused: %s", skill_id, exc.reason)
        return "skill_refused"
    if skill_hash is None:
        return "no_text"
    if found != len(skill.texts):
        return "register_refused" if read_register() is None else "text_not_registered"

    try:
        method_hash = (
            method_digest(skill.method, root=sources.root) if skill.method is not None else None
        )
    except MethodRefused as exc:
        _LOG.warning("IQ method %s for skill %s refused: %s", skill.method, skill_id, exc.reason)
        return "method_refused"
    return Pair(skill_hash, method_hash)


def _resolve_skill(
    plugin_id: str,
    skill: MethodSkill,
    verifications: Sequence[Verification],
    sources: Sources,
    read_register: Callable[[], third_party.Register | None],
) -> Item:
    skill_id = f"{plugin_id}/{skill.name}"
    pair = _pair_for_skill(skill_id, skill, sources, read_register)
    if not isinstance(pair, Pair):
        return Item(skill.name, pair, None, ())
    try:
        status = decide(pair, [record for record in verifications if record.skill == skill_id])
    except EvidenceRefused as exc:
        _LOG.warning("IQ evidence for skill %s refused: %s", exc.skill, exc.code)
        status = "not_verified"
    return Item(skill.name, None, status, skill.texts)


def resolve(
    plugin: Plugin, verifications: Sequence[Verification], sources: Sources = SOURCES
) -> PluginState:
    """Report each skill's availability and verification in plugin order."""

    @cache
    def read_register() -> third_party.Register | None:
        try:
            return third_party.load(sources.texts, approvals=sources.approvals)
        except third_party.RegisterRefused as exc:
            _LOG.warning(
                "IQ third-party register for plugin %s refused at %s: %s",
                plugin.id,
                exc.entry or "register",
                exc.code,
            )
            return None

    items = tuple(
        _resolve_skill(plugin.id, skill, verifications, sources, read_register)
        for skill in plugin.skills
    )
    if not items:
        return PluginState(plugin.id, False, (), ((plugin.id, "no_content"),))
    reasons = tuple((item.name, item.withheld) for item in items if item.withheld is not None)
    available = any(item.status is not None for item in items)
    return PluginState(plugin.id, available, items, reasons)
