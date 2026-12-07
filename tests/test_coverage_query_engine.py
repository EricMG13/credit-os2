from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from deploy_workflow.rv_book import RvBookRead, RvRow, RvValue, TabRead
from react_frontend.coverage_engine import analytics as an
from react_frontend.coverage_engine import query_engine as qe

USD = ("FY", "2024-Q4", "consolidated", "percent", "USD")
PERIOD = "FY:2024-Q4"
SPEC = {"periodKey": PERIOD, "cohortMetric": "gm"}


def test_search_and_sort_use_allowlisted_fields() -> None:
    rows = [{"key": "hidden", "runFolder": "secret", "name": "Acme", "qualitativeText": "Stable"}]
    assert qe.evaluate_query(rows, {"search": "acme stable"}).total_count == 1
    for term in ("hidden", "secret"):
        assert qe.evaluate_query(rows, {"search": term}).total_count == 0
    bad_items: list[object] = [None, {}, {"dir": "asc"}, {"field": "runFolder", "dir": "asc"}]
    bad_items.extend({"field": "issuer.name", "dir": d} for d in ("sideways", [], None))
    for sort in (None, "bad", *([item] for item in bad_items)):
        with pytest.raises(qe.QueryError, match="^invalid_sort$") as error:
            qe.validate_query_spec({"sort": sort})
        assert error.value.status == 400
    assert qe._field(rows[0], "runFolder", None) is None


@pytest.mark.parametrize(
    "field",
    (
        "cp1.ratio.",
        "cp2.factor.",
        "completeness.",
        "rv.",
        "cp1.ratio. ",
        "rv.oas ",
        "rv. oas",
        "rv.a.b",
        "cp1.ratio.a.b",
        " rv.oas",
        "",
        None,
    ),
)
def test_rejects_noncanonical_fields(field: object) -> None:
    with pytest.raises(qe.QueryError, match="^invalid_sort$"):
        qe.validate_query_spec({"sort": [{"field": field, "dir": "desc"}]})
    with pytest.raises(qe.QueryError, match="^invalid_field$"):
        qe.validate_query_spec({"filter": {"field": field, "op": "is_missing"}})


@pytest.mark.parametrize(
    "op", ["gt", "gte", "lt", "lte", "between", "eq", "contains_literal", "in"]
)
def test_predicates_require_their_own_operands(op: str) -> None:
    malformed = ({}, {"min": 2}, {"value": None}) if op in ("gt", "gte", "lt", "lte") else ({},)
    malformed = {
        "between": ({"value": 2}, {"min": None, "max": None}),
        "contains_literal": ({"value": None}, {"value": 2}),
        "in": ({"value": 2}, {"values": (2,)}),
    }.get(op, malformed)
    for args in malformed:
        node = {"field": "rv.oas", "op": op, **args}
        with pytest.raises(qe.QueryError, match="^invalid_predicate$"):
            qe.validate_query_spec({"filter": node})


def _ratio_row(key: str, value: int, grain: an.CohortKey | None) -> qe.Row:
    cell: dict[str, object] = {"value": Decimal(value)}
    if grain is not None:
        cell["cohort_key"] = grain
    return {"key": key, "ratios": {PERIOD: {"gm": cell, "cohort_key": USD}}}


@pytest.mark.parametrize(
    "grain",
    [
        ("FQ", "2025-Q1", *USD[2:]),
        (None, None, *USD[2:]),
        (*USD[:2], None, *USD[3:]),
        (*USD[:3], " ", USD[4]),
        (*USD[:4], ""),
        (*USD[:4], None),
    ],
)
def test_typed_cohort_period_and_below_threshold_diagnostics(grain: an.CohortKey) -> None:
    rows = [_ratio_row("a", 1, USD), _ratio_row("b", 2, None), _ratio_row("c", 3, USD)]
    stats = qe.evaluate_query(rows, SPEC).cohort_stats
    assert stats and stats.count == 3
    rows += [_ratio_row("c", 4, USD), _ratio_row("d", 5, grain)]
    result = qe.evaluate_query(rows, SPEC)
    assert result.cohort_stats is None and result.cohort_qualifying_count == 2
    reasons = {"c": "Conflicting issuer observations", "d": "Mismatched cohort"}
    assert dict(result.cohort_excluded) == reasons
    assert qe.evaluate_query(rows, SPEC | {"cohortKey": grain}).cohort_qualifying_count == 0
    missing = {"key": "m", "ratios": {PERIOD: {"gm": None, "cohort_key": USD}}}
    assert qe.evaluate_query([missing], SPEC).cohort_excluded == (("m", "Missing finite value"),)


