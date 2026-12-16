"""Validate marked CP-5 audit tables and reject fault grades on declared limitations (D653)."""

from __future__ import annotations

import re

from deploy_workflow.handoff_contract import AUDIT_MARKER, HandoffTask, is_audit_task

MARKER = AUDIT_MARKER

FAULTS = frozenset({"critical", "major"})
GRADES = FAULTS | {"minor"}
_SECTION = re.compile(r"^###\s+(.+?)\s*$")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)\s*$")
_NO_LIMITATION = re.compile(
    r"none|no (?:material )?limitations|none identified|not applicable|n/?a"
)
# Copying a passage may change its spacing, Markdown, quotation marks and dash style; no more.
_DROPPED = re.compile(r"[*_`\\]|(?<=\w)['’](?=\w)")
_SPACE = re.compile(r"""(?:[\s|—'"‘’“”]|--)+""")
_DASHES = str.maketrans(dict.fromkeys("‐‑–−", "-"))
_LONE = re.compile(r" (?:- )+|^- | -$")
_GAP = re.compile(r"…|\.{3}")
_EDGE = re.compile(r"^(?:[ ,;:!?]|\.(?!\d))+|[ .,;:!?]+$")  # `.5x` keeps its point
_CELL = re.compile(r"(?<!\\)\|")
_DIVIDER = re.compile(r"\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)+\|?")
_RULE = re.compile(r"\|(?:\s*:?-+:?\s*\|){4}")


def is_audit(task: HandoffTask) -> bool:
    """Whether the task has both a CP-5 audit id and the audit contract marker."""
    return is_audit_task(task.module_id, task.instructions)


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


def _limitation_spans(handoff: str) -> list[tuple[int, list[str]]]:
    """Each `### Limitations` section under `## Findings` (or before any `##`), falling back to
    all sections when none appear there, as ``(body_start_line_index, body_lines)``."""
    all_spans: list[tuple[int, list[str], str | None]] = []
    current_h2: str | None = None
    start: int | None = None
    body: list[str] = []
    span_h2: str | None = None
    for idx, line in enumerate(handoff.splitlines()):
        is_h2 = line.startswith("## ")
        match = None if is_h2 else _SECTION.match(line)
        if start is not None and (is_h2 or match is not None):
            all_spans.append((start, body, span_h2))
            start = None
        if is_h2:
            current_h2 = line[3:].strip().casefold()
        elif match is not None and match[1].casefold() == "limitations":
            start, body, span_h2 = idx + 1, [], current_h2
        elif start is not None:
            body.append(line)
    if start is not None:
        all_spans.append((start, body, span_h2))
    findings = [(s, b) for s, b, h2 in all_spans if h2 in (None, "findings")]
    return findings or [(s, b) for s, b, _ in all_spans]


def _before_audit_findings(audit: str) -> bool:
    """Whether ``audit`` has non-whitespace text, front matter or headings before
    `### Audit findings`."""
    for line in audit.splitlines():
        if match := _SECTION.match(line):
            return match[1].casefold() != "audit findings"
        if line.strip():
            return True
    return False


def _flat(text: str) -> str:
    text = _SPACE.sub(" ", _DROPPED.sub("", text)).translate(_DASHES)
    return _LONE.sub(" ", text).casefold()


def _stands(part: str, text: str) -> bool:
    """Whether the passage stands in the text as whole words and figures, signs and units too."""
    before = r"(?<![^\s\0(\[])" if part[0].isalpha() else r"(?<![^\s\0])"
    return bool(re.search(rf"{before}{re.escape(part)}(?=[.,;:!?)\]]*(?:[\s\0]|$))", text))


def _parts(quote: str) -> list[str]:
    """The passages a quote copies, without the list marker or the marks around them."""
    bare = (_ITEM.sub(r"\1", raw.strip("\"'“”‘’ ")) for raw in _GAP.split(quote))
    return [part for raw in bare if any(map(str.isalnum, part := _EDGE.sub("", _flat(raw))))]


def _outside(handoff: str) -> str:
    """The handoff without its declared limitations; their `Basis:` lines stay."""
    if not limitations(handoff):
        return _flat(handoff)
    lines = handoff.splitlines()
    for start, section in reversed(_limitation_spans(handoff)):
        kept = [x for x in section if x.strip().casefold().startswith("basis:")]
        lines[start : start + len(section)] = ["\0", *kept, "\0"]
    return _flat("\n".join(lines))


