"""Mechanical prose checks (H6) for a handoff's reader passages and, for checks 2-5 and 10, the
sentence text of every shown section (`## Findings`, `## Calculations`, `## Gaps`).

Pure module: no I/O. The specification is `docs/rulings/2026-11-11-reader-and-issuer-report.md`
(H1, H2, H3, H6); where this file and the ruling differ, the ruling wins.

Reader passages are the bodies of the four H3 sections of `## Findings`. Checks 2-6 and 8 read
only "sentence text": a passage without headings, Basis lines, table rows, fenced code and HTML
comments, list markers removed. Decisions where the ruling is silent:

- A section body ends at the next `#`, `##` or `###` heading outside a fence; `####` stays inside.
- A repeated passage heading is not an error here (presence is not gated beyond check 1); the
  bodies of repeats are pooled so that nothing escapes the checks.
- Check 6 reads a whole cell as one ID (surrounding backticks and asterisks removed) and matches it
  as a whole token: it may not touch a letter, digit, underscore or hyphen.
- Check 7 normalises by dropping every character that is not a word character or whitespace
  (so `year-on-year` becomes `yearonyear`), after lower-casing, and collapsing whitespace. An item
  is a list item or a paragraph; its Basis line is dropped.
- Check 8 treats a minus sign or parentheses as not part of the figure (`-5`, `(1,250)` and `5`,
  `1,250` are judged alike; a currency code or symbol before the opening parenthesis or sign
  still counts as preceding). Only an active ISO 4217 alphabetic code before a space counts as a
  currency code (`FCF` and `LTM` do not). A figure touching a letter is not re-judged as its
  trailing digit group (`USD1,250` is not `250`).
  Unit words are matched case-insensitively, the single-letter scale units `k` and `m` only in
  lower case (`9M` is a period label, not a figure). A unit directly after the digits (`3.1x`,
  `61bp`, `5bn`) counts; any other letter touching the digits (`3rd`, `FY2024`) makes it a
  non-figure, as does a hyphen-joined letter either side (`10-K`, `B-1`, `12-month`).
- Comments are removed before fences and headings are recognised, so a marker inside a multi-line
  comment toggles nothing. A `Basis: ` line is exempt only as the last line of its paragraph or
  item (next line blank, a heading, a list item or a fence, or none) with no blank line before it;
  otherwise it is sentence text.
- Blocked and data modules owe only `### Bottom line`; this module never demands the other three
  headings. `DATA_MODULES` names the data modules for callers.
"""

import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Context, Decimal, localcontext
from itertools import groupby
from typing import NamedTuple

from deploy_workflow.module_display_names import MODULE_NAMES, PATHWAY_MODULE_NAMES

DATA_MODULES = frozenset({"CP-0", "CP-PARSE", "CP-1", "CP-1C"})
READER_HEADINGS = (
    "Bottom line",
    "Key findings",
    "Contrary evidence and what would change the view",
    "Limitations",
)

FENCE = "```"
HEADING = re.compile(r"(#{1,6}) +(.*?)\s*")
LIST_MARKER = re.compile(r"\s*(?:[-*]|\d+\.)\s+")
BASIS = "Basis: "
_LEAD = "Lead:"
GAP_SEVERITIES = ("Critical", "Material", "Minor", "Scope limit")
PROSE_OPENERS = "\"“‘'"


class _Section(NamedTuple):
    title: str
    line: int
    body: list[tuple[int, str]]


class _Line(NamedTuple):
    number: int
    text: str
    bullet: bool
    section: str = ""  # the heading of the section the line is in, for the issue text


class _Visible(NamedTuple):
    number: int
    raw: str
    text: str  # the line without HTML comments
    skipped: bool  # a fence marker or a line inside a fence


def _visible(lines: list[tuple[int, str]]) -> list[_Visible]:
    """Strip HTML comments outside fences, then mark fence markers and fenced lines."""
    out: list[_Visible] = []
    fenced = in_comment = False
    for number, raw in lines:
        text = raw
        if not fenced:
            text, in_comment = _strip_comments(raw, in_comment)
        marker = text.lstrip().startswith(FENCE)
        if marker:
            fenced = not fenced
        out.append(_Visible(number, raw, text, marker or fenced))
    return out


def _physical_lines(text: str) -> list[str]:
    """The text's lines split on newlines only, as `handoff_delivery.physical_lines` does (the
    layer contract bars importing it here): `str.splitlines()` also splits on form feed, vertical
    tab, U+0085, U+001C to U+001E, U+2028 and U+2029, which no reader's "line N" counts."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not lines[-1]:
        lines.pop()
    return lines


def _sections(text: str, h2_titles: tuple[str, ...], lead_in: bool) -> tuple[list[_Section], bool]:
    """Every H3 section under the H2s named, and whether `## Findings` was seen. With `lead_in`
    the text between an H2 and its first H3 is a section too, titled as the H2."""
    sections: list[_Section] = []
    found = inside = False
    current: _Section | None = None
    for line in _visible(list(enumerate(_physical_lines(text), 1))):
        heading = None if line.skipped else HEADING.fullmatch(line.text)
        if heading is not None and len(heading[1]) <= 3:
            current = None
            if len(heading[1]) <= 2:
                inside = len(heading[1]) == 2 and heading[2] in h2_titles
                found = found or (inside and heading[2] == "Findings")
                if inside and lead_in:
                    current = _Section(heading[2], line.number, [])
                    sections.append(current)
            elif inside:
                current = _Section(heading[2], line.number, [])
                sections.append(current)
            continue
        if current is not None:
            current.body.append((line.number, line.raw))
    return sections, found


def _findings_sections(text: str) -> list[_Section] | None:
    """Every H3 section under `## Findings`; None when there is no such H2."""
    sections, found = _sections(text, ("Findings",), lead_in=False)
    return sections if found else None


# Sections whose body is data for a drawing, a calendar or a calculation, not sentence text.
DATA_SECTION_PREFIXES = ("chart data:", "map:", "events:", "forecast inputs", "confidence inputs")
# CP-8's dated trajectory quotes each earlier run's own lead conclusion under a dated `Basis:`
# line; `changes_check` checks it paragraph by paragraph, so it carries no `Lead:` line of its own.
TRAJECTORY_SECTION = "cross-run trajectory & summary"


def _shown_sentence_lines(text: str) -> list[_Line]:
    """Sentence text of everything the Modules page shows as prose: every section under
    `## Findings`, `## Calculations` and `## Gaps` except the data sections."""
    sections, _ = _sections(text, ("Findings", "Calculations", "Gaps"), lead_in=True)
    return [
        line._replace(section=section.title)
        for section in sections
        if not section.title.casefold().startswith(DATA_SECTION_PREFIXES)
        for line in _sentence_lines(section.body)
        if line.text.strip()
    ]


def _pooled(sections: list[_Section]) -> dict[str, list[tuple[int, str]]]:
    passages: dict[str, list[tuple[int, str]]] = {}
    for section in sections:
        if section.title in READER_HEADINGS:
            passages.setdefault(section.title, []).extend(section.body)
    return passages


def reader_passages(text: str) -> dict[str, list[tuple[int, str]]]:
    """The bodies of the four reader H3 sections under `## Findings`, as (line number, line)."""
    return _pooled(_findings_sections(text) or [])


def _strip_comments(line: str, in_comment: bool) -> tuple[str, bool]:
    kept: list[str] = []
    rest = line
    while rest:
        if in_comment:
            end = rest.find("-->")
            if end < 0:
                return "".join(kept), True
            rest, in_comment = rest[end + 3 :], False
        else:
            start = rest.find("<!--")
            if start < 0:
                kept.append(rest)
                break
            kept.append(rest[:start])
            rest, in_comment = rest[start + 4 :], True
    return "".join(kept), in_comment


def _ends_paragraph(following: list[_Visible]) -> bool:
    """True when nothing after a line continues its paragraph or list item."""
    for line in following:
        if line.skipped:
            return True
        if line.text.strip():
            return bool(HEADING.fullmatch(line.text) or LIST_MARKER.match(line.text))
        if not line.raw.strip():
            return True
    return True


def _sentence_lines(body: list[tuple[int, str]], *, include_leads: bool = False) -> list[_Line]:
    """Sentence text of a passage; blank lines stay (as empty text) to mark paragraph breaks."""
    out: list[_Line] = []
    lines = _visible(body)
    lead_bullet = False
    for index, visible in enumerate(lines):
        line = visible.text
        if visible.skipped:
            continue
        stripped = line.strip()
        joined = index > 0 and bool(lines[index - 1].raw.strip())  # No blank line before it.
        is_basis = stripped.startswith(BASIS) and joined and _ends_paragraph(lines[index + 1 :])
        if is_basis or stripped.startswith("|") or HEADING.fullmatch(line):
            continue
        marker = LIST_MARKER.match(line)
        sentence = line[marker.end() :] if marker else stripped
        if not include_leads and sentence.startswith(_LEAD):
            lead_bullet = marker is not None
            continue
        out.append(_Line(visible.number, sentence, marker is not None or lead_bullet))
        lead_bullet = False
    return out


def without_lead_lines(body: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """The passage's lines as written, less the `Lead:` field lines `_sentence_lines` leaves out."""
    leads = {line.number for line in _sentence_lines(body, include_leads=True)}
    leads -= {line.number for line in _sentence_lines(body)}
    return [(number, line) for number, line in body if number not in leads]


def findings_sentences(text: str, title: str) -> list[str] | None:
    """The sentence text of the `## Findings` H3 section titled `title` (repeats pooled), one entry
    per non-blank line, list markers and Basis lines removed; None when there is no such section."""
    bodies = [s.body for s in _findings_sections(text) or [] if s.title == title]
    if not bodies:
        return None
    return [line.text for body in bodies for line in _sentence_lines(body) if line.text.strip()]


def findings_sentence_lines(text: str) -> list[tuple[str, int, str]]:
    """Each non-blank sentence line under a Findings H3, with its title and physical line number."""
    raw = _physical_lines(text)
    # Include the heading so a comment opening there still hides the lines that follow it.
    return [
        (section.title, line.number, line.text)
        for section in _findings_sections(text) or []
        for line in _sentence_lines([(section.line, raw[section.line - 1]), *section.body])
        if line.text.strip()
    ]


def _limitation_items(text: str) -> list[tuple[int, str]]:
    """(first line number, text) of every item of `### Limitations`, its Basis line dropped."""
    items: list[tuple[int, list[str]]] = []
    open_item = False
    for line in _sentence_lines(reader_passages(text).get("Limitations", [])):
        if not line.text.strip():
            open_item = False
        elif line.bullet or not open_item:
            items.append((line.number, [line.text]))
            open_item = True
        else:
            items[-1][1].append(line.text)
    return [(number, " ".join(parts)) for number, parts in items]


def _limitation_entries(text: str) -> list[tuple[int, str]]:
    """(first line number, normalised text) of every item of `### Limitations`."""
    normalised = ((number, _normalise(item)) for number, item in _limitation_items(text))
    return [(number, item) for number, item in normalised if item]


def _normalise(item: str) -> str:
    return " ".join(re.sub(r"[^\w\s]|_", "", item.lower()).split())


def normalise_limitation(item: str) -> str:
    """The key by which two limitation lines are the same limitation (check 7's normalisation)."""
    return _normalise(item)


def limitation_texts(text: str) -> tuple[str, ...]:
    """The items of `### Limitations` as written (Basis line dropped, lines joined by a space)."""
    return tuple(item for _, item in _limitation_items(text))


def is_earlier_format(text: str) -> bool:
    """H7: the handoff's `## Findings` does not open with `### Bottom line`."""
    sections = _findings_sections(text)
    return not sections or sections[0].title != "Bottom line"


def _first_paragraph(section: _Section) -> list[_Line]:
    paragraph: list[_Line] = []
    for line in _sentence_lines(section.body):
        if not line.text.strip():
            if paragraph:
                break
            continue
        paragraph.append(line)
    return paragraph


def bottom_line_text(text: str) -> str | None:
    """The first paragraph of `### Bottom line` as written, its Basis line dropped; None when
    the handoff has no such passage."""
    sections = _findings_sections(text)
    if not sections or sections[0].title != "Bottom line":
        return None
    return " ".join(line.text for line in _first_paragraph(sections[0])) or None


def limitation_items(text: str) -> tuple[str, ...]:
    """Normalised items of `### Limitations` (lower case, no Basis line, no punctuation)."""
    return tuple(item for _, item in _limitation_entries(text))


def _issue(check: int, name: str, line: int, offending: str, advice: str) -> str:
    return f'Prose check {check} ({name}), line {line}: "{offending}" — {advice}'


def _issue_in(check: int, name: str, where: tuple[int, str], offending: str, advice: str) -> str:
    """An issue that names the section (heading) the line is in, as well as the line."""
    line, section = where
    return (
        f'Prose check {check} ({name}), line {line}: "{offending}" in section "{section}" '
        f"— {advice}"
    )


def _check_bottom_line(sections: list[_Section] | None) -> list[str]:
    name = "bottom line present"
    if sections is None:
        return [
            _issue(
                1,
                name,
                1,
                "no `## Findings` section",
                "add `## Findings` starting with `### Bottom line`.",
            )
        ]
    if not sections or sections[0].title != "Bottom line":
        first = sections[0] if sections else None
        return [
            _issue(
                1,
                name,
                first.line if first else 1,
                f"### {first.title}" if first else "no H3 section",
                "make `### Bottom line` the first H3 under `## Findings`.",
            )
        ]
    first_line = next(
        (
            (n, t.strip())
            for n, t in sections[0].body
            if t.strip() and not t.strip().startswith(_LEAD)
        ),
        None,
    )
    if first_line is None:
        return [
            _issue(
                1,
                name,
                sections[0].line,
                "### Bottom line",
                "write the bottom line as prose under it.",
            )
        ]
    number, stripped = first_line
    if stripped[0].isalpha() or stripped[0] in PROSE_OPENERS or stripped.startswith("**"):
        return _check_bottom_line_length(sections[0])
    return [
        _issue(
            1,
            name,
            number,
            stripped[:60],
            "start the bottom line with a prose sentence, not a table, list, fence or comment.",
        )
    ]


BOTTOM_LINE_FIRST_SENTENCE_WORDS = 45  # Decision 8 of 2026-11-12.
BOTTOM_LINE_WORDS = 180
SENTENCE_END = re.compile(r"[.!?][\"')\]”’*`]*(?:\s|$)")


def _check_bottom_line_length(section: _Section) -> list[str]:
    """The first sentence is at most 45 words and the whole passage at most 180, words being
    whitespace-separated. The sentence ends at the first `.`, `!` or `?` followed by a space or
    the end of the paragraph, so `3.1x` does not end it and an abbreviation such as `Inc.` may,
    which only shortens the sentence counted."""
    name = "bottom line shape"
    issues = []
    paragraph = _first_paragraph(section)
    first = " ".join(line.text for line in paragraph)
    end = SENTENCE_END.search(first)
    sentence = first[: end.end()] if end else first
    if len(sentence.split()) > BOTTOM_LINE_FIRST_SENTENCE_WORDS:
        issues.append(
            _issue_in(
                1,
                name,
                (paragraph[0].number, section.title),
                " ".join(sentence.split()[:8]) + " ...",
                f"the first sentence is {len(sentence.split())} words; state the view and its "
                f"consequence for creditors in at most {BOTTOM_LINE_FIRST_SENTENCE_WORDS} words.",
            )
        )
    total = sum(len(line.text.split()) for line in _sentence_lines(section.body))
    if total > BOTTOM_LINE_WORDS:
        issues.append(
            _issue_in(
                1,
                name,
                (section.line, section.title),
                f"{total} words",
                f"the whole Bottom line is at most {BOTTOM_LINE_WORDS} words; move detail to "
                "Key findings.",
            )
        )
    return issues


SIMPLE_CHECKS = (
    (
        2,
        "no module code",
        re.compile(r"\bCP-[A-Z0-9]+\b"),
        "move it to the paragraph's Basis line.",
    ),
    (
        3,
        "no page locator",
        re.compile(r"\bpp?\.\s*\d|\bpages?\s+\d|\bpg\.?\s*\d", re.IGNORECASE),
        "name the document in words and move the page to the paragraph's Basis line.",
    ),
    (
        4,
        "no bracket citation or chip",
        # One issue per bracket pair, the bracketed text whole when it is at most 80 characters; a
        # bracket with no partner (or a longer pair) is one issue per bracket character.
        re.compile(r"\[[^\[\]]{0,80}\]|【[^【】]{0,80}】|[\[\]【】]"),
        "remove the brackets; put the source in the paragraph's Basis line.",
    ),
    (
        5,
        "no hash",
        re.compile(r"\b[0-9a-fA-F]{12,}\b|sha256", re.IGNORECASE),
        "remove the hash from the sentence; hashes belong in the run record or a Basis line.",
    ),
)