def test_filtered_cohort_excludes_unverified_and_preview_by_default() -> None:
    states = ("Delivered", "Unverified", "Test preview")
    rows = [dict(_ratio_row(state, 1, USD), runState=state) for state in states]
    assert qe.evaluate_query(rows, SPEC).cohort_qualifying_count == 1
    result = qe.evaluate_query(rows, SPEC | {"includeUnverified": True})
    assert result.cohort_stats and result.cohort_qualifying_count == 3


def test_numeric_string_bounds_and_values_are_compared_as_decimals() -> None:
    rows = [{"key": v, "rv": {"oas": v}} for v in ("2", "9", "20", "NaN")]
    node = {"field": "rv.oas", "op": "between", "min": "2", "max": "9"}
    assert [r["key"] for r in qe.evaluate_query(rows, {"filter": node}).rows] == ["2", "9"]
    for bound in ("NaN", "Infinity", "1e1000", True, "9007199254740992", "-9.007199254740992e15"):
        with pytest.raises(qe.QueryError) as error:
            qe.validate_query_spec({"filter": node | {"max": bound}})
        assert error.value.status == 400
        if bound is True or (isinstance(bound, str) and "992" in bound):
            assert error.value.code == "unsafe_integer"


def test_empty_outlook_watch_matches_missing_predicates() -> None:
    field = "rating.outlook_watch"
    rows = [{"key": str(i), "ratingOutlookWatch": v} for i, v in enumerate(((), [], ["Stable"]))]
    for node in (
        {"op": "is_missing"},
        {"op": "eq", "value": None},
        {"op": "eq", "value": "Positive", "includeMissing": True},
    ):
        assert qe.evaluate_query(rows, {"filter": node | {"field": field}}).rows == tuple(rows[:2])


def test_headroom_matches_applicable_values_and_respects_units() -> None:
    rows = [
        {"key": k, "covenants": {"tests": [{"applies": True, "unit": u, "headroom": v}]}}
        for k, u, v in (("a", "x", "0"), ("b", "x", Decimal("0.5")), ("c", "%", "0"))
    ]
    rows.append({"key": "d", "covenants": None})
    between = {"op": "between", "min": "0", "max": "0.5", "unit": "x"}
    for node, keys in (
        ({"op": "eq", "value": 0}, "a"),
        ({"op": "in", "values": ["0.5"]}, "b"),
        ({"op": "is_missing"}, "cd"),
        (between, "ab"),
        (between | {"unit": "%"}, ""),
        (between | {"unit": "%", "includeMissing": True}, "cd"),
    ):
        matches = qe.evaluate_query(rows, {"filter": node | {"field": "covenant.headroom_x"}}).rows
        assert [item["key"] for item in matches] == list(keys)


@pytest.mark.parametrize("bound", [True, 1 << 53, "9007199254740992", "NaN", "Infinity", "1e1000"])
@pytest.mark.parametrize("op", ["eq", "in"])
def test_numeric_equality_rejects_invalid_operands(op: str, bound: object) -> None:
    args = {"values": [None, bound]} if op == "in" else {"value": bound}
    with pytest.raises(qe.QueryError, match=r"^(unsafe_integer|invalid_predicate)$"):
        qe.validate_query_spec({"filter": {"field": "rv.oas", "op": op, **args}})


