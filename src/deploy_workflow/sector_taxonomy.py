"""Coverage sector classification with independently retained BICS and desk fields."""

from dataclasses import dataclass
from typing import Literal

from .bics_sectors import UNCLASSIFIED, TabMapping, _mapped, _text
from .rv_book import BICS_HEADERS, RvRow, is_error

TaxonomyName = Literal["bloomberg_industry", "bics", "admin_mapping", "analyst_override", "none"]
MatchState = Literal["unique", "ambiguous", "stale", "unmatched", "overridden"]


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
    value = _text(row, header)
    return value if value and value.strip() and not is_error(value) else None


def classify_row(
    row: RvRow,
    mapping: TabMapping | None = None,
    *,
    rv_snapshot_at: str | None = None,
    match_state: MatchState = "unique",
    override: tuple[str, str | None] | None = None,
) -> TaxonomyClassification:
    bics_l1, bics_l2 = (_clean_text(row, header) for header in BICS_HEADERS)
    taxonomy: TaxonomyName
    source_field: str | None
    if override is not None:
        taxonomy, source_field = "analyst_override", "analyst_override"
        l1, raw_l2 = override[0].strip(), (override[1] or "").strip()
        if not l1 or is_error(l1):
            raise ValueError("override l1 must be non-empty")
        l2 = raw_l2 if raw_l2 and not is_error(raw_l2) else None
        match_state = "overridden"
    elif (industry := _clean_text(row, "Industry")) is not None:
        taxonomy, source_field = "bloomberg_industry", "Industry"
        l1, l2 = industry, _clean_text(row, "Sector")
    elif bics_l1 and bics_l2:
        taxonomy, source_field, l1, l2 = "bics", BICS_HEADERS[0], bics_l1, bics_l2
    elif pair := _mapped(row.tab, mapping or {}):
        taxonomy, source_field = "admin_mapping", "tab_mapping"
        l1, l2 = pair
    else:
        taxonomy, source_field, l1, l2 = "none", None, UNCLASSIFIED, None
    levels = (l1, l2, _clean_text(row, "Sub-Sector"), _clean_text(row, "Sub-Group"))
    desk_group = _clean_text(row, "Desk Group") or _clean_text(row, "Group")
    provenance = (source_field, rv_snapshot_at, match_state)
    return TaxonomyClassification(taxonomy, *levels, desk_group, bics_l1, bics_l2, *provenance)
