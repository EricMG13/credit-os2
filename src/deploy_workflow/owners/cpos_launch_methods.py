"""The selected method each module is sent: the method files, in instruction order, per
module (moved from ``cpos_launch``; the launcher re-exports every name).
"""

import hashlib
import re
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from deploy_workflow.owners.cpos_launch_replacements import (
    apply_replacements,
    validate_archive_replacements,
)
from deploy_workflow.prose_checks import DATA_MODULES

_SKILLS = "docs/reuse/selected-methods/skills/"
_VII = "src/deploy_vii/methods/"
# The Confidence Score rules `confidence_score.py` applies; the script cannot run in this transport.
_SCORE = "docs/reuse/selected-methods/CANON_SHARED.md § CP_CONFIDENCE_SCORE.md"
# Owner, 2026-11-13 (T4, ruling 2026-11-13-appendix-and-routing-scope.md) and 2026-11-28 (OD-01):
# the registers a module no longer writes (or explicit zero-cut scope), one `## <module>` section
# each, sent last in the module's method block for the sixteen scoped modules.
REGISTER_SCOPE = "docs/reuse/selected-methods/CPOS_REGISTER_SCOPE.md"
REGISTER_SCOPE_MODULES = (
    *(
        "CP-0",
        "CP-1A",
        "CP-DR",
        "CP-NEWS",
        "CP-2",
        "CP-2A",
        "CP-2E",
        "CP-2G",
        "CP-3",
        "CP-5",
        "CP-6",
    ),
    *("CP-2H", "CP-3C", "CP-3D", "CP-4", "CP-4C"),
)


@dataclass(frozen=True)
class _RegisterScope:
    text: str
    pin: str

    def section(self, name: str) -> str:
        _, _, module = name.partition(" § ")
        pattern = rf"^## {re.escape(module)}\n.*?(?=^#{{1,2}} |\Z)"
        sections = list(re.finditer(pattern, self.text, re.MULTILINE | re.DOTALL))
        if len(sections) != 1:
            raise ValueError(f"--register-scope: expected one section for {module}")
        return sections[0].group(0)


_REGISTER_SCOPE_OVERRIDE: ContextVar[_RegisterScope | None] = ContextVar(
    "register_scope_override", default=None
)
_JUDGED_INSTRUCTIONS: ContextVar[bytes | None] = ContextVar("judged_instructions", default=None)
_REGISTER_SCOPE_PIN = "register-scope-sha256:"


@contextmanager
def judging_scope(instructions: bytes) -> Iterator[None]:
    """Use the scope sent with the task when judging or recording method checks."""
    token = _JUDGED_INSTRUCTIONS.set(instructions)
    try:
        yield
    finally:
        _JUDGED_INSTRUCTIONS.reset(token)


def require_host_register_scope(path: Path | None, *, host: bool) -> None:
    if path is not None and not host:
        raise ValueError("--register-scope requires --config host")


@contextmanager
def register_scope_override(
    path: Path | None, directory: Path, *, read_bytes: Callable[[Path], bytes]
) -> Iterator[None]:
    scope = None
    if path is not None:
        resolved = path.expanduser().resolve()
        directory = directory.expanduser().resolve()
        if resolved == directory or not resolved.is_relative_to(directory):
            raise ValueError("--register-scope must resolve to a file inside --out")
        raw = read_bytes(resolved)
        text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        scope = _RegisterScope(text, _REGISTER_SCOPE_PIN + hashlib.sha256(raw).hexdigest())
    token = _REGISTER_SCOPE_OVERRIDE.set(scope)
    try:
        yield
    finally:
        _REGISTER_SCOPE_OVERRIDE.reset(token)


def register_scope_adaptations(
    adaptations: tuple[str, ...], held: tuple[str, ...] | None
) -> tuple[str, ...]:
    """Record the scope's input digest as a test adaptation, apart from issuer sources."""
    scope = _REGISTER_SCOPE_OVERRIDE.get()
    if held is None:
        return adaptations if scope is None else (*adaptations, scope.pin)
    prior = tuple(pin for pin in held if pin.startswith(_REGISTER_SCOPE_PIN))
    if scope is not None and prior != (scope.pin,):
        raise ValueError("--register-scope differs from the scope pinned in --out")
    return (*adaptations, *prior)


