"""Regression examples for the Coverage CSV builder and extended query fields."""

import csv
import io
import uuid
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest

from react_frontend.coverage_engine import csv_export as ce
from react_frontend.coverage_engine import query_engine as qe
from react_frontend.coverage_engine import service_projections as sp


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
        {"key": "other", "cp1": {"ratio": ratio}, "ratios": {"FY:2024-Q4": ratio}},
        {"key": "dated", "ratios": {"FY:2025-Q4": ratio}, "cp1": {"ratios": "unavailable"}},
        {"key": "nested", "cp1": {"ratios": {"FY:2025-Q4": ratio}}},
        {"key": "flat", "cp1.ratio.net_lev": "4.5"},
    ]
    node = {"field": "cp1.ratio.net_lev", "op": "eq", "value": "4.5"}
    dated = qe.evaluate_query(rows, {"filter": node, "periodKey": "FY:2025-Q4"})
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
    r_e = {"rv": {"Size": "100"}, "sizeCurrency": "EUR"}
    r_u = {"rv": {"Size": "100"}, "units": {"rv.Size": "USD"}}
    assert qe.field_unit(r_e, field, None) == "EUR"
    assert [sp.csv_cell(r, field, None) for r in (r_e, r_u)] == ["100", "100 USD"]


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


def test_headroom_sort_csv_and_rv_size_units() -> None:
    def mk(k: str, ts: list[tuple[bool, str, str]], c: str | None = None) -> dict[str, object]:
        cs = [{"applies": a, "unit": u, "headroom": h} for a, u, h in ts]
        return {"key": k, "currency": c, "rv": {"Size": "100"}, "covenants": {"tests": cs}}

    a_ts = [(False, "×", "-5"), (True, "×", "0.8"), (True, "×", "0.45"), (True, "pp", "12.3")]
    rs = qe.evaluate_query(
        [
            mk("b", [(True, "×", "1.2")], "EUR"),
            mk("z", [(True, "×", "0E-8")]),
            mk("a", a_ts, "USD"),
            mk("c", [(True, "pp", "4.0")]),
        ],
        {"sort": [{"field": "covenant.headroom_x", "dir": "asc"}]},
    ).rows
    assert [r["key"] for r in rs] == ["z", "a", "b", "c"]
    hx = [sp.csv_cell(r, "covenant.headroom_x", None) for r in rs]
    hp = [sp.csv_cell(r, "covenant.headroom_pct", None) for r in rs]
    assert hx == [Decimal("0E-8"), Decimal("0.45"), Decimal("1.2"), None]
    assert hp == [None, Decimal("12.3"), None, Decimal("4.0")]
    sizes = [sp.csv_cell(r, "rv.Size", None) for r in rs]
    assert sizes == ["100", "100", "100", "100"]


def test_instruments_cohort_deduplicates_by_issuer_key() -> None:
    ck = ("FY", "2025-Q4", "consolidated", "x", "USD")

    def tr(k: str, i: str, v: int, s: str = "Delivered") -> dict[str, object]:
        r = {"net_debt_to_ebitda": {"value": Decimal(v), "cohort_key": ck}}
        return {"key": k, "issuerKey": i, "runState": s, "ratios": {"FY:2025-Q4": r}}

    spec = {"mode": "instruments", "periodKey": "FY:2025-Q4", "cohortMetric": "net_debt_to_ebitda"}
    one = [tr(f"t{i}", "a", 4) for i in range(3)]
    assert qe.evaluate_query(one, spec).cohort_stats is None
    rm = qe.evaluate_query(
        one + [tr("b1", "b", 6), tr("b2", "b", 6), tr("c", "c", 8), tr("u", "u", 9, "Unverified")],
        spec,
    )
    assert rm.cohort_stats
    assert (rm.cohort_stats.count, rm.cohort_stats.median) == (3, Decimal(6))
    assert rm.excluded_counts["unverified"] == 1


# --- T2: export honours `export` and `modes` ---------------------------------------------


