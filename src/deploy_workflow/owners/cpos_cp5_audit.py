"""The check of a CP-5 per-module audit (D653, D-A11).

An audit answers with a `### Audit findings` table `| # | Severity | Finding | Quoted text |`;
`Critical` and `Major` are fault grades. A limitation the audited module declared in its
`### Limitations` list is never a fault, so a fault-graded row whose quoted text lies inside one of
those items is rejected, naming the limitation. The check runs only on a task whose instructions
carry `MARKER`: no marker, no check.
"""

from __future__ import annotations

import re

from deploy_workflow.handoff_contract import HandoffTask

MARKER = "CP-5 per-module audit contract v1"
FAULTS = frozenset({"critical", "major"})
GRADES = FAULTS | {"minor"}
_SECTION = re.compile(r"^###\s+(.+?)\s*$")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)\s*$")
_CELL = re.compile(r"(?<!\\)\|")


def is_audit(task: HandoffTask) -> bool:
    """Whether ``task`` is a CP-5 per-module audit: its instructions carry the marker."""
    return MARKER in task.instructions.decode("utf-8", errors="replace")


def _section(text: str, heading: str) -> list[str]:
    """The lines under the first ``### heading`` up to the next ``##`` or ``###`` heading."""
    lines, found = [], False
    for line in text.splitlines():
        if found and (line.startswith("## ") or _SECTION.match(line)):
            break
        if found:
            lines.append(line)
        else:
            match = _SECTION.match(line)
            found = match is not None and match.group(1).casefold() == heading.casefold()
    return lines


def _flat(text: str) -> str:
    return " ".join(text.replace("`", "").replace("*", "").split()).strip("\"'“”‘’ ").casefold()


def limitations(handoff: str) -> list[str]:
    """The items of the handoff's `### Limitations` list, each on one line."""
    items: list[str] = []
    for line in _section(handoff, "Limitations"):
        if match := _ITEM.match(line):
            items.append(match.group(1))
        elif items and line.strip():
            items[-1] += " " + line.strip()  # a wrapped item
    return items


def audit_issues(audited: str, audit: str) -> tuple[str, ...]:
    """The issues of ``audit``, an audit of the handoff ``audited``; empty when it is accepted."""
    rows = [line for line in _section(audit, "Audit findings") if line.lstrip().startswith("|")]
    if not rows:
        return (
            "Write `### Audit findings` as the table `| # | Severity | Finding | Quoted text |`.",
        )
    declared = [(item, _flat(item)) for item in limitations(audited)]
    issues: list[str] = []
    for row in rows[2:]:  # the header and its rule
        cells = [c.strip() for c in _CELL.split(row.strip())[1:-1]]
        if len(cells) != 4:
            issues.append(f"Audit finding row `{row.strip()[:60]}` needs four cells.")
            continue
        number, grade, _, quote = cells
        if grade.casefold() not in GRADES:
            issues.append(f"Finding {number}: severity `{grade}` is not Critical, Major or Minor.")
        elif grade.casefold() in FAULTS:
            issues.extend(_fault_issues(number, grade, quote, declared))
    return tuple(issues)


def _fault_issues(
    number: str, grade: str, quote: str, declared: list[tuple[str, str]]
) -> list[str]:
    if not _flat(quote):
        return [f"Finding {number} is graded {grade} and must quote the text it faults."]
    return [
        f"Finding {number} is graded {grade} but quotes a limitation the audited module declared "
        f"({item[:120]}): a declared limitation is never a fault; grade it Minor or drop it."
        for item, flat in declared
        if _flat(quote) in flat
    ]


def judged(task: HandoffTask, response: bytes) -> tuple[str, ...]:
    """The issues of ``response`` to the audit task ``task``, which is sent one handoff: the
    audited module's."""
    try:
        text = response.decode("utf-8")
    except UnicodeDecodeError:
        return ("The response must be UTF-8 Markdown.",)
    if len(task.handoffs) != 1:
        raise ValueError(f"cpos_audit: {task.module_id} must be sent exactly one handoff")
    (handoff,) = task.handoffs.values()
    return audit_issues(handoff.decode("utf-8"), text)