# Check 10 (decision 7 of 2026-11-12): wording that belongs to the pipeline, not to the reader.
# The phrases are the ruling's list; `downstream` is refused only before module, owner, work,
# analysis or use; a snake_case token has a lower-case letter either side of an underscore; a
# CAPS_WITH_UNDERSCORE token is all capitals, digits and underscores with a letter in it. A file
# name in a sentence is refused only when it is itself a snake_case token (source references
# belong to a Basis line, a table or `## Sources`).
PIPELINE_WORDING = re.compile(
    r"(?i:\bhandoffs?\b|\bthis transport\b|\bthe pack\b|\bfact pack\b|\bsource pack\b"
    r"|\bcanonical\b|\bre-anchor\w*|\bhelper scripts?\b|\bupstream modules?\b"
    r"|\bdownstream (?:modules?|owners?|work|analys[ie]s|use)\b)"
    r"|\w*[a-z]_[a-z]\w*"
    r"|\b(?=[A-Z0-9_]*[A-Z])[A-Z0-9]+(?:_[A-Z0-9]+)+\b"
)


def _check_pipeline_wording(lines: list[_Line]) -> list[str]:
    return [
        _issue_in(
            10,
            "no pipeline wording",
            (line.number, line.section),
            found[0],
            "write for the reader, not for the pipeline: name the document (for example the 2024 "
            "annual report), the module by its plain name or the analysis instead.",
        )
        for line in lines
        for found in PIPELINE_WORDING.finditer(line.text)
    ]


def _quoted(number: int, text: str, found: re.Match[str]) -> str:
    """What an issue quotes: the match, and for a bare bracket (check 4) 20 characters each side."""
    if number == 4 and len(found[0]) == 1:
        return text[max(0, found.start() - 20) : found.end() + 20].strip()
    return found[0].strip()


def _check_simple(lines: list[_Line]) -> list[str]:
    """Checks 2-5. An issue in a reader passage keeps its short form (the passage is known from
    the line); an issue in any other section names the section."""
    return [
        _issue(number, name, line.number, _quoted(number, line.text, found), advice)
        if line.section in READER_HEADINGS
        else _issue_in(
            number, name, (line.number, line.section), _quoted(number, line.text, found), advice
        )
        for number, name, pattern, advice in SIMPLE_CHECKS
        for line in lines
        for found in pattern.finditer(line.text)
    ]


def _cells(row: str) -> list[str]:
    inner = row.strip()[1:]
    inner = inner[:-1] if inner.endswith("|") and not inner.endswith("\\|") else inner
    return [c.strip().strip("`* ") for c in re.split(r"(?<!\\)\|", inner)]


def _tables(text: str) -> list[list[list[str]]]:
    """Pipe tables outside fences, each as rows of cells."""
    rows: list[str | None] = []
    fenced = False
    for line in _physical_lines(text):
        if line.lstrip().startswith(FENCE):
            fenced = not fenced
            rows.append(None)
            continue
        is_row = not fenced and line.lstrip().startswith("|")
        rows.append(line if is_row else None)
    return [
        [_cells(row) for row in run if row is not None]
        for is_row, chunk in groupby(rows, key=lambda item: item is not None)
        if is_row
        for run in [list(chunk)]
    ]


def _is_delimiter_row(row: list[str]) -> bool:
    return bool(row) and all(re.fullmatch(r":?-+:?", c) for c in row)


def _data_rows(table: list[list[str]]) -> list[list[str]]:
    """The rows after the header, without the second row only when it is the delimiter row."""
    rest = table[1:]
    return rest[1:] if rest and _is_delimiter_row(rest[0]) else rest


def _has_letter_and_digit(value: str) -> bool:
    return any(c.isalpha() for c in value) and any(c.isdigit() for c in value)


def _is_id_header(header: str) -> bool:
    folded = header.casefold()
    return folded == "id" or folded.endswith(" id")


def _register_ids(text: str) -> set[str]:
    ids: set[str] = set()
    for rows in _tables(text):
        id_columns = [i for i, h in enumerate(rows[0]) if _is_id_header(h)]
        for row in _data_rows(rows):
            ids.update(row[i] for i in id_columns if i < len(row) and _has_letter_and_digit(row[i]))
    return ids


def _check_register_ids(text: str, lines: list[_Line]) -> list[str]:
    patterns = [
        (found, re.compile(rf"(?<![\w-]){re.escape(found)}(?![\w-])"))
        for found in sorted(_register_ids(text))
    ]
    return [
        _issue(
            6,
            "no register ID",
            line.number,
            found,
            "move it to the paragraph's Basis line (`calculation <id>`) or describe it in words.",
        )
        for line in lines
        for found, pattern in patterns
        if pattern.search(line.text)
    ]


def _check_limitation_repeats(
    text: str, accepted: Mapping[str, str], *, exempt_blocked_repeats: bool = True
) -> list[str]:
    seen = {item for earlier in accepted.values() for item in limitation_items(earlier)}
    from deploy_workflow.method_scripts import blocked  # method_scripts imports this module

    issues = []
    # A producer is named by its code or, as check 2 requires in a reader sentence, its plain name
    # (the pathway's variant included).
    labels = {
        _normalise(label)
        for code, earlier in accepted.items()
        if exempt_blocked_repeats and blocked(earlier)
        for label in (
            code,
            MODULE_NAMES.get(code, code),
            *(names[code] for names in PATHWAY_MODULE_NAMES.values() if code in names),
        )
    }
    for number, item in _limitation_entries(text):
        # The line naming a Blocked producer's status is the consumer's own required answer to the
        # upstream notice (D661), so a producer or an earlier consumer carrying it is no repeat.
        status_line = "blocked" in item.casefold() and any(
            re.search(rf"(?<![a-z0-9]){re.escape(label)}(?![a-z0-9])", item) for label in labels
        )
        if item in seen and not status_line:
            issues.append(
                _issue(
                    7,
                    "no limitation repeated within the run",
                    number,
                    item[:60],
                    "state each limitation once in the run; delete this or move it to `## Gaps`.",
                )
            )
        seen.add(item)
    return issues


_MONTH = (
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December"
    r"|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)"
)
_ORDINAL = r"(?:st|nd|rd|th)?"
DATE = re.compile(
    rf"\b\d{{4}}-\d{{2}}-\d{{2}}\b"
    rf"|\b{_MONTH}\.?\s+(?:\d{{1,2}}{_ORDINAL},?\s+)?\d{{4}}\b"
    rf"|\b{_MONTH}\.?\s+\d{{1,2}}{_ORDINAL}\b"
    rf"|\b\d{{1,2}}{_ORDINAL}\s+{_MONTH}\b(?:,?\s+\d{{4}}\b)?"
)
# ISO 4217 alphabetic codes in the active list (current amendment; withdrawn codes such as HRK,
# BGN, SLL and ZWL are excluded; fund and metal codes are included).
ISO_4217 = frozenset(
    {
        "AED",
        "AFN",
        "ALL",
        "AMD",
        "ANG",
        "AOA",
        "ARS",
        "AUD",
        "AWG",
        "AZN",
        "BAM",
        "BBD",
        "BDT",
        "BHD",
        "BIF",
        "BMD",
        "BND",
        "BOB",
        "BOV",
        "BRL",
        "BSD",
        "BTN",
        "BWP",
        "BYN",
        "BZD",
        "CAD",
        "CDF",
        "CHE",
        "CHF",
        "CHW",
        "CLF",
        "CLP",
        "CNY",
        "COP",
        "COU",
        "CRC",
        "CUP",
        "CVE",
        "CZK",
        "DJF",
        "DKK",
        "DOP",
        "DZD",
        "EGP",
        "ERN",
        "ETB",
        "EUR",
        "FJD",
        "FKP",
        "GBP",
        "GEL",
        "GHS",
        "GIP",
        "GMD",
        "GNF",
        "GTQ",
        "GYD",
        "HKD",
        "HNL",
        "HTG",
        "HUF",
        "IDR",
        "ILS",
        "INR",
        "IQD",
        "IRR",
        "ISK",
        "JMD",
        "JOD",
        "JPY",
        "KES",
        "KGS",
        "KHR",
        "KMF",
        "KPW",
        "KRW",
        "KWD",
        "KYD",
        "KZT",
        "LAK",
        "LBP",
        "LKR",
        "LRD",
        "LSL",
        "LYD",
        "MAD",
        "MDL",
        "MGA",
        "MKD",
        "MMK",
        "MNT",
        "MOP",
        "MRU",
        "MUR",
        "MVR",
        "MWK",
        "MXN",
        "MXV",
        "MYR",
        "MZN",
        "NAD",
        "NGN",
        "NIO",
        "NOK",
        "NPR",
        "NZD",
        "OMR",
        "PAB",
        "PEN",
        "PGK",
        "PHP",
        "PKR",
        "PLN",
        "PYG",
        "QAR",
        "RON",
        "RSD",
        "RUB",
        "RWF",
        "SAR",
        "SBD",
        "SCR",
        "SDG",
        "SEK",
        "SGD",
        "SHP",
        "SLE",
        "SOS",
        "SRD",
        "SSP",
        "STN",
        "SVC",
        "SYP",
        "SZL",
        "THB",
        "TJS",
        "TMT",
        "TND",
        "TOP",
        "TRY",
        "TTD",
        "TWD",
        "TZS",
        "UAH",
        "UGX",
        "USD",
        "USN",
        "UYI",
        "UYU",
        "UYW",
        "UZS",
        "VED",
        "VES",
        "VND",
        "VUV",
        "WST",
        "XAF",
        "XAG",
        "XAU",
        "XBA",
        "XBB",
        "XBC",
        "XBD",
        "XCD",
        "XCG",
        "XDR",
        "XOF",
        "XPD",
        "XPF",
        "XPT",
        "XSU",
        "XUA",
        "YER",
        "ZAR",
        "ZMW",
        "ZWG",
    }
)
FIGURE = re.compile(
    r"(?<!\w)(?<!\d[,.])(?<![A-Za-z]-)(?P<int>\d{1,3}(?:,\d{3})+|\d+)(?P<dec>\.\d+)?(?!\d|-[A-Za-z])"
)
_MEASURE_UNITS = (
    r"basis points|percentage points|bps|bp|pp|times|notches|notch|days|day|weeks|week"
    r"|months|month|quarters|quarter|years|year|x"
    r"|mwh|gwh|mw|gw|kw|tonnes?|tons?|bbls?|bpd|boepd"
)
_COUNTED_NOUNS = (
    r"stores?|aircraft|theatres?|theaters?"
    r"|screens?|rooms?|customers?|countries|country|hotels?|casinos?|facilities|facility"
    r"|plants?|locations?|sites?|employees?|subscribers?|dealerships?|branches|branch"
    r"|vessels?|clinics?|hospitals?|beds?"
)
_UNITS = rf"{_MEASURE_UNITS}|{_COUNTED_NOUNS}"
_EIGHTH_DECIMALS = frozenset({".000", ".125", ".250", ".375", ".500", ".625", ".750", ".875"})
AFTER = re.compile(
    rf"\s?(?:(?P<scale>(?i:thousand|million|billion|trillion|bn|mm)|[km])(?![A-Za-z])"
    rf"|(?P<unit>%|(?i:{_UNITS})(?![A-Za-z])))"
)
CURRENCY_BEFORE = re.compile(r"(?:(?<![A-Za-z])(?P<code>[A-Z]{3})\s+|[$€£¥￥]\s?)\Z")
FIGURE_ADVICE = {
    "decimals": (
        "round to at most two decimals (eighth-point bond coupons such as 6.375% are permitted)."
    ),
    "scale": (
        "put a currency symbol or code before a scaled amount (`€250mm`, `CHF 250mm`), or reword "
        "a count."
    ),
    "unit": (
        "a number with no unit does not belong in a reader sentence: reword it in words or move "
        "it to a table, or add a unit or currency if it is an amount or ratio (for example "
        "`€1.25bn` or `£250mm`, `45%`, `3.1x`, `18 months`)."
    ),
}


def _figure_problem(masked: str, found: re.Match[str]) -> tuple[str, str] | None:
    """(reason key, quoted text) if the figure breaks check 8; None if it passes or is no figure."""
    tail = masked[found.end() :]
    after = AFTER.match(tail)
    if tail[:1].isalpha() and after is None:
        return None
    quoted = masked[found.start() : found.end() + (after.end() if after else 0)]
    if found["dec"] and len(found["dec"]) > 3:
        eighth_coupon = (
            after is not None and after["unit"] == "%" and found["dec"] in _EIGHTH_DECIMALS
        )
        if not eighth_coupon:
            return "decimals", quoted
    before = CURRENCY_BEFORE.search(masked[: found.start()].rstrip("(-−–+"))
    currency = before is not None and (before["code"] is None or before["code"] in ISO_4217)
    if after is not None and after["scale"]:
        return None if currency else ("scale", quoted)
    if after is not None or currency:
        return None
    whole = found["dec"] is None and "," not in found["int"]
    if whole and (
        int(found["int"]) < 100 or (len(found["int"]) == 4 and 1900 <= int(found["int"]) <= 2099)
    ):
        return None
    return "unit", quoted


def _check_figures(lines: list[_Line]) -> list[str]:
    name = "figures carry a unit or currency, at most two decimals"
    issues = []
    for line in lines:
        masked = DATE.sub(lambda m: " " * len(m[0]), line.text)
        for found in FIGURE.finditer(masked):
            problem = _figure_problem(masked, found)
            if problem is not None:
                reason, quoted = problem
                issues.append(
                    _issue(
                        8,
                        name,
                        line.number,
                        line.text[found.start() : found.start() + len(quoted)],
                        FIGURE_ADVICE[reason],
                    )
                )
    return issues


# Check 9: the provider's citation delimiters (U+E200 to U+E202; a genuine private-use character
# elsewhere is not refused) or the plain-text form a copy step leaves, citeturn0view0,
# citeturn0image0, cite turn0fetch1. Unlike checks 2-6 it reads the whole handoff, not only the
# reader passages: a marker left in Gaps or a Sources cell is as much a defect.
PROVIDER_MARKER = re.compile(r"[\ue200-\ue202]|cite\s*turn\d+[a-z]+\d+")


def _check_provider_markers(text: str) -> list[str]:
    return [
        _issue(
            9,
            "no provider citation marker",
            number,
            f"U+{ord(found[0]):04X}" if len(found[0]) == 1 else found[0],
            "remove the marker; put the source in the paragraph's Basis line.",
        )
        for number, line in enumerate(text.split("\n"), start=1)
        for found in PROVIDER_MARKER.finditer(line)
    ]


_LEGACY_HEADING_PATTERNS = (
    re.compile(r"\b(?:porter['’]?s\s+)?five\s+forces\b", re.IGNORECASE),
    re.compile(r"\b(?:PESTEL|PESTLE)\b", re.IGNORECASE),
    re.compile(r"\bPEST\b"),
    re.compile(r"\bPEST\s+(?:analysis|framework|scan|factors)\b", re.IGNORECASE),
    re.compile(r"\bSWOT\b", re.IGNORECASE),
    re.compile(
        r"^(?:(?:step\s+)?\d+[a-z]?(?:\s*[-—–.:)]\s*|\s+))?overall\s+credit\s+view\b",
        re.IGNORECASE,
    ),
)
_LEGACY_HEADING_ADVICE = (
    "replace legacy textbook or Step 13 headings with analytical prose under "
    "`### Key findings`, `### Business and operating leverage`, or `### Bottom line`."
)


def _check_legacy_headings(text: str) -> list[str]:
    """Check 11: refuse legacy textbook headings at H3+ under `## Findings` outside fences and
    HTML comments."""
    issues: list[str] = []
    inside = False
    for line in _visible(list(enumerate(_physical_lines(text), 1))):
        heading = None if line.skipped else HEADING.fullmatch(line.text)
        if heading is None:
            continue
        if len(heading[1]) <= 2:
            inside = len(heading[1]) == 2 and heading[2] == "Findings"
            continue
        if not inside:
            continue
        title = re.sub(r"[*_`]", "", heading[2]).strip()
        if any(pattern.search(title) for pattern in _LEGACY_HEADING_PATTERNS):
            issues.append(
                _issue(11, "no legacy textbook heading", line.number, title, _LEGACY_HEADING_ADVICE)
            )
    return issues


def prose_issues(
    text: str, accepted: Mapping[str, str] = {}, *, exempt_blocked_repeats: bool = True
) -> tuple[str, ...]:
    """Every H6 failure in this handoff; `accepted` (module -> Markdown) feeds check 7 only.
    Checks 2-5 and 10 read the sentence text of every section the Modules page shows (decision 7
    of 2026-11-12); checks 6 and 8 stay on the reader passages."""
    sections = _findings_sections(text)
    passages = sorted(
        (
            line
            for body in _pooled(sections or []).values()
            for line in _sentence_lines(body)
            if line.text.strip()
        ),
        key=lambda line: line.number,
    )
    shown = _shown_sentence_lines(text)
    return tuple(
        _check_bottom_line(sections)
        + _check_simple(shown)
        + _check_register_ids(text, passages)
        + _check_limitation_repeats(text, accepted, exempt_blocked_repeats=exempt_blocked_repeats)
        + _check_figures(passages)
        + _check_provider_markers(text)
        + _check_pipeline_wording(shown)
        + _check_legacy_headings(text)
    )