def _csv_header(columns: list[str], mode: str, tmp_path: object) -> list[str]:
    from test_coverage_service_answer_key import _make_service

    root = Path(str(tmp_path)) / uuid.uuid4().hex
    root.mkdir()
    svc, _store, _hist, ctx = _make_service(root)
    data, _name = svc.export_csv(ctx["p_a"], {"mode": mode, "columns": columns})
    return next(csv.reader(io.StringIO(data.decode())))


@pytest.mark.parametrize("mode", ["issuers", "instruments"])
def test_export_drops_the_identity_columns_marked_not_exportable(
    mode: str, tmp_path: object
) -> None:
    assert _csv_header(["issuer.key", "tranche.key", "issuer.name"], mode, tmp_path) == [
        "issuer.name"
    ]


def test_export_drops_instruments_only_columns_in_issuers_mode(tmp_path: object) -> None:
    header = _csv_header(["issuer.name", "rv.Bloomberg", "rv.figi"], "issuers", tmp_path)
    assert header == ["issuer.name"]
    both = _csv_header(["issuer.name", "rv.Bloomberg", "rv.figi"], "instruments", tmp_path)
    assert both == ["issuer.name", "rv.Bloomberg", "rv.figi"]


def test_export_left_with_no_column_is_the_existing_error(tmp_path: object) -> None:
    with pytest.raises(ValueError, match="at least one permitted column"):
        _csv_header(["issuer.key"], "issuers", tmp_path)


def test_export_refuses_an_unknown_or_unavailable_column_by_name(tmp_path: object) -> None:
    for column, code in (("cp1.ratio.nope", "unknown_field"), ("rec.final", "field_not_available")):
        with pytest.raises(qe.QueryError) as error:
            _csv_header(["issuer.name", column], "issuers", tmp_path)
        assert (error.value.code, error.value.status, error.value.detail.split(":")[0]) == (
            code,
            400,
            column,
        )


def test_service_refuses_a_period_in_neither_grammar_on_query_compare_and_export(
    tmp_path: object,
) -> None:
    from test_coverage_service_answer_key import _make_service

    svc, _store, _hist, ctx = _make_service(tmp_path)  # type: ignore[arg-type]
    prin = ctx["p_a"]
    bad = {"periodKey": "FY2025"}
    calls = (
        lambda: svc.query(prin, {"page": {"offset": 0, "limit": 5}} | bad),
        lambda: svc.compare(prin, {"ids": ["iss-00"]} | bad),
        lambda: svc.export_csv(prin, {"columns": ["issuer.name"]} | bad),
    )
    for call in calls:
        with pytest.raises(qe.QueryError) as error:
            call()
        assert (error.value.code, error.value.detail) == ("unknown_period", "FY2025")


def test_service_series_converts_either_period_grammar_and_checks_the_anchor(
    tmp_path: object,
) -> None:
    from test_coverage_service_answer_key import _make_service

    svc, _store, _hist, ctx = _make_service(tmp_path)  # type: ignore[arg-type]
    base = {"entities": ["iss-01"], "metrics": ["net_leverage"]}
    data = svc.series(ctx["p_a"], base | {"periods": ["Q/2024-Q3", "FY23"]})["data"]
    assert data["periods"] == ["FQ:2024-Q3", "FY23"]
    assert data["series"][0]["metric"] == "net_leverage"  # echoed as requested
    for key, value in (("anchorPeriod", "FY2025"), ("periods", ["FQ/2024-Q3"])):
        with pytest.raises(qe.QueryError) as error:
            svc.series(ctx["p_a"], base | {key: value})
        assert error.value.code == "unknown_period"
    with pytest.raises(qe.QueryError) as error:
        svc.series(ctx["p_a"], base | {"metrics": ["revenue"]})
    assert (error.value.code, error.value.detail) == ("unknown_field", "revenue")


def test_service_query_basis_is_stated_for_issuer_rows_only(tmp_path: object) -> None:
    from test_coverage_service_answer_key import _make_service

    svc, _store, _hist, ctx = _make_service(tmp_path)  # type: ignore[arg-type]
    page = {"page": {"offset": 0, "limit": 5}}
    issuers = svc.query(ctx["p_a"], page)["data"]
    instruments = svc.query(ctx["p_a"], page | {"mode": "instruments"})["data"]
    assert issuers["instrumentBasis"] == "representative_tranche"
    assert instruments["instrumentBasis"] is None


