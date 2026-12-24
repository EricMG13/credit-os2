"""The stage-aware Trust Strip and the original CP Confidence Score.

The formula, weights, caps and bands are those of CANON_SHARED.md (CP_CONFIDENCE_SCORE.md) and of
the archived `confidence_score.py`, whose float arithmetic and `round` (half to even) are kept
exactly. A module states inputs only; it never writes the score or the band; a blocked module
states one not-assessable row. Pure functions."""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import NamedTuple, TypedDict, Unpack

from deploy_workflow.handoff_contract import deduplicate_readiness_blockers
from deploy_workflow.prose_checks import bottom_line_text
from deploy_workflow.valuation_engine.dtos import (
    SCHEMA_VERSION,
    DealStage,
    EvidenceAxisDto,
    EvidenceBand,
    GroundingAxisDto,
    GroundingBand,
    ReadinessAxisDto,
    ReadinessBand,
    ReadinessBlocker,
    TrustStripDto,
)

HEADING = "Confidence inputs"
LINEAGE_WEIGHTS = {
    "directly sourced": 1.0,
    "calculated": 0.9,
    "assumption-based": 0.5,
    "analyst inference": 0.4,
    "weak lineage": 0.3,
    "untraced": 0.0,
    "conflicting": 0.0,
    "insufficient information": 0.0,
}
SOURCE_GATE = {"pass": 1.0, "partial": 0.7, "fail": 0.0}
PENALTIES = {"critical": 40, "material": 15, "minor": 3}
BANDS = ((80, "High"), (60, "Medium"), (40, "Low"), (0, "Insufficient Information"))

# The rows of the table, in the order a module is asked to write them: the lineage classes
# (counts of material claims whose strongest evidence is of that class), the required fields
# present and in all, the source gate, and the findings by severity.
LINEAGE_ROWS = (
    "Directly Sourced",
    "Calculated",
    "Assumption-Based",
    "Analyst Inference",
    "Weak Lineage",
    "Untraced",
    "Conflicting",
    "Insufficient Information",
)
PRESENT_ROW, TOTAL_ROW, GATE_ROW = "Fields present", "Fields total", "Source gate"
FIELD_ROWS = (PRESENT_ROW, TOTAL_ROW)
FINDING_ROWS = ("CRITICAL", "MATERIAL", "MINOR")
COUNT_ROWS = (*LINEAGE_ROWS, PRESENT_ROW, TOTAL_ROW, *FINDING_ROWS)
INPUT_ROWS = (*LINEAGE_ROWS, PRESENT_ROW, TOTAL_ROW, GATE_ROW, *FINDING_ROWS)
HEADER = ("Input", "Value")
# No real handoff counts 10**20 claims or findings. A claim or finding count with more digits is
# refused, so the float arithmetic on it cannot overflow (a 309-digit int cannot convert) and
# `score` itself raises ValueError for it, never OverflowError. Field counts only meet exact int
# division, which the archived script also does at any size; `from_handoff` bounds their digits
# under Python's own 4,300-digit limit on reading an int, so that limit never surfaces.
MAX_DIGITS = 20
MAX_COUNT = 10**MAX_DIGITS - 1
MAX_FIELD_DIGITS = 4000
FENCE = "```"
# A blocked module's Bottom line begins `Not assessable:` (the launcher's words, and the reader's
# test for a blocked module); it then writes the one row the launcher's blocked rule gives every
# table, `| Not assessable | Not supplied: <reason> |`, in place of the fourteen.
BLOCKED_MARK = "Not assessable:"
BLOCKED_ROW = "Not assessable"
GAP_MARK = "Not supplied:"

# What the library page shows when there is no score: one of these plain sentences, never model
# text, a heading marker or a module code. The detailed `reason` goes only to the retry message.
SHOWN_MISSING = "the inputs table is missing rows"
SHOWN_NOT_WHOLE = "the inputs table has a value that is not a whole number"
SHOWN_TWICE = "the inputs table is written more than once"
SHOWN_UNREADABLE = "the inputs table could not be read"
SHOWN_RANGE = "the inputs table has a value outside its allowed range"
SHOWN_BLOCKED = "the module was blocked, so no score is computed"
SHOWN = (
    SHOWN_MISSING,
    SHOWN_NOT_WHOLE,
    SHOWN_TWICE,
    SHOWN_UNREADABLE,
    SHOWN_RANGE,
    SHOWN_BLOCKED,
)


class Score(NamedTuple):
    value: int
    band: str
    status: str