# Fidelity check (decision 11, owner 2026-11-11), ported from the retired Reader-summary figure
# check: it is not one of the eight prose checks. A number as the reader sees it is the longest
# run of digits at that place (3.14 is read whole, never as 3.1; a malformed 1.2.3 or 12,5 is
# still read, as 1.2 and 3, or 12 and 5), with the sign it was written with (a leading minus, or
# parentheses) and the unit or scale beside it. A comma between digit groups of three is a
# thousands separator (4,173 is 4173); a parenthesised figure is a negative unless it directly
# follows a real figure and is a ratio or a rounding of it (`3,395 (51.6%)`), a note read as
# written. On the passage side dates and period labels are masked as in check 8. A figure with a
# known currency is not held by one whose known currency differs (`_ccy_agree`, owner 2026-12-14);
# a bare `$` agrees with any dollar and an unknown currency with every other. In a table cell, a
# parenthesis with a word after the cell's value is a note: its amounts hold nothing unless they
# restate that value (`_stated_cell`, 2026-11-16).
CODE = re.compile(r"\bCP-[A-Z0-9]+\b|\bT\d+[A-Z]?\.\d+\b|\b[0-9A-Fa-f]{16,}\b")
_NUMBER_UNIT = (
    r"%|x\b|\s?pp\b|\s?bps\b|\s?bp\b|\s?per ?cent\b"
    r"|(?:\s?(?:US\$|USD|\$|EUR|€|GBP|£|(?:JPY?|CNY?|RMB)[¥￥]|[¥￥]|JPY|CNY))?"
    r"\s?(?:thousands?|millions?|billions?|trillions?|bn|mm|mn|k|m)\b"
)
NUMBER = re.compile(
    r"(?<!\d)(?P<open>\()?(?P<minus>(?<![\w)])[-\u2212])?"
    r"(?P<n>\d+(?:,\d{3}(?!\d))*(?:\.\d+)?)"
    rf"(?P<u1>{_NUMBER_UNIT})?(?P<close>\))?(?P<u2>{_NUMBER_UNIT})?",
    re.IGNORECASE,
)
SCALES = {
    "thousand": "k",
    "thousands": "k",
    "k": "k",
    "million": "m",
    "millions": "m",
    "mm": "m",
    "mn": "m",
    "m": "m",
    "bps": "bp",
    "billion": "b",
    "billions": "b",
    "bn": "b",
    "trillion": "t",
    "trillions": "t",
}


class _Figure(NamedTuple):
    number: str  # Trailing decimal zeros dropped: 4.10 is 4.1.
    negative: bool
    bracketed: bool  # The sign was written as parentheses, not a minus.
    unit: str | None
    shown: str
    currency: str | None = None  # USD, EUR or GBP when written before or inside the figure
    raw_places: int = 0
    inferred_scale: str | None = None
    inferred_unit: str | None = None
    duration: str | None = None
    ccy: str | None = None  # the currency to compare: written, or the table's (`_ccy`)


_CURRENCY_CODES = {
    "us$": "USD",
    "usd": "USD",
    "$": "USD",
    "eur": "EUR",
    "€": "EUR",
    "£": "GBP",
    "¥": "¥",
    "￥": "¥",
    "jp¥": "JPY",
    "jp￥": "JPY",
    "jpy¥": "JPY",
    "jpy￥": "JPY",
    "cn¥": "CNY",
    "cn￥": "CNY",
    "cny¥": "CNY",
    "cny￥": "CNY",
    "rmb¥": "CNY",
    "rmb￥": "CNY",
}
# A prefixed dollar (`A$`, `HK$`, `USD$`) is a figure's currency as written, but its key is its ISO
# code, so `A$250 million` and `AUD 250 million` are one currency (notation, not a loss).
_DOLLAR_CODES = {
    "USD$": "USD",
    "A$": "AUD",
    "C$": "CAD",
    "HK$": "HKD",
    "NZ$": "NZD",
    "S$": "SGD",
    "R$": "BRL",
    "MX$": "MXN",
}
_CURRENCY_WORD = re.compile(
    r"US\$|USD|(?-i:[A-Z]{1,3}\$)|\$|EUR|€|GBP|£"
    r"|(?<![A-Za-z])(?:JPY?|CNY?|RMB)[¥￥]|[¥￥]|JPY|CNY",
    re.IGNORECASE,
)


def _currency(found: re.Match[str], base: str) -> str | None:
    """The currency a figure is written with (`USD 247 million`, `247 USD million`, `£5m`), as a
    code, or None."""
    end = found.start("minus") if found["minus"] else found.start("n")
    before = _ends_at(_CURRENCY_BEFORE, base, end) or _CURRENCY_WORD.search(
        found["u1"] or found["u2"] or ""
    )
    if before is None:
        return None
    key = before[0].strip().casefold()
    return _CURRENCY_CODES.get(key, key.upper())


# The currencies the comparison reads (coordinator's choice): a short closed list, so an acronym
# that is also an ISO code (`SCR`, `SAR`, `IDR`) is never one. Anything else is unknown. The
# dollars and pesos that write a bare `$` come first and are part of the list.
_DOLLAR_SIGN = frozenset({"USD", "AUD", "CAD", "NZD", "SGD", "HKD", "TWD", "MXN", "CLP", "ARS"})
_LISTED = (
    _DOLLAR_SIGN
    | {"EUR", "GBP", "CHF", "SEK", "NOK", "DKK", "ISK", "PLN", "CZK", "HUF"}
    | {
        "RON",
        "JPY",
        "CNY",
        "INR",
        "KRW",
        "THB",
        "ZAR",
        "BRL",
    }
)
# A currency mention is any currency-like token, whether or not the comparison reads it: a sign
# (`$ € £ ¥`), a prefixed dollar (`US$`, `A$`, `Can$`), `USD`/`EUR`/`GBP` in any case, `RMB` and
# every upper-case ISO 4217 code, word-like ones included. It is never taken from inside a longer
# word and may carry a glued scale (`EURm`). A mention outside `_LISTED` can only cast doubt.
_MENTION = re.compile(
    r"(?P<w>(?<![A-Za-z])[A-Za-z]+[$¥￥]|[$€£¥￥]"
    r"|(?<![A-Za-z])(?:(?i:USD|EUR|GBP|CHF|JPY|CNY)"
    r"|(?-i:RMB|" + "|".join(sorted(ISO_4217)) + r"))"
    r"(?=(?i:mm|mn|bn|k|m)?(?![A-Za-z])))(?:(?i:mm|mn|bn|k|m)(?![A-Za-z]))?"
)
# What may stand right before a currency mention that is an amount's: the start, a space, an
# opening bracket, quote or emphasis mark, a table bar, or `~ ≈ < > =`.
_BEFORE_MENTION = "([{\"'\u201c\u2018*_`|~\u2248<>="


_US_DOLLAR = frozenset({"us$", "usd$"})
_YEN_SIGN = frozenset({"JPY", "CNY"})
_YEN_PREFIX = {"": "¥", "JP": "JPY", "JPY": "JPY", "CN": "CNY", "CNY": "CNY", "RMB": "CNY"}


def _ccy(written: str) -> str | None:
    """A written currency as its code (`US$`, `A$`, `CAD$` are USD, AUD, CAD; `JP¥`/`CN¥` are
    JPY/CNY), a bare `$` as `$`, a bare `¥`/`￥` as `¥`, and anything outside `_LISTED` as
    None."""
    written = written.strip()
    if written == "$":
        return "$"
    if written.endswith(("¥", "￥")):
        return _YEN_PREFIX.get(written[:-1].upper())
    if (
        written.endswith("$")
        and not written[:-1].isupper()
        and written.casefold() not in _US_DOLLAR
    ):
        return None  # a letter-prefixed dollar in mixed or lower case (`Can$`) is a mention only
    code = _repair_currency(written)
    return code if code in _LISTED else None


def _is_duration(text: str, end: int) -> bool:
    """A figure ending at `end` followed by a period word (`5 years`, whole or not)."""
    return _DURATION_AFTER.match(text, end) is not None


_TRAILING_BOUNDARY = re.compile(r"[ \t]*(?:[(,;]|and\b(?![ \t]*/))", re.IGNORECASE)


def _prev_figure_end(base: str, before: re.Match[str] | None) -> int:
    """End of `before` and any trailing currency token separated by `(`, `,`, `;`, or `and`."""
    if before is None:
        return 0
    end = before.end()
    trailing = _TRAILING_CURRENCY.match(base, end)
    if trailing is None or _TRAILING_BOUNDARY.match(base, trailing.end()) is None:
        return end
    return trailing.end()


def _written_ccy(
    found: re.Match[str], base: str, before: re.Match[str] | None = None
) -> str | None:
    """The currency a figure is written with, to compare: a mention right before it (`EUR 486
    million`, `-EUR 486 million`, also before the brackets of `EUR (486) million`) when nothing
    casts doubt on it, else one inside it (`486 USD million`). A mention that is glued to a word,
    a slash, a sign or a dash, or that has another mention between it and the previous figure, bar
    or line break, makes the currency unknown, as does a mention after the amount."""
    first = found.start("open" if found["open"] and found["close"] else "n")
    if found["minus"] and not (found["open"] and found["close"]):
        first = found.start("minus")
    gap = first - 1 if first and base[first - 1] in " \t" else first
    floor = _prev_figure_end(base, before)
    run = gap
    while run > floor and base[run - 1] not in "|\n" and not base[run - 1].isdigit():
        run -= 1
    mentions = list(_MENTION.finditer(base, run, gap))
    if mentions and mentions[-1].end() == gap:
        lead = mentions[-1].start()
        if lead and base[lead - 1] in "-\u2212":  # a minus counts as nothing before the mention
            lead -= 1
        glued = lead and not base[lead - 1].isspace() and base[lead - 1] not in _BEFORE_MENTION
        return None if glued or len(mentions) > 1 else _ccy(mentions[-1]["w"])
    inside = _MENTION.search(found["u1"] or found["u2"] or "")
    return _ccy(inside["w"]) if inside else None


def _unit(written: str | None) -> str | None:
    """The unit or scale of a figure, spelled one way: `%`, `x`, `k`, `m`, `b`, ..."""
    if not written:
        return None
    word = re.sub(
        r"^(?:us\$|usd|\$|eur|€|gbp|£|(?:jpy?|cny?|rmb)[¥￥]|[¥￥]|jpy|cny)?\s*",
        "",
        written.strip().casefold(),
    )
    return "%" if "cent" in word else SCALES.get(word, word)


PERIOD_WORD = re.compile(r"\b(?:[QH][1-4]|FY\d{2,4}E?|LTM|\d+M)\b")


_REFERENCE = re.compile(
    r"\b(?:notes?|pages?|pp?\.|rows?|items?|steps?|sections?|tables?)\s*$", re.IGNORECASE
)
_YEAR = re.compile(r"(?:19|20)\d\d")
# ISO 4217 codes that are also English words (`TOP 10 lenders`, `TRY 5 times`): never read as a
# currency, so a change of case or wording around them is not a lost value.
_WORD_CODES = frozenset(
    {"ALL", "AMD", "ANG", "BAM", "BOB", "COP", "CUP", "GEL", "MAD", "MOP", "PEN", "RUB", "SOS"}
    | {"TOP", "TRY"}
)
# An ISO 4217 code counts only in capitals and right before the figure (`ALL lenders agreed 250
# million` has none); a prefixed dollar is written as `A$`.
_CURRENCY_BEFORE = re.compile(
    r"(?:US\$|USD|\$|EUR|€|GBP|£|(?<![A-Za-z])(?:JPY?|CNY?|RMB)[¥￥]|[¥￥]"
    rf"|(?-i:(?<![A-Za-z])(?:[A-Z]{{1,3}}\$|{'|'.join(sorted(ISO_4217 - _WORD_CODES))})))\s?$",
    re.IGNORECASE,
)
_PERIOD_BEFORE = re.compile(
    r"\b(?:FY|CY|LTM|YTD|Q[1-4]|H[12]|[1-4]Q|[12]H|years?|yr)\s?$", re.IGNORECASE
)


# The longest word these three patterns match is `sections` (8), plus at most one space for the
# currency and period patterns; 40 characters before the figure cover that with room to spare.
_LOOK_BEHIND = 40


def _ends_at(pattern: re.Pattern[str], base: str, end: int) -> re.Match[str] | None:
    """`pattern` (anchored with `$`) matched against `base[:end]`, reading only the last
    `_LOOK_BEHIND` characters (after any run of spaces, which `_REFERENCE` allows) instead of
    copying the whole text before the figure."""
    first = end
    while first > 0 and base[first - 1].isspace():
        first -= 1
    return pattern.search(base, max(first - _LOOK_BEHIND, 0), end)


def _is_amount_alone(found: re.Match[str], base: str) -> bool:
    """An amount, not a label number or a glued token: after a space, `|`, `(`, `:` or the start
    (a currency sign or code and a minus sign aside), and carrying a unit, a decimal part, a
    thousands separator or 100 or more (`Year 2`, `FY 24`, `Sep-24`, `A1`, `v2.5` are not)."""
    end = found.start("minus") if found["minus"] else found.start("n")
    currency = _ends_at(_CURRENCY_BEFORE, base, end)
    end = currency.start() if currency else end
    if currency and not found["minus"] and end > 0 and base[end - 1] in "-\u2212":
        end -= 1
    unit = found["u1"] or found["u2"] or currency or "." in found["n"] or "," in found["n"]
    return (end == 0 or base[end - 1].isspace() or base[end - 1] in "|(:") and bool(
        unit or len(found["n"].lstrip("0")) >= 3
    )


def _is_real_figure(found: re.Match[str], base: str, labels: list[tuple[int, int]]) -> bool:
    """A figure that is an amount (see `_is_amount_alone`), not in parentheses, not part of a date
    or period label, not a bare year, not a reference after `Note`, `page`, ... and not directly
    after a period word (`FY`, `Q3`, `H1`, `LTM`, `year`, ...)."""
    start, end = found.start("n"), found.end("n")
    return _is_amount_alone(found, base) and not (
        found["open"]
        or found["close"]
        or any(a < end and start < b for a, b in labels)
        or (_YEAR.fullmatch(found["n"]) and not (found["u1"] or found["u2"]))
        or _ends_at(_REFERENCE, base, start)
        or _ends_at(_PERIOD_BEFORE, base, start)
    )


def _is_note_on(
    found: re.Match[str], before: re.Match[str], *, before_negative: bool = False
) -> bool:
    """A bracketed figure that is a ratio (`%` or `x`), or, with no unit change, either the figure
    before it rounded to FEWER decimal places, or the same number to the same places with
    thousands separators the figure before it lacks (`9432.72 (9,432.72)`). `100 (100)` is
    neither."""
    unit = _unit(found["u1"] or found["u2"])
    if unit in ("%", "x"):
        return True
    if unit not in (None, _unit(before["u1"] or before["u2"])):
        return False
    if before["minus"] or before_negative:  # `-1,291.272 (1,291.27)` or `-$29,544.52 (29,544.5)`
        return False
    original, written = before["n"], found["n"]
    places = len(written.partition(".")[2])
    if len(original.partition(".")[2]) <= places:
        return (
            len(original.partition(".")[2]) == places
            and "," in written
            and "," not in original
            and written.replace(",", "") == original
        )
    # The context is sized from the operands, so quantize cannot overflow on a long figure.
    size = len(original.replace(",", "")) + places + 2
    with localcontext(Context(prec=size, Emax=size)):
        digits = Decimal(original.replace(",", ""))
        exponent = Decimal(1).scaleb(-places)
        return Decimal(written.replace(",", "")) in (
            digits.quantize(exponent, ROUND_HALF_UP),
            digits.quantize(exponent, ROUND_HALF_EVEN),
        )


_GLUED_BEFORE = re.compile(r"(?<![^\W\d])")  # not directly after a letter or underscore
_UNIT_SUFFIX = re.compile(r"(?i:x|mm|m|bn|b|bps|bp|pct|k)(?![A-Za-z])")
_ORDINAL_SUFFIX = re.compile(r"(?i:st|nd|rd|th)(?![A-Za-z])")
# CP-5 writes issue IDs as CP5-NNN.
_CP5_ISSUE_ID = re.compile(r"(?<![^\W_])CP5-[0-9]{3}\Z")
_SHORT_LABEL_BEFORE = re.compile(r"(?<![^\W_])[A-Z]\Z")
_COUNTED_NOUN_AFTER = re.compile(rf"\s(?i:{_COUNTED_NOUNS})(?![A-Za-z])")


def _is_label_number(found: re.Match[str], base: str) -> bool:
    """A number check 8 does not read as a figure: an integer with no unit that is an ordinal
    (`2nd`), has a letter glued before it (`A2`, `2Q24`) or hyphen-joined to a letter either side
    (`B-1`, `10-K`, `12-month`). A decimal, a unit (`10.5x`, `987mm`, `5%`) or a currency code or
    symbol right before it keeps it a figure (`USD1,250`). A lone capital and one or two digits
    also mark a label before a counted noun (`D5 customers`)."""
    start, end = found.start("n"), found.end("n")
    tail = base[end:]
    if (
        re.fullmatch(r"[0-9]{1,2}", found["n"])
        and _SHORT_LABEL_BEFORE.search(base, max(start - 1, 0), start)
        and _COUNTED_NOUN_AFTER.match(tail)
    ):
        return True
    if (
        "." in found["n"]
        or AFTER.match(tail)
        or _UNIT_SUFFIX.match(tail)
        or _ends_at(_CURRENCY_BEFORE, base, found.start("minus") if found["minus"] else start)
    ):
        return False
    return bool(
        _ORDINAL_SUFFIX.match(tail)
        or _GLUED_BEFORE.match(base, start) is None
        or re.search(r"[A-Za-z]-\Z", base[max(start - 2, 0) : start])
        or (_ends_at(_CP5_ISSUE_ID, base, end) and not (found["u1"] or found["u2"]))
        or tail.startswith("-")
        and tail[1:2].isalpha()
    )