def test_export_checks_supply_on_filter_and_sort_fields(tmp_path: object) -> None:
    from test_coverage_service_answer_key import _make_service

    root = Path(str(tmp_path)) / uuid.uuid4().hex
    root.mkdir()
    svc, _store, _hist, ctx = _make_service(root)
    base = {"mode": "issuers", "columns": ["issuer.name"]}
    leaf = {"op": "eq", "value": "x"}
    for extra in (
        {"filter": {**leaf, "field": "rec.final"}},
        {"filter": {**leaf, "field": "legacy:spread"}},
        {"sort": [{"field": "trend.direction", "dir": "asc"}]},
        {"filter": {"op": "not", "child": {**leaf, "field": "rec.final"}, "children": [leaf]}},
    ):
        with pytest.raises(qe.QueryError) as error:
            svc.export_csv(ctx["p_a"], base | extra)
        assert error.value.code == "field_not_available", extra


def test_query_refuses_a_gated_child_smuggled_beside_children(tmp_path: object) -> None:
    from test_coverage_service_answer_key import _make_service

    root = Path(str(tmp_path)) / uuid.uuid4().hex
    root.mkdir()
    svc, _store, _hist, ctx = _make_service(root)
    harmless = {"field": "issuer.name", "op": "contains_literal", "value": "a"}
    gated = {"field": "rec.final", "op": "eq", "value": "Buy"}
    node = {"op": "not", "child": gated, "children": [harmless]}
    with pytest.raises(qe.QueryError) as error:
        svc.query(ctx["p_a"], {"page": {"offset": 0, "limit": 5}, "filter": node})
    assert error.value.code == "field_not_available"
    with pytest.raises(qe.QueryError) as error:
        svc.query(ctx["p_a"], {"page": {"offset": 0, "limit": 5}, "cohortMetric": 5})
    assert error.value.code == "unknown_field"


# --- T2 round 2: export legacy columns, empty root and, series and check order ------------

# The v1 default columns (columnChooser.ts DEFAULT_COLUMN_KEYS) as screens_v2 migrates them.
_MIGRATED_V1_DEFAULTS = [
    "legacy:issuer",
    "legacy:rv:bics",
    "legacy:rating",
    "rv.mid_3y_dm",
    "legacy:rv:delta-1m",
    "rv.mid_ytm",
    "legacy:cp-1/coverage-data/net-leverage",
    "legacy:cp-1/coverage-data/gross-leverage",
    "legacy:cp-1/coverage-data/secured-leverage",
    "legacy:cp-1/coverage-data/interest-cover",
    "legacy:news",
]


def test_export_drops_legacy_columns_that_do_not_resolve_or_are_not_supplied(
    tmp_path: object,
) -> None:
    full = _csv_header(_MIGRATED_V1_DEFAULTS, "issuers", tmp_path)
    assert full == [
        "rv.mid_3y_dm",
        "rv.mid_ytm",
        "legacy:cp-1/coverage-data/net-leverage",
        "legacy:cp-1/coverage-data/gross-leverage",
        "legacy:cp-1/coverage-data/interest-cover",
    ]
    mixed = ["issuer.name", "legacy:mkt:spread", "legacy:nope", "rv.mid_3y_dm"]
    assert _csv_header(mixed, "issuers", tmp_path) == ["issuer.name", "rv.mid_3y_dm"]
    with pytest.raises(qe.QueryError) as error:
        _csv_header(["issuer.name", "cp1.ratio.nope"], "issuers", tmp_path)
    assert error.value.code == "unknown_field"


