"""Market identifiers in drawn names (owner, D216): a Bloomberg code closing a security or
instrument name leaves the deliverables. The pages draw the same rule
(`web/src/pages/connected/drawnNames.ts`).

Only the drawing changes. Keys, joins, calculations, identifier cells, retained handoffs, Sources
and trace text keep the written name.

Drawn forms are decided once over a source (a handoff), as the pages decide them: each name and
code has one form, however it is spelled (`X / BL1`, `X / BL1 Corp`, `X, BL1`), numbered in the
order first written (`· 2`, `· 3`) past any text the source writes and any form another pair has.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence

from deploy_workflow.credit_os.source import source_table_cells, table_row

# What the pages' patterns mean by `.` and `\S` (JavaScript's, which differ from Python's): any
# character but a line break, and any character but white space, a byte order mark included.
_ANY = r"[^\n\r\u2028\u2029]"
_NOT_SPACE = r"[^\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]"
# A code after "/" or "," (`StandardAero B1 / BL4793859`, `... / I38940US Index`,
# `Tranche J, BL466719 Corp`), or after "sheet" (`provisional sheet BL466719 Corp`); closing bold
# marks are kept.
_CLOSING = (
    re.compile(
        rf"({_ANY}*?{_NOT_SPACE})(?: / |, )(BL[0-9]+(?: Corp)?|I[0-9]+US(?: Index)?)(\*\*)?"
    ),
    re.compile(rf"({_ANY}*\bsheet) (BL[0-9]+ Corp)(\*\*)?", re.ASCII),
)
# A code standing in a name: what is left of such a name is no name without it.
_HOLDS_CODE = re.compile(r"\b(?:BL[0-9]{4,}|I[0-9]{4,}US)\b", re.ASCII)
# A forecast facility rate row label: the facility's name, then its rate caption.
_RATE_LABEL = re.compile(r"(.*?)( (?:reference|interest) rate)", re.DOTALL)


def _closing(text: str) -> tuple[str, str, str] | None:
    """(the name without its closing code, the code, closing bold marks), or None for any other
    text. A name that is only a code, opens with one or lists them stays as written."""
    for pattern in _CLOSING:
        found = pattern.fullmatch(text)
        if found and not _HOLDS_CODE.search(found[1]):
            code = found[2].removesuffix(" Corp").removesuffix(" Index")
            return found[1], code, found[3] or ""
    return None


def _bare(text: str) -> str:
    return text.replace("**", "")


def _key(found: tuple[str, str, str]) -> tuple[str, str]:
    """(the name without bold marks, the code) of what `_closing` found."""
    return _bare(found[0]), found[1]


def _places(texts: Iterable[str]) -> dict[tuple[str, str], str]:
    """Each (name, code) `texts` writes -> what its drawn name takes after it ("" or ` · 2`)."""
    read = [(text, _closing(text)) for text in texts]  # tested as written, bold marks and all
    taken = {_bare(text) for text, found in read if found is None}
    places: dict[tuple[str, str], str] = {}
    for _, found in read:
        if found is None or (key := _key(found)) in places:
            continue
        name, place = key[0], 1
        drawn = name
        while drawn in taken:
            place += 1
            drawn = f"{name} · {place}"
        taken.add(drawn)
        places[key] = drawn[len(name) :]
    return places


def table_texts(lines: Sequence[str]) -> tuple[str, ...]:
    """Every cell of every pipe-table row of a handoff's lines, in the order written."""
    return tuple(
        cell.replace(r"\|", "|")
        for line in lines
        if (row := table_row(line)) is not None
        for cell in source_table_cells(row)
    )


class Names:
    """The drawn names of some sources: each source's texts in the order it writes them. A name is
    numbered by the source asked for, else by the first source that writes it."""

    def __init__(self, sources: Mapping[str, Sequence[str]]) -> None:
        self._places = {source: _places(texts) for source, texts in sources.items()}

    def draw(self, text: str, source: str | None = None, written: str | None = None) -> str:
        """`text` as drawn; any text with no closing code is returned as it is. `written` is the
        handoff's own text when `text` already differs from it."""
        found = _closing(text)
        if found is None:
            return text
        own = _closing(written or text)
        key = _key(own) if own else None
        ordered = (self._places.get(source or "", {}), *self._places.values())
        place = next((places[key] for places in ordered if key in places), "")
        return f"{found[0]}{place}{found[2]}"

    def label(
        self,
        label: str,
        source: str | None = None,
        written: str | None = None,
        *,
        suffix: str = "",
    ) -> str:
        """A row label as drawn: the name in it drawn in `source`, any synthesized `suffix`
        (or a facility rate caption) kept. Arbitrary parentheticals in the name itself stay."""
        if suffix and label.endswith(suffix):
            base = label[: -len(suffix)]
            return self.draw(base, source, written) + suffix
        found = _RATE_LABEL.fullmatch(label)
        if found is not None:
            return self.draw(found[1], source, written) + found[2]
        return self.draw(label, source, written)
