"""Answer key for the RV book reader (S4 brief "Answer key" items 1 to 8, plan rulings A-M2, A-M3
and A-M4). Expected values come from the brief, `schema.json` and the fixture CSVs read here;
nothing is computed by production code. The workbook is built at test time by
`rv_book_workbook.build_rv_book` into a tmp path. Production modules are imported inside the
tests. The implementer does not edit this file."""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import FIXTURES, Formula, build_rv_book, csv_table

FIRST_AT = datetime(2026, 6, 27, 9, 0)
SECOND_AT = datetime(2026, 6, 27, 10, 0)
ISSUER_SHEETS = {"entertainment": 16, "telecoms": 40, "it-services": 35, "software": 80}
PEER_SHEETS = ("chemicals", "healthcare", "power")
RATINGS_TABS = tuple(f"{sheet}-ratings-average" for sheet in ISSUER_SHEETS)
SCHEMA = json.loads((FIXTURES / "schema.json").read_text(encoding="utf-8"))
DIRTY = ("#N/A N/A", "#N/A Field Not Applicable")
CANONICAL = {
    "Bloomberg ID": "Bloomberg",
    "Ratings": "Rating",
    "Size ($Mn)": "Size",
    **{f"Δ {span}": f"Δ{span}" for span in ("1D", "1W", "1M", "3M", "6M", "1YR", "YTD")},
}


def canonical(header: str) -> str:
    return CANONICAL.get(header, header)


def read(path: Path, at: datetime = FIRST_AT) -> Any:
    from deploy_workflow.rv_book import read_rv_book

    return read_rv_book(path, read_at=at)


@pytest.fixture(scope="module")
def plain(tmp_path_factory: pytest.TempPathFactory) -> Any:
    return read(build_rv_book(tmp_path_factory.mktemp("rv") / "book.xlsx"))


# --- 1. Rows read ----------------------------------------------------------------------------------


def test_each_issuer_tab_reads_its_rows_and_the_book_reads_171(plain: Any):
    assert {tab: len(plain.tab(tab).rows) for tab in ISSUER_SHEETS} == ISSUER_SHEETS
    assert {plain.tab(tab).result for tab in ISSUER_SHEETS} == {"rows"}
    assert len(plain.rows()) == 171


def test_the_peer_layout_tabs_are_not_read(plain: Any):
    for tab in PEER_SHEETS:
        assert plain.tab(tab).result == "peer layout: not read"
        assert plain.tab(tab).rows == ()


def test_index_statistics_and_the_ratings_average_tabs_hold_no_issuer_table(plain: Any):
    for tab in ("index-statistics", *RATINGS_TABS):
        assert plain.tab(tab).result == "no issuer table"
        assert plain.tab(tab).rows == ()


# --- 2. Software, first row -----------------------------------------------------------------------


def test_the_first_software_row_reads_as_the_brief_lists(plain: Any):
    from deploy_workflow.rv_book import RvValue

    first = plain.tab("software").rows[0]
    assert (first.tab, first.line) == ("software", 2)
    expected = {
        "Company": RvValue("Aurdora"),
        "Borrower Name": RvValue("Aurdora Holdings Inc"),
        "Sub-Sector": RvValue("Applications"),
        "Sub-Group": RvValue("Horizontal"),
        "Bloomberg": RvValue("SYN5676877"),
        "FIGI": RvValue("SYN0112XNKVY"),
        "Rating": RvValue("Ba3 / BB-"),
        "Size": RvValue(Decimal(2700)),
        "Margin": RvValue(Decimal(250)),
        "Maturity": RvValue(date(2028, 2, 14)),
        "Bid": RvValue(Decimal("100.25")),
        "Ask": RvValue(Decimal("100.625")),
        "Δ1D": RvValue(Decimal("0.125")),
        "Mid YTM": RvValue(Decimal("6.0")),
        "Mid 3Y DM": RvValue(Decimal(235)),
    }
    assert {name: first.values[name] for name in expected} == expected


# --- 3. A real zero --------------------------------------------------------------------------------


def test_aurmiums_zero_changes_are_zero_and_supplied(plain: Any):
    from deploy_workflow.rv_book import RvValue

    row = plain.tab("software").rows[2]
    assert row.values["Company"] == RvValue("Aurmium")
    for name in ("Δ1D", "Δ1W"):
        assert row.values[name] == RvValue(Decimal(0))
        assert row.values[name].supplied
        assert row.values[name].value is not None