def read_method_section(name: str, read_default: Callable[[str], str]) -> str:
    scope = _REGISTER_SCOPE_OVERRIDE.get()
    if scope is not None and name.startswith(f"{REGISTER_SCOPE} § "):
        return scope.section(name)
    return read_default(name)


def scope_cuts(section: str) -> str:
    cuts = section.partition("Register scope in this transport: do not write ")[2]
    return cuts.partition(". Any figure")[0]


def active_scope_cuts(module: str) -> tuple[str, str] | None:
    instructions = _JUDGED_INSTRUCTIONS.get()
    if instructions is not None:
        return pinned_scope_cuts(module, instructions)
    scope = _REGISTER_SCOPE_OVERRIDE.get()
    if scope is None or module not in REGISTER_SCOPE_MODULES:
        return None
    return scope.pin, scope_cuts(scope.section(f"{REGISTER_SCOPE} § {module}"))


def pinned_scope_cuts(module: str, instructions: bytes) -> tuple[str, str] | None:
    """Read the scope actually sent, including when reopening a manifest without its override."""
    # method_specs imports this module to assemble methods.
    from deploy_workflow.method_specs import METHOD_MARK

    _, mark, method = instructions.partition(METHOD_MARK.encode())
    if mark:
        instructions = method
    name = re.escape(f"{REGISTER_SCOPE} § {module}".encode())
    pattern = rb"^=== " + name + rb" sha256 ([a-f0-9]{64}) ===\n"
    match = re.search(pattern, instructions, re.MULTILINE)
    if match is None:
        return None
    section = instructions[match.end() :].partition(b"\n=== ")[0]
    return match[1].decode(), scope_cuts(section.decode())