_DURATION_AFTER = re.compile(
    r"[ \t]*(?P<dur>years?|months?|quarters?|weeks?|days?)(?![A-Za-z-])",
    re.IGNORECASE,
)


_PROSE_RATIO_BREAK = re.compile(r"[.;:!?|,()\[\]]")
_PROSE_RATIO_TRAILING = frozenset(
    {"of", "at", "to", "by", "for", "in", "on", "from", "with", "vs", "versus"}
    | {"after", "before", "against"}
)
_PROSE_RATIO_BLOCKERS = frozenset(
    {"was", "were", "is", "are", "be", "fell", "dropped", "drop", "declined", "decline"}
    | {"decreased", "decrease", "lost", "narrowed", "widened", "reduced", "cut", "down"}
    | {"loss", "deficit", "outflow", "shortfall", "negative", "minus", "with", "vs", "versus"}
    | {"after", "before", "against", "compression", "burn", "contraction", "erosion"}
    | {"drag", "headwind", "dip", "slip"}
)


def _before_currency_minus(before: re.Match[str], base: str) -> bool:
    curr = (
        _ends_at(_CURRENCY_BEFORE, base, before.start("n"))
        if not (before["minus"] or before["open"])
        else None
    )
    pos = curr.start() if curr is not None else -1
    return (
        pos > 0
        and base[pos - 1] in "-\u2212"
        and (pos < 2 or not (base[pos - 2].isalnum() or base[pos - 2] in "_)"))
    )


def _prose_ratio_annotation(
    found: re.Match[str],
    before: re.Match[str],
    between_end: int,
    base: str,
    spans: list[tuple[int, int]],
) -> bool:
    """In prose, a parenthetical `%` or `x` right after a short noun phrase anchored on a real
    figure (`USD 1,534 million of third-quarter net sales (42.6%)`) is a positive ratio
    annotation, not an accounting negative."""
    if before["minus"] or _before_currency_minus(before, base):
        return False
    if _unit(found["u1"] or found["u2"]) not in ("%", "x"):
        return False
    b_start = before.end()
    if any(a < between_end and b_start < b for a, b in spans):
        return False
    phrase = base[b_start:between_end].strip()
    if not phrase or _PROSE_RATIO_BREAK.search(phrase) or len(phrase.split()) > 6:
        return False
    tokens = re.findall(r"[a-z]+", phrase.casefold())
    if not tokens or tokens[-1] in _PROSE_RATIO_TRAILING:
        return False
    return not any(t in _PROSE_RATIO_BLOCKERS for t in tokens) and _is_real_figure(
        before, base, spans
    )


def _is_bare_prose_year(fig: _Figure) -> bool:
    """A plain calendar year (`2026`, `2029`) with no unit, currency or sign in prose."""
    return fig.unit is None and not fig.negative and _is_bare_year(fig)


def _figures_with_spans(
    text: str, passage: bool = False, amounts_only: bool = False
) -> list[tuple[_Figure, int, int]]:
    """Figures of `text` with each number token's `(start, end)` span in `CODE.sub(" ", text)`.
    On the passage side dates and period labels are not figures (as in check 8); held text is read
    unmasked, so a year held only in a date still matches. `amounts_only` keeps just the figures
    `_is_real_figure` accepts."""
    base = CODE.sub(" ", text)
    spans = [m.span() for pattern in (DATE, PERIOD_WORD) for m in pattern.finditer(base)]
    masked = base
    if passage:
        masked = PERIOD_WORD.sub(
            lambda m: " " * len(m[0]), DATE.sub(lambda m: " " * len(m[0]), base)
        )
    figures: list[tuple[_Figure, int, int]] = []
    before: re.Match[str] | None = None
    before_minus_curr: bool = False
    for found in NUMBER.finditer(masked):
        curr_before = (
            _ends_at(_CURRENCY_BEFORE, base, found.start("n"))
            if not (found["minus"] or found["open"])
            else None
        )
        curr_pos = curr_before.start() if curr_before is not None else -1
        minus_curr = (
            curr_pos > 0
            and base[curr_pos - 1] in "-\u2212"
            and (curr_pos < 2 or not (base[curr_pos - 2].isalnum() or base[curr_pos - 2] in "_)"))
        )
        bracketed_curr = (
            not minus_curr and curr_pos > 0 and base[curr_pos - 1] == "(" and bool(found["close"])
        )
        bracketed = bool(
            (found["open"] or bracketed_curr) and found["close"] and not found["minus"]
        )
        # A bracketed figure right after a real figure annotates it when it is a ratio or a
        # rounding of it: 3,395 (51.6%). In prose, a parenthetical ratio right after a short noun
        # phrase anchored on a real figure (e.g. `USD 1,534 million of net sales (42.6%)`) is also
        # a positive annotation. Any other bracketed figure is an accounting negative.
        between_end = curr_pos - 1 if bracketed_curr else found.start()
        between = base[before.end() : between_end] if before is not None else ""
        annotation = (
            bracketed
            and before is not None
            and (
                (
                    between.strip(" \t") == ""
                    and _is_real_figure(before, base, spans)
                    and _is_note_on(found, before, before_negative=before_minus_curr)
                )
                or (passage and _prose_ratio_annotation(found, before, between_end, base, spans))
            )
        )
        prev_before = before
        before = found
        before_minus_curr = minus_curr
        if (amounts_only and not _is_real_figure(found, base, spans)) or (
            passage and _is_label_number(found, masked)
        ):
            continue
        number = found["n"].replace(",", "")  # a comma in a figure is a thousands separator
        raw_places = len(number.partition(".")[2])
        unit = _unit(found["u1"] or found["u2"])
        duration: str | None = None
        if raw_places > 0 and unit is None:
            dur_match = _DURATION_AFTER.match(masked, found.end())
            if dur_match is not None:
                duration = dur_match["dur"].casefold().rstrip("s")
        if minus_curr or bracketed_curr:
            shown_start = (
                curr_pos - 2
                if minus_curr and found["close"] and curr_pos >= 2 and base[curr_pos - 2] == "("
                else curr_pos - 1
            )
            shown = base[shown_start : found.end()].strip()
        else:
            shown = found[0].strip()
        if annotation:
            shown = re.sub(r"[()]", "", shown).strip()  # a note is no longer written as a minus
        fig = _Figure(
            number.rstrip("0").rstrip(".") if "." in number else number,
            bool(found["minus"] or minus_curr or (bracketed and not annotation)),
            bracketed and not annotation,
            unit,
            shown,
            _currency(found, base),
            raw_places,
            duration=duration,
            ccy=None
            if unit in _ROUNDABLE_UNITS or _is_duration(masked, found.end())
            else _written_ccy(found, base, prev_before),
        )
        figures.append((fig, found.start("n"), found.end("n")))
    return figures


def _figures(text: str, passage: bool = False, amounts_only: bool = False) -> list[_Figure]:
    """Figures of `text`. On the passage side dates and period labels are not figures (as in
    check 8); held text is read unmasked, so a year held only in a date still matches.
    `amounts_only` keeps just the figures `_is_real_figure` accepts."""
    return [
        fig for fig, _, _ in _figures_with_spans(text, passage=passage, amounts_only=amounts_only)
    ]


_SCALE_EXP = {"k": 3, "m": 6, "b": 9, "t": 12}
_ROUNDABLE_UNITS = frozenset({"%", "x", "bp", "pp"})

_UNIT_TOKEN_WORDS = (
    (re.compile(r"%"), "%"),
    (re.compile(r"(?<![A-Za-z-])per ?cent(?![A-Za-z-])", re.IGNORECASE), "%"),
    (re.compile(r"(?<![A-Za-z-])percent(?![A-Za-z-])", re.IGNORECASE), "%"),
    (re.compile(r"(?<![A-Za-z-])times(?![A-Za-z-])", re.IGNORECASE), "x"),
    (re.compile(r"(?<![A-Za-z-])multiples?(?![A-Za-z-])", re.IGNORECASE), "x"),
    (re.compile(r"(?<![A-Za-z-])(?:basis points?|bps?)(?![A-Za-z-])", re.IGNORECASE), "bp"),
    (re.compile(r"(?<![A-Za-z-])(?:percentage points?|pp)(?![A-Za-z-])", re.IGNORECASE), "pp"),
    (re.compile(r"(?<![A-Za-z-])years?(?![A-Za-z-])", re.IGNORECASE), "year"),
    (re.compile(r"(?<![A-Za-z-])months?(?![A-Za-z-])", re.IGNORECASE), "month"),
    (re.compile(r"(?<![A-Za-z-])quarters?(?![A-Za-z-])", re.IGNORECASE), "quarter"),
    (re.compile(r"(?<![A-Za-z-])weeks?(?![A-Za-z-])", re.IGNORECASE), "week"),
    (re.compile(r"(?<![A-Za-z-])days?(?![A-Za-z-])", re.IGNORECASE), "day"),
)
_STANDALONE_X = re.compile(r"(?<![A-Za-z$€£¥￥-])x(?![A-Za-z-])", re.IGNORECASE)
_SCALE_WORD_PAT = re.compile(
    r"(?<![A-Za-z-])(?P<s>thousands?|millions?|billions?|trillions?|bn|mm|mn)(?![A-Za-z-])",
    re.IGNORECASE,
)
_CURRENCY_SCALE_PAT = re.compile(
    r"(?:(?P<sym>(?i:US\$)|[A-Z]{1,3}\$|[$€£¥￥])"
    r"|(?<![A-Za-z])(?P<code>(?i:USD|EUR|GBP|CHF|JPY|CNY)|[A-Z]{3}))"
    r"\s*(?P<s>(?i:mm|mn|bn|k|m))(?![A-Za-z-])"
)


def _find_unit_tokens(text: str) -> set[str]:
    units = {canonical for pattern, canonical in _UNIT_TOKEN_WORDS if pattern.search(text)}
    for found in _STANDALONE_X.finditer(text):
        if _ends_at(_CURRENCY_BEFORE, text, found.start()) is None:
            units.add("x")
    return units


def _find_scale_tokens(text: str) -> set[str]:
    scales = {SCALES[m["s"].casefold()] for m in _SCALE_WORD_PAT.finditer(text)}
    for found in _CURRENCY_SCALE_PAT.finditer(text):
        code = found["code"]
        if code is None or code.upper() in ISO_4217:
            scales.add(SCALES[found["s"].casefold()])
    return scales


_PREFIX_SCALE = re.compile(
    r"(?<![A-Za-z])(?:(?P<k>[kKtT])|(?P<m>[mM]|(?i:Mio)(?:\.[ \t]*|[ \t]+)))"
    r"(?P<c>(?i:USD|EUR|GBP|CHF))(?![A-Za-z])"
)


def _suffix_form(text: str) -> str:
    """A heading's prefix scale written as the suffix form the readers know: `kEUR` and `TEUR`
    (thousand euros) as `EURk`, `MEUR` and `Mio. EUR` as `EURm`."""
    return _PREFIX_SCALE.sub(lambda f: f["c"].upper() + ("k" if f["k"] else "m"), text)


def _declared_scale(text: str) -> str | None:
    text = _suffix_form(text)
    scales = _find_scale_tokens(text)
    if len(scales) != 1 or _find_unit_tokens(text):
        return None
    return next(iter(scales))


def _declared_unit(text: str) -> str | None:
    units = _find_unit_tokens(text)
    if len(units) != 1 or _find_scale_tokens(_suffix_form(text)):
        return None
    return next(iter(units))


def _is_unit_header(header: str) -> bool:
    folded = header.casefold().strip()
    return (
        folded in {"unit", "units", "scale", "period and unit"}
        or folded.startswith(("unit ", "unit/"))
        or folded.endswith(" unit")
    )


def _raw_cells(row: str) -> list[str]:
    inner = row.strip()[1:]
    inner = inner[:-1] if inner.endswith("|") and not inner.endswith("\\|") else inner
    return re.split(r"(?<!\\)\|", inner)


_SCALE_WORDS = r"(?i:mm|mn|bn|[mk]|(?:thousand|million|billion|trillion)s?)"
_SCALE_AFTER = re.compile(rf"\s*(?:{_SCALE_WORDS}|\(\s*[$¥￥]?\s*{_SCALE_WORDS}\s*\))")
_PAIRED_SIGNS = {"$": _DOLLAR_SIGN, "¥": _YEN_SIGN}


def _is_currency_and_scale(part: str, bare: bool) -> bool:
    """`part` is just a currency mention and a scale (`USD millions`, `USDm`, `US$ (millions)`),
    or, when `bare`, just the currency."""
    part = part.strip(" *_`")
    mention = _MENTION.match(part)
    if mention is None:
        return False
    rest = part[mention.end() :]
    glued = mention.end() > mention.end("w")
    return _SCALE_AFTER.fullmatch(rest) is not None or (not rest and (glued or bare))


def _declared_ccy(text: str, bare: bool = False) -> str | None:
    """The currency a column heading or unit cell states: exactly one mention, and the whole text,
    its last bracket or the part after its last comma just that currency and a scale. A listed
    dollar code directly followed by its `$` scale (`USD ($m)`), or `JPY`/`CNY` by its `¥`/`￥`
    scale (`JPY (¥bn)`), is that code. Anything else is unknown (`USD`, `Loans in USD`,
    `CAD-hedged debt ($m)`, `Non-USD ($m)`); a bare currency is read only as a whole unit
    cell."""
    text = _suffix_form(CODE.sub(" ", text)).strip(" *_`")
    mentions = list(_MENTION.finditer(text))
    if not mentions or _find_unit_tokens(text):
        return None
    code = _ccy(mentions[0]["w"])
    sign = (_ccy(mentions[1]["w"]) or "") if len(mentions) == 2 else ""
    paired_scale = (
        code in _PAIRED_SIGNS.get(sign, frozenset())
        and _SCALE_AFTER.fullmatch(text[mentions[0].end() :].strip(" *_`")) is not None
    )
    if code is None or (len(mentions) != 1 and not paired_scale):
        return None
    bracket = re.search(r"[(\[]([^()\[\]]*)[)\]]$", text)
    parts = [text, text.rsplit(",", 1)[-1]] + ([bracket[1]] if bracket and not paired_scale else [])
    return (
        code
        if any(_is_currency_and_scale(p, bare and i == 0) for i, p in enumerate(parts))
        else None
    )


def _row_unit_override(
    line: str, unit_cols: list[int]
) -> tuple[bool, str | None, str | None, str | None]:
    if not unit_cols:
        return False, None, None, None
    cells = _cells(line)
    parts = [cells[i] for i in unit_cols if i < len(cells) and cells[i].strip()]
    if not parts:
        return False, None, None, None
    joined = " ".join(parts)
    named = [part for part in parts if _MENTION.search(_suffix_form(CODE.sub(" ", part)))]
    ccy = _declared_ccy(named[0], bare=True) if len(named) == 1 else None  # one cell names one
    return True, _declared_scale(joined), _declared_unit(joined), ccy


_NON_VALUE_HEADERS = frozenset(
    {
        "id",
        "measure",
        "metric",
        "item",
        "line item",
        "description",
        "notes",
        "note",
        "source",
        "sources",
        "basis",
        "period",
        "date",
        "dates",
        "year",
        "years",
        "filing",
        "document",
        "label",
        "calculation",
        "category",
        "driver",
        "factor",
        "topic",
        "status",
        "comment",
        "comments",
    }
)
_NON_VALUE_SUFFIXES = (" id", " date", " source", " period")


def _is_non_value_header(header: str) -> bool:
    folded = header.casefold().strip()
    return folded in _NON_VALUE_HEADERS or folded.endswith(_NON_VALUE_SUFFIXES)


def _is_bare_year(fig: _Figure) -> bool:
    return (
        fig.currency is None
        and _YEAR.fullmatch(fig.number) is not None
        and "," not in fig.shown
        and "." not in fig.shown
        and "." not in fig.number
    )


def _is_pure_numeric_cell(cell_text: str, fig: _Figure, fig_count: int) -> bool:
    if fig_count != 1:
        return False
    stripped = cell_text.strip().strip("`* ")
    return stripped == fig.shown or stripped.lstrip("+").strip() == fig.shown


def _attach_inferred(
    cell_text: str, scale: str | None, unit: str | None, ccy: str | None = None
) -> list[_Figure]:
    items = _figures_with_spans(cell_text)
    if scale is None and unit is None and ccy is None:
        return [fig for fig, _, _ in items]
    base = CODE.sub(" ", cell_text)
    spans = [m.span() for pattern in (DATE, PERIOD_WORD) for m in pattern.finditer(base)]
    count = len(items)
    out: list[_Figure] = []
    for fig, start, end in items:
        blocked = (
            fig.unit is not None
            or fig.duration is not None
            or any(a < end and start < b for a, b in spans)
            or bool(_ends_at(_REFERENCE, base, start) or _ends_at(_PERIOD_BEFORE, base, start))
            or (_is_bare_year(fig) and not _is_pure_numeric_cell(cell_text, fig, count))
        )
        takes = None if _is_duration(base, end) else ccy  # a duration takes no currency
        out.append(
            fig
            if blocked
            else fig._replace(inferred_scale=scale, inferred_unit=unit, ccy=fig.ccy or takes)
        )
    return out