@dataclass(frozen=True)
class Refused:
    """No score: `reason` says why in words for the module's retry; `shown` is the one plain
    sentence of `SHOWN` for the page; `absent` is true when the section is not there at all
    (nothing was asked of the module), false when it is there and wrong; `blocked` is true for a
    blocked module's one not-assessable row, which is the form it was asked to write."""

    reason: str
    absent: bool = False
    shown: str = SHOWN_UNREADABLE
    blocked: bool = False


class Absent(ValueError):
    """The handoff has no confidence inputs section at all."""


class Unreadable(ValueError):
    """The section is wrong; the message is the reason, `shown` the page sentence."""

    def __init__(self, reason: str, shown: str = SHOWN_UNREADABLE):
        super().__init__(reason)
        self.shown = shown


class Blocked(Unreadable):
    """A blocked module's one not-assessable row: no score, and nothing wrong."""

    def __init__(self) -> None:
        super().__init__("the module is blocked, so it states no inputs", SHOWN_BLOCKED)


def _is_blocked_row(text: str, rows: list[list[str]]) -> bool:
    """Exactly one body row, `Not assessable` with a stated gap, in a handoff whose Bottom line
    begins `Not assessable:`. Any other handoff writing it is wrong, as before."""
    if len(rows) != 2 or rows[1][0] != BLOCKED_ROW or len(rows[1]) != len(HEADER):
        return False
    cell = rows[1][1]
    if not (cell.startswith(GAP_MARK) and cell.removeprefix(GAP_MARK).strip()):
        return False
    return (bottom_line_text(text) or "").startswith(BLOCKED_MARK)


def _count(value: int, what: str, limit: int = MAX_COUNT) -> None:
    if value < 0:
        raise ValueError(f"negative {what}")
    if value > limit:
        raise ValueError(f"{what} has more than {len(str(limit))} digits")


def _band(value: int) -> str:
    return next(name for threshold, name in BANDS if value >= threshold)


def score(
    lineage: dict[str, int],
    fields_present: int,
    fields_total: int,
    source_gate: str,
    findings: dict[str, int],
) -> Score:
    """The score, band and QA status; ValueError, as the script exits 2, for an input it refuses."""
    gate = str(source_gate).strip().casefold()
    if gate not in SOURCE_GATE:
        raise ValueError(f"Source gate must be one of {sorted(SOURCE_GATE)}, got {source_gate!r}")
    if fields_total <= 0:
        raise ValueError("Fields total must be positive")
    if not 0 <= fields_present <= fields_total:
        raise ValueError(f"Fields present {fields_present} is outside 0..{fields_total}")
    total, weighted = 0, 0.0
    for name, count in lineage.items():
        key = str(name).strip().casefold()
        if key not in LINEAGE_WEIGHTS:
            raise ValueError(f"unknown lineage class {name!r}")
        _count(count, f"claim count for {name!r}")
        weighted += LINEAGE_WEIGHTS[key] * count
        total += count
    evidence = (weighted / total) * 100.0 if total else 0.0  # No claims is not perfect evidence.
    coverage = (fields_present / fields_total) * 100.0
    penalty, counts = 0, {}
    for severity, count in findings.items():
        key = str(severity).strip().casefold()
        if key not in PENALTIES:
            raise ValueError(f"unknown finding severity {severity!r}")
        _count(count, f"finding count for {severity!r}")
        penalty += PENALTIES[key] * count
        counts[key] = count
    raw = (0.6 * evidence + 0.4 * coverage) * SOURCE_GATE[gate] - penalty
    capped = max(0, min(100, raw))
    if counts.get("critical"):
        capped, status = min(capped, 39), "Blocked"
    elif counts.get("material"):
        capped, status = min(capped, 59), "Restricted"
    else:
        status = "Passed"
    value = round(capped)  # Half to even, as the script's `int(round(..))`; an int result.
    return Score(value, _band(value), status)


def _table_rows(lines: list[str]) -> list[list[str]]:
    rows = [
        [cell.strip() for cell in line.strip().strip("|").split("|")]
        for line in lines
        if line.startswith("|")
    ]
    return [row for row in rows if not all(re.fullmatch(r":?-+:?", cell) for cell in row)]


def _lines(text: str) -> tuple[list[str], list[bool]]:
    """The text's lines, and for each whether it is a fence marker or inside a fence: fenced text
    is an example, not the table (as prose_checks reads it). A marker line is blanked."""
    lines: list[str] = []
    fenced: list[bool] = []
    inside = False
    for line in text.splitlines():
        marker = line.lstrip().startswith(FENCE)
        inside ^= marker
        lines.append("" if marker else line.rstrip())
        fenced.append(inside or marker)
    return lines, fenced


