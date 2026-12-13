"""Validate marked CP-5 audit tables and reject fault grades on declared limitations (D653)."""

from __future__ import annotations

import re
import unicodedata

from deploy_vii import registry
from deploy_workflow.handoff_contract import HandoffTask

MARKER = "CP-5 per-module audit contract v1"
FAULTS = frozenset({"critical", "major"})
GRADES = FAULTS | {"minor"}
_SECTION = re.compile(r"^###\s+(.+?)\s*$")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)\s*$")
_NO_LIMITATION = re.compile(r"none|no(?:material)?limitations|noneidentified|notapplicable|n/?a")
# Copying a passage may change its spacing, Markdown, quotation marks and dash style; no more.
_LOOSE = re.compile(r"""[\s*_`|\\'"‘’“”]+""")
_DASHES = str.maketrans(dict.fromkeys("‐‑–—−", "-"))
_GAP = re.compile(r"…|\.{3}")
_EDGE = ".,;:!?()[]"
_CELL = re.compile(r"(?<!\\)\|")
_RULE = re.compile(r"\|(?:\s*:?-+:?\s*\|){4}")


def is_audit(task: HandoffTask) -> bool:
    """Whether the task has both a CP-5 audit id and the audit contract marker."""
    return registry.is_audit_id(task.module_id) and MARKER in task.instructions.decode(
        "utf-8", errors="replace"
    )


def _section(text: str, heading: str, *, to_end: bool = False) -> list[str]:
    lines, found = [], False
    for line in text.splitlines():
        if found:
            if not to_end and (line.startswith("## ") or _SECTION.match(line)):
                break
            lines.append(line)
        elif match := _SECTION.match(line):
            found = match[1].casefold() == heading.casefold()
    return lines


def _flat(text: str) -> str:
    return _LOOSE.sub("", unicodedata.normalize("NFKC", text)).translate(_DASHES).casefold()


def _parts(quote: str) -> list[str]:
    """The passages a quote copies, without the list marker or the marks around them."""
    bare = (_ITEM.sub(r"\1", raw.strip("\"'“”‘’ ")) for raw in _GAP.split(quote))
    return [part for raw in bare if (part := _flat(raw).strip(_EDGE))]


def _outside(handoff: str) -> str:
    """The handoff without its declared limitations; `Basis:` lines and "None" stay."""
    section = _section(handoff, "Limitations")
    kept = [x for x in section if x.strip().casefold().startswith("basis:")]
    if not limitations(handoff):
        kept = section
    lines = handoff.splitlines()
    heads = (i for i, x in enumerate(lines, 1) if re.match(r"(?i)###\s+limitations\s*$", x))
    start = next(heads, len(lines))
    lines[start : start + len(section)] = ["\0", *kept, "\0"]
    return _flat("\n".join(lines))


def limitations(handoff: str) -> list[str]:
    """The bullets and prose paragraphs of the handoff's `### Limitations` section."""
    items: list[str] = []
    starts_item = True
    for line in _section(handoff, "Limitations"):
        line = line.strip()
        if not line or line.casefold().startswith("basis:"):
            starts_item = True
        elif starts_item or _ITEM.match(line):
            items.append(_ITEM.sub(r"\1", line))
            starts_item = False
        else:
            items[-1] += " " + line
    return [item for item in items if not _NO_LIMITATION.fullmatch(_flat(item).strip(_EDGE + "-"))]


def _cells(row: str) -> list[str]:
    cells = _CELL.split(row)
    if cells[0] or cells[-1]:
        return []
    return [cell.strip().replace(r"\|", "|") for cell in cells[1:-1]]


def audit_issues(audited: str, audit: str) -> tuple[str, ...]:
    """The issues of ``audit``, an audit of the handoff ``audited``; empty when it is accepted."""
    rows = [line.strip() for line in _section(audit, "Audit findings", to_end=True) if line.strip()]
    if (
        len(rows) < 2
        or [cell.casefold() for cell in _cells(rows[0])]
        != ["#", "severity", "finding", "quoted text"]
        or not _RULE.fullmatch(rows[1])
    ):
        return ("Write `### Audit findings` as `| # | Severity | Finding | Quoted text |`.",)
    declared = [(item, _flat(item).strip(_EDGE)) for item in limitations(audited)]
    whole, outside = _flat(audited), _outside(audited)
    issues: list[str] = []
    inexact: list[str] = []
    for row in rows[2:]:  # the header and its rule
        if len(cells := _cells(row)) != 4:
            issues.append(f"Audit finding row `{row.strip()[:60]}` needs four cells.")
            continue
        number, grade, _, quote = cells
        if grade.casefold() not in GRADES:
            issues.append(f"Finding {number}: severity `{grade}` is not Critical, Major or Minor.")
        elif grade.casefold() in FAULTS:
            parts = _parts(quote)
            if not parts:
                issues.append(
                    f"Finding {number} is graded {grade} and must quote the text it faults."
                )
            elif any(part not in whole for part in parts):
                inexact.append(number)
            else:
                issues.extend(_limit_issues(number, grade, parts, declared, outside))
    if inexact:
        issues.append(
            f"Findings {', '.join(inexact)}: the Quoted text is not in the audited handoff word "
            "for word. Copy each passage exactly, and mark a gap inside it with `...`."
        )
    return tuple(issues)


def _limit_issues(
    number: str, grade: str, parts: list[str], declared: list[tuple[str, str]], outside: str
) -> list[str]:
    """Where the passage stands decides: a fault needs text outside the declared limitations."""
    limits = {flat for _, flat in declared}
    limited = next((part for part in parts if part in limits or part not in outside), None)
    if limited is None:
        return []
    item = next((i for i, flat in declared if limited in flat or flat in limited), limited)
    return [
        (
            f"Finding {number} is graded {grade} but quotes a limitation the audited module "
            f"declared ({item[:120]}): a declared limitation is never a fault; grade it Minor or "
            "drop it."
        )
    ]


def judged(task: HandoffTask, response: bytes) -> tuple[str, ...]:
    """Check the response against the task's one audited handoff."""
    try:
        text = response.decode("utf-8")
    except UnicodeDecodeError:
        return ("The response must be UTF-8 Markdown.",)
    if len(task.handoffs) != 1:
        raise ValueError(f"cpos_audit: {task.module_id} must be sent exactly one handoff")
    (handoff,) = task.handoffs.values()
    return audit_issues(handoff.decode("utf-8"), text)