# The method each module runs, per METHODOLOGY-REVIEW.md and what the 2026-11-05 live campaigns
# consumed. prompts/CP-0.md and CP-1-intake.md are TDG case instructions, so they are left out.
# Owner, 2026-11-10 ("Fix all"): each skill is sent every companion its SKILL.md calls mandatory
# or binding (a runbook, a phase's method bundle). Each sent file's own entry in
# docs/reuse/selected-methods/manifest.json records its source, any named edits and, where
# recorded, its revision. Companions the SKILL opens only "to resolve an ambiguity" (the schema
# and system references) are archived, not sent. CANON_SHARED.md is sent only as the reader-layer
# sections of READER_LAYER, to every prose module (ruling
# 2026-11-11, decision 8; the Analytical appendix section was added 2026-11-13, Deploy V methods
# plan, Task 6, because the section above it ends at its heading); the rest of it is archived.
_SELECTED: dict[str, tuple[str, ...]] = {
    # Owner-directed, 2026-11-13 (Deploy V methods plan, Task 3): Deploy V's skill and step file,
    # byte-identical to Deploy V c4d2e35 (the readiness part; CP-PARSE's own step file, the schema
    # and system references are archived, not sent). CP0_BLOCK says what the launcher already did.
    # The DEPLOY VII stand-in (cp0.md, a JSON ReadinessReview) is no longer sent.
    "CP-0": (
        _SKILLS + "cp-0-source-readiness/SKILL.md",
        _SKILLS + "cp-0-source-readiness/references/REF_CP-0_STEPS.md",
    ),
    # Owner, 2026-11-13 (CP-1 moves to the Deploy V method): caos-databricks dfff264's skill,
    # runbook and step file with named edits (no workbook step, no routing, host section layout,
    # carrying-value debt, reported EBITDA first; manifest.json lists them). The schema and
    # system references are archived, not sent. prompts/CP-1.md stays: its amendments are project
    # rules. The 26 KB of STEP_CONTRACTS written for the JSON runtime is no longer sent.
    "CP-1": (
        _SKILLS + "cp-1-canonical-data-foundation/SKILL.md",
        _SKILLS + "cp-1-canonical-data-foundation/references/CP-1_RUNBOOK.md",
        _SKILLS + "cp-1-canonical-data-foundation/references/REF_CP-1_STEPS.md",
        "prompts/CP-1.md",
    ),
    # Owner, 2026-11-13 ("Build rec. 1, then run"): Deploy V's skill from cp-os b57a344 with the
    # bundle its SKILL binds on every run. The DEPLOY VII stand-in (cp1a.md) is no longer sent.
    "CP-1A": (
        _SKILLS + "cp-1a-business-transaction-fact-pack/SKILL.md",
        _SKILLS + "cp-1a-business-transaction-fact-pack/references/REF_CP-1A_STEPS.md",
        _SKILLS + "cp-1a-business-transaction-fact-pack/references/REF_CP-2C_STEPS.md",
    ),
    # Deploy V's skill: earnings_delta.md needs the structured runtime's `read_inputs` view, which
    # CP-OS does not give, so it blocked on every CP-OS run (2026-11-09, 2026-11-10).
    "CP-1B": (
        _SKILLS + "cp-1b-earnings-delta/SKILL.md",
        _SKILLS + "cp-1b-earnings-delta/references/REF_CP-1B_STEPS.md",
    ),
    "CP-1C": (
        _SKILLS + "cp-1c-peer-benchmark/SKILL.md",
        _SKILLS + "cp-1c-peer-benchmark/references/REF_CP-1C_STEPS.md",
    ),
    "CP-1D": (_SKILLS + "cp-1d-earnings-quality/SKILL.md",),
    # Owner, 2026-11-11: the Short Credit Snapshot's one page, read from CP-1's handoff alone.
    "CP-L10": (_VII + "cpl10.md",),
    # Owner, 2026-11-13 ("Build rec. 1, then run"): Deploy V's skill from cp-os b57a344 with the
    # bundle its SKILL binds on every run. The DEPLOY VII stand-in (cp2.md) is no longer sent.
    "CP-2": (
        _SKILLS + "cp-2-fundamental-credit-synthesizer/SKILL.md",
        _SKILLS + "cp-2-fundamental-credit-synthesizer/references/REF_CP-2_STEPS.md",
    ),
    "CP-2A": (
        _SKILLS + "cp-2a-downside-pathway/SKILL.md",
        _SKILLS + "cp-2a-downside-pathway/references/REF_CP-2A_STEPS.md",
        _SKILLS + "cp-2a-downside-pathway/references/REF_CP-2B_STEPS.md",
        # Owner, 2026-11-13 (Deploy V methods plan, Task 6): a CP-OS-only copy of cp2a.md whose
        # tables are T2DS.n, since cp2a.md's T2B.n collide with the step file's. cp2a.md stays on
        # disk, unchanged, for the structured runtime.
        _SKILLS + "cp-2a-downside-pathway/references/CP-2A_STRESS_DESIGN_CPOS.md",
    ),
    "CP-2D": (
        _SKILLS + "cp-2d-liquidity-cash-flow-bridge/SKILL.md",
        _SKILLS + "cp-2d-liquidity-cash-flow-bridge/references/REF_CP-2D_STEPS.md",
    ),
    "CP-2E": (
        _SKILLS + "cp-2e-macro-fx-hedging-sensitivity/SKILL.md",
        _SKILLS + "cp-2e-macro-fx-hedging-sensitivity/references/REF_CP-2E_STEPS.md",
        _SKILLS + "cp-2e-macro-fx-hedging-sensitivity/references/REF_CP-2F_STEPS.md",
    ),
    "CP-2G": (
        _SKILLS + "cp-2g-forward-credit-model/SKILL.md",
        _SKILLS + "cp-2g-forward-credit-model/references/REF_CP-2G_STEPS.md",
    ),
    "CP-2H": (
        _SKILLS + "cp-2h-ratings-migration-trigger/SKILL.md",
        _SKILLS + "cp-2h-ratings-migration-trigger/references/REF_CP-2H_STEPS.md",
    ),
    "CP-3": (
        _SKILLS + "cp-3-relative-value-security-selection/SKILL.md",
        _SKILLS + "cp-3-relative-value-security-selection/references/REF_CP-3_STEPS.md",
        _SKILLS + "cp-3-relative-value-security-selection/references/REF_CP-3A_STEPS.md",
        _SKILLS + "cp-3-relative-value-security-selection/references/CP-3A_RUNBOOK.md",
        _SKILLS + "cp-3-relative-value-security-selection/references/REF_CP-3B_STEPS.md",
        _SKILLS + "cp-3-relative-value-security-selection/references/CP-3B_RUNBOOK.md",
        _SKILLS + "cp-3-relative-value-security-selection/references/CP-3_SCHEMA_REFERENCE.md",
    ),
    # Owner-directed, 2026-11-13 (Deploy V methods plan, Task 2): Deploy V's skill with the runbook
    # and step file its SKILL binds, from Deploy V c4d2e35, plus the named r17 `Scale` edit to
    # register T3D.2. The DEPLOY VII stand-in (cp3c.md) is no longer sent.
    "CP-3C": (
        _SKILLS + "cp-3c-refinancing-lme-risk/SKILL.md",
        _SKILLS + "cp-3c-refinancing-lme-risk/references/REF_CP-3C_STEPS.md",
        _SKILLS + "cp-3c-refinancing-lme-risk/references/CP-3C_RUNBOOK.md",
    ),
    "CP-3D": (
        _SKILLS + "cp-3d-market-implied-risk/SKILL.md",
        _SKILLS + "cp-3d-market-implied-risk/references/REF_CP-3D_STEPS.md",
    ),
    "CP-4": (
        _SKILLS + "cp-4-legal-covenant-interpreter/SKILL.md",
        _SKILLS + "cp-4-legal-covenant-interpreter/references/CP-4_RUNBOOK.md",
        _SKILLS + "cp-4-legal-covenant-interpreter/references/REF_CP-4_STEPS.md",
        _SKILLS + "cp-4-legal-covenant-interpreter/references/CP-4A_RUNBOOK.md",
        _SKILLS + "cp-4-legal-covenant-interpreter/references/REF_CP-4A_STEPS.md",
        _SKILLS + "cp-4-legal-covenant-interpreter/references/CP-4B_RUNBOOK.md",
        _SKILLS + "cp-4-legal-covenant-interpreter/references/REF_CP-4B_STEPS.md",
    ),
    "CP-4C": (
        _SKILLS + "cp-4c-restructuring-fulcrum/SKILL.md",
        _SKILLS + "cp-4c-restructuring-fulcrum/references/REF_CP-4C_STEPS.md",
    ),
    "CP-5": (
        _SKILLS + "cp-5-evidence-trace-validator/SKILL.md",
        _SKILLS + "cp-5-evidence-trace-validator/references/CP-5_RUNBOOK.md",
        _SKILLS + "cp-5-evidence-trace-validator/references/REF_CP-5_STEPS.md",
        _SKILLS + "cp-5-evidence-trace-validator/references/REF_CP-5A_STEPS.md",
    ),
    "CP-6": (
        _SKILLS + "cp-6-ic-debate-challenge/SKILL.md",
        _SKILLS + "cp-6-ic-debate-challenge/references/REF_CP-6_STEPS.md",
        _SKILLS + "cp-6-ic-debate-challenge/references/REF_CP-6A_STEPS.md",
    ),
    # Owner, 2026-11-11: what has changed since the last run (replaces the deliverable comparison).
    "CP-8": (_VII + "cp8.md",),
    # Owner-directed, 2026-11-13 (Deploy V methods plan, Task 4): one CP-DR text, the cp-os
    # version 2.0 skill (sha256 0cc76aea, cp-os 5a78f93) with two named edits (open-web limit
    # conditional on the web-search rules; gap row typed `gap`, missing evidence never Blocked).
    # `cpdr.md` stays on disk for another runtime; it is no longer sent: it told the model
    # "Python composes the tables".
    "CP-DR": (
        _SKILLS + "cp-dr-deep-research/SKILL.md",
        _SKILLS + "cp-dr-deep-research/references/REF_CP-DR_STEPS.md",
        _SKILLS + "cp-os-credit-os/references/CP_DR_RESEARCH_BRIEF_V1.md",
    ),
    "CP-NEWS": (_SKILLS + "cp-news-issuer-news/SKILL.md",),
}
_UNSCORED_SKILLS = frozenset({"CP-NEWS"})
_CANON = "docs/reuse/selected-methods/CANON_SHARED.md"
# The reader-facing layer every prose module is sent (not the data modules).
_APPENDIX = f"{_CANON} § Analytical appendix"
READER_LAYER = (
    f"{_CANON} § Reader-facing research layer",
    f"{_CANON} § Credit-research reading order",
    # PROSE_PASSAGES says the canon's "table and appendix rules still apply"; the first section
    # ends at the next `####` heading, so the appendix rule needs its own entry.
    _APPENDIX,
)