def limitations(handoff: str) -> list[str]:
    """The bullets, table rows and prose paragraphs of `### Limitations` under `## Findings`."""
    items: list[str] = []
    for _, section in _limitation_spans(handoff):
        starts_item = True
        in_table = False
        for raw_line in section:
            line = raw_line.strip()
            if not line or line.casefold().startswith("basis:"):
                starts_item, in_table = True, False
                continue
            in_table = not _ITEM.match(line) and (in_table or bool(_DIVIDER.fullmatch(line)))
            row = line.startswith("|") or (in_table and bool(_CELL.search(line)))
            if starts_item or _ITEM.match(line) or row:
                items.append(_ITEM.sub(r"\1", line))
                starts_item = False
            else:
                items[-1] += " " + line
    return [item for item in items if not _NO_LIMITATION.fullmatch(_flat(item).strip(" .,;:!?-"))]


def _cells(row: str) -> list[str]:
    cells = _CELL.split(row)
    if cells[0] or cells[-1]:
        return []
    return [cell.strip().replace(r"\|", "|") for cell in cells[1:-1]]


def _check_audit_row(
    cells: list[str],
    declared: list[tuple[str, str]],
    outside: str,
    issues: list[str],
    inexact: list[tuple[str, str]],
) -> None:
    number, grade, finding, quote = cells
    if grade.casefold() not in GRADES:
        issues.append(f"Finding {number}: severity `{grade}` is not Critical, Major or Minor.")
    if not finding.strip():
        issues.append(f"Finding {number}: Finding cell must not be empty.")
    if grade.casefold() == "minor":
        if not _parts(quote):
            issues.append(
                f"Finding {number} is graded Minor and must quote the text it is about: "
                "Quoted text must not be empty."
            )
        return
    # An unknown grade too: its row's faults come at once.
    parts = _parts(quote)
    if not parts:
        issues.append(
            f"Finding {number} is graded {grade} and must quote the text it faults: "
            "copy the passage from the handoff into Quoted text."
        )
    elif limit := _limit_quoted(parts, declared, outside):
        issues.append(
            f"Finding {number} is graded {grade} but quotes a limitation the audited "
            f"module declared ({limit[:120]}): a declared limitation is never a fault; "
            "grade it Minor or drop it."
        )
    elif missing := next((part for part in parts if not _stands(part, outside)), ""):
        inexact.append((number, missing[:80]))


def audit_issues(audited: str, audit: str) -> tuple[str, ...]:
    """The issues of ``audit``, an audit of the handoff ``audited``; empty when it is accepted."""
    rows = [line.strip() for line in _section(audit, "Audit findings", to_end=True) if line.strip()]
    if (
        len(rows) < 2
        or [cell.casefold() for cell in _cells(rows[0])]
        != ["#", "severity", "finding", "quoted text"]
        or not _RULE.fullmatch(rows[1])
    ):
        issue = (
            "Write `### Audit findings` as a table: the header "
            "`| # | Severity | Finding | Quoted text |`, then the divider line "
            "`| --- | --- | --- | --- |`, both with their outer pipes."
        )
        return (issue,)
    issues: list[str] = []
    if _before_audit_findings(audit):
        issues.append(
            "Write `### Audit findings` only, with no front matter, `##` heading or preamble "
            "before it."
        )
    declared = [(item, _EDGE.sub("", _flat(item))) for item in limitations(audited)]
    outside = _outside(audited)
    inexact: list[tuple[str, str]] = []
    for row in rows[2:]:  # the header and its rule
        if len(cells := _cells(row)) != 4:
            issues.append(
                f"Audit finding row `{row[:60]}` needs four cells: write a `|` inside a cell as "
                "`\\|`, and write nothing but rows after the header."
            )
            continue
        _check_audit_row(cells, declared, outside, issues, inexact)
    if inexact:
        issues.append(
            f"Findings {', '.join(number for number, _ in inexact)}: the Quoted text is not in "
            "the audited handoff word for word. Copy whole words and figures as they stand there, "
            "with their signs, units and brackets, and mark anything left out between them with "
            "`...`. "
            f"Not found: {'; '.join(f'{number} (`{part}`)' for number, part in inexact)}."
        )
    return tuple(issues)


def _limit_quoted(parts: list[str], declared: list[tuple[str, str]], outside: str) -> str:
    """The declared limitation a quote copies, or "". A passage that also stands outside the
    limitations may be faulted, unless it is a whole limitation."""
    limits = {flat for _, flat in declared}
    inside = [part for part in parts if part in limits or not _stands(part, outside)]
    return next(
        (
            i
            for i, flat in declared
            for p in inside
            if p in flat or (any(map(str.isalnum, flat)) and flat in p)
        ),
        "",
    )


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