_NEGATED_MENTION = re.compile(r"(?<![A-Za-z])non[-\u2013\u2212]\Z", re.IGNORECASE)


def _mention_casts_doubt(row_text: str, found: re.Match[str], ccy: str) -> bool:
    """True when a row currency mention negates or conflicts with `ccy`."""
    if _NEGATED_MENTION.search(row_text[: found.start()]):
        return True
    word = found["w"]
    other = _ccy(word)
    if other is not None:
        return not _ccy_agree(ccy, other)
    return word.endswith(("$", "¥", "￥")) or word == "RMB" or word in _WORD_CODES


def _table_block_figures(block: list[str]) -> list[_Figure]:
    rows = [_cells(line) for line in block]
    if len(rows) < 3 or not rows[1] or not all(re.fullmatch(r":?-+:?", c) for c in rows[1]):
        return _figures("\n".join(block))
    headers = rows[0]
    unit_cols = [i for i, h in enumerate(headers) if _is_unit_header(h)]
    non_value_cols = {i for i, h in enumerate(headers) if i in unit_cols or _is_non_value_header(h)}
    col_scales = [_declared_scale(h) for h in headers]
    col_units = [_declared_unit(h) for h in headers]
    col_ccys = [_declared_ccy(h) for h in headers]
    figures = _figures(block[0])
    for line in block[2:]:
        has_row_unit, row_scale, row_unit, row_ccy = _row_unit_override(line, unit_cols)
        # any other or negated currency mention in the row makes the inferred one unknown
        row_text = _suffix_form(CODE.sub(" ", line))
        mentions = list(_MENTION.finditer(row_text))
        for idx, cell_text in enumerate(_raw_cells(line)):
            inferred: tuple[str | None, str | None, str | None]
            if idx in non_value_cols:
                inferred = (None, None, None)
            elif has_row_unit:
                inferred = (row_scale, row_unit, row_ccy)
            elif idx < len(headers):
                inferred = (col_scales[idx], col_units[idx], col_ccys[idx])
            else:
                inferred = (None, None, None)
            scale, unit_inferred, ccy = inferred
            if ccy is not None and any(_mention_casts_doubt(row_text, m, ccy) for m in mentions):
                ccy = None
            figures.extend(_attach_inferred(cell_text, scale, unit_inferred, ccy))
    return figures


def _held_figures(outside: list[str]) -> list[_Figure]:
    """Held figures from lines outside reader passages, attaching table-declared scale and unit
    to bare figures in valid GFM tables (row Unit cell overrides column header without fallback)."""
    figures: list[_Figure] = []
    block: list[str] = []
    plain: list[str] = []
    fenced = False

    def flush_plain() -> None:
        if plain:
            figures.extend(_figures("\n".join(plain)))
            plain.clear()

    def flush_block() -> None:
        if block:
            figures.extend(_table_block_figures(block))
            block.clear()

    for line in outside:
        if line.lstrip().startswith(FENCE):
            flush_block()
            fenced = not fenced
            plain.append(line)
            continue
        if not fenced and line.lstrip().startswith("|"):
            flush_plain()
            block.append(line)
        else:
            flush_block()
            plain.append(line)
    flush_plain()
    flush_block()
    return figures


def _sign_ok(figure: _Figure, held_fig: _Figure) -> bool:
    """A figure the handoff writes with a minus may be narrated as its magnitude; one written in
    parentheses, or a minus the handoff does not write, may not."""
    return held_fig.negative == figure.negative or (
        held_fig.negative and not held_fig.bracketed and not figure.negative
    )


def _effective_unit(figure: _Figure) -> str | None:
    if figure.unit is not None:
        return figure.unit
    return figure.inferred_scale or figure.inferred_unit or figure.duration


def _ccy_agree(written: str | None, held: str | None) -> bool:
    """Whether two currencies can be one: either unknown, the same, a bare `$` and a dollar, or
    a bare `¥` and yen or yuan."""
    if written is None or held is None or written == held:
        return True
    return (
        (written == "$" and held in _DOLLAR_SIGN)
        or (held == "$" and written in _DOLLAR_SIGN)
        or (written == "¥" and held in _YEN_SIGN)
        or (held == "¥" and written in _YEN_SIGN)
    )


def _exact_match(figure: _Figure, same: list[_Figure]) -> bool:
    fig_unit = _effective_unit(figure)
    return any(
        _sign_ok(figure, h)
        and (_effective_unit(h) == fig_unit or _effective_unit(h) is None or fig_unit is None)
        for h in same
    )


def _matches_quantized(exact: Decimal, written: Decimal, places: int, size: int) -> bool:
    with localcontext(Context(prec=size, Emax=max(size, 999))):
        exponent = Decimal(1).scaleb(-places)
        return written in (
            exact.quantize(exponent, ROUND_HALF_UP),
            exact.quantize(exponent, ROUND_HALF_EVEN),
        )


def _scale_rounding_match(figure: _Figure, held_fig: _Figure) -> bool:
    if figure.unit not in _SCALE_EXP or not _sign_ok(figure, held_fig):
        return False
    h_scale = held_fig.unit if held_fig.unit in _SCALE_EXP else held_fig.inferred_scale
    if h_scale not in _SCALE_EXP:
        return False
    fig_val, held_val = Decimal(figure.number), Decimal(held_fig.number)
    if held_val != 0 and fig_val == 0:
        return False
    shift = _SCALE_EXP[h_scale] - _SCALE_EXP[figure.unit]
    h_step_exp = _SCALE_EXP[h_scale] - held_fig.raw_places
    fig_step_exp = _SCALE_EXP[figure.unit] - figure.raw_places
    size = len(held_fig.number) + abs(shift) + figure.raw_places + 8
    with localcontext(Context(prec=size, Emax=max(size, 999))):
        exact = held_val.scaleb(shift)
        if fig_val == exact:
            return True
        if fig_step_exp < h_step_exp:
            return False
        exponent = Decimal(1).scaleb(-figure.raw_places)
        return fig_val in (
            exact.quantize(exponent, ROUND_HALF_UP),
            exact.quantize(exponent, ROUND_HALF_EVEN),
        )


def _display_rounding_match(figure: _Figure, held_fig: _Figure) -> bool:
    if not _sign_ok(figure, held_fig) or figure.raw_places >= held_fig.raw_places:
        return False
    if held_fig.inferred_scale is not None:
        return False
    if figure.unit in _ROUNDABLE_UNITS:
        unit_ok = held_fig.duration is None and (
            held_fig.unit == figure.unit
            or (held_fig.unit is None and held_fig.inferred_unit in (figure.unit, None))
        )
    elif figure.unit is None and figure.duration is not None:
        unit_ok = held_fig.unit is None and (
            held_fig.duration == figure.duration
            or (held_fig.duration is None and held_fig.inferred_unit in (figure.duration, None))
        )
    else:
        return False
    if not unit_ok:
        return False
    fig_val, held_val = Decimal(figure.number), Decimal(held_fig.number)
    if held_val != 0 and fig_val == 0:
        return False
    size = len(held_fig.number) + figure.raw_places + 8
    return _matches_quantized(held_val, fig_val, figure.raw_places, size)


def _rounding_match(figure: _Figure, held: list[_Figure]) -> bool:
    if figure.unit in _SCALE_EXP:
        return any(_scale_rounding_match(figure, h) for h in held)
    return any(_display_rounding_match(figure, h) for h in held)


_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "¥": "¥"}


def _written_number(value: Decimal, places: int) -> str:
    return f"{value:,.{places}f}"


def _held_reading(figure: _Figure, held_fig: _Figure, *, allow_rounding: bool) -> bool:
    """The held figure is the passage figure in its digits and unit (or, when `allow_rounding`, a
    rounding of it), whatever sign it is held with."""
    signed = figure._replace(negative=held_fig.negative, bracketed=held_fig.bracketed)
    if held_fig.number == figure.number and _exact_match(signed, [held_fig]):
        return True
    return allow_rounding and _rounding_match(signed, [held_fig])


def _example_currency(figure: _Figure, held: list[_Figure], *, allow_rounding: bool) -> str | None:
    """The currency code the example writes: the figure's own, or the one the held figures it
    matches share (a currency written outside the brackets is not in `figure`)."""
    if figure.currency is not None:
        return _figure_key(figure)[3]
    codes = {
        _figure_key(h)[3] for h in held if _held_reading(figure, h, allow_rounding=allow_rounding)
    } - {None}
    return codes.pop() if len(codes) == 1 else None


def _example_candidates(figure: _Figure, code: str, *, allow_bn: bool = True) -> list[str]:
    """The money style (`$486mm`, `€1.53bn`, `CHF 486mm`) for an amount, the preferred reading
    first and the exact one last; none for a unit that is not a scale (`%`, `x`, `bp`)."""
    head = _SYMBOLS.get(code) or f"{code} "
    sign = "-" if figure.negative and not figure.bracketed else ""
    value, places = Decimal(figure.number), figure.raw_places

    def write(amount: Decimal, places: int, tail: str) -> str:
        return f"{sign}{head}{_written_number(amount, places)}{tail}"

    if figure.unit == "b" and not allow_bn:
        size = len(figure.number) + 8
        with localcontext(Context(prec=size, Emax=max(size, 999))):
            millions = value.scaleb(3)
        m_places = max(len(figure.number.partition(".")[2]) - 3, 0)
        return [write(millions, m_places, "mm")]
    tails = {None: "", "k": "k", "b": "bn", "t": " trillion"}
    if figure.unit in tails:
        return [write(value, places, tails[figure.unit])]
    if figure.unit != "m":
        return []
    readings = [write(value, places, "mm")]
    if allow_bn and value >= 1000:
        size = len(figure.number) + 8
        with localcontext(Context(prec=size, Emax=max(size, 999))):
            billions = (value / 1000).quantize(Decimal("0.01"), ROUND_HALF_UP)
        readings.insert(0, write(billions, 2, "bn"))
    return readings


def _example_amount(
    figure: _Figure, held: list[_Figure], *, allow_rounding: bool = True, allow_bn: bool = True
) -> str:
    """The figure as the message's example writes it: no brackets, in the money style, with its
    currency. A scaled amount in millions of 1,000 or more is offered in `bn` only when `allow_bn`
    and that reading, put in the passage, is held (as the same call reads it: with rounding only if
    `allow_rounding`); with no currency known the figure is shown as written, without its
    brackets, and a decimal duration keeps its word."""
    text = " ".join(re.sub(r"[()]", "", figure.shown).split())
    if figure.duration is not None:
        return f"{text} {figure.duration}s"
    code = _example_currency(figure, held, allow_rounding=allow_rounding)
    readings = _example_candidates(figure, code, allow_bn=allow_bn) if code else []
    for reading in readings:
        found = _figures(reading, passage=True)
        if len(found) == 1 and any(
            _held_reading(found[0], h, allow_rounding=allow_rounding) for h in held
        ):
            return reading
    return readings[-1] if readings else text


def _is_held(figure: _Figure, held: list[_Figure], allow_rounding: bool) -> bool:
    same = [h for h in held if h.number == figure.number]
    return _exact_match(figure, same) or (allow_rounding and _rounding_match(figure, held))


def _written_amount(figure: _Figure) -> str:
    """The figure as the refusal quotes it: as written when it holds its currency (`-EUR 486
    million`, `486 USD million`, `(486) EURm`), else the currency before it (`EUR 486`)."""
    if _MENTION.search(figure.shown):
        return figure.shown
    return f"{figure.ccy}{'' if figure.ccy == '$' else ' '}{figure.shown}"


def _currency_problem(figure: _Figure, apart: list[_Figure], allow_rounding: bool) -> str | None:
    """The refusal for a figure that the held figures of another currency would hold. A figure
    alone in brackets counts as held without them (`EUR (486) million`)."""
    bare = figure._replace(negative=False, bracketed=False)
    by_currency: dict[str | None, list[_Figure]] = {}
    for h in apart:
        by_currency.setdefault(h.ccy, []).append(h)
    codes = [
        code
        for code, group in by_currency.items()
        if _is_held(figure, group, allow_rounding)
        or (figure.bracketed and _is_held(bare, group, allow_rounding))
    ]
    if not codes or figure.ccy is None:
        return None
    text = _written_amount(figure)
    held_in = ", ".join(map(str, codes))
    return (
        f'"{text}" does not match the handoff: it holds that amount in {held_in}. '
        f"Write the currency the table states, or add the {figure.ccy} amount as a sourced table "
        "value."
    )


def _bracket_problem(
    figure: _Figure, held: list[_Figure], allow_rounding: bool, exact_examples: bool = False
) -> str | None:
    """The refusal for a positive figure written alone in brackets that `held` holds without."""
    if not figure.bracketed:
        return None
    bare = figure._replace(negative=False, bracketed=False)
    stated = [h for h in held if _ccy_agree(figure.ccy, h.ccy)]
    if not (
        _exact_match(bare, [h for h in stated if h.number == figure.number])
        or (allow_rounding and _rounding_match(bare, stated))
    ):
        return None
    shown = figure
    if exact_examples:
        # CP-8 compares digits: offer the held figure's own, not the passage's rounding of them,
        # preferring a millions-scaled match so CP-8 is never offered a forbidden `bn` figure.
        matches = [h for h in stated if _held_reading(bare, h, allow_rounding=allow_rounding)]
        own = next(
            (h for h in matches if (h.unit or h.inferred_scale) == "m"),
            matches[0] if matches else None,
        )
        if own is not None:
            shown = figure._replace(
                number=own.number,
                raw_places=own.raw_places,
                unit=own.unit or own.inferred_scale or figure.unit,
            )
    text = _example_amount(
        shown,
        stated,
        allow_rounding=allow_rounding and not exact_examples,
        allow_bn=not exact_examples,
    )
    return (
        f'"{figure.shown}" does not match the handoff: alone in brackets, it is read as a '
        "minus. If it is positive, write it without the brackets, for example "
        f"`{text}`. If it is negative, write it with a minus sign and hold that negative "
        "figure in a table."
    )


def _fidelity_problem(
    figure: _Figure,
    held: list[_Figure],
    *,
    allow_rounding: bool = False,
    exact_examples: bool = False,
) -> str | None:
    """Why a passage figure is not held in the handoff, or None: 12.3% is not (12.3)%, 4.1x is
    not 4.1%, 250 thousand is not 250 million; when `allow_rounding` is True, coarser display
    rounding and scale-equivalent currency shorthand match. A held figure of another known
    currency holds nothing (a bare `$` agrees with any dollar). `exact_examples` keeps the digits
    of the example the message offers (a module whose check compares digits); it does not change
    the verdict."""
    known = figure.ccy is not None  # a figure with no currency agrees with every held figure
    usable = [h for h in held if _ccy_agree(figure.ccy, h.ccy)] if known else held
    same = [h for h in held if h.number == figure.number]
    where = "elsewhere in the handoff (tables, calculations or other findings)"
    if _is_held(figure, usable, allow_rounding):
        return None
    if problem := _bracket_problem(figure, usable, allow_rounding, exact_examples):
        return problem
    apart = [h for h in held if not _ccy_agree(figure.ccy, h.ccy)] if known else []
    if apart and (problem := _currency_problem(figure, apart, allow_rounding)):
        return problem
    if not same:
        return (
            f'"{figure.shown}" does not appear {where}, with the same sign, unit and scale: add '
            "it as a sourced table value outside the reader passages or remove it from the passage."
        )
    written = ", ".join(dict.fromkeys(h.shown for h in same[:3]))
    return (
        f'"{figure.shown}" does not match the handoff. Other figures using those digits '
        f"include {written}. Add the sourced figure for "
        "this metric with its sign, unit and scale as a table value outside the reader passages, "
        "or correct the passage against that metric's evidence."
    )


def _repair_currency(written: str) -> str:
    code = _CURRENCY_CODES.get(written.casefold(), written.upper())
    return _DOLLAR_CODES.get(code, code.removesuffix("$") if len(code) == 4 else code)


def _figure_key(figure: _Figure) -> tuple[Decimal, bool, str | None, str | None]:
    written = figure.currency or ""
    code = _DOLLAR_CODES.get(written, figure.currency)
    if code == written and len(written) == 4 and written.endswith("$") and written[:3].isalpha():
        code = written[:3]  # An ISO code before the dollar sign (`CAD$`) is that code.
    power = _SCALE_EXP.get(figure.unit or "")
    value = Decimal(f"{figure.number}e{power or 0}")
    return value, figure.negative, figure.unit if power is None else "amount", code


def _is_percent_of(figure: _Figure, held: list[_Figure]) -> bool:
    """A bare fraction (0.1146) that the new draft writes as a percentage (11.46%)."""
    return figure.unit is None and any(
        h.unit == "%"
        and h.negative == figure.negative
        and Decimal(h.number) == Decimal(figure.number) * 100
        for h in held
    )