def _method_of(module: str, paths: tuple[str, ...], *, scoped: bool) -> tuple[str, ...]:
    """The sections one module is sent, in order: its files (and the Confidence Score rules when
    any of them is a selected skill's), the reader layer unless it is a data module, and its
    register-scope section when ``scoped``."""
    return (
        *(
            (*paths, _SCORE)
            if any(p.startswith(_SKILLS) for p in paths) and module not in _UNSCORED_SKILLS
            else paths
        ),
        *(() if module in DATA_MODULES else READER_LAYER),
        *((f"{REGISTER_SCOPE} § {module}",) if scoped else ()),
    )


METHODS: dict[str, tuple[str, ...]] = {
    module: _method_of(module, paths, scoped=module in REGISTER_SCOPE_MODULES)
    for module, paths in _SELECTED.items()
}
# Owner, 2026-11-25 (ruling R12, plan C1 and C2): the method a (pathway, module) is sent in place of
# `METHODS[module]`. Credit screening runs CP-L10 as the archived five-screen method (SKILL.md, the
# five adaptive methods, the lite policy and the five schema references) instead of the one page
# the deactivated short snapshot is sent. The five `*payload.schema.txt` files are not sent: they
# are JSON Schema for the JSON payload the Markdown transport overrides, each refers to a base
# schema that is not in this repository, and what they constrain is restated in the sent SKILL.md
# and schema references. Every other (pathway, module) is sent `METHODS[module]`. This block, like
# every module's, is trimmed as it is sent (see `TRIMMED_METHODS`).
_L10 = _SKILLS + "cp-l10-financial-change-screen/"
SCREENING = ("credit_screening", "CP-L10")  # the one (pathway, module) with a method of its own
PATHWAY_SELECTED: dict[tuple[str, str], tuple[str, ...]] = {
    SCREENING: (
        _L10 + "SKILL.md",
        *(f"{_L10}references/REF_CP-L{n}_ADAPTIVE_METHOD.md" for n in (10, 20, 23, 30, 40)),
        _L10 + "references/CP-L10_CP_LITE_ANALYSIS_POLICY_v1.md",
        *(f"{_L10}references/CP-L{n}_SCHEMA_REFERENCE.md" for n in (10, 20, 23, 30, 40)),
    ),
}
# Each pathway method owes its module's register-scope section (`## CP-L10`: nothing cut, the 20
# registers required).
PATHWAY_METHODS: dict[tuple[str, str], tuple[str, ...]] = {
    key: _method_of(key[1], paths, scoped=True) for key, paths in PATHWAY_SELECTED.items()
}
_MODULE_BY_FIRST_SECTION = {files[0]: module for module, files in METHODS.items()} | {
    files[0]: module for (_, module), files in PATHWAY_METHODS.items()
}


