"""Independent frozen answer key for PR 2C-2b: Unified Coverage Query Engine."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from react_frontend.coverage_engine import query_engine as qe


def _issuer(key: str, **kw: Any) -> dict[str, Any]:
    origin = kw.get("origin", "computed")
    sector = kw.get("sector", "Communications")
    ratios: dict[str, dict[str, Any]] = {}
    for pk, arg, kind, qtr in (
        ("FY:2024-Q4", "gm_24q4", "FY", "2024-Q4"),
        ("FY:2024-Q3", "gm_24q3", "FY", "2024-Q3"),
        ("FQ:2026-Q3", "gm_26q3", "FQ", "2026-Q3"),
    ):
        if (val := kw.get(arg)) is not None:
            ratios[pk] = {
                "gross_margin": Decimal(val),
                "origin": origin,
                "cohort_key": (kind, qtr, "consolidated", "percent", "USD"),
            }
    return {
        "key": key,
        "name": key.title(),
        "runState": kw.get("state", "Delivered"),
        "runSector": sector,
        "taxonomy": {"l1": sector, "l2": sector},
        "ratingRank": kw.get("rating_rank", 15),
        "ratios": ratios,
        "qualitativeText": kw.get("qual", ""),
        "instruments": [],
    }


def test_spec7_2_eleven_issuer_cohort_and_distressed_ordering() -> None:
    universe = [
        _issuer("alpha", rating_rank=14, gm_24q4="45.00"),
        _issuer("beta", rating_rank=15, gm_24q4="42.50", gm_26q3="43.00", origin="stated"),
        _issuer("gamma", rating_rank=16, gm_24q3="40.00"),
        _issuer("delta", rating_rank=16, gm_24q4="50.00", gm_26q3="48.00"),
        _issuer("epsilon", rating_rank=None, gm_24q4="41.00"),
        _issuer("zeta", sector="Technology", rating_rank=16, gm_24q4="55.00"),
        _issuer("eta", rating_rank=15, state="Unverified", gm_24q4="90.00"),
        _issuer("theta", rating_rank=17, gm_24q4="38.00"),
        _issuer("iota", rating_rank=18, gm_24q4="46.00"),
        _issuer("kappa", rating_rank=22),
        _issuer("lambda", rating_rank=23),
        _issuer("mu", rating_rank=21),
    ]
    spec = {
        "filter": {
            "op": "and",
            "children": [
                {"field": "taxonomy.l1", "op": "in", "values": ["Communications"]},
                {"field": "rating.rank", "op": "between", "min": 15, "max": 23},
            ],
        },
        "sort": [{"field": "rating.rank", "dir": "asc"}, {"field": "issuer.key", "dir": "asc"}],
        "cohortMetric": "gross_margin",
        "periodKey": "FY:2024-Q4",
        "page": {"offset": 0, "limit": 50},
    }
    res = qe.evaluate_query(universe, spec)
    keys = [row["key"] for row in res.rows]
    assert "alpha" not in keys and "epsilon" not in keys and "zeta" not in keys
    assert keys.index("beta") < keys.index("mu") < keys.index("kappa") < keys.index("lambda")
    assert res.excluded_counts["unverified"] == 1
    stats = res.cohort_stats
    assert stats is not None and stats.count == 4
    assert (stats.min, stats.q1, stats.median, stats.q3, stats.max) == (
        Decimal("38.00"),
        Decimal("40.25"),
        Decimal("44.25"),
        Decimal("48.00"),
        Decimal("50.00"),
    )
    assert qe.evaluate_query(universe, spec | {"periodKey": "FY:2024-Q3"}).cohort_stats is None
    assert qe.evaluate_query(universe, spec | {"periodKey": "FQ:2026-Q3"}).cohort_stats is None


def test_ast_bounds_safe_int_literal_search_and_paginated_trace() -> None:
    deep: dict[str, Any] = {"field": "issuer.key", "op": "eq", "value": "a"}
    for _ in range(5):
        deep = {"op": "and", "children": [deep]}
    with pytest.raises(qe.QueryError):
        qe.validate_query_spec({"filter": deep})
    with pytest.raises(qe.QueryError):
        qe.validate_query_spec(
            {
                "filter": {
                    "op": "and",
                    "children": [
                        {"field": "issuer.key", "op": "eq", "value": str(i)} for i in range(33)
                    ],
                }
            }
        )
    with pytest.raises(qe.QueryError):
        qe.validate_query_spec({"filter": {"field": "rating.rank", "op": "gt", "value": 1 << 53}})
    with pytest.raises(qe.QueryError):
        qe.validate_query_spec({"search": "x" * 201})

    universe = [
        _issuer(
            f"iss-{i:02d}",
            gm_24q4=str(30 + i),
            qual="Covenant (100%)+ regex-unsafe [test]" if i == 0 else "Other",
        )
        for i in range(51)
    ]
    res = qe.evaluate_query(
        universe,
        {
            "cohortMetric": "gross_margin",
            "periodKey": "FY:2024-Q4",
            "page": {"offset": 0, "limit": 10},
        },
    )
    assert res.total_count == 51 and len(res.rows) == 10 and res.cohort_trace_id is not None
    p1 = qe.get_trace_page(res.traces, res.cohort_trace_id, offset=0, limit=50)
    p2 = qe.get_trace_page(res.traces, res.cohort_trace_id, offset=50, limit=50)
    assert p1.total_operands == 51 and len(p1.operands) == 50 and len(p2.operands) == 1
    lit = qe.evaluate_query(universe, {"search": "(100%)+ [test]"})
    assert [r["key"] for r in lit.rows] == ["iss-00"]
