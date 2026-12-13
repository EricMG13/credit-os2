"""Validate marked CP-5 audit tables and reject fault grades on declared limitations (D653)."""

from __future__ import annotations

import re

from deploy_vii import registry
from deploy_workflow.handoff_contract import HandoffTask

MARKER = "CP-5 per-module audit contract v1"
FAULTS = frozenset({"critical", "major"})
GRADES = FAULTS | {"minor"}
_SECTION = re.compile(r"^###\s+(.+?)\s*$")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)\s*$")
_NO_LIMITATION = re.compile(r"none|no (?:material )?limitations|none identified|not applicable|n a")
# Marks that can join two words. A mark inside a number (1,000, 0.5, 1/3) or a range dash stays.
_JOINT = re.compile(r'--+|[—…;!?"“”()[\]{}|]|(?<=[a-z])–(?=[a-z])|(?<!\d)[,:/]|[.,:/](?!\d)')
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
    text = _ITEM.sub(r"\1", re.sub(r"^(?:[\s\"'“”‘’_`~…]|\.\.\.|\*(?=\S))*", "", text))
    text = _JOINT.sub(" ", re.sub(r"[*`\\]", "", text)).replace("’", "'").casefold()
    return " ".join(w for raw in text.split() if (w := raw.strip("'‘_")) not in {"", "-", "–"})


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
    return [item for item in items if not _NO_LIMITATION.fullmatch(_flat(item))]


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
    declared = [(item, _flat(item)) for item in limitations(audited)]
    issues: list[str] = []
    for row in rows[2:]:  # the header and its rule
        if len(cells := _cells(row)) != 4:
            issues.append(f"Audit finding row `{row.strip()[:60]}` needs four cells.")
            continue
        number, grade, _, quote = cells
        if grade.casefold() not in GRADES:
            issues.append(f"Finding {number}: severity `{grade}` is not Critical, Major or Minor.")
        elif grade.casefold() in FAULTS:
            issues.extend(_fault_issues(number, grade, quote, declared))
    return tuple(issues)


def _fault_issues(number: str, grade: str, quote: str, limits: list[tuple[str, str]]) -> list[str]:
    quoted = _flat(quote)
    if not quoted:
        return [f"Finding {number} is graded {grade} and must quote the text it faults."]
    # A clipped last word with only one or two of its letters present cannot match.
    suffix = r"[^\W\d_]*" if f" {quoted}"[-3:].isalpha() else ""
    in_limit = re.compile(rf"(?<!\S){re.escape(quoted)}{suffix}(?!\S)").search
    return [
        f"Finding {number} is graded {grade} but quotes a limitation the audited module declared "
        f"({item[:120]}): a declared limitation is never a fault; grade it Minor or drop it."
        for item, flat in limits
        if in_limit(flat) or (flat.count(" ") >= 4 and f" {flat} " in f" {quoted} ")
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
