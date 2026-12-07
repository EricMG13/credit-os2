"""Own tests for sector assignment (S4 T2): cases the answer key does not cover.

Rows are built by hand, so no workbook is needed."""

from __future__ import annotations

import pytest

from deploy_vii.bics import BICS
from deploy_workflow.bics_sectors import (
    UNCLASSIFIED,
    Sector,
    SectorNote,
    admin_notes,
    check_tab_mapping,
    sector_of,
)
from deploy_workflow.rv_book import RvRow, RvValue

L1_HEADER = "BICS_LEVEL_1_SECTOR_NAME"
L2_HEADER = "BICS_LEVEL_2_INDUSTRY_GROUP_NAME"


def _row(tab: str = "Software", line: int = 2, **cells: str | None) -> RvRow:
    return RvRow(tab, line, {name: RvValue(text) for name, text in cells.items()})


def _bdp(l1: str | None, l2: str | None, **more: str | None) -> RvRow:
    return _row(**{L1_HEADER: l1, L2_HEADER: l2}, **more)


def test_the_owners_list_is_exactly_eleven_sectors_and_twenty_two_groups():
    assert list(BICS) == [
        "Communications",
        "Consumer Discretionary",
        "Consumer Staples",
        "Energy",
        "Financials",
        "Health Care",
        "Industrials",
        "Materials",
        "Real Estate",
        "Technology",
        "Utilities",
    ]
    assert sum(len(groups) for groups in BICS.values()) == 22
    assert BICS["Financials"] == ("Banking", "Financial Services", "Insurance")
    assert "Financial Transaction Processors" not in BICS
    assert "Financial Info Services" not in BICS


@pytest.mark.parametrize(
    ("l1", "l2"), [("Financials", None), (None, "Financial Services"), ("Financials", "")]
)
def test_one_bics_column_blank_falls_back_and_is_noted(l1: str | None, l2: str | None):
    row = _bdp(l1, l2)
    mapping = {"Software": ("Technology", "Software & Tech Services")}
    assert sector_of(row, mapping) == Sector(
        "Technology", "Software & Tech Services", None, None, "tab mapping"
    )
    assert sector_of(row, {}).l1 == UNCLASSIFIED
    assert admin_notes([row]) == (
        SectorNote("Software", 2, l1 or None, l2 or None, "one BICS column blank"),
    )


def test_both_bics_columns_blank_or_absent_are_not_noted():
    assert admin_notes([_bdp(None, None), _row(), _bdp("Financials", "Insurance")]) == ()


def test_tab_title_is_compared_folded_and_the_written_pair_is_kept():
    mapping = {"  SOFTWARE  tab ": ("Technology", "Software & Tech Services")}
    sector = sector_of(_row("software TAB"), mapping)
    assert (sector.l1, sector.l2, sector.source) == (
        "Technology",
        "Software & Tech Services",
        "tab mapping",
    )


def test_bics_pair_is_compared_folded_but_used_as_written():
    row = _bdp("financials", "  FINANCIAL   services")
    assert sector_of(row, {}) == Sector("financials", "  FINANCIAL   services", None, None, "bics")
    assert admin_notes([row]) == ()


def test_a_l2_from_another_l1_is_outside_the_list():
    row = _bdp("Energy", "Insurance")
    assert sector_of(row, {}).source == "bics"
    assert admin_notes([row]) == (
        SectorNote("Software", 2, "Energy", "Insurance", "outside the BICS list"),
    )


def test_sub_sector_and_sub_group_are_kept_as_written_or_none():
    row = _row(**{"Sub-Sector": "  Mixed Case ", "Sub-Group": None})
    sector = sector_of(row, {})
    assert (sector.l3, sector.sub_group) == ("  Mixed Case ", None)
    assert sector_of(_row(), {}).l3 is None
    assert sector_of(_row(), {}).sub_group is None


def test_an_error_token_cell_is_not_supplied():
    row = RvRow(
        "Software",
        2,
        {
            L1_HEADER: RvValue(None, token="#N/A N/A"),
            L2_HEADER: RvValue("Insurance"),
            "Sub-Sector": RvValue(None, token="#N/A N/A"),
        },
    )
    assert sector_of(row, {}) == Sector(UNCLASSIFIED, None, None, None, "none")


def test_an_empty_mapping_leaves_every_unmapped_row_unclassified():
    assert sector_of(_row("anything"), {}) == Sector(UNCLASSIFIED, None, None, None, "none")


def test_check_tab_mapping_accepts_every_listed_pair_and_an_empty_mapping():
    check_tab_mapping({})
    check_tab_mapping({f"{l1}/{l2}": (l1, l2) for l1, groups in BICS.items() for l2 in groups})


def test_check_tab_mapping_names_the_first_bad_pair():
    with pytest.raises(ValueError, match="Mars") as raised:
        check_tab_mapping(
            {"a": ("Energy", "Oil & Gas"), "b": ("Mars", "Rocks"), "c": ("Venus", "Gas")}
        )
    assert "Venus" not in str(raised.value)