def inputs(text: str) -> dict[str, str]:
    """The table's rows by input name. `Absent` when there is no section, `ValueError` (its
    message the reason) when the section is not a well-formed table; `from_handoff` turns both
    into a `Refused`."""
    lines, fenced = _lines(text)
    at = [i for i, line in enumerate(lines) if line == f"### {HEADING}" and not fenced[i]]
    if not at:
        raise Absent(f"there is no `### {HEADING}` section")
    if len(at) > 1:
        raise Unreadable(f"`### {HEADING}` is written more than once", SHOWN_TWICE)
    body: list[str] = []
    for i in range(at[0] + 1, len(lines)):
        if fenced[i]:
            continue
        if lines[i].startswith("#"):
            break
        body.append(lines[i])
    rows = _table_rows(body)
    if not rows or tuple(rows[0]) != HEADER:
        raise Unreadable(f"`### {HEADING}` needs a table headed `| {' | '.join(HEADER)} |`")
    if _is_blocked_row(text, rows):
        raise Blocked
    found: dict[str, str] = {}
    for row in rows[1:]:
        if len(row) != len(HEADER):
            raise Unreadable(f"a `{HEADING}` row needs 2 cells: {' | '.join(row)}")
        if row[0] not in INPUT_ROWS:
            raise Unreadable(f"`{row[0]}` is not an input; the rows are {', '.join(INPUT_ROWS)}")
        if row[0] in found:
            raise Unreadable(f"`{row[0]}` is stated twice")
        found[row[0]] = row[1]
    missing = [name for name in INPUT_ROWS if name not in found]
    if missing:
        raise Unreadable(
            f"the `{HEADING}` table has no row for {', '.join(missing)}", SHOWN_MISSING
        )
    return found


def _check_counts(found: dict[str, str]) -> None:
    malformed, oversized = [], []
    first = None
    for name in COUNT_ROWS:
        if not re.fullmatch(r"\d+", found[name]):
            first = first or SHOWN_NOT_WHOLE
            malformed.append(f'`{name}` ("{found[name]}")')
        elif len(found[name]) > (MAX_FIELD_DIGITS if name in FIELD_ROWS else MAX_DIGITS):
            first = first or SHOWN_RANGE
            oversized.append(f'`{name}` ("{found[name]}")')
    if first is None:
        return
    issues = []
    if malformed:
        issues.append(f"use digits only in the Value cells for {', '.join(malformed)}")
    if oversized:
        issues.append(f"these Value cells have too many digits: {', '.join(oversized)}")
    total, present = (
        int(value) if re.fullmatch(rf"\d{{1,{MAX_FIELD_DIGITS}}}", value) else None
        for value in (found[TOTAL_ROW], found[PRESENT_ROW])
    )
    if total == 0:
        issues.append(f'{TOTAL_ROW} "{found[TOTAL_ROW]}" must be positive')
    elif total is not None and present is not None and present > total:
        issues.append(f'{PRESENT_ROW} "{found[PRESENT_ROW]}" is outside 0..{total}')
    raise Unreadable(f"{HEADING}: {'. '.join(issues)}. State the actual counts", first)


def from_handoff(text: str) -> Score | Refused:
    """The score of a handoff's inputs table, or the reason there is none."""
    try:
        found = inputs(text)
        _check_counts(found)
        if found[GATE_ROW].strip().casefold() not in SOURCE_GATE:
            raise Unreadable(
                f"{GATE_ROW} must be one of {sorted(SOURCE_GATE)}, got {found[GATE_ROW]!r}"
            )
        n = {name: int(found[name]) for name in COUNT_ROWS}
        return score(
            {name: n[name] for name in LINEAGE_ROWS},
            n[PRESENT_ROW],
            n[TOTAL_ROW],
            found[GATE_ROW],
            {name: n[name] for name in FINDING_ROWS},
        )
    except Absent as error:
        return Refused(str(error), absent=True)
    except Blocked as error:
        return Refused(str(error), shown=error.shown, blocked=True)
    except Unreadable as error:
        return Refused(str(error), shown=error.shown)
    except ValueError as error:  # `score` refusing a value that is outside what it allows
        return Refused(str(error), shown=SHOWN_RANGE)


