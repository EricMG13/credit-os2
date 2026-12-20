"""Pure-Python verification and skill-activation gate (PD-18)."""

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from deploy_workflow.accounts.store import StoreError, utc_text
from deploy_workflow.iq import plugins as plugins_mod
from deploy_workflow.iq.method_skills import Pair, Reproduction, Status, Verification
from deploy_workflow.iq.plugins import PLUGINS, SOURCES, MethodSkill, Plugin, Sources, Withheld

_SKILL_ID_RE = re.compile(r"[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*", re.ASCII)
_SHA256_RE = re.compile(r"[0-9a-f]{64}", re.ASCII)


class UnknownSkill(LookupError):
    """The requested skill id does not match any registered plugin skill."""


@dataclass(frozen=True)
class Activation:
    skill_id: str
    allowed: bool
    withheld: Withheld | None
    status: Status | None
    label: Literal["verified", "unverified"] | None
    texts: tuple[str, ...]


@dataclass(frozen=True)
class RunCapture:
    pair_before: Pair
    pair_after: Pair
    key_bytes: bytes = field(repr=False)
    output_bytes: bytes = field(repr=False)
    passed: bool
    at: datetime


def find_skill(skill_id: str, plugins: Sequence[Plugin] = PLUGINS) -> tuple[Plugin, MethodSkill]:
    """Return `(plugin, skill)` for `skill_id` after scanning all plugins for duplicate ids."""
    seen: set[str] = set()
    match: tuple[Plugin, MethodSkill] | None = None
    is_exact_str = type(skill_id) is str
    for plugin in plugins:
        for skill in plugin.skills:
            candidate = f"{plugin.id}/{skill.name}"
            if candidate in seen:
                raise ValueError("duplicate skill id")
            seen.add(candidate)
            if is_exact_str and candidate == skill_id:
                match = (plugin, skill)
    if not is_exact_str:
        raise UnknownSkill("unknown_skill")
    if match is not None:
        return match
    if _SKILL_ID_RE.fullmatch(skill_id) is not None:
        raise UnknownSkill(f"{skill_id}: unknown_skill")
    raise UnknownSkill("unknown_skill")


def activation_for(
    skill_id: str,
    verifications: Sequence[Verification],
    *,
    plugins: Sequence[Plugin] = PLUGINS,
    sources: Sources = SOURCES,
) -> Activation:
    """Resolve one skill's activation status and texts without reading sibling skills."""
    plugin, skill = find_skill(skill_id, plugins)
    single = Plugin(plugin.id, plugin.name, (skill,))
    (item,) = plugins_mod.resolve(single, verifications, sources).skills
    if item.withheld is None:
        label: Literal["verified", "unverified"] = (
            "verified" if item.status == "verified" else "unverified"
        )
        return Activation(skill_id, True, None, item.status, label, item.texts)
    return Activation(skill_id, False, item.withheld, None, None, ())


def _check_pair_types(pair: Pair) -> None:
    if type(pair) is not Pair or type(pair.skill) is not str:
        raise TypeError("pair must be a Pair with str skill digest")
    if pair.method is not None and type(pair.method) is not str:
        raise TypeError("pair method digest must be a str or None")


def _check_pair_digests(pair: Pair) -> None:
    if _SHA256_RE.fullmatch(pair.skill) is None:
        raise ValueError("pair skill digest must be 64 lowercase hex characters")
    if pair.method is not None and _SHA256_RE.fullmatch(pair.method) is None:
        raise ValueError("pair method digest must be 64 lowercase hex characters")


def _check_capture_types(capture: RunCapture) -> None:
    if type(capture) is not RunCapture:
        raise TypeError("capture must be a RunCapture")
    _check_pair_types(capture.pair_before)
    _check_pair_types(capture.pair_after)
    if type(capture.key_bytes) is not bytes or type(capture.output_bytes) is not bytes:
        raise TypeError("key_bytes and output_bytes must be bytes")
    if type(capture.passed) is not bool or type(capture.at) is not datetime:
        raise TypeError("passed must be a bool and at must be a datetime")


def build_reproduction(capture: RunCapture) -> Reproduction:
    """Build a `Reproduction` from a captured run, enforcing exact types and pair stability."""
    _check_capture_types(capture)
    _check_pair_digests(capture.pair_before)
    _check_pair_digests(capture.pair_after)
    try:
        at_utc = utc_text(capture.at)
    except (StoreError, OverflowError, ValueError):
        raise ValueError("at must be an aware UTC-convertible datetime") from None
    key_sha256 = hashlib.sha256(capture.key_bytes).hexdigest()
    output_sha256 = hashlib.sha256(capture.output_bytes).hexdigest()
    effective_passed = capture.passed and (capture.pair_before == capture.pair_after)
    return Reproduction(capture.pair_before, key_sha256, output_sha256, effective_passed, at_utc)