# --- 4. Dirty tokens -------------------------------------------------------------------------------


def test_every_dirty_token_cell_reads_not_supplied_with_its_token(plain: Any):
    from deploy_workflow.rv_book import RvValue

    seen: set[str] = set()
    for tab in ISSUER_SHEETS:
        table = csv_table(tab)
        rows = plain.tab(tab).rows
        for index, line in enumerate(table[1:]):
            assert rows[index].line == index + 2
            for header, text in zip(table[0], line, strict=True):
                if text in DIRTY:
                    seen.add(text)
                    value = rows[index].values[canonical(header)]
                    assert value == RvValue(None, token=text), (tab, index + 2, header)
                    assert not value.supplied
                    assert value.value is None and value.token == text
    assert seen == set(DIRTY)


def test_a_composite_rating_with_a_dirty_half_is_kept_as_written_text(plain: Any):
    from deploy_workflow.rv_book import RvValue

    table = csv_table("telecoms")
    column = table[0].index("Ratings")
    found = [
        (i, line[column]) for i, line in enumerate(table[1:]) if "#N/A N/A / B-" in line[column]
    ]
    assert found
    for index, text in found:
        assert text.startswith("#N/A N/A / ")
        assert plain.tab("telecoms").rows[index].values["Rating"] == RvValue(text)


# --- 5. Formulas with saved values ----------------------------------------------------------------


def test_formula_cells_read_their_saved_values_not_their_formulas(tmp_path: Path, plain: Any):
    formulas = read(build_rv_book(tmp_path / "book.xlsx", formula_sheets=("software",)))
    assert len(formulas.tab("software").rows) == 80
    assert formulas.tab("software").rows == plain.tab("software").rows


# --- 6. Header change keeps the last good rows -----------------------------------------------------


def test_a_changed_header_keeps_the_first_read_for_that_tab_only(tmp_path: Path):
    from deploy_workflow.rv_book import RvValue, merge_last_good

    first = read(build_rv_book(tmp_path / "one.xlsx"), FIRST_AT)
    second = read(
        build_rv_book(
            tmp_path / "two.xlsx",
            rename={"software": {"Mid 3Y DM": "3Y DM"}},
            edits={"telecoms": {(0, "Bid"): 91.5}},
        ),
        SECOND_AT,
    )
    assert second.tab("software").result == "header changed: missing Mid 3Y DM"
    assert second.tab("software").rows == ()
    merged = merge_last_good(first, second)
    software = merged.tab("software")
    assert software.result == "header changed: missing Mid 3Y DM"
    assert (software.kept, len(software.rows)) == (True, 80)
    assert software.rows == first.tab("software").rows
    assert software.rows_read_at == FIRST_AT
    assert merged.header_changes() == ("header changed: software, missing Mid 3Y DM",)
    assert merged.read_at == SECOND_AT
    telecoms = merged.tab("telecoms")
    assert (telecoms.kept, telecoms.result, len(telecoms.rows)) == (False, "rows", 40)
    assert telecoms.rows_read_at == SECOND_AT
    assert telecoms.rows[0].values["Bid"] == RvValue(Decimal("91.5"))
    table = csv_table("telecoms")
    original = Decimal(table[1][table[0].index("Bid")])
    assert first.tab("telecoms").rows[0].values["Bid"] == RvValue(original)
    assert original != Decimal("91.5")
    for tab in ("entertainment", "it-services"):
        assert merged.tab(tab).rows == first.tab(tab).rows
        assert merged.tab(tab).kept is False


def test_a_renamed_company_header_reads_missing_company_and_keeps_rows(tmp_path: Path):
    from deploy_workflow.rv_book import merge_last_good

    first = read(build_rv_book(tmp_path / "one.xlsx"), FIRST_AT)
    second = read(
        build_rv_book(tmp_path / "two.xlsx", rename={"software": {"Company": "Name"}}), SECOND_AT
    )
    assert second.tab("software").result == "header changed: missing Company"
    assert second.tab("software").rows == ()
    merged = merge_last_good(first, second)
    assert merged.tab("software").rows == first.tab("software").rows
    assert merged.tab("software").kept is True
    assert merged.header_changes() == ("header changed: software, missing Company",)


