"""Answer key for sector assignment (S4 brief "Answer key" item 9 and plan ruling A-L8).

The workbook is built at test time from the fixture CSVs; the BDP columns are added by
`extra_columns`. Production modules are imported inside the tests. The implementer does not edit
this file."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import build_rv_book, csv_table

AT = datetime(2026, 6, 27, 9, 0)
L1_HEADER = "BICS_LEVEL_1_SECTOR_NAME"
L2_HEADER = "BICS_LEVEL_2_INDUSTRY_GROUP_NAME"
MAPPING = {
    "telecoms": ("Communications", "Telecommunications"),
    "software": ("Technology", "Software & Tech Services"),
}


def _read(path: Path) -> Any:
    from deploy_workflow.rv_book import read_rv_book

    return read_rv_book(path, read_at=AT)


@pytest.fixture(scope="module")
def book(tmp_path_factory: pytest.TempPathFactory) -> Any:
    path = build_rv_book(
        tmp_path_factory.mktemp("sectors") / "book.xlsx",
        extra_columns={
            "software": {
                L1_HEADER: {0: "Financials", 2: "Conglomerates"},
                L2_HEADER: {0: "Financial Services", 2: "Conglomerates"},
            },
            # A-L8: the BDP columns are there on an unmapped tab, and empty.
            "it-services": {L1_HEADER: {}, L2_HEADER: {}},
        },
    )
    return _read(path)


def _as_read(sheet: str, index: int) -> tuple[str, str]:
    table = csv_table(sheet)
    line = table[index + 1]
    return line[table[0].index("Sub-Sector")], line[table[0].index("Sub-Group")]


def test_a_row_with_both_bdp_cells_takes_them_as_written(book: Any):
    from deploy_workflow.bics_sectors import Sector, sector_of

    sub_sector, sub_group = _as_read("software", 0)
    assert sector_of(book.tab("software").rows[0], MAPPING) == Sector(
        "Financials", "Financial Services", sub_sector, sub_group, "bics"
    )


def test_a_row_with_both_bdp_cells_blank_takes_its_tabs_mapping(book: Any):
    from deploy_workflow.bics_sectors import Sector, sector_of

    sub_sector, sub_group = _as_read("software", 1)
    assert sector_of(book.tab("software").rows[1], MAPPING) == Sector(
        "Technology", "Software & Tech Services", sub_sector, sub_group, "tab mapping"
    )
    # A tab with no BDP columns at all takes its mapping too.
    sub_sector, sub_group = _as_read("telecoms", 0)
    assert sector_of(book.tab("telecoms").rows[0], MAPPING) == Sector(
        "Communications", "Telecommunications", sub_sector, sub_group, "tab mapping"
    )


def test_a_row_on_an_unmapped_tab_with_blank_bdp_cells_is_unclassified(book: Any):
    from deploy_workflow.bics_sectors import UNCLASSIFIED, Sector, sector_of

    assert UNCLASSIFIED == "Unclassified"
    sub_sector, sub_group = _as_read("it-services", 0)
    assert sector_of(book.tab("it-services").rows[0], MAPPING) == Sector(
        "Unclassified", None, sub_sector, sub_group, "none"
    )


def test_a_row_on_an_unmapped_tab_without_bdp_columns_is_unclassified(book: Any):
    from deploy_workflow.bics_sectors import UNCLASSIFIED, sector_of

    sector = sector_of(book.tab("entertainment").rows[0], MAPPING)
    assert (sector.l1, sector.l2, sector.source) == (UNCLASSIFIED, None, "none")


def test_a_bdp_l1_outside_the_bics_list_is_kept_and_listed_for_the_admin(book: Any):
    from deploy_workflow.bics_sectors import SectorNote, admin_notes, sector_of

    row = book.tab("software").rows[2]
    sector = sector_of(row, MAPPING)
    assert (sector.l1, sector.l2, sector.source) == ("Conglomerates", "Conglomerates", "bics")
    assert admin_notes(book.rows()) == (
        SectorNote("software", row.line, "Conglomerates", "Conglomerates", "outside the BICS list"),
    )
    assert row.line == 4


def test_a_mapping_naming_a_pair_outside_the_bics_list_is_refused():
    from deploy_workflow.bics_sectors import check_tab_mapping

    check_tab_mapping(MAPPING)
    with pytest.raises(ValueError, match="Conglomerates"):
        check_tab_mapping({"software": ("Conglomerates", "Conglomerates")})