def pathway_method(module: str, pathway: str | None) -> tuple[str, ...] | None:
    """The method ``pathway`` sends ``module`` instead of `METHODS[module]`; None if none."""
    return None if pathway is None else PATHWAY_METHODS.get((pathway, module))


def has_scope(module: str, pathway: str | None = None) -> bool:
    """Whether ``module`` carries a register-scope section in ``pathway``: one of the fifteen
    scoped modules in any pathway, or a module a pathway sends its own scoped method."""
    return module in REGISTER_SCOPE_MODULES or (
        pathway is not None and (pathway, module) in PATHWAY_METHODS
    )


def methods_for(module: str, pathway: str | None = None) -> tuple[str, ...]:
    """The sections ``module`` is sent in ``pathway``: its pathway method when there is one,
    else `METHODS[module]` (a KeyError for a module with no method, as `METHODS[module]` raises)."""
    found = pathway_method(module, pathway)
    return METHODS[module] if found is None else found


NOT_ANALYTICAL = frozenset({"CP-MODEL", "CP-8"})  # In the presets; each has its own route.

# Every module's method block is sent without its repeats (owner, 2026-11-25: "apply
# recommendations", then "add now apply to all modules";
# docs/sweeps/2026-11-25-instruction-length/REPORT.md). The method files are unchanged: the block
# is trimmed as it is sent. CP-4 alone had runs compared before it joined; the others joined on
# the owner's instruction, checked offline (no register or table id lost).
TRIMMED_METHODS = frozenset(METHODS)
# A paragraph body shorter than this is a heading, a table rule or a one-line note.
_REPEAT_FLOOR = 200
# Paragraphs that only tell the model to run a helper script or to copy what one prints, which
# `TRANSPORT_RULES` says cannot be done in this transport, and the worked example of a score the
# head says Python computes. A paragraph that also holds a rule that still applies is not listed.
CANNOT_APPLY = re.compile(
    r"## Invocation fields — binding before drafting\n"
    # the heading goes only with the script line under it: in CP-5 a live rule follows it
    r"|## Automated QA validation\nRun `python3 \./scripts/validate_handoff\.py"
    r"|Run `python3 \./scripts/validate_handoff\.py"
    r"|#### Worked example\n"
)
COMMENT_LINE = re.compile(r"<!--.*-->")


