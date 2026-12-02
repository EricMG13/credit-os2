"""Sector assignment for RV book rows (ruling G-20).

L1 is the BICS Sector and L2 the BICS Industry Group. A row takes them from its two Bloomberg
columns when both are supplied, else from the admin's tab mapping, else it is Unclassified. L3 is
the row's Sub-Sector and Sub-Group is kept; both stay as written, and None means not supplied.
A Bloomberg pair outside the owner's BICS list is used as written and listed for the admin.
Names are compared folded (case and spacing); the value kept is the one written.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from deploy_vii.inputs.portfolio_export import folded

from .rv_book import BICS_HEADERS, RvRow

BICS: Mapping[str, tuple[str, ...]] = {
    "Communications": ("Media", "Telecommunications"),
    "Consumer Discretionary": (
        "Consumer Discretionary Products",
        "Consumer Discretionary Services",
        "Retail & Wholesale - Discretionary",
    ),
    "Consumer Staples": ("Consumer Staple Products", "Retail & Wholesale - Staples"),
    "Energy": ("Oil & Gas", "Renewable Energy"),
    "Financials": ("Banking", "Financial Services", "Insurance"),
    "Health Care": ("Health Care", "Pharmaceuticals & Biotechnology"),
    "Industrials": ("Industrial Products", "Industrial Services", "Transportation & Logistics"),
    "Materials": ("Materials",),
    "Real Estate": ("Real Estate",),
    "Technology": ("Software & Tech Services", "Tech Hardware & Semiconductors"),
    "Utilities": ("Utilities",),
}
UNCLASSIFIED = "Unclassified"
OUTSIDE_LIST = "outside the BICS list"
ONE_BLANK = "one BICS column blank"

# RV book tab title -> (L1, L2). Ships empty: the admin's table fills it (O-1).
TabMapping = Mapping[str, tuple[str, str]]


@dataclass(frozen=True)
class Sector:
    l1: str  # UNCLASSIFIED when neither source gives one
    l2: str | None  # None when unclassified
    l3: str | None  # Sub-Sector as read (None when not supplied)
    sub_group: str | None  # Sub-Group as read (None when not supplied)
    source: Literal["bics", "tab mapping", "none"]


@dataclass(frozen=True)
class SectorNote:
    """One line of the admin's list."""

    tab: str
    line: int
    l1: str | None
    l2: str | None
    reason: str  # OUTSIDE_LIST | ONE_BLANK


def _in_list(l1: str, l2: str) -> bool:
    wanted = folded(l2)
    return any(
        folded(known) == folded(l1) and any(folded(group) == wanted for group in groups)
        for known, groups in BICS.items()
    )


def check_tab_mapping(mapping: TabMapping) -> None:
    """Raise ValueError naming the first pair that is not in the BICS list."""
    for tab, (l1, l2) in mapping.items():
        if not _in_list(l1, l2):
            raise ValueError(f"tab {tab!r}: {l1!r} / {l2!r} is not in the BICS list")


def _text(row: RvRow, header: str) -> str | None:
    """The cell's text as written; None when the column is absent or the cell not supplied."""
    cell = row.values.get(header)
    if cell is None or not isinstance(cell.value, str) or not cell.value:
        return None
    return cell.value


def _bdp(row: RvRow) -> tuple[str | None, str | None]:
    l1_header, l2_header = BICS_HEADERS
    return _text(row, l1_header), _text(row, l2_header)


def _mapped(tab: str, mapping: TabMapping) -> tuple[str, str] | None:
    wanted = folded(tab)
    for name, pair in mapping.items():
        if folded(name) == wanted:
            return pair
    return None


def sector_of(row: RvRow, mapping: TabMapping) -> Sector:
    l3 = _text(row, "Sub-Sector")
    sub_group = _text(row, "Sub-Group")
    l1, l2 = _bdp(row)
    if l1 is not None and l2 is not None:
        return Sector(l1, l2, l3, sub_group, "bics")
    pair = _mapped(row.tab, mapping)
    if pair is not None:
        return Sector(pair[0], pair[1], l3, sub_group, "tab mapping")
    return Sector(UNCLASSIFIED, None, l3, sub_group, "none")


def _note(row: RvRow) -> SectorNote | None:
    l1, l2 = _bdp(row)
    if l1 is None and l2 is None:
        return None
    if l1 is None or l2 is None:
        return SectorNote(row.tab, row.line, l1, l2, ONE_BLANK)
    if _in_list(l1, l2):
        return None
    return SectorNote(row.tab, row.line, l1, l2, OUTSIDE_LIST)


def admin_notes(rows: Sequence[RvRow]) -> tuple[SectorNote, ...]:
    """The admin's list, in row order: a pair outside the BICS list, or one BICS column blank."""
    return tuple(note for note in map(_note, rows) if note is not None)