STAGE_DUE_CORE: Mapping[DealStage, tuple[str, ...]] = {
    "pre_launch": (
        "Preliminary financials OR teaser/investor deck",
        "Capital-structure/deal summary",
    ),
    "marketed": (
        "Preliminary OM / lender presentation",
        "Audited historicals (≥2y, incl. inside Prelim OM)",
        "Summary terms (summary_terms+)",
        "Price talk",
    ),
    "priced": (
        "Final OM / final term sheet",
        "Final pricing terms",
        "Audited historicals (≥2y)",
        "Pro-forma cap table",
    ),
    "executed": (
        "Executed credit agreement/indenture",
        "Audited financials",
        "Current cap table",
        "Facility register",
    ),
    "secondary": (
        "Latest audited annuals",
        "Latest interim/quarterly",
        "Executed credit agreement/indenture",
        "Current market/RV pricing",
    ),
}
STAGE_DUE_SUPPORTING: Mapping[DealStage, tuple[str, ...]] = {
    "pre_launch": ("Sector/peer comps OR RV book", "Management/rating agency summary"),
    "marketed": (
        "Management model / financial projections",
        "Rating agency presale / credit opinion",
        "Current peer RV book",
        "Historical quarterly/interim bridge",
    ),
    "priced": ("Rating agency report", "Current peer RV book", "Quarterly/interim financials"),
    "executed": ("Latest quarterly/interim", "Rating agency report", "Peer RV book"),
    "secondary": (
        "Latest earnings presentation/transcript",
        "Rating agency report",
        "Compliance certificate / covenant calculation",
    ),
}
STAGE_NOT_YET_DUE: Mapping[DealStage, tuple[str, ...]] = {
    "pre_launch": (
        "Executed credit agreement",
        "final OM/indenture",
        "final pricing",
        "compliance cert",
    ),
    "marketed": (
        "Executed credit agreement/indenture",
        "final pricing",
        "post-close compliance cert",
    ),
    "priced": ("Executed credit agreement (pre-funding)", "first compliance cert"),
    "executed": ("First post-close compliance cert (if < 90d from close)",),
    "secondary": (),
}


def stage_evidence_checklist(deal_stage: DealStage) -> dict[str, str]:
    """The v1 wire IDs and names of the documents due at this stage, core first."""
    return {
        f"{group}_{position}": name
        for group, names in (
            ("core", STAGE_DUE_CORE[deal_stage]),
            ("supporting", STAGE_DUE_SUPPORTING[deal_stage]),
        )
        for position, name in enumerate(names, 1)
    }


class _EvidenceDocuments(TypedDict, total=False):
    """Document names the host can supply alongside aggregate counts."""

    missing_due: tuple[str, ...] | None
    not_yet_due: tuple[str, ...] | None


def _evidence_band(
    core: tuple[int, int], supp: tuple[int, int], solvency_core_ok: bool
) -> EvidenceBand:
    core_present, core_due = core
    supp_present, supp_due = supp
    if core_present == core_due and supp_present * 10 >= supp_due * 9:
        return "Full"
    total_present = core_present + supp_present
    total_due = core_due + supp_due
    if not solvency_core_ok:
        return "Sparse"
    if core_present * 4 >= core_due * 3 and total_present * 20 >= total_due * 13:
        return "Working"
    if total_present * 5 >= total_due * 2:
        return "Preliminary"
    return "Sparse"


def evidence_axis(
    deal_stage: DealStage,
    *,
    core: tuple[int, int],
    supp: tuple[int, int],
    solvency_core_ok: bool,
    **documents: Unpack[_EvidenceDocuments],
) -> EvidenceAxisDto:
    """Band due-document counts. Pass exact missing names when document identities are known.

    Counts alone identify the incomplete groups, so the fallback gives those stage checklists.
    """
    if documents.keys() - {"missing_due", "not_yet_due"}:
        raise TypeError("Unknown evidence document override")
    core_present, core_due = core
    supp_present, supp_due = supp
    if core_due < 1 or supp_due < 1:
        raise ValueError("Evidence due counts must be positive")
    if not (0 <= core_present <= core_due and 0 <= supp_present <= supp_due):
        raise ValueError("Evidence present counts must be between zero and their due counts")

    missing_due = documents.get("missing_due")
    if missing_due is None:
        missing_due = (
            *(STAGE_DUE_CORE[deal_stage] if core_present < core_due else ()),
            *(STAGE_DUE_SUPPORTING[deal_stage] if supp_present < supp_due else ()),
        )
    not_yet_due = documents.get("not_yet_due")
    if not_yet_due is None:
        not_yet_due = STAGE_NOT_YET_DUE[deal_stage]
    return EvidenceAxisDto(
        deal_stage,
        _evidence_band(core, supp, solvency_core_ok),
        core_present,
        core_due,
        supp_present,
        supp_due,
        solvency_core_ok,
        not_yet_due=not_yet_due,
        missing_due=missing_due,
    )


