"""Selected method texts, headings, and section scoping (Layer 5)."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from pathlib import Path

from deploy_workflow.owners.cpos_launch_methods import (
    _SCORE,
    METHODS,
    PHASE_STEP_FILES,
    TRIMMED_METHODS,
    methods_for,
    pathway_method,
    scope_section,
    trim_method,
)
from deploy_workflow.owners.cpos_launch_replacements import (
    apply_replacements,
    validate_archive_replacements,
)
from deploy_workflow.platform_io import runtime_asset_path

__all__ = [
    "METHODS",
    "METHOD_MARK",
    "ROOT",
    "_RULE_OPENS",
    "_method_file",
    "_scoped_sections",
    "_sections",
    "method_heading",
    "method_sections",
    "method_text",
    "pathway_method",
    "without_notes",
]

ROOT = Path(__file__).resolve().parents[2]
# The method block follows this line and runs to the end of a module's instructions.
METHOD_MARK = "Selected method, verbatim:\n\n"
_RULE_OPENS = "First-pass reading notes. A separate reader went through each "


def without_notes(method_block: str) -> str:
    """The method block of a sent instruction with any reading notes after it removed."""
    return method_block.partition("\n" + _RULE_OPENS)[0]


def method_sections(module: str, pathway: str | None = None) -> list[tuple[str, str]]:
    """The selected method a module is sent, as (name, text) sections in instruction order. In a
    pathway that has its own method for the module (`PATHWAY_METHODS`) that is the method;
    otherwise it is `METHODS[module]`.

    Each section is written into the instructions under a ``=== name sha256 hex ===`` heading, so
    a run's retained instructions record exactly which method it ran.
    """
    return [(name, _method_file(name)) for name in methods_for(module, pathway)]


def _method_file(name: str) -> str:
    """A method file's text; `path § heading` gives the one heading line of any level
    `#{2,6} heading` and everything under it, to the next heading of the same or higher level."""
    path, _, heading = name.partition(" § ")
    text = runtime_asset_path(path, root=ROOT).read_text(encoding="utf-8")
    if not heading:
        return text
    found = list(re.finditer(rf"^(#{{2,6}}) {re.escape(heading)}\n", text, re.MULTILINE))
    if len(found) != 1:
        raise ValueError(f"{path}: expected one heading {heading!r}, found {len(found)}")
    start, level = found[0].start(), len(found[0][1])
    after = re.compile(rf"^#{{1,{level}}} ", re.MULTILINE).search(text, found[0].end())
    return text[start:] if after is None else text[start : after.start()]


def method_heading(name: str, text: str) -> str:
    """The heading that names one method section and the sha256 of its text."""
    return f"=== {name} sha256 {hashlib.sha256(text.encode()).hexdigest()} ==="


def method_text(
    module: str,
    pathway: str | None = None,
    phases: tuple[str, ...] = (),
    *,
    reduced: bool = False,
    _sections_fn: Callable[..., list[tuple[str, str]]] | None = None,
) -> str:
    """The method block exactly as a module's instructions carry it: each selected section under
    a heading that names it and the sha256 of its whole text. For modules in `TRIMMED_METHODS`,
    check replacement counts before trimming and apply the edits to the trimmed block.
    The issuer library may opt into trim-only comparison if the archived opening is absent."""
    sections = _scoped_sections(module, pathway, phases, _sections_fn=_sections_fn)
    block = "\n\n".join(f"{method_heading(name, text)}\n{text}" for name, text in sections)
    if module not in TRIMMED_METHODS:
        return block
    if not sections or sections[0][0] != methods_for(module, pathway)[0]:
        if reduced:
            return trim_method(block)
        raise ValueError(f"{module} ({pathway}): missing archived method opening")
    validate_archive_replacements(module, block)
    return apply_replacements(module, trim_method(block))


def _sections(
    module: str,
    pathway: str | None,
    *,
    _sections_fn: Callable[..., list[tuple[str, str]]] | None = None,
) -> list[tuple[str, str]]:
    """`method_sections` in its one-argument form unless a pathway is named, so a caller (or a test
    stand-in) that knows only the module is called as before."""
    fn = method_sections if _sections_fn is None else _sections_fn
    if pathway_method(module, pathway) is None:
        return fn(module)
    return fn(module, pathway)


def _scoped_sections(
    module: str,
    pathway: str | None,
    phases: tuple[str, ...],
    *,
    _sections_fn: Callable[..., list[tuple[str, str]]] | None = None,
) -> list[tuple[str, str]]:
    sections = _sections(module, pathway, _sections_fn=_sections_fn)
    if not phases:
        return sections
    scoped = [
        part
        for name, text in sections
        if (part := scope_section(name, text, module, phases)) is not None
    ]
    steps = [
        (path, _method_file(path))
        for phase in phases
        if (path := PHASE_STEP_FILES.get(phase)) is not None
    ]
    at = next((i for i, (name, _) in enumerate(scoped) if name == _SCORE), len(scoped))
    scoped[at:at] = steps
    return scoped