def _body(paragraph: str) -> str:
    """A paragraph without its heading line: the same text sent again under a renamed heading
    ("relocated from", "continued") is still a repeat."""
    first, _, rest = paragraph.strip().partition("\n")
    return rest.strip() if first.startswith("#") else paragraph.strip()


def trim_method(method: str) -> str:
    """A method block without its repeats: the second and later copies of a paragraph body of
    200 characters or more are dropped, and so is each paragraph that cannot apply in this
    transport. Check archived edit counts first, then apply the edits to the remaining text."""
    first_section = method.partition("\n")[0].removeprefix("=== ").partition(" sha256 ")[0]
    module = _MODULE_BY_FIRST_SECTION.get(first_section)
    if module is not None:
        validate_archive_replacements(module, method)
    seen: set[str] = set()
    kept = []
    for paragraph in re.split(r"\n[ \t]*\n", method):
        lines = paragraph.strip().split("\n")
        opening = "\n".join(line for line in lines if not COMMENT_LINE.fullmatch(line.strip()))
        if CANNOT_APPLY.match(opening + "\n"):
            marker = COMMENT_LINE.fullmatch(lines[0].strip()) and "BEGIN" in lines[0]
            if marker and not any("END" in line for line in lines[1:]):
                kept.append(lines[0])  # an opening marker whose closing one is further down
            continue
        body = _body(paragraph)
        if len(body) >= _REPEAT_FLOOR:
            if body in seen:
                continue
            seen.add(body)
        kept.append(paragraph)
    trimmed = "\n\n".join(kept)
    return apply_replacements(module, trimmed) if module is not None else trimmed


@dataclass(frozen=True)
class Phase:
    parent: str
    name: str
    register_prefix: str


# Keep method order, including structural priority before intercreditor control.
PHASES = {
    "CP-2C": Phase("CP-1A", "Sponsor and governance", "T2D."),
    "CP-1E": Phase("CP-1D", "Adjusted debt", "T1E."),
    "CP-2B": Phase("CP-2A", "Event and catalyst risk", "T5."),
    "CP-2F": Phase("CP-2E", "Environmental, social and governance risks", "T2G."),
    "CP-3A": Phase("CP-3", "Instrument priority and recovery", "T3B."),
    "CP-3B": Phase("CP-3", "Portfolio fit", "T3C."),
    "CP-4A": Phase("CP-4", "Covenant capacity", "T4C."),
    "CP-4B": Phase("CP-4", "Structural priority", "T4D."),
    "CP-4D": Phase("CP-4", "Intercreditor control", "T4F."),
    "CP-5A": Phase("CP-5", "Cross-module audit", "T5."),
    "CP-6A": Phase("CP-6", "Portfolio posture", "T6E."),
}