@pytest.mark.parametrize(
    ("node", "keys"),
    [
        ({"op": "eq", "value": 2}, "a"),
        ({"op": "eq", "value": "2.0"}, "a"),
        ({"op": "eq", "value": 2, "includeMissing": True}, "adefghi"),
        ({"op": "in", "values": [2, 9], "includeMissing": True}, "abdefghi"),
        ({"op": "in", "values": [2, 9], "includeMissing": "true"}, "ab"),
        ({"op": "eq", "value": None}, "defghi"),
        ({"op": "in", "values": ["2.0", 9]}, "ab"),
        ({"op": "in", "values": ["NR", 9]}, "bdefghi"),
        ({"op": "is_missing"}, "defghi"),
        ({"op": "between", "min": 20, "includeMissing": True}, "cdefghi"),
    ],
)
def test_numeric_filters_agree_on_missing_values(node: dict[str, object], keys: str) -> None:
    rows = [
        {"key": k, "rv": {"oas": v}}
        for k, v in zip(
            "abcdefghi",
            ("2", "9", "20", "NaN", "Infinity", None, "NR", "", True),
            strict=True,
        )
    ]
    result = qe.evaluate_query(rows, {"filter": node | {"field": "rv.oas"}})
    assert [row["key"] for row in result.rows] == list(keys)


@pytest.mark.parametrize(("direction", "keys"), [("asc", "abcdefg"), ("desc", "cbadefg")])
def test_numeric_sort_orders_numbers_before_missing(direction: str, keys: str) -> None:
    values = ("2", "9", "20", "NaN", None, "NR", True)
    rows = [{"key": k, "rv": {"oas": v}} for k, v in zip("abcdefg", values, strict=True)]
    result = qe.evaluate_query(rows, {"sort": [{"field": "rv.oas", "dir": direction}]})
    assert [row["key"] for row in result.rows] == list(keys)


@pytest.mark.parametrize("column", ["Size", "Margin", "Coupon", "Mid", "Δ1D", "Δ1W", "Δ1M", "ΔYTD"])
def test_rv_numeric_columns_use_numeric_equality(column: str) -> None:
    rows = [{"key": "a", "rv": {column: "2"}}]
    node = {"field": f"rv.{column}", "op": "eq", "value": 2}
    assert qe.evaluate_query(rows, {"filter": node}).total_count == 1


def test_missing_sentinels_in_filters_and_sort() -> None:
    sentinels = (None, "", "NR", "Unclassified", "–", "B")
    rows = [
        {"key": str(i), "ratingBucket": value, "maturity": value}
        for i, value in enumerate(sentinels)
    ]
    for node in ({"op": "eq", "value": "BB"}, {"op": "in", "values": ["BB"]}):
        for flag, expected in ((True, tuple(rows[:-1])), ("false", ())):
            spec = {"filter": node | {"field": "rating.bucket", "includeMissing": flag}}
            assert qe.evaluate_query(rows, spec).rows == expected
    flag_row = {"key": "6", "ratingBucket": True, "maturity": True}
    for field in ("rating.bucket", "maturity"):
        for direction in ("asc", "desc"):
            spec = {"sort": [{"field": field, "dir": direction}]}
            result = qe.evaluate_query([*rows, flag_row], spec)
            assert result.rows == (rows[-1], *rows[:-1], flag_row)
    assert qe.build_meta(rows, rv_loaded=False)["rvLoaded"] is False
    assert qe.build_issuer_detail(rows, "0") == rows[0]