_REPAIR_CURRENCY = _CURRENCY_BEFORE.pattern.removesuffix(r"\s?$") + r"(?![A-Za-z])"
_CELL_CURRENCIES = re.compile(rf"(?<![A-Za-z]){_REPAIR_CURRENCY}", re.IGNORECASE)
_TRAILING_CURRENCY = re.compile(
    rf"(?:{_NUMBER_UNIT})?\)?[ \t]*({_REPAIR_CURRENCY})(?![ \t]*[(−-]?\d)", re.IGNORECASE
)
_COUNTED_NOUN = re.compile(r"\)?(?:[ \t]+|-)(?!(?:and|or|to|as)\b)[A-Za-z]", re.IGNORECASE)
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def _repair_figures(text: str, *, amounts_only: bool = False) -> Iterator[tuple[_Figure, bool]]:
    base = CODE.sub(" ", text)
    for fig, _, end in _figures_with_spans(text, amounts_only=amounts_only):
        if not fig.raw_places and re.fullmatch(r"0\d+", fig.number):
            continue
        if fig.currency or fig.duration or fig.unit not in (None, *_SCALE_EXP):
            yield fig, False
        elif after := _TRAILING_CURRENCY.match(base, end):
            yield fig._replace(currency=_repair_currency(after[1])), False
        else:
            yield fig, fig.unit is not None or not _COUNTED_NOUN.match(base, end)


def _date_key(date_text: str) -> str:
    month, digits = re.search(_MONTH, date_text, re.IGNORECASE), re.findall(r"\d+", date_text)
    if month and len(digits) == 2 and len(digits[1]) == 4:
        return f"{digits[1]}-{_MONTHS.index(month[0][:3].casefold()) + 1:02d}-{int(digits[0]):02d}"
    return " ".join(date_text.casefold().split())


def _shape(line: str) -> str:
    """A line with every number written as `#`: two lines of one shape differ only in numbers."""
    return NUMBER.sub("#", line.strip())


# A number after the label's first one is another line unless it begins an amount: followed by a
# decimal or thousands part, a percent sign or a word other than "and"/"to" (`line 2, 247 million`).
_LINE_SEPARATOR = r"\s*(?:-|\u2013|to|and|&|,)\s*"
_LINE_NUMBER = r"\d+(?!\d|,\d{3}\b|\.\d|\s*%|\s*(?!and\b|to\b)[a-z])"
_LINE_LABEL = re.compile(rf"\blines? (\d+(?:{_LINE_SEPARATOR}{_LINE_NUMBER})*)", re.IGNORECASE)
_LINE_RANGE = re.compile(r"(\d+)\s*(?:-|\u2013|to)\s*(\d+)", re.IGNORECASE)
_MAX_RANGE = 10_000
_QUOTED = re.compile(r'"([^"]*)"|`([^`]*)`')
_BARE_CELL = re.compile(r"-?\d+(?:\.\d+)?")


def _tokens(text: str) -> set[str]:
    """Figure numbers and dates written in `text`."""
    return {f.number for f in _figures(text)} | {_date_key(m[0]) for m in DATE.finditer(text)}


def _named_lines(issue: str) -> frozenset[int] | None:
    """Every line an issue names (`line 3`, `lines 3-7`, `lines 3 and 7`), or None if none."""
    label = _LINE_LABEL.search(issue)
    if label is None:
        return None
    named = {int(n) for n in re.findall(r"\d+", label[1])}
    for first, last in _LINE_RANGE.findall(label[1]):
        if int(first) < int(last) <= int(first) + _MAX_RANGE:
            named.update(range(int(first), int(last) + 1))
    return frozenset(named)


def _issue_quotes(issue: str) -> tuple[frozenset[int] | None, bool, set[str]]:
    """The lines an issue names (None if none), whether it quotes, and the numbers and dates it
    quotes: those inside "..." or backticks, or, for an issue that quotes nothing, those of its
    text outside the `line N` label."""
    # Table previews locate a shape error and never authorize dropping a value.
    if issue.startswith(
        (
            "Markdown table row does not match its header at line ",
            "Invalid Markdown table header at line ",
        )
    ):
        return _named_lines(issue), False, set()
    spans = [a or b for a, b in _QUOTED.findall(issue)]
    text = " ".join(spans) if spans else _LINE_LABEL.sub(" ", issue)
    return _named_lines(issue), bool(spans), _tokens(text)


# A fiscal-period label (`FY2023`, `Q3 2023`, `H1 2023`) or a bare year, as written in a prose line.
_PERIOD_LABEL = re.compile(
    r"\bFY\s?\d{2,4}E?\b|\b[QH][1-4]\s?(?:FY\s?)?(?:19|20)\d\d\b"
    r"|(?<![\w.,$€£¥-])(?:19|20)\d\d(?![\w,%]|\.\d)",
    re.IGNORECASE,
)


def _period_labels(line: str) -> list[str]:
    """The period labels of a line outside its dates and codes, each as written."""
    return [m[0] for m in _PERIOD_LABEL.finditer(DATE.sub(" ", CODE.sub(" ", line)))]


def _period_key(label: str) -> tuple[str, str]:
    return "period", "".join(label.casefold().split())


def _tracked(
    line: str, kept: set[object], table: bool
) -> list[tuple[object, str, str, _Figure | None]]:
    """The (key, shown, excuse token) of every value of a line that a repair must not drop
    silently: amounts, bracketed negatives of three digits or more, a bare number alone in a table
    cell and dates."""
    found: list[tuple[object, str, str, _Figure | None]] = []
    bare_cell = table and _BARE_CELL.fullmatch(line.strip("`* "))
    figures = list(_repair_figures(line, amounts_only=not bare_cell))
    figures += [
        (f, eligible) for f, eligible in _repair_figures(line) if f.bracketed and len(f.number) >= 3
    ]
    codes = {_repair_currency(m[0]) for m in _CELL_CURRENCIES.finditer(CODE.sub(" ", line))}
    scales = _find_scale_tokens(NUMBER.sub(" ", PERIOD_WORD.sub(" ", DATE.sub(" ", line))))
    currency, scale = (next(iter(s)) if len(s) == 1 else None for s in (codes, scales))
    for f, eligible in figures:
        shown = f"{f.currency} {f.shown}" if f.currency else f.shown
        if (key := _figure_key(f)) not in kept and table and eligible:
            key = _figure_key(f._replace(currency=currency, unit=f.unit or scale))
        found.append((key, shown, f.number, f))
    found += [(_date_key(m[0]), m[0], _date_key(m[0]), None) for m in DATE.finditer(line)]
    if not bare_cell:
        found += [
            (_period_key(label), label, _period_key(label)[1], None)
            for label in _period_labels(line)
        ]
    return found


# Prose checks sit below the model layer. Use conservative prefix matching for
# loss contexts, where a key can be embedded in a label or an encoded escape.
_CONTEXT_KEYS = re.compile(
    r"(?:(?<![A-Za-z0-9])|(?<=%[0-9A-Fa-f]{2})|(?<=\\[nrtbf])"
    r"|(?<=\\u[0-9A-Fa-f]{4})|(?<=\\x[0-9A-Fa-f]{2})|(?<=\\U[0-9A-Fa-f]{8}))"
    r"(?:sk-(?:or|ant|proj)-[A-Za-z0-9_-]{6,}|sk-[A-Za-z0-9_-]{20,}"
    r"|gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,}"
    r"|tvly-(?:dev-|prod-)?[A-Za-z0-9_-]{12,})"
)
_DIAGNOSTIC_SEPARATOR = re.compile(r"(?<!\\)\|")
_RAW_CREDENTIAL = re.compile(
    r"(?i:https?://)[^:/@\s|]+:(?:\\\||[^/@\s|])+@"
    r"""|(?<![A-Za-z0-9_])(?i:["']?[A-Za-z0-9_]*(?:API_KEY|ACCESS_KEY|SECRET_KEY|SECRET|"""
    r"""TOKEN|PASSWORD|PASSWD|PRIVATE_KEY|AUTH_KEY)["']?[ \t]*[:=])[ \t]*(?:\|[ \t]*)?"""
    r"""(?:"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|\x60(?:\\.|[^\x60\\\r\n])*\x60"""
    r"""|["'\x60][^\r\n|]*|(?:\\\||[^\s|;])+)"""
    r"|-----BEGIN (?:[A-Z0-9 ]*PRIVATE KEY|(?:RSA|EC|DSA|OPENSSH|ENCRYPTED) [A-Z0-9 ]*KEY)-----"
)
_JWT_BODY = re.compile(
    r"eyJ[A-Za-z0-9_-]{8,}\."
    r"(?:eyJ[A-Za-z0-9_-]{6,}(?:\.[A-Za-z0-9_-]{6,})?|[A-Za-z0-9_-]{2,}\.[A-Za-z0-9_-]{6,})"
)
_JWT_RUN = re.compile(r"[A-Za-z0-9_-]+")
_JWT_CREDENTIAL = re.compile(r"(?<![A-Za-z0-9_-])" + _JWT_BODY.pattern)
_EXTRA_CREDENTIAL = re.compile(
    r"(?i:Bearer)[ \t]+[A-Za-z0-9._~+/\-=]+"
    "|" + _JWT_CREDENTIAL.pattern
)
_BEARER_VALUE = re.compile(r"[A-Za-z0-9._~+/\-=]+")
_ACCESS_KEY = re.compile(r"(?=((?:AKIA|ASIA)[0-9A-Z]{16}))")
_KEY_END = re.compile(r"[ \t]*\|[ \t]*[+-]?\$?\d[\d,.]{0,8}(?:%|x|bps|m|bn)?[ \t]*(?:\||$)")
_PLAIN_INTEGER = re.compile(r"[ \t]*\|[ \t]*\d+[ \t]*(?:\||$)")
_FIXED_GITHUB = re.compile(r"gh[pousr]_")
_FIXED_LABEL = re.compile(r"[ \t]+\|[ \t]+[A-Za-z]{1,9}[ \t]*(?:\||$)")
_NEGATIVE_CELL = re.compile(r"sk[ \t]+\|[ \t]+-\d+[ \t]*(?:\||$)")
_PIPE_SEP = re.compile(r"\\?\|[ \t]*")
_PIPE_PROBE_WINDOW = 128
_LOOKBEHIND_PREFIX = 10  # Longest lookbehind in key_pattern is \UXXXXXXXX (10 chars).
_OVERLAP_BACKTRACK = 32  # Covers any key_pattern prefix before '_' or '-' across a pipe.


def _collapse_pipes(text: str) -> tuple[str, list[int], list[int]]:
    """Strip ``|`` and ``\\|`` separators while mapping collapsed offsets back to ``text``."""
    chunks: list[str] = []
    orig_index: list[int] = []
    pipe_boundaries: list[int] = []
    spans = [match.span() for match in _PIPE_SEP.finditer(text)]
    spans.append((len(text), len(text)))
    pos = 0
    total = 0
    for start, end in spans:
        # Trim on the left after finding the pipe to avoid retrying long whitespace runs.
        start = pos + len(text[pos:start].rstrip(" \t"))
        if start > pos:
            if pos > 0:
                pipe_boundaries.append(total)
            chunks.append(text[pos:start])
            orig_index.extend(range(pos, start))
            total += start - pos
        pos = end
    return "".join(chunks), orig_index, pipe_boundaries


def _match_key_at(collapsed: str, start: int, key_pattern: re.Pattern[str]) -> int | None:
    """Match ``key_pattern`` at ``start`` with geometric window growth (O(match))."""
    window = _PIPE_PROBE_WINDOW
    remaining = len(collapsed) - start
    while True:
        chunk = collapsed[start : start + window]
        match = key_pattern.match(chunk)
        if match is None:
            return None
        if match.end() < len(chunk) or window >= remaining:
            return start + match.end()
        window *= 2


def _can_cross_boundary(collapsed: str, pos: int, max_end: int) -> bool:
    """True if a match at ``pos`` can extend past ``max_end``."""
    return pos >= max_end or (
        max_end < len(collapsed)
        and collapsed[max_end] in ("_", "-")
        and max_end - pos <= _OVERLAP_BACKTRACK
    )


def _merge_orig_spans(
    collapsed_spans: list[tuple[int, int]], orig_index: list[int]
) -> list[tuple[int, int]]:
    """Merge overlapping collapsed spans and project them onto original string indices."""
    merged: list[tuple[int, int]] = []
    for cs, ce in sorted(collapsed_spans):
        if merged and cs < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], ce))
        elif ce > cs:
            merged.append((cs, ce))
    return [(orig_index[cs], orig_index[ce - 1] + 1) for cs, ce in merged]


def _pipe_split_spans(
    text: str, intact: dict[int, int], key_pattern: re.Pattern[str], *, tracking: bool
) -> list[tuple[int, int]]:
    """Original ``(start, end)`` spans of ``key_pattern`` matches, including across pipes."""
    collapsed, orig_index, pipe_boundaries = _collapse_pipes(text)
    if not collapsed:
        return []

    collapsed_spans: list[tuple[int, int]] = []
    for match in key_pattern.finditer(collapsed):
        cs, ce = match.span()
        orig_start = orig_index[cs]
        prefix_len = min(orig_start, _LOOKBEHIND_PREFIX)
        if key_pattern.match(
            text[orig_start - prefix_len : orig_start] + collapsed[cs:ce], prefix_len
        ):
            collapsed_spans.append((cs, ce))

    max_end = 0
    for k in pipe_boundaries:
        if not _can_cross_boundary(collapsed, k, max_end) or _reject_start(
            text, orig_index[k], intact
        ):
            continue
        end = _match_key_at(collapsed, k, key_pattern)
        if end is not None:
            max_end = max(max_end, end)
            collapsed_spans.append((k, end))

    pattern = _JWT_CREDENTIAL if tracking else _EXTRA_CREDENTIAL
    collapsed_spans.extend(_extra_spans(collapsed, pipe_boundaries, pattern))
    if not tracking:
        collapsed_spans.extend(_split_bearers(collapsed, pipe_boundaries))
    # Filter before merging so a financial neighbor cannot discard a later key.
    candidates = [
        (cs, ce)
        for cs, ce in collapsed_spans
        if _keep_candidate(text, orig_index[cs], orig_index[ce - 1] + 1, intact)
    ]
    return _merge_orig_spans(candidates, orig_index)


def _reject_start(text: str, start: int, intact: dict[int, int]) -> bool:
    if _NEGATIVE_CELL.match(text, start):
        return True
    stop = intact.get(start)
    if stop is None:
        return False
    if stop - start == 40 and _FIXED_GITHUB.match(text, start):
        return bool(_KEY_END.match(text, stop) or _FIXED_LABEL.match(text, stop))
    return bool(_KEY_END.match(text, stop) and not _PLAIN_INTEGER.match(text, stop))


def _keep_candidate(text: str, start: int, end: int, intact: dict[int, int]) -> bool:
    if text.startswith("ASIA", start) and re.fullmatch(
        r"ASIA(?:[ \t]*\|[ \t]*\d{1,5})+[ \t]*", text[start:end]
    ):
        return False
    return not _reject_start(text, start, intact)


def _split_bearers(text: str, boundaries: list[int]) -> Iterator[tuple[int, int]]:
    """The required space after Bearer can itself be part of the cell padding."""
    covered = 0
    for start in boundaries:
        if start < covered or text[max(0, start - 6) : start].lower() != "bearer":
            continue
        if match := _BEARER_VALUE.match(text, start):
            covered = match.end()
            yield start - 6, covered


def _extra_spans(
    text: str, boundaries: list[int], pattern: re.Pattern[str] = _EXTRA_CREDENTIAL
) -> list[tuple[int, int]]:
    """Treat each cell start as a fresh token boundary, even inside a previous match."""
    edges = set(boundaries)
    spans = [match.span() for match in pattern.finditer(text)]
    for match in _ACCESS_KEY.finditer(text):
        start, end = match.span(1)
        if (start in edges or not start or not text[start - 1].isalnum()) and (
            end in edges or end == len(text) or not text[end].isalnum()
        ):
            spans.append((start, end))
    failed_until = 0
    for start in boundaries:
        if key := _ACCESS_KEY.match(text, start):
            spans.append(key.span(1))
        if start < failed_until or not text.startswith("eyJ", start):
            continue
        if jwt := _JWT_BODY.match(text, start):
            spans.append(jwt.span())
            failed_until = jwt.end()
        elif run := _JWT_RUN.match(text, start):
            failed_until = run.end()
    return spans


def redact_diagnostic_text(
    text: str,
    key_pattern: re.Pattern[str] = _CONTEXT_KEYS,
    *,
    final_pass: Callable[[str], str] | None = None,
) -> str:
    """Mask credentials before clipping diagnostic text, retaining each cell separator."""
    masked = _mask_credentials(text, key_pattern, tracking=False)
    return final_pass(masked) if final_pass is not None else masked


def _tracking_end(text: str, start: int, end: int) -> int:
    """Keep figures following a complete key, ignoring empty cells."""
    non_empty: list[tuple[int, int, str]] = []
    pos = start
    for part in _DIAGNOSTIC_SEPARATOR.split(text[start:end]):
        stop = pos + len(part)
        if cell := part.strip():
            non_empty.append((pos, stop, cell))
        pos = stop + 1

    prefix = ""
    for _, stop, cell in non_empty:
        prefix += cell
        if len(prefix) > 40:
            break
        if re.fullmatch(r"gh[pousr]_[A-Za-z0-9]{36}|(?:AKIA|ASIA)[0-9A-Z]{16}", prefix):
            return stop

    if (
        len(non_empty) >= 3
        and non_empty[2][2].isdigit()
        and _CONTEXT_KEYS.fullmatch(non_empty[0][2] + non_empty[1][2])
    ):
        return non_empty[1][1]
    return end


