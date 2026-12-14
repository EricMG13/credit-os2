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
# An amount alone in brackets is negative, so it is quoted with its bracket.
_MONEY = r"(?:usd|eur|gbp|chf|jpy|cad|aud|nzd|sek|nok|dkk|pln|czk|huf|cny|hkd|sgd|inr|brl|mxn|zar)"
_AMOUNT = re.compile(
    rf"[-+~<>]?(?:[a-z]{{0,3}}[$€£¥]|{_MONEY})? ?\d[\d.,]*"
    r"(?: ?(?:k|mm?|mn|bn?|tn?|thousand|million|billion|trillion))?"
    rf"(?: ?(?:%|x|bps?|pp|per ?cent|basis points|percentage points|[$€£¥]|{_MONEY}))?"
)
_CLOSES = re.compile(r"[^(\[]*[)\]]")  # a closing bracket without its opening one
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
    text = _SPACE.sub(" ", _DROPPED.sub("", text)).translate(_DASHES)
    return _LONE.sub(" ", text).casefold()


def _stands(part: str, text: str) -> bool:
    """Whether the passage stands in the text as whole words and figures, signs and units too."""
    word, start = re.escape(part), r"(?<![^\s\0])"
    if part[0].isalpha() and not _AMOUNT.fullmatch(part):
        start = r"(?<![^\s\0(\[])"
    elif " " in part and not _AMOUNT.fullmatch(part) and not _CLOSES.match(part):
        # Up to three words that fill the brackets are a figure and its unit, so maybe negative.
        fills = rf"(?!{word}[.,;:!?]*[)\]])" if part.count(" ") < 3 else ""
        start = rf"(?:{start}|(?<=[(\[]){fills})"
    return bool(re.search(rf"{start}{word}(?=[.,;:!?)\]]*(?:[\s\0]|$))", text))


def _parts(quote: str) -> list[str]:
    """The passages a quote copies, without the list marker or the marks around them."""
    bare = (_ITEM.sub(r"\1", raw.strip("\"'“”‘’ ")) for raw in _GAP.split(quote))
    return [part for raw in bare if any(map(str.isalnum, part := _EDGE.sub("", _flat(raw))))]


def _outside(handoff: str) -> str:
    """The handoff without its declared limitations; their `Basis:` lines stay."""
    if not limitations(handoff):
        return _flat(handoff)
    section = _section(handoff, "Limitations")
    kept = [x for x in section if x.strip().casefold().startswith("basis:")]
    lines = handoff.splitlines()
    heads = (i for i, x in enumerate(lines, 1) if re.match(r"(?i)###\s+limitations\s*$", x))
    start = next(heads, len(lines))
    lines[start : start + len(section)] = ["\0", *kept, "\0"]
    return _flat("\n".join(lines))


def limitations(handoff: str) -> list[str]:
    """The bullets, table rows and prose paragraphs of the handoff's `### Limitations` section."""
    items: list[str] = []
    starts_item = True
    in_table = False
    for line in _section(handoff, "Limitations"):
        line = line.strip()
        if not line or line.casefold().startswith("basis:"):
            starts_item, in_table = True, False
            continue
        in_table = in_table or bool(_DIVIDER.fullmatch(line))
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
    declared = [(item, _EDGE.sub("", _flat(item))) for item in limitations(audited)]
    outside = _outside(audited)
    issues: list[str] = []
    inexact: list[tuple[str, str]] = []
    for row in rows[2:]:  # the header and its rule
        if len(cells := _cells(row)) != 4:
            issues.append(
                f"Audit finding row `{row[:60]}` needs four cells: write a `|` inside a cell as "
                "`\\|`, and write nothing but rows after the header."
            )
            continue
        number, grade, _, quote = cells
        if grade.casefold() not in GRADES:
            issues.append(f"Finding {number}: severity `{grade}` is not Critical, Major or Minor.")
        if grade.casefold() != "minor":  # an unknown grade too: its row's faults come at once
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