# --- 7. Index statistics ---------------------------------------------------------------------------


def test_index_statistics_hold_four_rows_inside_the_schema_bounds(plain: Any):
    from deploy_workflow.rv_book import INDEX_COLUMNS

    tab = plain.tab("index-statistics")
    assert len(tab.index_statistics) == 1
    block = tab.index_statistics[0]
    assert (block.tab, block.line) == ("index-statistics", 1)
    assert block.columns == INDEX_COLUMNS and block.missing == ()
    assert len(block.rows) == 4
    names = [row["Index"].value for row in block.rows]
    assert [str(name).rsplit(": ", 1)[1] for name in names] == ["Ba", "Ba/B", "B", "Caa"]
    for name, suffix in zip(names, (": Ba", ": Ba/B", ": B", ": Caa"), strict=True):
        assert str(name).endswith(suffix)
    for row in block.rows:
        bounds = SCHEMA["index_bounds"][str(row["Index"].value).rsplit(": ", 1)[1]]
        for name in ("Market Value ($Bn)", "Avg Price", "YTM", "3Y DM"):
            low, high = bounds[name]
            value = row[name].value
            assert isinstance(value, Decimal) and Decimal(str(low)) <= value <= Decimal(str(high))
        for span in ("1D", "1W", "1M", "3M", "6M", "1YR", "YTD"):
            value = row[f"Δ{span}"].value
            assert isinstance(value, Decimal) and abs(value) <= Decimal(
                str(bounds["delta_abs_max"])
            )


# --- 8. Sector averages ----------------------------------------------------------------------------


@pytest.mark.parametrize("sector", list(ISSUER_SHEETS))
def test_each_ratings_average_tab_holds_one_block_of_nine_buckets(plain: Any, sector: str):
    block_columns = [canonical(name) for name in SCHEMA["ratings_average_columns"]]
    tab = plain.tab(f"{sector}-ratings-average")
    assert len(tab.sector_averages) == 1
    block = tab.sector_averages[0]
    assert block.columns == tuple(block_columns) and block.missing == ()
    assert dict(block.headers) == {
        canonical(name): name for name in SCHEMA["ratings_average_columns"]
    }
    assert [row["Rating"].value for row in block.rows] == SCHEMA["ratings_average_buckets"]


# --- A-M3: a block stacked under or beside the issuer table --------------------------------------


def _block_checks(tab: Any) -> None:
    assert tab.result == "rows"
    assert len(tab.rows) == 80
    assert [row.line for row in tab.rows] == list(range(2, 82))
    assert len(tab.sector_averages) == 1
    assert [row["Rating"].value for row in tab.sector_averages[0].rows] == SCHEMA[
        "ratings_average_buckets"
    ]


@pytest.mark.parametrize("gap", [0, 1])
def test_a_ratings_block_stacked_under_the_table_does_not_join_it(tmp_path: Path, gap: int):
    path = build_rv_book(
        tmp_path / "book.xlsx", stack_block={"software": ("software-ratings-average", gap)}
    )
    tab = read(path).tab("software")
    _block_checks(tab)
    assert tab.sector_averages[0].line == 82 + gap


def test_a_ratings_block_beside_the_table_does_not_join_it(tmp_path: Path):
    path = build_rv_book(
        tmp_path / "book.xlsx", side_block={"software": "software-ratings-average"}
    )
    tab = read(path).tab("software")
    _block_checks(tab)
    assert tab.sector_averages[0].line == 1


# --- A-M3: error-typed cells -----------------------------------------------------------------------


def test_an_error_cell_and_a_formula_saving_an_error_read_not_supplied_with_the_text(
    tmp_path: Path,
):
    from deploy_workflow.rv_book import RvValue

    path = build_rv_book(
        tmp_path / "book.xlsx",
        edits={
            "software": {
                (0, "Δ 1D"): "#NAME?",
                (1, "Δ 1D"): Formula("1/0", "#DIV/0!"),
            }
        },
    )
    rows = read(path).tab("software").rows
    assert rows[0].values["Δ1D"] == RvValue(None, token="#NAME?")
    assert rows[1].values["Δ1D"] == RvValue(None, token="#DIV/0!")
    assert not rows[0].values["Δ1D"].supplied and not rows[1].values["Δ1D"].supplied