def _mask_credentials(text: str, key_pattern: re.Pattern[str], *, tracking: bool) -> str:
    intact = {match.start(): match.end() for match in key_pattern.finditer(text)}
    spans = [*intact.items(), *_extra_spans(text, [])]
    spans.extend(
        (match.start(), match.start() + len(match.group().rstrip(" \t")))
        for match in _RAW_CREDENTIAL.finditer(text)
    )
    if "|" in text:
        spans.extend(_pipe_split_spans(text, intact, key_pattern, tracking=tracking))
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    out: list[str] = []
    pos = 0
    for start, end in merged:
        if tracking:
            end = _tracking_end(text, start, end)
        out.append(text[pos:start])
        out.append(
            "|".join(
                "[redacted]" if part else ""
                for part in _DIAGNOSTIC_SEPARATOR.split(text[start:end])
            )
        )
        pos = end
    out.append(text[pos:])
    return "".join(out)


def _tracked_line(
    line: str, kept: set[object]
) -> Iterator[tuple[object, str, str, _Figure | None]]:
    if not line.lstrip().startswith("|"):
        yield from _tracked(line, kept, False)
        return
    for cell in re.split(r"(?<!\\)\|", line.strip()[1:]):
        yield from _tracked(cell, kept, True)


def _excused_loss(
    quotes: list[tuple[frozenset[int] | None, bool, set[str]]],
    number: int,
    token: str,
    nearby: set[str],
) -> bool:
    return any(
        (lines is None or number in lines)
        and (((quoted or lines is not None) and token in tokens) or tokens & nearby)
        for lines, quoted, tokens in quotes
    )


def lost_values(previous: str, new: str, named: Sequence[str] = ()) -> list[dict[str, str | int]]:
    """What a repair removed: the amounts, bracketed negatives (755), bare numbers alone in a
    table cell, and dates written in the `previous` rejected draft and nowhere in `new`, in the
    order they first appear, as one list of {value, previous_line, context}. A value changed in
    place (247 to 240) is a dropped old value: the old one is absent. An amount is its number,
    sign, unit and currency, and counts as present in `new` however it is written there (a
    bracket, a date, a label number), so only a value that has gone is listed.

    Left out: a value an issue in `named` quotes inside "..." or backticks, only on the lines the
    issue names, or on any line holding it when the issue names none; a number in an issue that
    quotes nothing counts only when the issue names a line, and then only on that line; the same
    when the issue quotes a number on the line of `new` of the same shape (a value corrected in
    place); a bare fraction `new` writes as a percentage on the line of the same shape.
    A table figure stating no currency or scale may take the one its own cell states.
    A period label (`FY2023`, `Q3 2023`, `H1 2023`, a bare year) counts as lost only when `new`
    writes a label `previous` did not: relabelled, not left out.

    Limits: a small bare table cell whose unit sits in the column header is tracked only as a
    bare number, so `| 47 |` is compared with a bare 47, not with `47 USD m`; a fraction is
    hidden by a percentage of that value times 100 on a line of the same shape, related or not."""
    kept: set[object] = {_figure_key(f) for f, _ in _repair_figures(new)}
    kept.update(_date_key(m[0]) for m in DATE.finditer(new))
    kept.update(_period_key(label) for label in _period_labels(new))
    # a period label is lost only when the repair wrote another one (a relabel), not when it
    # left the label out
    relabelled = {_period_key(x) for x in _period_labels(new)} - {
        _period_key(x) for x in _period_labels(previous)
    }
    quotes = [_issue_quotes(issue) for issue in named]
    twins: dict[str, set[str]] = {}
    twin_figures: dict[str, list[_Figure]] = {}
    for line in _physical_lines(new):
        twins.setdefault(_shape(line), set()).update(_tokens(line))
        twin_figures.setdefault(_shape(line), []).extend(_figures(line))
    lost: list[dict[str, str | int]] = []
    seen: set[object] = set()
    for number, line in enumerate(_physical_lines(previous), 1):
        # only numbers the repair brought onto the line can be a correction of it
        nearby = twins.get(_shape(line), set()) - set(_tokens(line))
        masked = _mask_credentials(line, _CONTEXT_KEYS, tracking=True)
        context = ""
        for key, shown, token, figure in _tracked_line(masked, kept):
            excused = _excused_loss(quotes, number, token, nearby)
            fraction = figure is not None and _is_percent_of(
                figure, twin_figures.get(_shape(line), [])
            )
            is_period = isinstance(key, tuple) and key[:1] == ("period",)
            if is_period and not relabelled:
                continue
            if key not in kept and key not in seen and not excused and not fraction:
                seen.add(key)
                context = context or redact_diagnostic_text(line.strip())[:200]
                lost.append(
                    {
                        "value": shown,
                        "previous_line": number,
                        "context": context,
                    }
                )
    return lost


KEY_FIGURES_HEADING = "### Key figures"
KEY_FIGURES_HEADER = ["Measure", "Value", "Period", "Source"]


def _tables_under(lines: list[str], start: int) -> list[list[list[str]]]:
    """The tables in the rows after line `start` up to the next heading."""
    section: list[str] = []
    for line in lines[start + 1 :]:
        if re.match(r"#{1,6}\s", line):
            break
        section.append(line)
    return _tables("\n".join(section))


def key_figures_issues(text: str, cp1: str) -> tuple[str, ...]:
    """CP-L10's Key figures: exactly one table with the columns `Measure | Value | Period |
    Source`, and every figure of a Value cell held in the CP-1 handoff with the same sign, unit
    and scale (the sign must match exactly; a unit CP-1 carries only in a column header is not
    matched). It proves the figure exists in CP-1, not that it is the right measure or period."""
    lines = _physical_lines(text)
    start = next((i for i, line in enumerate(lines) if line.strip() == KEY_FIGURES_HEADING), None)
    if start is None:
        return ()  # the report selector check names a missing section
    tables = _tables_under(lines, start)
    if not tables or any(t[0] != KEY_FIGURES_HEADER for t in tables):
        header = "`| Measure | Value | Period | Source |`"
        return (f"Key figures: the table header must be exactly {header}.",)
    issues = []
    if len(tables) > 1:
        issues.append("Key figures: write exactly one table under the heading.")
    held = _figures(cp1)
    for table in tables:
        for row in _data_rows(table):
            for figure in dict.fromkeys(_figures(row[1] if len(row) > 1 else "")):
                same = [h for h in held if h.negative == figure.negative]
                if _fidelity_problem(figure, same) is not None:
                    issues.append(
                        f'Key figures: "{figure.shown}" is not stated in the CP-1 handoff with '
                        "the same sign, unit and scale: copy it exactly from CP-1 or remove "
                        "the row."
                    )
    return tuple(issues)


# Owner, 2026-11-25 (ruling R12, plan C4): the five reader tables CP-L10 writes in a credit
# screening, one per screen, under the titles of the method's own front tables.
SCREEN_TITLES = (
    "Financial change screen",
    "Credit screen",
    "Liquidity and forward-risk screen",
    "Security opportunity screen",
    "Creditor-document screen",
)
SCREEN_HEADER = ["Topic", "Finding", "Materiality", "Evidence", "Next step"]


def screen_table_issues(text: str) -> tuple[str, ...]:
    """Each screen's reader table: written under its own `### <title>` heading with exactly the
    header `Topic | Finding | Materiality | Evidence | Next step`. One issue per screen that has no
    such heading, no table under it, more than one table, or another header. Rows are not judged:
    a register with few rows is noted, never refused (ruling 2026-11-15-method-script-checks)."""
    lines = _physical_lines(text)
    header = "`| " + " | ".join(SCREEN_HEADER) + " |`"
    issues = []
    for title in SCREEN_TITLES:
        start = next((i for i, line in enumerate(lines) if line.strip() == f"### {title}"), None)
        if start is None:
            issues.append(f"`### {title}` is missing: write that screen's reader table under it.")
            continue
        tables = _tables_under(lines, start)
        if not tables:
            issues.append(f"`### {title}` has no table: write the screen's reader table under it.")
        elif any(t[0] != SCREEN_HEADER for t in tables):
            issues.append(f"`### {title}`: the table header must be exactly {header}.")
        elif len(tables) > 1:
            issues.append(f"`### {title}`: write exactly one table under the heading.")
    return tuple(issues)


FORECAST_HEADING = "### Forecast inputs (machine-readable)"


def _forecast_block_lines(text: str) -> set[int]:
    """Line numbers of the forecast inputs block (its heading to the next heading). Its rationale
    and limit text is the module's input to a calculation, not a table, so it holds no figure."""
    lines: set[int] = set()
    inside = False
    for number, line in enumerate(_physical_lines(text), 1):
        if line.strip() == FORECAST_HEADING:
            inside = True
        elif inside and re.match(r"#{1,6}\s", line):
            inside = False
        if inside:
            lines.add(number)
    return lines


# A parenthesis inside one table cell, holding at most one more: `(about 0.39x (see note))`.
_PARENTHESIS = re.compile(r"\((?:[^()|\n]|\([^()|\n]*\))*\)")


def _is_note(parenthesis: str) -> bool:
    """A parenthesis holding a word, `~` or `≈` besides its figures, units and currency: `(about
    0.39x measured against ...)` and `(~0.39x)` are notes; `(USD 45 million)`, `(12.3)` and
    `(0.32x)` are not."""
    rest = _CURRENCY_WORD.sub(" ", NUMBER.sub(" ", parenthesis))
    return any(word not in ISO_4217 for word in re.findall(r"[^\W\d_]+|[~≈]", rest))


def _restates(found: re.Match[str], value: _Figure) -> bool:
    """`found` is `value` rounded, or a bare fraction written as a percentage: `0.32x` and `0.3x`
    restate 0.3150, `2.5%` restates 0.025. Signs aside; a different unit restates nothing."""
    unit = _unit(found["u1"] or found["u2"])
    scales = [0] if unit in (None, value.unit) or value.unit is None else []
    if unit == "%" and value.unit is None:
        scales.append(2)
    written = found["n"].replace(",", "")
    places = len(written.partition(".")[2])
    # The context is sized from the operands, so quantize cannot overflow on a long figure.
    size = len(value.number) + places + 4
    with localcontext(Context(prec=size, Emax=size)):
        exponent = Decimal(1).scaleb(-places)
        return any(
            Decimal(written)
            in (exact.quantize(exponent, ROUND_HALF_UP), exact.quantize(exponent, ROUND_HALF_EVEN))
            for exact in (Decimal(value.number).scaleb(scale) for scale in scales)
        )


def _is_note_amount(found: re.Match[str], note: str) -> bool:
    """A figure of a note that could compete with a value: one with a unit, a currency, a decimal
    part or a thousands separator, or of 100 or more and not a year (`~0.39x` is; the figures of
    `FY2024`, `Q3`, `9 months` and `note 4` are not)."""
    if found["u1"] or found["u2"] or _ends_at(_CURRENCY_BEFORE, note, found.start()):
        return True
    number = found["n"]
    large = len(number.lstrip("0")) >= 3 and not _YEAR.fullmatch(number)
    return "." in number or "," in number or large


def _stated_cell(cell: str) -> str:
    """A table cell with each amount of a note blanked unless it restates the value the note
    follows: the cell states `0.3150 (about 0.32x)` but not the 0.39x of `0.3150 (about 0.39x
    measured against ...)` (live run, TDG as of 2024-09-30, CP-1D). A parenthesis with no value
    before it is the cell's own figure."""
    masked = _PARENTHESIS.sub(lambda found: " " * len(found[0]), cell)

    def blank(note: re.Match[str]) -> str:
        values = _figures(masked[: note.start()], amounts_only=True)
        if not values or not _is_note(note[0]):
            return note[0]

        def kept(found: re.Match[str]) -> str:
            stated = not _is_note_amount(found, note[0]) or _restates(found, values[-1])
            return found[0] if stated else " "

        return NUMBER.sub(kept, note[0])

    return _PARENTHESIS.sub(blank, cell)


def _stated(line: str) -> str:
    """A held line with its table cells as `_stated_cell` reads them; other lines unchanged."""
    if not line.lstrip().startswith("|"):
        return line
    return "|".join(_stated_cell(cell) for cell in line.split("|"))


_HELD_ONLY = (
    '"{shown}" does not match the handoff: the handoff holds it {reason}. {fix} Or correct the '
    "passage against that metric's evidence."
)
_FIX_NOTE = "Hold the figure in a table cell of its own, without brackets, for example `{text}`."
_FIX_BRACKETS = (
    "If it is positive, hold it in a table cell of its own, without brackets, for example "
    "`{text}`; if it is negative, write the passage figure with a minus sign, `-{text}`."
)
_IN_BRACKETS = "only in brackets, as {written}, and alone in brackets a figure reads as a minus"
_IN_A_NOTE = "only in a note beside a different table value, and a note states no value"
_IN_BOTH = (
    "only in brackets, as {written}, and in a note beside a different table value; alone in "
    "brackets a figure reads as a minus, and a note states no value"
)


_SUFFIX = r"(?:mm|mn|mln|mio|bln|bn|tn|trn|[kmbt])?"
_PREFIX = r"(?:[kmt])?"  # `kEUR`, `MEUR`, `TEUR`
# `dollars` after the name of another dollar's country does not name this currency
_DOLLAR_COUNTRIES = {
    "USD": ("us", r"u\.s\.", "usa", "usd", r"united\sstates", "american"),
    "CAD": ("canadian", "cad"),
    "AUD": ("australian", "aud"),
    "": (
        "nz",
        "nzd",
        r"new\szealand",
        "singapore",
        "sgd",
        r"hong\skong",
        "hkd",
        "taiwan",
        "twd",
    ),
}


def _dollars_for(code: str) -> str:
    others = (name for k, names in _DOLLAR_COUNTRIES.items() if k != code for name in names)
    return "".join(rf"(?<!\b{name}[\s-])" for name in others) + "dollars?"


_USD_WORDS = (f"{_PREFIX}usd{_SUFFIX}", "sofr")
_CAD_WORDS = (f"cad{_SUFFIX}", "canadian", "corra")
_AUD_WORDS = (f"aud{_SUFFIX}", "australian", "bbsw", "bbsy")
_OTHER_DOLLAR_WORDS = (f"(?:nzd|sgd|hkd|twd|ntd|mxn|clp|ars){_SUFFIX}", "pesos?")
# What a handoff writes when it names a currency: signs, and whole words (no letter beside them).
_CURRENCY_NAMES = {
    code: re.compile(
        "|".join(([signs] if signs else []) + [rf"(?<![A-Za-z])(?:{'|'.join(words)})(?![A-Za-z])"]),
        re.IGNORECASE,
    )
    for code, signs, words in (
        ("EUR", "€", (f"{_PREFIX}eur{_SUFFIX}", "euros?", "euribor", "estr")),
        (
            "GBP",
            "£",
            (
                f"{_PREFIX}gbp{_SUFFIX}",
                f"stg{_SUFFIX}",
                f"gbx{_SUFFIX}",
                "sterling",
                "pounds?",
                "pence",
                "sonia",
            ),
        ),
        ("CHF", "", (f"{_PREFIX}chf{_SUFFIX}", f"sfr{_SUFFIX}", "swiss", "francs?", "saron")),
        (
            "JPY",
            r"(?<![A-Za-z])(?:jpy?)?[¥￥]",
            (f"jpy{_SUFFIX}", "yen", "japanese", "tonar?", "tibor"),
        ),
        ("USD", r"(?<![A-Za-z])(?:usd?)?\$", (_dollars_for("USD"), *_USD_WORDS)),
        (
            "CAD",
            r"(?<!\bu\.s\.)(?<![A-Za-z])(?:cad?|can|cdn|c)?\$",
            (_dollars_for("CAD"), *_CAD_WORDS),
        ),
        (
            "AUD",
            r"(?<!\bu\.s\.)(?<![A-Za-z])(?:aud?|aus|a)?\$",
            (_dollars_for("AUD"), *_AUD_WORDS),
        ),
        ("$", r"\$", ("dollars?",) + _USD_WORDS + _CAD_WORDS + _AUD_WORDS + _OTHER_DOLLAR_WORDS),
    )
}


def _bare_number_problem(
    figure: _Figure, held: list[_Figure], outside: str, named: dict[str, bool]
) -> str | None:
    """A figure in a stated currency that only a bare held number holds, when the handoff never
    names that currency but holds the amount in another: the bare number is the other
    currency's. A currency without a list of names is never refused."""
    code = figure.ccy or ""
    pattern = _CURRENCY_NAMES.get(code)
    if pattern is None:
        return None
    if code not in named:
        named[code] = pattern.search(CODE.sub(" ", outside)) is not None
    if named[code]:
        return None
    apart = [h for h in held if h.ccy and not _ccy_agree(figure.ccy, h.ccy)]
    return _currency_problem(figure, apart, True)


