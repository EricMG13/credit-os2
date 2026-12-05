"""Coverage sector classification with independently retained BICS and desk fields."""

from __future__ import annotations

from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Literal

from .bics_sectors import TabMapping, _text, sector_of
from .rv_book import BICS_HEADERS, RvRow, is_error

TaxonomyName = Literal["bloomberg_industry", "bics", "admin_mapping", "analyst_override", "none"]
MatchState = Literal["unique", "ambiguous", "stale", "unmatched", "overridden"]
_EMPTY_MAPPING: TabMapping = MappingProxyType({})
_FALLBACK_NAMES: dict[str, tuple[TaxonomyName, str | None]] = {
    "bics": ("bics", BICS_HEADERS[0]),
    "tab mapping": ("admin_mapping", "tab_mapping"),
    "none": ("none", None),
}


@dataclass(frozen=True)
class TaxonomyClassification:
    taxonomy: TaxonomyName
    l1: str
    l2: str | None
    l3: str | None
    sub_group: str | None
    desk_group: str | None
    bics_l1: str | None
    bics_l2: str | None
    source_field: str | None
    rv_snapshot_at: str | None
    match_state: MatchState


def _clean_text(row: RvRow, header: str) -> str | None:
    if (value := _text(row, header)) is not None and value.strip() and not is_error(value):
        return value
    return None


def classify_row(
    row: RvRow,
    mapping: TabMapping = _EMPTY_MAPPING,
    *,
    rv_snapshot_at: str | None = None,
    match_state: MatchState = "unique",
    override: tuple[str, str | None] | None = None,
) -> TaxonomyClassification:
    bics_l1, bics_l2 = (_clean_text(row, header) for header in BICS_HEADERS)
    if bics_l1 is None or bics_l2 is None:
        values = {key: value for key, value in row.values.items() if key not in BICS_HEADERS}
        row = replace(row, values=values)
    fallback = sector_of(row, mapping)
    taxonomy: TaxonomyName
    source_field: str | None
    if override is not None:
        taxonomy, source_field = "analyst_override", "analyst_override"
        l1, l2 = override
        match_state = "overridden"
    elif (industry := _clean_text(row, "Industry")) is not None:
        taxonomy, source_field = "bloomberg_industry", "Industry"
        l1, l2 = industry, _clean_text(row, "Sector")
    else:
        taxonomy, source_field = _FALLBACK_NAMES[fallback.source]
        l1, l2 = fallback.l1, fallback.l2
    return TaxonomyClassification(
        taxonomy=taxonomy,
        l1=l1,
        l2=l2,
        l3=fallback.l3,
        sub_group=fallback.sub_group,
        desk_group=_clean_text(row, "Desk Group") or _clean_text(row, "Group"),
        bics_l1=bics_l1,
        bics_l2=bics_l2,
        source_field=source_field,
        rv_snapshot_at=rv_snapshot_at,
        match_state=match_state,
    )