# Scoped companions extracted from the selected SKILL.md module blocks at 36c39519.
# Whole modules still receive the original archived method.
PHASE_STEP_FILES = {
    "CP-1E": "src/deploy_workflow/prompts/texts/REF_CP-1E_STEPS.md",
    "CP-4D": "src/deploy_workflow/prompts/texts/REF_CP-4D_STEPS.md",
}
_INLINE_PHASE_STEPS = re.compile(
    r'^#{3,4} (CP-1E|CP-4D) method\n\n<module id="\1"[^\n]*\n.*?^</module>\n+',
    re.MULTILINE | re.DOTALL,
)


# A consumer module needs the producer phase if it is in this run. The producer is
# already present through ordinary module dependency rules or an explicit selection.
# Consumer phases added by an earlier rule can trigger a later rule.
DEPENDENCIES = {
    "CP-2C": ("CP-2", "the credit scorecard"),
    "CP-3B": ("CP-6", "Portfolio posture"),
    "CP-3A": ("CP-3B", "Portfolio fit"),
    "CP-4A": ("CP-4C", "the recovery assessment"),
    "CP-4D": ("CP-4C", "the recovery assessment"),
    "CP-4B": ("CP-4D", "Intercreditor control"),
}

# Selectors whose content belongs to a phase rather than the parent core.
REPORT_PHASES = {
    ("CP-3", "compensation-preference"): "CP-3A",
    ("CP-3", "portfolio-fit"): "CP-3B",
    ("CP-3", "recommendation-portfolio-fit"): "CP-3B",
    ("CP-4", "capacity"): "CP-4A",
    ("CP-4", "covenant-tests-headroom"): "CP-4A",
}


def complete_phases(
    chosen: Collection[str], planned: Collection[str]
) -> tuple[dict[str, tuple[str, ...]], dict[str, str]]:
    """Complete scoped parents only. A whole parent already runs each phase."""
    selected = {phase for phase in PHASES if phase in chosen}
    parents = {PHASES[phase].parent for phase in selected}
    added: dict[str, str] = {}
    for phase, (consumer, label) in DEPENDENCIES.items():
        if (
            PHASES[phase].parent in parents
            and phase not in selected
            and (consumer in planned or consumer in selected)
        ):
            selected.add(phase)
            added[phase] = f"Needed by {label}."
    complete = {
        parent: tuple(
            phase for phase, info in PHASES.items() if info.parent == parent and phase in selected
        )
        for parent in planned
        if parent in parents
    }
    return complete, added


def scope_label(phases: Sequence[str]) -> str:
    """The same reader-facing names in the handoff and the run summary."""
    return "Analysis scope: Core analysis and " + ", ".join(PHASES[p].name for p in phases) + "."


def phase_active(phase: str, selected: Mapping[str, tuple[str, ...]]) -> bool:
    phases = selected.get(PHASES[phase].parent, ())
    return not phases or phase in phases


def method_check_enabled(module: str, phases: Mapping[str, tuple[str, ...]]) -> bool:
    """The recovery and headroom scripts read the instrument and capacity phase tables."""
    phase = {"CP-3": "CP-3A", "CP-4": "CP-4A"}.get(module)
    return phase is None or phase_active(phase, phases)


def owns_report_block(module: str, block: str, selected: Mapping[str, tuple[str, ...]]) -> bool:
    phase = REPORT_PHASES.get((module, block))
    return phase is None or phase_active(phase, selected)


def register_matches(ident: str, phases: Collection[str]) -> bool:
    return any(ident.startswith(PHASES[phase].register_prefix) for phase in phases)


def _scope_cuts(text: str, phases: Collection[str]) -> str:
    if not register_matches("T4C.9", phases):
        text = re.sub(r" \(for `T4C\.9`[^)]*\)", "", text)
    head, mark, tail = text.partition("do not write ")
    cuts, stop, after = tail.partition(". Any figure")
    if not (mark and stop):
        return text
    keep = [
        entry.strip()
        for entry in cuts.split(";")
        if not register_matches(entry.strip().split(" ", 1)[0], phases)
    ]
    return head + (
        mark + "; ".join(keep) + stop + after if keep else f"No register is cut. {after}"
    )


