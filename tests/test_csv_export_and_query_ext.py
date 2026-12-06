"""Regression examples for the Coverage CSV builder and extended query fields."""

import csv
import io
from collections.abc import Iterator
from decimal import Decimal

import pytest

from react_frontend.coverage_engine import csv_export as ce
from react_frontend.coverage_engine import query_engine as qe


@pytest.mark.parametrize(
    ("cap", "limit", "message"),
    [("MAX_EXPORT_ROWS", 1, "1 rows"), ("MAX_EXPORT_BYTES", 5, "5 bytes")],
)
def test_csv_stops_at_first_over_budget_row(
    monkeypatch: pytest.MonkeyPatch, cap: str, limit: int, message: str
) -> None:
    monkeypatch.setattr(ce, cap, limit)

    def rows() -> Iterator[tuple[str]]:
        yield ("é",)
        yield ("x",)
        pytest.fail("CSV builder read beyond the first over-budget row")

    assert ce.build_csv_bytes(["h"], [("é",)]) == b"h\n\xc3\xa9\n"
    with pytest.raises(ce.ExportTooLarge, match=message):
        ce.build_csv_bytes(["h"], rows())


def test_csv_counts_header_before_consuming_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ce, "MAX_EXPORT_BYTES", 2)
    rows = (pytest.fail("CSV builder read past the over-budget header") for _ in range(1))
    with pytest.raises(ce.ExportTooLarge, match="2 bytes"):
        ce.build_csv_bytes(["é"], rows)


def test_csv_neutralizes_leading_whitespace_in_headers_and_cells() -> None:
    cells = [" =1", "\x0b+1", "\x0c-1", "\xa0@name", "\u2003=1"]
    cells += ["\ttext", "\rtext", " \ttext", "\xa0\rtext"]
    exported = ce.build_csv_bytes(cells, [cells])
    expected = ["'" + cell for cell in cells]
    assert list(csv.reader(io.StringIO(exported.decode(), newline=""))) == [expected, expected]


def test_csv_only_preserves_signed_numbers_in_numeric_columns() -> None:
    row = (Decimal("-2.50"), "+.5", "-٢", "+２", "-3", None)
    exported = ce.build_csv_bytes(["-1"] * len(row), iter([row]), numeric_columns={0, 1, 2, 3})
    expected = ["-2.50", "+.5", "'-٢", "'+２", "'-3", ""]
    assert list(csv.reader(io.StringIO(exported.decode()))) == [["'-1"] * len(row), expected]


@pytest.mark.parametrize(
    ("include_missing", "expected"), [(True, ["match", "missing", "nonfinite"]), (False, ["match"])]
)
def test_between_units_honor_include_missing(include_missing: bool, expected: list[str]) -> None:
    rows = [
        {"key": key, "cp1": {"ratio": {"net_leverage": record}}}
        for key, record in (
            ("match", {"value": "4.5", "unit": "x"}),
            ("wrong-unit", {"value": "4.5", "unit": "%"}),
            ("unknown-unit", {"value": "4.5"}),
            ("missing", None),
            ("nonfinite", {"value": "NaN"}),
        )
    ]
    node = {"field": "cp1.ratio.net_lev", "op": "between", "min": "4", "max": "6", "unit": "x"}
    result = qe.evaluate_query(rows, {"filter": node | {"includeMissing": include_missing}})
    assert [row["key"] for row in result.rows] == expected


def test_period_filter_uses_only_ratios_for_the_requested_period() -> None:
    ratio = {"net_leverage": {"value": "4.5", "unit": "x"}}
    rows = [
        {"key": "undated", "cp1": {"ratio": ratio}},
        {"key": "other", "cp1": {"ratio": ratio}, "ratios": {"FY2024": ratio}},
        {"key": "dated", "ratios": {"FY2025": ratio}, "cp1": {"ratios": "unavailable"}},
        {"key": "nested", "cp1": {"ratios": {"FY2025": ratio}}},
        {"key": "flat", "cp1.ratio.net_lev": "4.5"},
    ]
    node = {"field": "cp1.ratio.net_lev", "op": "eq", "value": "4.5"}
    dated = qe.evaluate_query(rows, {"filter": node, "periodKey": "FY2025"})
    assert [row["key"] for row in dated.rows] == ["dated", "nested"]
    for period in (None, ""):
        result = qe.evaluate_query(rows, {"filter": node, "periodKey": period})
        assert [row["key"] for row in result.rows] == ["flat", "other", "undated"]


@pytest.mark.parametrize("field", ["rv.Size", "rv.size"])
def test_rv_size_uses_the_size_currency(field: str) -> None:
    rows = [
        {"key": "projected", "rv": {"Size": "40"}, "size_currency": "USD", "currency": "EUR"},
        {"key": "snake", "rv": {"Size": "40", "size_currency": "USD"}, "currency": "EUR"},
        {"key": "camel", "rv": {"size": "40", "sizeCurrency": "GBP"}, "currency": "USD"},
        {"key": "fallback", "rv": {"Size": "40"}, "currency": "USD"},
        {"key": "unknown", "rv": {"Size": "40"}, "currency": "", "unit": "USD"},
    ]
    node = {"field": field, "op": "between", "min": 20, "max": 50, "unit": "USD"}
    result = qe.evaluate_query(rows, {"filter": node | {"includeMissing": True}})
    assert [row["key"] for row in result.rows] == ["fallback", "projected", "snake"]
    assert [qe.field_unit(row, field, None) for row in rows] == ["USD", "USD", "GBP", "USD", None]


def test_extended_query_fields_and_metadata() -> None:
    row = {
        "key": "target",
        "pathway": "Full",
        "ratingMoodys": "Ba2",
        "ratingSp": "BB",
        "ratingFitch": "BB-",
        "ratingBucket": "BB",
        "currency": "USD",
        "runState": "Delivered",
        "runSector": "Software",
        "taxonomy": {"l1": "Tech", "l2": "Software", "sub_group": "Vertical", "desk_group": "TMT"},
    }
    rows = [
        row,
        dict(row, key="other", pathway="Lite", currency="EUR", ratingMoodys="B1"),
        dict(row, key="missing", pathway=None, currency=" ", ratingBucket=""),
    ]
    for field, value, expected in (
        ("run.pathway", "Full", ["target"]),
        ("rating.moodys", "Ba2", ["target"]),
        ("rating.sp", "BB", ["other", "target"]),
        ("rating.fitch", "BB-", ["other", "target"]),
    ):
        node = {"field": field, "op": "eq", "value": value}
        result = qe.evaluate_query(rows[:2], {"filter": node})
        assert [item["key"] for item in result.rows] == expected
    assert qe.build_meta(rows, rv_loaded=False) == {
        "totalCount": 3,
        "rvLoaded": False,
        "pathways": ["Full", "Lite"],
        "ratingBuckets": ["BB"],
        "currencies": ["EUR", "USD"],
        "runStates": ["Delivered"],
        "runSectors": ["Software"],
        "taxonomy": {
            "l1": ["Tech"],
            "l2": ["Software"],
            "l3": [],
            "subGroup": ["Vertical"],
            "deskGroup": ["TMT"],
        },
    }