def _held_ccy(figure: _Figure) -> str | None:
    """Effective currency of a held or noted figure, falling back to `figure.currency` when
    `_written_ccy` returned None (for example `100 USDm (EUR 1,534 million)`)."""
    if figure.ccy is not None:
        return figure.ccy
    return _ccy(figure.currency) if figure.currency else None


def _held_only_in(
    figure: _Figure, held: list[_Figure], noted: list[_Figure], *, exact: bool = False
) -> str | None:
    """Why a passage figure is refused though its digits and unit are held, only in brackets,
    only in a note beside a table value, or both; None where it is neither (the digits are held
    with another unit, or not at all)."""
    if figure.bracketed:
        return None

    def own_currency(figures: list[_Figure]) -> list[_Figure]:
        return [h for h in figures if _ccy_agree(figure.ccy, _held_ccy(h))]

    same = [
        h
        for h in held
        if h.number == figure.number
        or (not exact and _held_reading(figure, h, allow_rounding=True))
    ]
    bracketed = [
        h
        for h in own_currency(same)
        if h.bracketed
        and not figure.negative
        and _held_reading(figure, h, allow_rounding=not exact)
    ]
    if len(bracketed) < len(same):
        # The digits are also held with another unit or currency: the general message says so.
        return None
    in_note = _fidelity_problem(figure, own_currency(noted), allow_rounding=not exact) is None
    if not bracketed and not in_note:
        return None
    written = ", ".join(dict.fromkeys(h.shown for h in bracketed[:3]))
    reason = (_IN_BOTH if in_note else _IN_BRACKETS) if bracketed else _IN_A_NOTE
    text = _example_amount(figure, [*held, *noted], allow_rounding=False, allow_bn=not exact)
    fix = (_FIX_BRACKETS if bracketed else _FIX_NOTE).format(text=text.removeprefix("-"))
    if not bracketed and figure.negative:
        fix = _FIX_NOTE.format(text=text)
    return _HELD_ONLY.format(shown=figure.shown, reason=reason.format(written=written), fix=fix)


def figure_issues(text: str, *, exact: bool = False) -> tuple[str, ...]:
    """Every figure of a reader passage not held, with its sign, unit and scale, in the handoff
    outside the reader passages (a note beside a table value holds only that value). Sentence
    text only, as in the prose checks. With `exact`, an amount the messages offer keeps its digits
    (`$6,261mm`, not `$6.26bn`); which figures are refused does not change."""
    passages = _pooled(_findings_sections(text) or [])
    inside = {number for body in passages.values() for number, _ in body}
    inside |= _forecast_block_lines(text)
    visible_lines = _visible(list(enumerate(_physical_lines(text), 1)))
    outside = [v.text for v in visible_lines if v.number not in inside]
    held = _held_figures([_stated(line) for line in outside])
    outside_text = "\n".join(outside)  # with the notes, to name a figure held only in one
    currency_text = "\n".join(
        v.text for v in visible_lines if v.number not in inside and not v.skipped
    )
    noted = _figures(outside_text)
    named: dict[str, bool] = {}
    lines = sorted(
        (line for body in passages.values() for line in _sentence_lines(body) if line.text.strip()),
        key=lambda line: line.number,
    )
    issues = []
    for line in lines:
        for figure in dict.fromkeys(_figures(line.text, passage=True)):
            problem = _fidelity_problem(figure, held, allow_rounding=True, exact_examples=exact)
            if problem is None:
                problem = _bare_number_problem(figure, held, currency_text, named)
            if problem is not None:
                problem = _held_only_in(figure, held, noted, exact=exact) or problem
                issues.append(f"Fidelity check, line {line.number}: {problem}")
    return tuple(issues)


def _lead_paragraphs(body: list[tuple[int, str]]) -> Iterator[list[_Line]]:
    paragraph: list[_Line] = []
    for line in _sentence_lines(body, include_leads=True):
        if paragraph and (line.bullet or not line.text.strip()):
            yield paragraph
            paragraph = []
        if line.text.strip():
            paragraph.append(line)
    if paragraph:
        yield paragraph


_LEAD_EXCLUDED_H2 = frozenset({"sources", "request", "gaps", "next module"})
_READER_HEADINGS_CF = frozenset(heading.casefold() for heading in READER_HEADINGS)
_ANY_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)$")
_LEAD_HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*")


@dataclass(frozen=True, slots=True)
class _TableBlock:
    held: list[_Figure]
    currency_text: str
    noted: list[_Figure]


def _visible_tables(lines: list[tuple[int, str]]) -> list[_Visible]:
    """Strip HTML comments outside fences, marking backtick and tilde fence lines."""
    out: list[_Visible] = []
    fence: tuple[str, int] | None = None
    in_comment = False
    for number, raw in lines:
        if fence is not None:
            if re.match(rf" {{0,3}}{re.escape(fence[0])}{{{fence[1]},}}[ \t]*$", raw) is not None:
                fence = None
            out.append(_Visible(number, raw, raw, True))
        else:
            text, in_comment = _strip_comments(raw, in_comment)
            opened = _ANY_FENCE.match(text)
            if opened is not None and not (opened[1][0] == "`" and "`" in opened[2]):
                fence = (opened[1][0], len(opened[1]))
            out.append(_Visible(number, raw, text, fence is not None))
    return out


def _is_excluded_lead_state(headings: Mapping[int, str]) -> bool:
    return headings.get(2, "") in _LEAD_EXCLUDED_H2 or any(
        (t := headings.get(lvl)) is not None
        and (
            t in _READER_HEADINGS_CF
            or t == "sources"
            or t.startswith("forecast inputs")
            or _is_gap_register(t)
        )
        for lvl in range(3, 7)
    )


def _is_table_line(text: str) -> bool:
    stripped = text.lstrip(" ")
    return len(text) - len(stripped) <= 3 and stripped.startswith("|")


def _is_gfm_separator_line(line: str) -> bool:
    cells = _cells(line) if _is_table_line(line) else []
    return bool(cells) and all(re.fullmatch(r":?-+:?", cell) for cell in cells)


def _build_table_block(rows: list[str]) -> _TableBlock | None:
    if len(rows) < 3 or not _is_gfm_separator_line(rows[1]):
        return None
    if not (held := _held_figures([_stated(line) for line in rows])):
        return None
    currency_text = "\n".join(rows)
    return _TableBlock(held, currency_text, _figures(currency_text))


def _table_and_calc_held(text: str) -> tuple[_TableBlock, ...]:
    """Per-table-block held figures from Markdown tables outside reader/excluded sections."""
    passages = _pooled(_findings_sections(text) or [])
    excluded = {n for b in passages.values() for n, _ in b} | _forecast_block_lines(text)
    blocks: list[_TableBlock] = []
    current: list[str] = []
    headings: dict[int, str] = {}

    def flush() -> None:
        if block := _build_table_block(current):
            blocks.append(block)
        current.clear()

    for line in _visible_tables(list(enumerate(_physical_lines(text), 1))):
        if line.skipped:
            flush()
        elif (match := _LEAD_HEADING.fullmatch(line.text)) is not None:
            flush()
            level = len(match[1])
            for lvl in range(level, 7):
                headings.pop(lvl, None)
            headings[level] = re.sub(r"[ \t]+#+[ \t]*$", "", match[2] or "").strip().casefold()
        elif (
            line.number in excluded
            or _is_excluded_lead_state(headings)
            or not _is_table_line(line.text)
        ):
            flush()
        else:
            if (
                _is_gfm_separator_line(line.text)
                and len(current) >= 2
                and not _is_gfm_separator_line(current[-1])
            ):
                header = current.pop()
                flush()
                current.append(header)
            current.append(line.text)
    flush()
    return tuple(blocks)


def _fig_scale(figure: _Figure) -> str | None:
    return figure.unit if figure.unit in _SCALE_EXP else figure.inferred_scale


def _scaled_decimal(figure: _Figure) -> Decimal:
    return Decimal(f"{figure.number}e{_SCALE_EXP.get(_fig_scale(figure) or '', 0)}")


def _unit_family(figure: _Figure) -> str | None:
    unit = _effective_unit(figure)
    return "amount" if unit in _SCALE_EXP or (unit is None and _held_ccy(figure)) else unit


def _scale_exp_of(figure: _Figure) -> int | None:
    scale = _fig_scale(figure)
    if scale is not None:
        return _SCALE_EXP[scale]
    return 0 if _effective_unit(figure) is None else None


def _scaled_match(figure: _Figure, other: _Figure) -> bool:
    f_exp, o_exp = _scale_exp_of(figure), _scale_exp_of(other)
    if f_exp is None or o_exp is None:
        return False
    fig_val, other_val = Decimal(figure.number), Decimal(other.number)
    if other_val != 0 and fig_val == 0:
        return False
    shift = o_exp - f_exp
    size = len(other.number) + abs(shift) + figure.raw_places + 8
    with localcontext(Context(prec=size, Emax=max(size, 999))):
        exact = other_val.scaleb(shift)
        if fig_val == exact:
            return True
        return (f_exp - figure.raw_places) >= (o_exp - other.raw_places) and fig_val in (
            exact.quantize(Decimal(1).scaleb(-figure.raw_places), ROUND_HALF_UP),
            exact.quantize(Decimal(1).scaleb(-figure.raw_places), ROUND_HALF_EVEN),
        )


def _raw_match(figure: _Figure, other: _Figure) -> bool:
    fig_val, other_val = Decimal(figure.number), Decimal(other.number)
    if fig_val == other_val:
        return True
    if figure.raw_places >= other.raw_places or (other_val != 0 and fig_val == 0):
        return False
    return _matches_quantized(
        other_val, fig_val, figure.raw_places, len(other.number) + figure.raw_places + 8
    )


def _contradicts_figure(figure: _Figure, other: _Figure) -> bool:
    scaled = _scaled_match(figure, other) or _scaled_match(other, figure)
    raw = _raw_match(figure, other) or _raw_match(other, figure)
    if not (scaled or raw):
        return False
    fig_ccy, other_ccy = _held_ccy(figure), _held_ccy(other)
    fig_unit, other_unit = _unit_family(figure), _unit_family(other)
    dropped_scale = (
        raw
        and not scaled
        and (_fig_scale(figure) is None) != (_fig_scale(other) is None)
        and fig_unit == other_unit == "amount"
    )
    return (
        figure.negative != other.negative
        or (fig_ccy is not None and other_ccy is not None and not _ccy_agree(fig_ccy, other_ccy))
        or dropped_scale
        or (fig_unit is not None and other_unit is not None and fig_unit != other_unit)
    )


def _table_block_matches(figure: _Figure, block: _TableBlock) -> bool:
    fig_scale = _fig_scale(figure)
    matches = [
        h
        for h in block.held
        if (
            _fidelity_problem(figure, [h], allow_rounding=False) is None
            and fig_scale == _fig_scale(h)
        )
        or (
            fig_scale is not None
            and _fig_scale(h) is not None
            and _scaled_decimal(figure) == _scaled_decimal(h)
            and _sign_ok(figure, h)
            and _ccy_agree(figure.ccy, h.ccy)
        )
    ]
    if (
        not matches
        or _bare_number_problem(figure, block.held, block.currency_text, {}) is not None
        or _held_only_in(figure, block.held, block.noted) is not None
    ):
        return False
    fig_ccy = _held_ccy(figure)
    if fig_ccy is not None:
        return any(h.ccy is not None and _ccy_agree(fig_ccy, h.ccy) for h in matches)
    if figure.currency is not None:
        return any(h.currency == figure.currency for h in matches)
    return True


def _lead_year_problem(lead: str, body_text: str) -> str | None:
    """A bare year in the lead is not a figure to match, but the paragraph must state it."""
    unstated = (
        fig
        for fig in _figures(lead, passage=True)
        if _is_bare_prose_year(fig) and not re.search(rf"(?<![\d.]){fig.number}(?!\d)", body_text)
    )
    return "name only years the paragraph states" if next(unstated, None) else None


def _lead_figures_mismatch(
    shown: Sequence[_Figure], written: list[_Figure], blocks: Sequence[_TableBlock]
) -> bool:
    for figure in shown:
        if _fidelity_problem(figure, written) is None:
            continue
        if (
            blocks
            and not any(_contradicts_figure(figure, other) for other in written)
            and any(_table_block_matches(figure, block) for block in blocks)
        ):
            continue
        return True
    return False


def _non_year_figures(text: str) -> list[_Figure]:
    return [fig for fig in _figures(text, passage=True) if not _is_bare_prose_year(fig)]


def _lead_problem(paragraph: list[_Line], blocks: Sequence[_TableBlock] = ()) -> str | None:
    first, *body = paragraph
    if not first.text.startswith(_LEAD + " "):
        return "start the paragraph with a separate `Lead: …` line"
    lead = first.text.removeprefix(_LEAD).strip()
    if not 1 <= len(lead.split()) <= 15:
        return "write a lead of one to 15 words"
    if not body or any(line.text.startswith(_LEAD) for line in body):
        return "write the paragraph immediately after exactly one Lead line"
    body_text = " ".join(line.text for line in body)
    written = _non_year_figures(body_text)
    shown = _non_year_figures(lead)
    if written and not shown:
        return "include a stated figure from the paragraph in the lead"
    if _lead_figures_mismatch(shown, written, blocks):
        return "each figure in the lead must match the paragraph's sign, unit and scale"
    return _lead_year_problem(lead, body_text)


def lead_issues(module: str, text: str) -> tuple[str, ...]:
    sections, _ = _sections(text, ("Findings",), lead_in=True)
    blocks = _table_and_calc_held(text)
    return tuple(
        f"{module} Lead, line {paragraph[0].number} in `{section.title}`: {issue}."
        for section in sections
        if not (
            section.title.casefold().startswith(DATA_SECTION_PREFIXES)
            or section.title.casefold() == TRAJECTORY_SECTION
            or _is_gap_register(section.title)
        )
        for paragraph in _lead_paragraphs(section.body)
        if (issue := _lead_problem(paragraph, blocks)) is not None
    )


def _gap_row_issues(
    header: list[str], rows: list[list[str]], table: str, *, name_rows: bool
) -> Iterator[str]:
    severity_count, gap_count = header.count("Severity"), header.count("Gap")
    if severity_count != 1 or gap_count != 1:
        defects = " and ".join(
            f"`{column}` is {'missing' if count == 0 else 'repeated'}"
            for column, count in (("Severity", severity_count), ("Gap", gap_count))
            if count != 1
        )
        repair = (
            "it needs exactly one `Severity` and one `Gap` column: rename a header that already "
            "means that, or add the missing column and keep the others"
            if 0 in (severity_count, gap_count)
            else "rename its headers to exactly one `Severity` and one `Gap`"
        )
        yield (
            f"{table}: {defects}. If this table lists gaps, {repair}. "
            f"Allowed severities are {', '.join(GAP_SEVERITIES)}. "
            "If it is another register, move it unchanged under `#### Supporting register` "
            "within `### Analytical appendix` of `## Findings`"
        )
        return
    severity_at, title_at = header.index("Severity"), header.index("Gap")
    row_prefix = f"{table}, " if name_rows else ""
    for at, row in enumerate(rows, 1):
        if len(row) != len(header):
            yield f"{row_prefix}row {at}: use {len(header)} cells"
            continue
        if row[severity_at] not in GAP_SEVERITIES:
            yield f"{row_prefix}row {at}: Severity must be one of {', '.join(GAP_SEVERITIES)}"
        if not row[title_at] or row[title_at] in {"–", "—", "-"}:
            yield f"{row_prefix}row {at}: write a non-empty gap title in the `Gap` cell"


def _is_gap_register(title: str) -> bool:
    return (
        re.search(r"\bgaps? (?:ledger|register)\b", title.casefold().replace("_", " ")) is not None
    )


def _gap_sections(text: str) -> Iterator[_Section]:
    sections, _ = _sections(text, ("Gaps",), lead_in=True)
    yield from sections
    findings, _ = _sections(text, ("Findings",), lead_in=False)
    yield from (section for section in findings if _is_gap_register(section.title))


def gap_severity_issues(module: str, text: str) -> tuple[str, ...]:
    issues = []
    for section in _gap_sections(text):
        where = f"{module} `{section.title}`"
        lines = _visible(section.body)
        data = "\n".join(line.text for line in lines if not line.skipped)
        prose = [
            line.text
            for line in _sentence_lines(section.body, include_leads=True)
            if line.text.strip()
        ]
        tables = _tables(data)
        if prose and (prose != ["None."] or tables):
            issues.append(f"{where}: write each gap as a table row; use `None.` if there are none.")
        checked_tables = [table for table in tables if len(table) >= 2]
        headers = [table[0] for table in checked_tables]
        for index, header in enumerate(headers, 1):
            rows = _data_rows(checked_tables[index - 1])
            ordinal = f" {index} of {len(headers)}" if headers.count(header) > 1 else ""
            # The retry audit treats ASCII quotes and backticks as permission to drop a value.
            label = re.sub(r'"([^"]*)"', r"“\1”", " | ".join(header))
            label = label.replace('"', "”").replace("`", "’")
            issues.extend(
                f"{where}: {issue}."
                for issue in _gap_row_issues(
                    header, rows, f"table{ordinal} “{label}”", name_rows=len(checked_tables) > 1
                )
            )
    return tuple(issues)