def test_empty_root_and_matches_all_rows_but_a_nested_one_is_refused() -> None:
    rows = [{"key": "a", "name": "A"}, {"key": "b", "name": "B"}]
    spec = {"filter": {"op": "and", "children": []}, "page": {"offset": 0, "limit": 5}}
    assert qe.evaluate_query(rows, qe.validate_query_spec(spec)).total_count == 2
    for nested in (
        {"op": "and", "children": [{"op": "and", "children": []}]},
        {"op": "or", "children": []},
        {"op": "not", "child": {"op": "and", "children": []}},
    ):
        with pytest.raises(qe.QueryError) as error:
            qe.validate_query_spec({"filter": nested})
        assert error.value.code == "invalid_filter", nested


def test_service_series_dedupes_periods_and_treats_empty_anchor_as_absent(
    tmp_path: object,
) -> None:
    from test_coverage_service_answer_key import _make_service

    svc, _store, _hist, ctx = _make_service(tmp_path)  # type: ignore[arg-type]
    base = {"entities": ["iss-01"], "metrics": ["net_leverage"]}
    both = svc.series(ctx["p_a"], base | {"periods": ["FY:2024-Q4", "FY/2024-Q4"]})["data"]
    assert both["periods"] == ["FY:2024-Q4"]
    plain = svc.series(ctx["p_a"], base | {"periods": ["FY:2024-Q4"]})["data"]
    blank = svc.series(ctx["p_a"], base | {"periods": ["FY:2024-Q4"], "anchorPeriod": ""})["data"]
    assert blank == plain
    with pytest.raises(qe.QueryError) as error:
        svc.series(ctx["p_a"], base | {"anchorPeriod": 5})
    assert error.value.code == "invalid_period"


def test_service_query_checks_the_mode_before_the_fields(tmp_path: object) -> None:
    from test_coverage_service_answer_key import _make_service

    svc, _store, _hist, ctx = _make_service(tmp_path)  # type: ignore[arg-type]
    leaf = {"field": "tranche.key", "op": "eq", "value": "x"}
    with pytest.raises(ValueError, match="invalid mode"):
        svc.query(ctx["p_a"], {"mode": "bogus", "filter": leaf, "page": {"limit": 5}})


def test_service_series_empty_anchor_behaves_like_no_anchor(tmp_path: object) -> None:
    from test_coverage_service_answer_key import _make_service

    svc, _store, _hist, ctx = _make_service(tmp_path)  # type: ignore[arg-type]
    base = {
        "entities": ["iss-00", "iss-01"],
        "metrics": ["net_leverage"],
        "transform": "indexed_100",
    }
    data = svc.series(ctx["p_a"], base | {"anchorPeriod": ""})["data"]
    assert data["anchorPeriod"] == "FY24"
    lines = {line["entity"]: line for line in data["series"]}
    assert lines["iss-00"]["transformedValues"] == ["0.00", "100.00", "200.00"]
    assert lines["iss-01"]["transformedValues"] == ["80.00", "100.00", "200.00"]
    assert all(
        line["excludedFromTransform"] is False and line["note"] is None for line in lines.values()
    )
    assert data == svc.series(ctx["p_a"], base)["data"]


def test_service_query_instruments_issuer_rows_carry_issuer_key(tmp_path: object) -> None:
    from test_coverage_service_answer_key import _make_service

    svc, _store, _hist, ctx = _make_service(tmp_path)  # type: ignore[arg-type]
    eq = {"field": "issuer.key", "op": "eq", "value": "iss-01"}
    data = svc.query(ctx["p_a"], {"mode": "instruments", "filter": eq, "page": {"limit": 5}})[
        "data"
    ]
    assert data["totalCount"] == 1
    assert [r["key"] for r in data["rows"]] == ["iss-01"]
    assert data["rows"][0]["issuerKey"] == "iss-01"
    desc = svc.query(
        ctx["p_a"],
        {
            "mode": "instruments",
            "sort": [{"field": "issuer.key", "dir": "desc"}],
            "page": {"limit": 3},
        },
    )["data"]
    assert [r["key"] for r in desc["rows"]] == ["iss-50", "iss-49", "iss-48"]
    plain = svc.query(ctx["p_a"], {"page": {"limit": 3}})["data"]
    assert all("issuerKey" not in r for r in plain["rows"])
