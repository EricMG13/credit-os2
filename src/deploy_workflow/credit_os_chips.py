"""Citation chips for the Credit OS library: what each handoff row or paragraph points at.

Python resolves; the page draws. A citation the patterns below do not match is a gap, never a
guess. Page text comes from the run's ``source-text/<file>`` JSONL (one ``{"page", "text"}``
object per line); the file name and sha256 come from CP-0's inventory or ``## Sources`` table.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from collections.abc import Callable, Collection, Iterable, Iterator
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, NamedTuple, TypedDict, cast

from deploy_workflow.derived import derived
from deploy_workflow.module_display_names import MODULE_NAMES as _BASE_MODULE_NAMES
from deploy_workflow.module_display_names import PATHWAY_MODULE_NAMES

EXCERPT = 600
NOT_SUPPLIED = "Not supplied"
NO_PAGE = "no page"
HASH_CONFLICT = "two inventory keys hold this file with different hashes"
NUMBER = re.compile(r"[-−]?\d[\d,]*(?:\.\d+)?")
QUOTE = re.compile(r"“([^”]+)”")
BRACKET = re.compile(r"\[(CP-[0-9A-Z]+):\s*([A-Z]\d{1,2}(?:\s*[,;]\s*[A-Z]\d{1,2})*)\s*\]")
# A page marker: ``page``, ``pages``, ``page:``, ``p.``, ``pp.`` (any case), then the first number
# or range, then (for a plural marker) more after commas. The source key, when the run has any, is
# built from CP-0's inventory in ``key_index``.
MARKER = r"(?<![\w?&=/#.:-])(?P<marker>(?i:pages?|pp?\.))\s*:?\s*"
NUMBERS = (
    r"(?P<a>\d+)(?!\d|\.\d)(?:\s*[-–]\s*(?P<b>\d+)(?!\d|\.\d))?"
    r"(?P<more>(?:\s*,\s*\d+(?!\d|\.\d)(?:\s*[-–]\s*\d+(?!\d|\.\d))?)*)"
)
ITEM = re.compile(r"(\d+)(?:\s*[-–]\s*(\d+))?")
MAX_PAGE_DIGITS = 9  # a longer number is no page (and int() refuses thousands of digits)
# A web source of the research module is keyed ``web-`` and hex digits; no inventory lists it.
WEB_KEY = r"web-[0-9a-f]{6,}"
SOURCE_ID_HEADERS = ("source_id", "source id", "source key")
# "Financial foundation (CP-1)": an upstream module named in a Source cell, by name and code.
UPSTREAM_ITEM = re.compile(r"(?P<name>[A-Za-z][A-Za-z &,'/-]*?)\s*\((?P<code>CP-[0-9A-Z]+)\)")
ALTERNATE = re.compile(r"\balternate\b", re.IGNORECASE)
# Register letters exclude A, B, H and Q, which also open rating grades ("B2"), halves and quarters.
CODE = r"[CD-GI-PR-Z]\d{1,2}"
TRAILING = re.compile(rf"(?:\.\s+|;\s*|(?<=[A-Za-z])\s+)({CODE}(?:\s*[,;]\s*{CODE})*)\.?\s*$")
PERIOD_HEADER = re.compile(r"\b(?:period|year|date)s?\b", re.IGNORECASE)
SENTENCE_END = re.compile(r"[.;]\s")
CLAIM_HEADERS = ("finding", "bottom line")
BASIS = "Basis: "
_LOG = logging.getLogger(__name__)
_SPAN = r"\d+(?:\s*[-–]\s*\d+)?"
BASIS_FILE = re.compile(rf"(?P<file>.+?), (?P<marker>pages?) (?P<pages>{_SPAN}(?:, {_SPAN})*)")
BASIS_MODULE = re.compile(r".+ \((?P<module>CP-[0-9A-Z]+)\)")
BASIS_CALCULATION = re.compile(r"calculation \S+")
# Beside a page citation: the page's text was read by OCR (the CP-OS checker asks for it).
BASIS_OCR = "read by OCR"
# CP-8's two extra items, read only in a CP-8 handoff: the comparison pack (exactly the words) and
# an earlier run's handoff (a plain name, no digits or file names, and a registered module code).
# Neither names a page or a handoff of this run, so there is nothing to open.
BASIS_COMPARISON = "Run comparison"
BASIS_TRAJECTORY = re.compile(
    r"Cross-run trajectory \((?P<as_of>\d{4}-\d{2}-\d{2}), (?P<pathway>[a-z][a-z0-9_]*)\)"
    r"(?:, entry (?P<n>[1-9][0-9]*) of (?P<m>[1-9][0-9]*))?"
)
BASIS_EARLIER_RUN = re.compile(r"[A-Za-z][A-Za-z ,'&/-]* \((?P<code>CP-[0-9A-Z]+)\), earlier run")


# Reader display names for absorbed phases and CP-MODEL (matching `web/src/pages/connected/api.ts`
# `MODULE_NAMES`); kept here so `module_display_names.MODULE_NAMES` (the launcher prompt list)
# remains unchanged.
_READER_EXTRA_NAMES: dict[str, str] = {
    "CP-1E": "Adjusted debt",
    "CP-2B": "Event and catalyst risk",
    "CP-2C": "Sponsor and governance",
    "CP-2F": "Environmental, social and governance risks",
    "CP-3A": "Instrument priority and recovery",
    "CP-3B": "Portfolio fit",
    "CP-5A": "Cross-module audit",
    "CP-6A": "Portfolio posture",
    "CP-MODEL": "Cash flow model",
}
MODULE_NAMES: dict[str, str] = {**_BASE_MODULE_NAMES, **_READER_EXTRA_NAMES}


def module_names(pathway: str | None = None) -> dict[str, str]:
    """The reader display names shown for a run of ``pathway`` (not launcher prompt names):
    ``MODULE_NAMES`` with that pathway's variants; for any other pathway (or none) exactly
    ``MODULE_NAMES``."""
    return {**MODULE_NAMES, **PATHWAY_MODULE_NAMES.get(pathway or "", {})}


class Locator(TypedDict):
    kind: Literal["issuer_page", "upstream", "gap"]
    source: str | None
    page: int | None
    page_end: int | None
    module: str | None
    codes: tuple[str, ...]
    label: str | None
    note: str | None


def locator(kind: Literal["issuer_page", "upstream", "gap"], **fields: Any) -> Locator:
    """A Locator with every field present; ``fields`` names only those that are not empty."""
    base: dict[str, Any] = {
        "kind": kind,
        "source": None,
        "page": None,
        "page_end": None,
        "module": None,
        "codes": (),
        "label": None,
        "note": None,
    }
    unknown = set(fields) - set(base)
    if unknown:
        raise TypeError(f"Unknown locator fields: {sorted(unknown)}")
    return cast(Locator, base | fields)


def span_text(page: int | None, page_end: int | None) -> str:
    return f"{page}-{page_end}" if page_end else f"{page}"


def as_gap(loc: Locator) -> Locator:
    """The same citation, unresolved: kept with its key and pages so the reader sees what failed."""
    return locator(
        "gap",
        source=loc["source"],
        page=loc["page"],
        page_end=loc["page_end"],
        label=f"{loc['source']} p.{span_text(loc['page'], loc['page_end'])} · unresolved",
        note=loc["note"],
    )


def split_codes(text: str) -> tuple[str, ...]:
    return tuple(c.strip() for c in re.split(r"[,;]", text) if c.strip())


class Resolved(NamedTuple):
    """The source a written key names: ``source`` is None when the key is ambiguous."""

    source: str | None
    note: str | None
    word: str
    outside: bool = False  # a web source: written with its key, but no inventory lists it


class KeyIndex(NamedTuple):
    pattern: re.Pattern[str]
    exact: dict[str, str | None]  # written key (single spaces) -> inventory key or ambiguity
    prefixes: dict[str, tuple[str, ...]]  # leading words -> the multi-word keys they begin
    alternates: frozenset[str]

    def lookup(self, written: str) -> Resolved | None:
        """What a written key means in this run: an alias in full, or by its leading words."""
        word = " ".join(written.split())
        if word in self.exact:
            target = self.exact[word]
            return Resolved(target, HASH_CONFLICT if target is None else None, word)
        candidates = self.prefixes.get(word, ())
        if not candidates:
            if re.fullmatch(WEB_KEY, word):
                return Resolved(None, f"the web source {word} is not in the inventory", word, True)
            return None
        chosen = [c for c in candidates if c not in self.alternates]
        if len(chosen) != 1:
            left = ", ".join(repr(c) for c in chosen) or "none"
            fits = ", ".join(repr(c) for c in candidates)
            note = f"alias '{word}' fits {fits}; {MODULE_NAMES['CP-0']} roles leave {left}"
            return Resolved(None, note, word)
        key = chosen[0]
        if self.exact[" ".join(key.split())] is None:
            return Resolved(None, HASH_CONFLICT, word)
        skipped = [c for c in candidates if c != key]
        note = f"alias '{word}' → '{key}'"
        if skipped:
            note += f" ({', '.join(skipped)} marked alternate in {MODULE_NAMES['CP-0']})"
        return Resolved(key, note, word)


# A listed file name ("report.pdf") is whole: no file-name character, nor a word and a space, may
# precede it, or the citation names a longer unlisted file ("annual-report.pdf", "Draft report.pdf")
# and must not open the listed one. "Source: report.pdf" still reads; "see report.pdf" stays a gap.
FILE_KEY = re.compile(r"\.[A-Za-z0-9]{1,5}$")
# The key's match opens at the start of the whitespace run before it, so that run is read whole
# (a lookbehind is fixed width): the character before the run may not be a file-name character.
FILE_START = r"(?<![\w.\-/\s])\s*"


@lru_cache(maxsize=32)
def key_index(
    keys: tuple[str, ...],
    alternates: frozenset[str] = frozenset(),
    aliases: tuple[tuple[str, str | None], ...] = (),
) -> KeyIndex:
    """The page-citation pattern for one run: keys are the inventory's, longest first, exact. A key
    that ends in an extension (``FILE_KEY``), whichever inventory section it came from, takes the
    strict start of ``FILE_START`` and registers no word-prefix alias; any other key keeps both.
    Aliases add filename bindings or mark a phrase ambiguous when the target is None."""
    exact: dict[str, str | None] = {}
    prefixes: dict[str, list[str]] = {}
    for key in keys:
        words = key.split()
        if not words:
            continue
        phrase = " ".join(words)
        exact[phrase] = key if exact.get(phrase, key) == key else None
        if FILE_KEY.search(key):
            continue
        for n in range(1, len(words)):
            prefixes.setdefault(" ".join(words[:n]), []).append(key)
    for alias, target in aliases:
        phrase = " ".join(alias.split())
        exact[phrase] = target if exact.get(phrase, target) == target else None
    phrases = sorted({*exact, *prefixes}, key=len, reverse=True)
    strict = {p for p in exact if FILE_KEY.search(p)} - set(prefixes)
    spaced = [
        (FILE_START if p in strict else "") + r"\s+".join(re.escape(w) for w in p.split())
        for p in phrases
    ]
    spaced.append(WEB_KEY)
    keyed = rf"(?:(?<!\w)(?P<key>{'|'.join(spaced)})(?:\s*,\s*|\s+))?"
    pattern = re.compile(keyed + MARKER + NUMBERS)
    return KeyIndex(pattern, exact, {k: tuple(v) for k, v in prefixes.items()}, alternates)


def cited_spans(match: re.Match[str]) -> list[tuple[str, str]]:
    """The (first, last) page texts of a ``MARKER`` + ``NUMBERS`` match, ``last`` empty for one
    page: a singular marker reads its first page or range only, a plural one the list."""
    items = [(match["a"], match["b"] or "")]
    if match["marker"].lower() in ("pages", "pp."):
        items += ITEM.findall(match["more"])
    return items


def _backwards_gap(first: int, last: int) -> Locator:
    """A cited range whose last page is before its first: no page is read from it."""
    return locator(
        "gap",
        label=f"p.{first}-{last} · range runs backwards",
        note="the cited page range runs backwards",
    )


def page_locators(match: re.Match[str], key: Resolved | None) -> list[Locator]:
    """One locator per page or range the citation lists; a plural marker may list several."""
    result = []
    for first_text, last_text in cited_spans(match):
        if max(len(first_text), len(last_text or "")) > MAX_PAGE_DIGITS:
            label = f"p.{first_text[:12]}… · not a page number"
            result.append(locator("gap", label=label, note="the cited number is not a page"))
            continue
        first, last = int(first_text), int(last_text) if last_text else None
        if last == first:
            last = None  # "3–3" is page 3
        if last is not None and last < first:
            result.append(_backwards_gap(first, last))
            continue
        if key is None:
            loc = locator(
                "gap", page=first, page_end=last, label=f"p.{span_text(first, last)} · no key"
            )
        elif key.source is None:
            state = "not in inventory" if key.outside else "ambiguous"
            label = f"{key.word} p.{span_text(first, last)} · {state}"
            source = key.word if key.outside else None
            loc = locator(
                "gap", source=source, page=first, page_end=last, label=label, note=key.note
            )
        else:
            loc = locator(
                "issuer_page", source=key.source, page=first, page_end=last, note=key.note
            )
        result.append(loc)
    return result


def _trajectory_item(item: str) -> bool:
    """A dated trajectory item: a real date and, when numbered, an entry within its total."""
    found = BASIS_TRAJECTORY.fullmatch(item)
    if found is None:
        return False
    try:
        date.fromisoformat(found["as_of"])
    except ValueError:
        return False
    return found["n"] is None or int(found["n"]) <= int(found["m"])


def _cp8_item(item: str) -> bool:
    """CP-8's own Basis items: `Run comparison`, `Cross-run trajectory (<as_of>, <pathway>)` (with
    `, entry n of m` when the pathway repeats on that date), or `<plain module name> (<code>),
    earlier run` with a code the registry knows. All three trace to the comparison pack."""
    from deploy_vii.registry import modules

    if item == BASIS_COMPARISON or _trajectory_item(item):
        return True
    found = BASIS_EARLIER_RUN.fullmatch(item)
    return found is not None and found["code"] in {m.module_id for m in modules()}


def basis_pages(marker: str, text: str) -> list[tuple[str, str | None]] | None:
    """The (first, last) page texts of a Basis page list; None when a number is no page or a
    singular marker lists more than one page."""
    spans = ITEM.findall(text)
    if marker == "page" and len(spans) > 1:
        return None
    if any(max(len(a), len(b)) > MAX_PAGE_DIGITS for a, b in spans):
        return None
    return [(a, b or None) for a, b in spans]


def basis_file_locators(
    file: str, spans: list[tuple[str, str | None]], files: dict[str, str | None]
) -> list[Locator]:
    """One locator per listed page or range of one Basis file."""
    result: list[Locator] = []
    for a, b in spans:
        first, last = int(a), int(b) if b else None
        if last is not None and last < first:
            result.append(_backwards_gap(first, last))
            continue
        span = span_text(first, last)
        if file not in files:
            label = f"{file} p.{span} · not in inventory"
            note = f"the Basis file is not in the {MODULE_NAMES['CP-0']} inventory"
            result.append(locator("gap", page=first, page_end=last, label=label, note=note))
        elif (key := files[file]) is None:
            label = f"{file} p.{span} · ambiguous"
            result.append(
                locator("gap", page=first, page_end=last, label=label, note=HASH_CONFLICT)
            )
        else:
            result.append(locator("issuer_page", source=key, page=first, page_end=last))
    return result


def basis_locators(
    line: str,
    files: dict[str, str | None],
    writer: str | None = None,
    *,
    news_pack_ids: frozenset[str] = frozenset(),
) -> list[Locator]:
    """The locators of one ``Basis: `` line (H3): items split on ``; `` and read by their form.
    ``files`` maps an inventory file name to its key, or None when two keys hold different bytes.
    ``writer`` is the module whose handoff holds the line; only CP-8 may write the two items
    `_cp8_item` reads. Only CP-NEWS may cite `news_pack_ids` resolved by Evidence."""
    result: list[Locator] = []
    for item in (i.strip() for i in line.removeprefix(BASIS).removesuffix(".").split("; ")):
        if BASIS_CALCULATION.fullmatch(item):
            continue  # the library reads calculations from ## Calculations
        if item == BASIS_OCR:
            continue  # marks the page citations of its line; the page itself is cited beside it
        if writer == "CP-8" and _cp8_item(item):
            continue  # the comparison pack or an earlier run's handoff: nothing to quote
        if module := BASIS_MODULE.fullmatch(item):
            result.append(locator("upstream", module=module["module"]))
        elif item in files or (writer == "CP-NEWS" and item in news_pack_ids):
            continue  # no page to quote; Evidence and Trace draw the vendor link from the Basis
        elif (m := BASIS_FILE.fullmatch(item)) and (spans := basis_pages(m["marker"], m["pages"])):
            result.extend(basis_file_locators(m["file"], spans, files))
        else:
            result.append(locator("gap", label="Basis item not recognised", note=item))
    return result


def _after_unknown_key(text: str, end: int) -> bool:
    """A capitalised word and a comma right before ``end``: a source key the inventory does not
    hold. The linear form of ``\\b[A-Z]\\w*\\s*,\\s*$`` searched in ``text[:end]``."""
    j = end
    while j and text[j - 1].isspace():
        j -= 1
    if not j or text[j - 1] != ",":
        return False
    j -= 1
    while j and text[j - 1].isspace():
        j -= 1
    i = j
    while i and (text[i - 1].isalnum() or text[i - 1] == "_"):
        i -= 1
    return i < j and "A" <= text[i] <= "Z"


def scan(
    text: str,
    index: KeyIndex | None = None,
    row_key: Resolved | None = None,
    pages: Pages | None = None,
    module: str | None = None,
) -> list[tuple[int, Locator]]:
    """Every citation in ``text`` with its position; what no pattern matches is not guessed.
    ``row_key`` is the source key the row itself names, for a page with no key of its own.
    With ``pages`` from the run, a last line starting ``Basis: `` is read by its own forms
    and the patterns see only the text before it."""
    found: list[tuple[int, Locator]] = []
    head, _, last_line = text.rpartition("\n")
    last_line = last_line.strip()
    if pages is not None and last_line.startswith(BASIS):
        at = len(head) + 1
        found = [
            (at, loc)
            for loc in basis_locators(
                last_line, pages.files, module, news_pack_ids=pages.news_pack_ids
            )
        ]
        text = head
    for m in BRACKET.finditer(text):
        found.append((m.start(), locator("upstream", module=m[1], codes=split_codes(m[2]))))
    last_key: Resolved | None = None
    previous = 0
    for m in (index or key_index(())).pattern.finditer(text):
        spelled = m.groupdict().get("key")
        written = index.lookup(spelled) if index and spelled else None
        # A strict key's match opens at the whitespace before it: the citation starts at the key.
        begin = m.start() + len(spelled) - len(spelled.lstrip()) if spelled else m.start()
        if SENTENCE_END.search(text, previous, begin):
            last_key = None
        last_key = written or last_key
        previous = m.end()
        # A bare page after an unknown capitalised key ("X, page:3") is a gap, not the last key's.
        stray = written is None and _after_unknown_key(text, begin)
        key = written or (None if stray else last_key or row_key)
        found.extend((begin, loc) for loc in page_locators(m, key))
    if (at := text.find(NOT_SUPPLIED)) >= 0:
        found.append((at, locator("gap", label=NOT_SUPPLIED)))
    if (tail := TRAILING.search(text)) and not BRACKET.search(text[tail.start(1) :]):
        found.append((tail.start(1), locator("upstream", codes=split_codes(tail[1]))))
    return sorted(found, key=lambda pair: pair[0])


def parse_locators(
    text: str, keys: Iterable[str] = (), alternates: Iterable[str] = ()
) -> list[Locator]:
    """Every citation in ``text``, in reading order. ``keys`` are the run's inventory keys and
    ``alternates`` those its CP-0 roles mark alternate; without keys no page names a source."""
    index = key_index(tuple(keys), frozenset(alternates))
    return [loc for _, loc in scan(text, index)]


class InventoryColumns(NamedTuple):
    key: int
    file: int
    sha: int
    role: int | None
    register: bool


def _table_cell(cell: str) -> str:
    return cell.strip().strip("`").strip()


def _first_header(names: list[str], predicate: Callable[[str], object]) -> int | None:
    return next((i for i, name in enumerate(names) if predicate(name)), None)


def _inventory_columns(headers: list[str], *, legacy: bool) -> InventoryColumns | None:
    names = [_table_cell(header).lower() for header in headers]
    sha = _first_header(names, lambda name: "sha256" in name)
    if sha is None or (legacy and len(names) < 3):
        return None
    role = _first_header(names, lambda name: "role" in name)
    if legacy:
        return InventoryColumns(0, 1, sha, role, False)
    file = _first_header(names, re.compile(r"file(?:\s*name)?|exact.*name").fullmatch)
    if file is None:
        file = _first_header(names, {"source", "source name", "source file"}.__contains__)
    if file is None:
        return None
    aliases = {*SOURCE_ID_HEADERS, "alias", "id"}
    key = _first_header(names, aliases.__contains__)
    return InventoryColumns(file if key is None else key, file, sha, role, True)


def _hashed_tables(
    cp0_sections: list[dict[str, Any]],
) -> Iterator[tuple[InventoryColumns, list[list[str]], list[str]]]:
    for section in cp0_sections:
        heading = section["heading"].lower()
        legacy = "inventory" in heading
        if not (legacy or "source register" in heading or "input sources" in heading):
            continue
        for block in section["blocks"]:
            if block["type"] == "table" and (
                columns := _inventory_columns(block["headers"], legacy=legacy)
            ):
                yield columns, [r["cells"] for r in block["rows"]], block["headers"]


def inventory_tables(
    cp0_sections: list[dict[str, Any]],
) -> Iterator[tuple[list[str], list[list[str]], int]]:
    """The headers, rows and sha256 column of each hashed inventory or source register."""
    for columns, rows, headers in _hashed_tables(cp0_sections):
        yield headers, rows, columns.sha


def _inventory_tables(
    cp0_sections: list[dict[str, Any]],
) -> Iterator[tuple[InventoryColumns, list[list[str]]]]:
    for columns, rows, _ in _hashed_tables(cp0_sections):
        yield columns, rows


class Inventory(dict[str, tuple[str, str]]):
    """key -> (file, sha256), with alternate keys and contradictory file and key hashes."""

    alternates: frozenset[str] = frozenset()
    conflicts: frozenset[str] = frozenset()
    conflicting_keys: frozenset[str] = frozenset()


LISTED_SOURCE = re.compile(r"^[-*] (?P<file>\S.*?) (?P<sha>[0-9a-fA-F]{64})\s*$")


def sources_rows(cp0_sections: list[dict[str, Any]]) -> Iterator[tuple[str, str]]:
    """(file, sha256 or "") of every entry of a ``## Sources`` section: a table row (the file is
    the first cell, the hash the column headed sha256 when the table has one) or a list item
    written "- file sha256", the file being what precedes the final 64-hex hash."""
    for section in cp0_sections:
        if section["heading"].strip().lower() != "sources":
            continue
        for block in section["blocks"]:
            if block["type"] == "text":
                # The parser keeps consecutive "* " lines in one block: each line is an entry.
                for text_line in block["text"].split("\n"):
                    if listed := LISTED_SOURCE.match(text_line.strip()):
                        yield _table_cell(listed["file"]), listed["sha"]
                continue
            if block["type"] != "table":
                continue
            sha = _first_header(block["headers"], lambda h: _table_cell(h).lower() == "sha256")
            for row in block["rows"]:
                cells = row["cells"]
                if cells and (file := _table_cell(cells[0])):
                    digest = _table_cell(cells[sha]) if sha is not None and sha < len(cells) else ""
                    yield file, digest


def inventory(
    cp0_sections: list[dict[str, Any]], available: Collection[str] | None = None
) -> Inventory:
    """key -> (file, sha256). An inventory table gives its key in column 0 and its file name in
    column 1; ``alternates`` are the keys whose role marks them alternate. A ``## Sources`` row
    adds its file as its own key (no hash when the table has no sha256 column) unless an
    inventory key already names the file; with ``available`` (the run's source-text files) a row
    naming any other file, such as the run settings, is left out rather than guessed.
    A Sources filename that conflicts with an inventory key is ambiguous. A hashed source
    register supplies its own column names and also indexes the filename."""
    result = Inventory()
    result.alternates = inventory_alternates(cp0_sections)
    filenames: dict[str, tuple[str, str]] = {}
    conflicts: set[str] = set()
    conflicting_keys: set[str] = set()
    for columns, rows in _inventory_tables(cp0_sections):
        last = max(columns.file, columns.key, columns.sha)
        for cells in rows:
            if len(cells) <= last or not (file := _table_cell(cells[columns.file])):
                continue
            key = _table_cell(cells[columns.key]) or file
            sha = _table_cell(cells[columns.sha])
            previous = result.get(key)
            if previous is not None and (
                key in conflicting_keys
                or previous[0] != file
                or normal_hash(previous[1]) != normal_hash(sha)
            ):
                conflicts.update((previous[0], file))
                conflicting_keys.add(key)
            result[key] = entry = (file, sha)
            if columns.register:
                registered = filenames.setdefault(file, entry)
                if normal_hash(registered[1]) != normal_hash(sha):
                    conflicts.add(file)
    for file, entry in filenames.items():
        if file not in conflicts:
            result.setdefault(file, entry)
    named = {file for file, _ in result.values()}
    for file, sha in sources_rows(cp0_sections):
        if file in named or (available is not None and file not in available):
            continue
        previous = result.setdefault(file, (file, sha))
        if previous[0] != file or normal_hash(previous[1]) != normal_hash(sha):
            conflicts.add(file)
            conflicting_keys.add(file)
    result.conflicts = frozenset(conflicts)
    result.conflicting_keys = frozenset(conflicting_keys)
    return result


def inventory_alternates(cp0_sections: list[dict[str, Any]]) -> frozenset[str]:
    """The keys whose "Role" cell (the column headed with "role") marks them alternate; runs
    whose inventory has no such column have none."""
    result: set[str] = set()
    for columns, rows in _inventory_tables(cp0_sections):
        role = columns.role
        if role is None:
            continue
        for cells in rows:
            if len(cells) <= max(role, columns.key, columns.file):
                continue
            if (file := _table_cell(cells[columns.file])) and ALTERNATE.search(cells[role]):
                result.add(_table_cell(cells[columns.key]) or file)
    return frozenset(result)


def read_pages(raw: bytes) -> tuple[dict[int, str], str | None]:
    """The page texts of one source-text file, or the reason it could not be read."""
    pages: dict[int, str] = {}
    try:
        for line in raw.decode("utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                pages[int(record["page"])] = str(record["text"])
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as error:
        return {}, f"source text unreadable: {type(error).__name__}: {error}"
    return pages, None


def numeric_cell(cells: list[str], headers: list[str]) -> str | None:
    """The first purely numeric cell outside a period, year or date column: the number is the
    claim for every page the row cites."""
    for i, cell in enumerate(cells):
        label = headers[i] if i < len(headers) else ""
        if NUMBER.fullmatch(cell.strip()) and not PERIOD_HEADER.search(label):
            return cell.strip()
    return None


def bound_quotes(cell: str, found: list[tuple[int, Locator]]) -> dict[int, str]:
    """Each “…” quote, bound to the nearest page locator before it (the first quote wins)."""
    bound: dict[int, str] = {}
    for m in QUOTE.finditer(cell):
        before = [pos for pos, loc in found if pos < m.start() and loc["page"] is not None]
        if before:
            bound.setdefault(max(before), m[1])
    return bound


def number_pattern(quote: str) -> str:
    """A number as the page may print it: thousands commas only between 3-digit groups; a
    negative also as its bracketed accounting form; a positive never as either."""
    text = quote.strip().replace(",", "").replace("−", "-")
    negative = text.startswith("-")
    whole, _, fraction = text.lstrip("-").partition(".")
    body = ""
    for i, digit in enumerate(whole):
        body += digit + (",?" if i < len(whole) - 1 and (len(whole) - i - 1) % 3 == 0 else "")
    if fraction:
        body += r"\." + fraction
    if negative:
        return rf"(?:[-−]{body}|\({body}\))"
    # A positive may follow a hyphen only as the end of a range ("2023-2024"): a digit before it.
    return rf"(?:(?<![-−(])|(?<=\d-)|(?<=\d−)){body}"


def quote_span(quote: str, text: str) -> tuple[int, int] | None:
    """Where ``quote`` occurs in ``text``; a number matches as ``number_pattern`` says."""
    if NUMBER.fullmatch(quote.strip()):
        found = re.search(
            rf"(?<!\d)(?<!\d,)(?<!\d\.){number_pattern(quote)}(?!\d)(?!\.\d)(?!,\d{{3}}(?!\d))",
            text,
        )
    else:
        # A run of whitespace in the quote is any run of whitespace on the page (line breaks).
        found = re.search(r"\s+".join(map(re.escape, re.split(r"\s+", quote))), text)
    return found.span() if found else None


def excerpt_start(span: tuple[int, int] | None) -> int:
    return 0 if span is None else max(0, span[0] - (EXCERPT - (span[1] - span[0])) // 2)


def excerpt_around(text: str, span: tuple[int, int] | None) -> str:
    start = excerpt_start(span)
    return text[start : start + EXCERPT]


def match_in_excerpt(text: str, span: tuple[int, int] | None) -> tuple[str | None, int | None]:
    """The page text the quote matched, as printed, and where it sits in ``excerpt_around``."""
    if span is None:
        return None, None
    start = excerpt_start(span)
    first, last = max(span[0], start), min(span[1], start + EXCERPT, len(text))
    return (text[first:last], first - start) if first < last else (None, None)


def avatar(key: str) -> str:
    """What the 18px chip avatar prints: the key, or the initials of a multi-word key."""
    words = key.split()
    return "".join(w[0].upper() for w in words) if len(words) > 1 else key


def chip(loc: Locator, line: int, **fields: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "kind": loc["kind"],
        "source": loc["source"],
        "file": None,
        "sha256": None,
        "hash_matches_inventory": None,
        "page": loc["page"],
        "page_end": loc["page_end"],
        "quote": None,
        "quote_found": None,
        "excerpt": None,
        "module": loc["module"],
        "codes": list(loc["codes"]),
        "line": line,
        "label": loc["label"],
        "reason": None,
        "avatar": None,
        "match": None,
        "match_at": None,
    }
    base.update(fields)
    return base


def source_bytes(path: Path) -> tuple[bytes | None, str | None, str | None]:
    """(bytes, their sha256, None) of a source-text file, or (None, None, why it was not read)."""
    # Imported here: library_index imports this module at load.
    from deploy_workflow import library_index
    from deploy_workflow.credit_os.source import UnreadableFile, describe, regular_chunks
    from deploy_workflow.credit_os.store import linked

    try:
        if linked(path.parent):  # A linked folder resolves every name outside the run.
            raise UnreadableFile("a link")
        raw = b"".join(regular_chunks(path, follow=False, limit=library_index.MAX_FILE_BYTES))
    except FileNotFoundError:
        return None, None, "source text file not found"
    except UnreadableFile as error:
        return None, None, f"source text unreadable: {error}"
    except OSError as error:
        # The reason is published: the kind only. The path and the system's words go to the log.
        _LOG.warning("source text %s unreadable: %s", path, error)
        return None, None, f"source text unreadable: {describe(error)}"
    return raw, hashlib.sha256(raw).hexdigest(), None


def normal_hash(listed: str) -> str:
    """A listed sha256 as comparable hex: no padding, backticks or ``sha256:``; lower case."""
    text = listed.strip().strip("`").strip()
    if text[:7].lower() == "sha256:":
        text = text[7:]
    return text.strip().lower()


SourceBytes = tuple[bytes | None, str | None, str | None]


def _source_path_parts(name: str) -> list[str]:
    parts = name.split("/")
    if any(char in name for char in "\\:\x00") or any(
        not part or part.startswith(".") for part in parts
    ):
        return []
    return parts


def _source_text_bytes(folder: Path, name: str) -> SourceBytes:
    from deploy_workflow.credit_os.source import describe
    from deploy_workflow.library_index import Refused, read_inside

    if not _source_path_parts(name):
        return None, None, "source text unreadable: invalid path"
    try:
        raw = read_inside(folder.parent, f"{folder.name}/{name}")
    except (OSError, Refused) as error:
        if isinstance(error, FileNotFoundError) or isinstance(error.__cause__, FileNotFoundError):
            return None, None, "source text file not found"
        if str(error).endswith((" is a link", " is inside a linked folder")):
            return None, None, "source text unreadable: a link"
        _LOG.debug("source text %s unreadable: %s", folder / name, error)
        cause = error.__cause__ if isinstance(error.__cause__, OSError) else error
        reason = "source text unreadable"
        if isinstance(cause, OSError):
            reason = f"{reason}: {describe(cause)}"
        return None, None, reason
    return raw, hashlib.sha256(raw).hexdigest(), None


def _pdf_text_pin(workflow: object, name: str) -> tuple[str, str] | None:
    if not isinstance(workflow, dict):
        return None
    try:
        raw_sha = workflow["sources"][name]["sha256"]
        pin = workflow["source_text_pins"][name]
        text_sha = pin["sha256"]
    except (KeyError, TypeError):
        return None
    if (
        pin == {"path": f"source-text/{name}", "sha256": text_sha}
        and isinstance(raw_sha, str)
        and isinstance(text_sha, str)
        and re.fullmatch(r"[0-9a-f]{64}", raw_sha)
        and re.fullmatch(r"[0-9a-f]{64}", text_sha)
    ):
        return raw_sha, text_sha
    return None


def _workflow_bytes(run_dir: Path) -> SourceBytes:
    from deploy_workflow.library_index import _COMPLETED, Refused, read_inside, report_completion

    try:
        raw = read_inside(run_dir, "workflow.json")
    except (OSError, Refused) as error:
        _LOG.debug("workflow in %s unreadable: %s", run_dir, error)
        return None, None, "workflow unreadable"
    digest = hashlib.sha256(raw).hexdigest()
    # An unfinished run has no completion seal. A publication must agree with its seal.
    try:
        has_completion = any(_COMPLETED.match(entry) for entry in os.listdir(run_dir))
        completion = report_completion(run_dir) if has_completion else {}
    except (OSError, ValueError, RecursionError) as error:
        _LOG.debug("workflow completion in %s unreadable: %s", run_dir, error)
        return None, digest, "workflow completion unreadable"
    if completion and completion.get("workflow_sha256") != digest:
        return None, digest, "workflow completion hash mismatch"
    return raw, digest, None


def _workflow_record(raw: bytes | None) -> object:
    try:
        return json.loads(raw) if raw is not None else None
    except (ValueError, RecursionError):
        return None


class Pages:
    """Source-text files of one run, read once each, with the run's inventory."""

    def __init__(
        self,
        run_dir: Path,
        inv: dict[str, tuple[str, str]],
        news_pack_ids: frozenset[str] = frozenset(),
        *,
        workflow: SourceBytes | None = None,
    ) -> None:
        self.inv = inv
        self.news_pack_ids = news_pack_ids
        conflicts: frozenset[str] = getattr(inv, "conflicts", frozenset())
        conflicting_keys: frozenset[str] = getattr(inv, "conflicting_keys", frozenset())
        self.files: dict[str, str | None] = {file: None for file in sorted(conflicts)}
        for key, (file, sha) in inv.items():
            kept = self.files.setdefault(file, key)
            if kept is not None and normal_hash(inv[kept][1]) != normal_hash(sha):
                self.files[file] = None
        file_keys = tuple(
            (file, key)
            for file, key in self.files.items()
            if (key is None or file not in inv or inv[file][0] != file)
            and (file in inv or FILE_KEY.search(file))
        )
        blocked_keys = tuple((key, None) for key in sorted(conflicting_keys))
        self.index = key_index(
            tuple(inv), getattr(inv, "alternates", frozenset()), file_keys + blocked_keys
        )
        self.folder = run_dir / "source-text"
        raw, _, _ = _workflow_bytes(run_dir) if workflow is None else workflow
        record = _workflow_record(raw)
        self.pins = {file: pin for file in self.files if (pin := _pdf_text_pin(record, file))}
        self.cache: dict[str, tuple[dict[int, str], str | None, str | None]] = {}

    def get(self, name: str) -> tuple[dict[int, str], str | None, str | None]:
        """(pages, actual sha256 or None when nothing was read, problem or None)."""
        if name not in self.cache:
            self.cache[name] = self.read(name)
        return self.cache[name]

    def read(self, name: str) -> tuple[dict[int, str], str | None, str | None]:
        raw, digest, problem = _source_text_bytes(self.folder, name)
        if raw is None:
            return {}, None, problem
        pages, problem = read_pages(raw)
        return pages, digest, problem


def is_file_name(name: str) -> bool:
    """An inventory name is a bare file name: it cannot leave source-text/ (no separator, no drive
    prefix such as C:x, which replaces the folder on Windows)."""
    return "/" not in name and bool(_source_path_parts(name))


def _verify_source_hash(
    file: str, expected: str, actual: str | None, pin: tuple[str, str] | None
) -> tuple[bool | None, str | None]:
    mismatch = "source text extract does not match its pinned sha256"
    if actual is None:
        return None, None
    if pin is not None and actual != pin[1]:
        return False, mismatch
    if not expected:
        return None, None
    matches = actual == expected if pin is None else pin == (expected, actual)
    if not matches and (pin is not None or file.lower().endswith(".pdf")):
        reason = (
            mismatch
            if pin is not None
            else "source text extract could not be verified against the run manifest"
        )
        return False, reason
    return matches, None


def issuer_chip(loc: Locator, line: int, quote: str | None, pages: Pages) -> dict[str, Any]:
    inv = pages.inv
    entry = inv.get(loc["source"] or "")
    if not inv:
        return chip(as_gap(loc), line, reason="no inventory")
    if entry is None:
        return chip(as_gap(loc), line, reason="key not in inventory")
    file, listed = entry
    expected = normal_hash(listed)
    if not _source_path_parts(file):
        return chip(as_gap(loc), line, reason="source name not a file name")
    texts, actual, problem = pages.get(file)
    hash_matches, verify_problem = _verify_source_hash(file, expected, actual, pages.pins.get(file))
    if verify_problem is not None:
        texts = {}
        problem = "; ".join(reason for reason in (verify_problem, problem) if reason)
    fields: dict[str, Any] = {
        "file": file,
        "sha256": listed or None,
        "hash_matches_inventory": hash_matches,
        "quote": quote,
        "reason": problem,
        "avatar": avatar(loc["source"] or ""),
    }
    first = loc["page"] or 0
    last = loc["page_end"] or first
    # From the pages the source has: the cited range is model output and can be any size.
    here = sorted((n, text) for n, text in texts.items() if first <= n <= last)
    if problem is None and not here:
        fields["reason"] = "page not in source text"
    fields["reason"] = "; ".join(r for r in (fields["reason"], loc["note"]) if r) or None
    span, shown = None, here[0] if here else None
    for number, text in here:
        if quote and (span := quote_span(quote, text)):
            shown = (number, text)
            break
    fields["quote_found"] = (span is not None) if quote and here else None
    if shown:
        fields["excerpt"] = excerpt_around(shown[1], span)
        fields["match"], fields["match_at"] = match_in_excerpt(shown[1], span)
    return chip(loc, line, **fields)


GAP_REASONS = {
    NOT_SUPPLIED: "the cell says Not supplied",
}


def other_chip(loc: Locator, line: int, module: str, has_inventory: bool) -> dict[str, Any]:
    """A chip that needs no source text: upstream codes, or a gap the patterns left open."""
    if loc["kind"] == "upstream":
        # Register codes with no module named belong to the citing module itself.
        return chip(loc, line, module=loc["module"] or module)
    unkeyed = "page cited without a source key" if has_inventory else "no inventory"
    reason = loc["note"] or GAP_REASONS.get(loc["label"] or "", unkeyed)
    return chip(loc, line, reason=reason)


class Row(NamedTuple):
    line: int
    cells: list[str]
    headers: list[str]  # empty for a paragraph
    claim: bool


def row_source(row: Row, pages: Pages) -> Resolved | None:
    """The source key a table row names: its source-id column when it has one that names a source
    of the run, else its first cell. A paragraph names none."""
    if not row.headers or not row.cells:
        return None
    for index, header in enumerate(row.headers):
        named = _table_cell(header).lower() in SOURCE_ID_HEADERS and index < len(row.cells)
        if named and (found := pages.index.lookup(_table_cell(row.cells[index]))):
            return found
    return pages.index.lookup(_table_cell(row.cells[0]))


def upstream_chips(row: Row) -> list[dict[str, Any]]:
    """What a claim row cites when it names only upstream modules ("Financial foundation (CP-1)"):
    one chip per module, labelled by the module's name as the row writes it."""
    result = []
    for cell in row.cells:
        for item in UPSTREAM_ITEM.finditer(cell):
            name = MODULE_NAMES.get(item["code"], item["name"].strip())
            loc = locator("upstream", module=item["code"], label=f"{name} output")
            reason = f"the row cites the output of {name}, not a page"
            result.append(chip(loc, row.line, module=item["code"], reason=reason))
    return result


def drop_not_supplied(chips_: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A “Not supplied” chip is no source beside a real citation and goes; a row citing only
    “Not supplied” keeps one of them, because that is what the row says."""
    if all(c["label"] != NOT_SUPPLIED for c in chips_):
        return chips_
    real = [c for c in chips_ if c["label"] != NOT_SUPPLIED]
    return real or chips_[:1]


def chips_for_cells(row: Row, module: str, pages: Pages) -> list[dict[str, Any]]:
    """Chips of one row or paragraph. A “…” quote is tested only against the page it follows;
    a numeric cell is tested against every page of the row. A bare page takes the source key the
    row's source-id column (else its first cell) names. A “Not supplied” cell is no source when
    the row cites something else. A claim row that cites nothing gets the upstream modules it
    names, else one ``no page`` gap."""
    number = numeric_cell(row.cells, row.headers)
    named = row_source(row, pages)
    result = []
    for index, cell in enumerate(row.cells):
        found = scan(cell, pages.index, named if index else None, pages, module)
        quotes = bound_quotes(cell, found)
        for pos, loc in found:
            if loc["kind"] == "issuer_page":
                result.append(issuer_chip(loc, row.line, quotes.get(pos) or number, pages))
            else:
                result.append(other_chip(loc, row.line, module, bool(pages.inv)))
    result = drop_not_supplied(result)
    if row.claim and not result:
        result = upstream_chips(row)
    if row.claim and not result:
        result.append(
            chip(
                locator("gap", label=NO_PAGE), row.line, reason="the row cites no page or register"
            )
        )
    return result


def is_claim_table(findings: bool, heading: str, headers: list[str]) -> bool:
    """A claim table: under ## Findings, chart data, or headed Finding or Bottom line."""
    first = headers[0].strip().lower() if headers else ""
    return findings or heading.startswith("Chart data") or first in CLAIM_HEADERS


def chips_for_output(
    run_dir: Path,
    output_id: str,
    module: str,
    sections: list[dict[str, Any]],
    inv: dict[str, tuple[str, str]],
) -> dict[str, list[dict[str, Any]]]:
    """Chips of one handoff, keyed ``<output id>:<line>`` for each row or paragraph with any."""
    return chips_with(Pages(run_dir, inv), output_id, module, sections)


def chips_with(
    pages: Pages, output_id: str, module: str, sections: list[dict[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    """``chips_for_output`` reading the run's source text through ``pages``."""
    result: dict[str, list[dict[str, Any]]] = {}
    findings = False
    for section in sections:
        if section["level"] == 2:
            findings = section["heading"].strip().lower().startswith("findings")
        for block in section["blocks"]:
            if block["type"] == "tableError":
                continue
            if block["type"] == "table":
                head = block["headers"]
                claim = is_claim_table(findings, section["heading"], head)
                rows = [Row(r["line"], r["cells"], head, claim) for r in block["rows"]]
            elif block["type"] in ("text", "paragraph"):
                rows = [Row(block["line"], [block["text"]], [], False)]
            else:
                continue
            for row in rows:
                if found := chips_for_cells(row, module, pages):
                    result[f"{output_id}:{row.line}"] = found
    return result


SourceState = tuple[str | None, str | None]  # (sha256, None) as read, or (None, why not read)


class RunChips:
    """The chips of one run's outputs, kept between publications by what they were made from.

    Chips are a function of the output's id and module, its sections (the handoff's sha256 and
    which of its sections), the run's inventory, the resolved CP-NEWS vendor IDs and the source-text
    files the citations opened. The files are only known once the chips are made, so they are kept
    beside the chips with the sha256 of the bytes read (or why none were). Everything else
    forms the key, including the state of the workflow pins and their completion seal.
    Kept chips are used only when those files have the same state in this build."""

    def __init__(
        self,
        run_dir: Path,
        inv: dict[str, tuple[str, str]],
        news_pack_ids: frozenset[str],
    ) -> None:
        self.run_dir = run_dir
        self.inv = inv
        self.news_pack_ids = news_pack_ids
        alternates: frozenset[str] = getattr(inv, "alternates", frozenset())
        conflicts: frozenset[str] = getattr(inv, "conflicts", frozenset())
        conflicting_keys: frozenset[str] = getattr(inv, "conflicting_keys", frozenset())
        self.inventory = (tuple(inv.items()), alternates, conflicts, conflicting_keys)
        self.states: dict[str, SourceState] = {}
        self.workflow = _workflow_bytes(run_dir)

    def state(self, name: str) -> SourceState:
        """The state of one source-text file, read once per build."""
        if name not in self.states:
            _, digest, problem = _source_text_bytes(self.run_dir / "source-text", name)
            self.states[name] = (digest, problem)
        return self.states[name]

    def of(
        self, output_id: str, module: str, sections: list[dict[str, Any]], which: tuple[str, str]
    ) -> dict[str, list[dict[str, Any]]]:
        """Chips of ``sections``, which are the ``which`` (part, handoff sha256) of the output."""
        news_pack_ids = self.news_pack_ids if module == "CP-NEWS" else frozenset()

        def make() -> tuple[dict[str, list[dict[str, Any]]], dict[str, SourceState]]:
            pages = Pages(self.run_dir, self.inv, news_pack_ids, workflow=self.workflow)
            found = chips_with(pages, output_id, module, sections)
            # A file that was read and could not be parsed has a sha256: its bytes say why.
            opened = {
                name: (digest, None if digest else problem)
                for name, (_, digest, problem) in pages.cache.items()
            }
            return found, opened

        def current(kept: tuple[dict[str, list[dict[str, Any]]], dict[str, SourceState]]) -> bool:
            return all(self.state(name) == state for name, state in kept[1].items())

        return derived(
            ("chips", output_id, module, which, self.inventory, news_pack_ids, self.workflow[1:]),
            make,
            current,
        )[0]


def _available_source_text(folder: Path) -> set[str]:
    if any(path.is_symlink() or path.is_junction() for path in (folder.parent, folder)):
        return set()
    available = set()
    for parent, directories, files in folder.walk():
        directories[:] = [
            name
            for name in directories
            if _source_path_parts(name) and not (parent / name).is_junction()
        ]
        for name in files:
            path = parent / name
            relative = path.relative_to(folder).as_posix()
            if _source_path_parts(relative) and not path.is_symlink() and path.is_file():
                available.add(relative)
    return available


def chips(workspace: Path, store: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Chips for every output of the store, keyed like the page's evidence keys. The store is
    `workspace_store`'s: `handoffs` holds each output's sections by the sha256 of its bytes."""
    outputs: dict[str, Any] = store["outputs"]
    parsed: dict[str, Any] = store["handoffs"]
    by_run: dict[str, dict[str, tuple[str, str]]] = {}
    for output_id in sorted(outputs):
        record = outputs[output_id]
        folder = output_id.split("/", 1)[0]
        if record["module"] == "CP-0" and not by_run.get(folder):
            texts = workspace / "runs" / folder / "source-text"
            available = _available_source_text(texts)
            by_run[folder] = inventory(parsed.get(record["sha256"]) or [], available)
    result: dict[str, list[dict[str, Any]]] = {}
    runs: dict[str, RunChips] = {}
    published_runs: dict[str, Any] = store.get("runs", {})
    for output_id, record in outputs.items():
        folder = output_id.split("/", 1)[0]
        if folder not in runs:
            pack = published_runs.get(folder, {}).get("evidence", {}).get("newsPack") or {}
            runs[folder] = RunChips(
                workspace / "runs" / folder,
                by_run.get(folder, {}),
                frozenset(pack.get("links", {})),
            )
        sections = parsed.get(record["sha256"]) or []
        module, digest = record["module"], record["sha256"]
        result |= runs[folder].of(output_id, module, sections, ("handoff", digest))
        confidence_section = record.get("confidenceTrace", {}).get("section")
        if confidence_section and not any(
            section["heading"] == confidence_section["heading"] for section in sections
        ):
            result |= runs[folder].of(
                output_id, module, [confidence_section], ("confidence", digest)
            )
    return result