def _grounding_band(
    assessable: int, verified: int, critical: int, material: int, minor: int
) -> GroundingBand:
    if critical >= 1:
        return "Unusable"
    if assessable == 0:
        return "Not Assessed"
    if material >= 1 or minor >= 2 or verified * 20 < assessable * 13:
        return "Weak"
    if minor == 0 and verified * 20 >= assessable * 17:
        return "Strong"
    return "Moderate"


def grounding_axis(
    *,
    total_claims: int,
    verified_assessable: int,
    expected_absences: int = 0,
    insufficient_info_disclosures: int = 0,
    findings: Mapping[str, int] | None = None,
) -> GroundingAxisDto:
    """Grade the assessable claims, retaining the two excluded counts separately."""
    if isinstance(total_claims, bool):
        raise TypeError("Total claims must be an integer")
    assessable = total_claims - expected_absences - insufficient_info_disclosures
    if not 0 <= verified_assessable <= assessable:
        raise ValueError("Verified claims must be between zero and the assessable claim count")
    counts = dict.fromkeys(PENALTIES, 0)
    for severity, count in (findings if findings is not None else {}).items():
        key = str(severity).strip().casefold()
        if key not in PENALTIES:
            raise ValueError(f"unknown finding severity {severity!r}")
        if isinstance(count, bool) or not isinstance(count, int):
            raise TypeError(f"finding count for {severity!r} must be an integer")
        if count < 0:
            raise ValueError(f"finding count for {severity!r} must be a non-negative integer")
        counts[key] += count
    critical = counts["critical"]
    material = counts["material"]
    minor = counts["minor"]
    return GroundingAxisDto(
        _grounding_band(assessable, verified_assessable, critical, material, minor),
        assessable,
        verified_assessable,
        critical,
        material,
        minor,
        expected_absences,
        insufficient_info_disclosures,
    )


def readiness_axis(
    evidence: EvidenceAxisDto | None,
    grounding: GroundingAxisDto,
    blockers: Sequence[ReadinessBlocker],
    *,
    blockers_complete: bool = True,
) -> ReadinessAxisDto:
    """Combine the two axes and the full set of module-written blockers."""
    deduped = deduplicate_readiness_blockers(blockers)
    blocking_count = sum(blocker.severity == "blocking" for blocker in deduped)
    conditional_count = len(deduped) - blocking_count
    band: ReadinessBand
    if (
        evidence is None
        or not blockers_complete
        or grounding.band in {"Unusable", "Weak", "Not Assessed"}
        or blocking_count >= 1
        or (evidence.band == "Sparse" and not evidence.solvency_core_ok)
    ):
        band = "Not Decidable"
    elif (
        grounding.band == "Strong"
        and evidence.band in {"Full", "Working"}
        and conditional_count == 0
    ):
        band = "Ready"
    else:
        band = "Conditional"
    return ReadinessAxisDto(band, blocking_count, conditional_count, deduped)


def _rollup_grounding(module_groundings: Iterable[GroundingAxisDto]) -> GroundingAxisDto:
    # A critical finding remains scored even when the module has no assessable claims.
    scored = [axis for axis in module_groundings if axis.band != "Not Assessed"]
    assessable = sum(axis.assessable for axis in scored)
    verified = sum(axis.verified_assessable for axis in scored)
    critical = sum(axis.critical_errors for axis in scored)
    material = sum(axis.material_errors for axis in scored)
    minor = sum(axis.minor_errors for axis in scored)
    band = _grounding_band(assessable, verified, critical, material, minor)
    bands = {axis.band for axis in scored}
    if "Unusable" in bands:
        band = "Unusable"
    elif "Weak" in bands:
        band = "Weak"
    return GroundingAxisDto(
        band,
        assessable,
        verified,
        critical,
        material,
        minor,
        sum(axis.expected_absences for axis in scored),
        sum(axis.insufficient_info_disclosures for axis in scored),
    )


def rollup_trust_strip(
    evidence: EvidenceAxisDto | None,
    module_groundings: Iterable[GroundingAxisDto],
    blockers: Sequence[ReadinessBlocker] | None,
    *,
    legacy_archive: bool = False,
    blockers_complete: bool = True,
) -> TrustStripDto:
    """Roll up module grounding and blockers against the host's run-wide evidence check.

    Pass None when legacy handoffs never supplied blockers, or set legacy_archive when the
    host had to map the deal stage from historical fields.
    """
    grounding = _rollup_grounding(module_groundings)
    readiness = readiness_axis(
        evidence, grounding, blockers or (), blockers_complete=blockers_complete
    )
    return TrustStripDto(
        SCHEMA_VERSION, evidence, grounding, readiness, legacy_archive or blockers is None
    )