def test_rv_projection_preserves_retained_provenance_and_field_aliases() -> None:
    old, now = (datetime(2026, 12, day, tzinfo=UTC) for day in (1, 5))
    values = {
        "Sub-Group": "Vertical",
        "Quote Date": old.date(),
        "Currency": "EUR",
        "Size": Decimal(12),
        "OAS": Decimal(13),
        "Z-Spread": Decimal(30),
    }
    row = RvRow("Software", 2, {k: RvValue(v) for k, v in values.items()})
    headers = {"Size": "Size ($Mn)"}
    kept = TabRead(row.tab, "rows", (row,), headers, True, old, (), (), tab_kind="legacy_peer")
    fresh = replace(kept, kept=False, headers={"Size": "Size"}, tab_kind="universe")
    book = RvBookRead(now, (kept, fresh))
    stale, current = qe.rv_book_instruments(book, mapping={"Software": ("Technology", "Software")})
    assert (stale["size_currency"], current["size_currency"]) == ("USD", "EUR")
    assert (stale["tabKind"], current["tabKind"]) == ("legacy_peer", "universe")
    assert (stale["rv"]["oas"], stale["rv"]["z_spread"]) == (Decimal(13), Decimal(30))
    z_spread = {"field": "rv.zSpread", "op": "eq", "value": "30.0"}
    assert qe.evaluate_query([dict(stale, key="a")], {"filter": z_spread}).total_count == 1
    taxonomy = stale["taxonomy"]
    assert (taxonomy["l1"], taxonomy["match_state"]) == ("Technology", "stale")
    assert taxonomy["rv_snapshot_at"] == old.isoformat()
    assert current["taxonomy"]["rv_snapshot_at"] == now.isoformat()
    assert qe._field(stale, "taxonomy.subGroup", None) == "Vertical"
    for field in ("rv.quote_date", "rv.quoteDate"):
        assert qe._field(stale, field, None) == old.date().isoformat()
    with pytest.raises(qe.QueryError, match="^trace_not_found$") as error:
        qe.get_trace_page({}, "unknown")
    assert error.value.status == 404


@pytest.mark.parametrize(
    ("hint", "fallback", "expected"),
    [
        ("mn", "eur", "EUR"),
        ("Millions", "EUR", "EUR"),
        ("bn", "", None),
        ("€m", "USD", "EUR"),
        ("$m", "EUR", "USD"),
        ("£m", "EUR", "GBP"),
        ("CHFm", "EUR", "CHF"),
        ("GBP mn", "EUR", "GBP"),
        ("USDm", "EUR", "EUR"),
    ],
)
def test_rv_size_currency_uses_currency_hints(
    hint: str, fallback: str, expected: str | None
) -> None:
    now = datetime(2026, 12, 5, tzinfo=UTC)
    row = RvRow("T", 2, {"Currency": RvValue(fallback)})
    tab = TabRead("T", "rows", (row,), {"Size": f"Size ({hint})"}, False, now, (), ())
    assert qe.rv_book_instruments(RvBookRead(now, (tab,)))[0]["size_currency"] == expected


def test_instruments_mode_cohort_counts_issuers_not_tranches() -> None:
    from react_frontend.coverage_engine import service_projections as sp

    rows = [_ratio_row("a", 10, USD), _ratio_row("b", 50, USD), _ratio_row("c", 60, USD)]
    rows[2]["tranches"] = [{"key": f"figi:T{i}"} for i in range(5)]
    for instruments in (False, True):
        projected = list(sp.project_rows(rows, {"kind": "none"}, instruments))
        assert len(projected) == (7 if instruments else 3)
        stats = qe.evaluate_query(projected, SPEC).cohort_stats
        assert stats and stats.count == 3 and stats.median == Decimal(50)
    projected = list(sp.project_rows([rows[0], rows[2]], {"kind": "none"}, True))
    result = qe.evaluate_query(projected, SPEC)
    assert result.cohort_stats is None and result.cohort_qualifying_count == 2


def test_numeric_equality_honours_include_missing_like_the_text_path() -> None:
    rows = [{"key": "a", "ratingRank": 10}, {"key": "b", "ratingRank": 12}, {"key": "c"}]
    rows += [{"key": "d", "ratingRank": None}]
    node = {"field": "rating.rank", "op": "in", "values": [10, 11], "includeMissing": True}
    result = qe.evaluate_query(rows, {"filter": node})
    assert [row["key"] for row in result.rows] == ["a", "c", "d"]
    node = node | {"includeMissing": False}
    assert [r["key"] for r in qe.evaluate_query(rows, {"filter": node}).rows] == ["a"]