# The absorbed phase sections are headings in the selected SKILL.md. CP-4D is nested
# in CP-4B; CP-4D's dependency keeps the containing CP-4B section in the method.
_SECTION = re.compile(r"^(#{2,6}) Absorbed phase — (CP-[\w]+),[^\n]*\n", re.MULTILINE)
_REGISTER_DEF = re.compile(r"^( +)- \*\*(T[\w]+\.\d+)\*\*:", re.MULTILINE)
_REGISTER_LIST = re.compile(r"((?:\*\*)?required_register_ids(?:\*\*)?:[^\n]*\n(?: +-[^\n]*\n)*)")
_REGISTER_ID = re.compile(r"\bT[\w]+\.\d+\b")


def _without_sections(text: str, omitted: Collection[str]) -> str:
    """Remove omitted embedded methods at their heading depth."""
    for heading in reversed(list(_SECTION.finditer(text))):
        if heading[2] not in omitted:
            continue
        end = re.compile(rf"^#{{1,{len(heading[1])}}} ", re.MULTILINE).search(text, heading.end())
        text = text[: heading.start()] + (text[end.start() :] if end else "")
    return text


_COMPANIONS = re.compile(
    r"^For the absorbed `(CP-[\w]+)` phase on every run:\n(?:- [^\n]*\n)*",
    re.MULTILINE,
)


def _without_companions(text: str, omitted: Collection[str]) -> str:
    return _COMPANIONS.sub(lambda m: "" if m[1] in omitted else m[0], text)


def _without_registers(text: str, omitted: Collection[str]) -> str:
    """Filter the merged declared lists and nested register definitions in scoped methods."""
    for entry in reversed(list(_REGISTER_DEF.finditer(text))):
        if not register_matches(entry[2], omitted):
            continue
        next_peer = re.compile(rf"^(?: {{0,{len(entry[1])}}}- |#|\S)", re.MULTILINE)
        end = next_peer.search(text, text.find("\n", entry.end()) + 1)
        text = text[: entry.start()] + (text[end.start() :] if end else "")
    return _REGISTER_LIST.sub(lambda m: _filter_register_list(m[0], omitted), text)


def _filter_register_list(block: str, omitted: Collection[str]) -> str:
    return "".join(_filter_register_line(line, omitted) for line in block.splitlines(keepends=True))


def _filter_register_line(line: str, omitted: Collection[str]) -> str:
    head = re.match(r"\s*(?:- |(?:\*\*)?required_register_ids(?:\*\*)?: *)", line)
    if head is None:
        return line
    parts = line[head.end() :].rstrip("\n").split("; ")
    kept = [
        part
        for part in parts
        if not ((ident := _REGISTER_ID.search(part)) and register_matches(ident[0], omitted))
    ]
    if kept:
        return head[0] + "; ".join(kept) + "\n"
    return "" if head[0].endswith("- ") else head[0].rstrip() + " none\n"


def omitted_phases(module: str, selected: Collection[str]) -> set[str]:
    return {
        phase for phase, info in PHASES.items() if info.parent == module and phase not in selected
    }


def scope_section(
    name: str, text: str, module: str, selected: tuple[str, ...]
) -> tuple[str, str] | None:
    """A method section after scope selection, or None for an omitted phase companion."""
    omitted = omitted_phases(module, selected)
    basename = PurePosixPath(name).name
    if any(f"{phase}_" in basename for phase in omitted):
        return None
    if name.endswith(f"CPOS_REGISTER_SCOPE.md § {module}"):
        return name, _scope_cuts(text, selected)
    if basename == "SKILL.md":
        text = _without_sections(text, omitted)
        text = _INLINE_PHASE_STEPS.sub(lambda match: "" if match[1] in selected else match[0], text)
        text = _without_registers(text, omitted)
        text = _without_companions(text, omitted)
    return name, text
