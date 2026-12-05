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


def test_rejects_blank_dotted_field_suffix() -> None:
    for field in ("cp1.ratio.", "cp2.factor.", "completeness.", "rv.", "cp1.ratio. "):
        with pytest.raises(qe.QueryError, match="^invalid_sort$"):
            qe.validate_query_spec({"sort": [{"field": field, "dir": "desc"}]})
        with pytest.raises(qe.QueryError, match="^invalid_field$"):
            qe.validate_query_spec({"filter": {"field": field, "op": "is_missing"}})


def _ratio_row(key: str, value: int, grain: an.CohortKey | None) -> qe.Row:
    cell: dict[str, object] = {"value": Decimal(value)}
    if grain is not None:
        cell["cohort_key"] = grain
    return {"key": key, "ratios": {PERIOD: {"gm": cell, "cohort_key": USD}}}


@pytest.mark.parametrize("grain", [("FQ", "2025-Q1", *USD[2:]), (None, None, *USD[2:])])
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
    for field in ("rating.bucket", "maturity"):
        for direction in ("asc", "desc"):
            spec = {"sort": [{"field": field, "dir": direction}]}
            assert qe.evaluate_query(rows, spec).rows == (rows[-1], *rows[:-1])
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
