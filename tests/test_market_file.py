from __future__ import annotations

import csv
import io
from datetime import date
from pathlib import Path

import pytest
from openpyxl import Workbook

from deploy_workflow.market_file import (
    MarketFileError,
    MarketIssuer,
    MarketRow,
    match_market_rows,
    read_market_file,
    validate_path,
)

HEADERS = [
    "Issuer name",
    "Ticker",
    "CIK",
    "Instrument",
    "Seniority",
    "Currency",
    "Maturity",
    "Size",
    "Price",
    "Yield",
    "DM",
    "Spread",
    "Moody’s rating",
    "S&P",
    "Fitch",
    "Moody’s rating date",
    "S&P date",
    "Fitch date",
]
ROW = [
    "Example Industrial, Inc.",
    "EXM",
    "0000012345",
    "Term loan B",
    "1L",
    "USD",
    "2029-12-01",
    "35.00",
    "100.2500",
    "7.65%",
    "0",
    "",
    "Ba2",
    "BB-",
    "",
    "2026-03-20",
    "2026-01-15",
    "",
]


def _csv(path: Path, header: list[str], *rows: list[str]) -> Path:
    target = path.resolve()
    out = io.StringIO(newline="")
    csv.writer(out).writerows([header, *rows])
    target.write_bytes(out.getvalue().encode("utf-8-sig"))
    return target


def test_csv_preserves_exact_notation_and_distinguishes_blank_from_zero(tmp_path: Path) -> None:
    path = _csv(tmp_path / "desk.CSV", HEADERS, [], ROW)
    (row,) = read_market_file(path)
    assert row.line == 3
    assert row.values == {
        "issuer": "Example Industrial, Inc.",
        "ticker": "EXM",
        "cik": "0000012345",
        "instrument": "Term loan B",
        "seniority": "1L",
        "currency": "USD",
        "maturity": "2029-12-01",
        "size": "35.00",
        "price": "100.2500",
        "yield": "7.65%",
        "dm": "0",
        "spread": "",
        "moodys": "Ba2",
        "sp": "BB-",
        "fitch": "",
        "moodys_date": "2026-03-20",
        "sp_date": "2026-01-15",
        "fitch_date": "",
    }


def test_single_identity_column_and_empty_table_are_supported(tmp_path: Path) -> None:
    path = _csv(tmp_path / "empty.csv", [label for label in HEADERS if label != "Ticker"])
    assert read_market_file(path) == ()


@pytest.mark.parametrize(
    ("header", "message"),
    [
        ([label for label in HEADERS if label not in {"Ticker", "CIK"}], "Ticker or CIK"),
        ([label for label in HEADERS if label != "Fitch date"], "Fitch date"),
        ([*HEADERS, "Moody's"], "Repeated market column"),
    ],
)
def test_rejects_an_incomplete_or_ambiguous_column_layout(
    tmp_path: Path, header: list[str], message: str
) -> None:
    path = _csv(tmp_path / "incomplete.csv", header, ROW)
    with pytest.raises(MarketFileError, match=message):
        read_market_file(path)


def test_rejects_a_damaged_file_instead_of_publishing_a_partial_read(tmp_path: Path) -> None:
    path = _csv(tmp_path / "desk.csv", HEADERS, ROW)
    path.write_bytes(path.read_bytes() + b'"unterminated\n')
    with pytest.raises(MarketFileError, match="could not be parsed"):
        read_market_file(path)


def test_path_must_be_absolute_regular_and_have_no_link_components(tmp_path: Path) -> None:
    direct = tmp_path.resolve()
    written = _csv(direct / "desk.csv", HEADERS, ROW)
    linked = direct / "linked.csv"
    linked.symlink_to(written)
    elsewhere = direct / "another-directory"
    elsewhere.symlink_to(direct, target_is_directory=True)
    directory = direct / "folder.csv"
    directory.mkdir()
    with pytest.raises(MarketFileError, match="absolute"):
        validate_path("desk.csv")
    with pytest.raises(MarketFileError, match="regular file"):
        validate_path(directory)
    for invalid in (linked, elsewhere / "desk.csv"):
        with pytest.raises(MarketFileError, match="cannot use links"):
            read_market_file(invalid)


def test_workbook_reads_cached_cells_and_formats_native_dates_and_percentages(
    tmp_path: Path,
) -> None:
    path = (tmp_path / "desk.xlsx").resolve()
    book = Workbook()
    cover = book.active
    assert cover is not None
    cover["A1"] = "Desk snapshot"
    sheet = book.create_sheet("Instruments")
    sheet.append(HEADERS)
    sheet.append(ROW)
    sheet["G2"] = date(2029, 12, 1)
    sheet["J2"] = 0.0765
    sheet["J2"].number_format = "0.00%"
    sheet["L2"] = "=1+1"
    book.save(path)
    before = path.read_bytes()

    (row,) = read_market_file(path)

    assert row.line == 2
    assert row.values["maturity"] == "2029-12-01"
    assert row.values["yield"] == "7.65%"
    assert row.values["spread"] == ""
    assert path.read_bytes() == before


def test_exact_issuer_matching_uses_precedence_and_rejects_ambiguity() -> None:
    issuers = [
        MarketIssuer("alpha", "Exact Alpha", "0000012345", "ALP", ("Alias Alpha",)),
        MarketIssuer("beta", "Exact Beta", "0000098765", "DUP", ("Shared Company",)),
        MarketIssuer("gamma", "Exact Gamma", "", "DUP", ("Shared Company",)),
    ]
    keys = [
        ("Exact Beta", "DUP", "12345"),
        ("Exact Beta", "ALP", "99999"),
        ("alias alpha", "", ""),
        ("Exact Alpha Ltd.", "", ""),
        ("Exact Alpha", "DUP", ""),
        ("Shared Company", "", ""),
    ]
    rows = [
        MarketRow(i, {"issuer": name, "ticker": ticker, "cik": cik})
        for i, (name, ticker, cik) in enumerate(keys, 2)
    ]

    matched = match_market_rows(rows, issuers)

    assert [item.issuer for item in matched] == ["alpha", "alpha", "alpha", None, None, None]
    assert [item.row for item in matched] == rows
