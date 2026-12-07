"""Independent answer key for coverage wiring T2: engine and service refusals."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_coverage_service_answer_key import _make_service

from react_frontend.coverage_engine import query_engine as qe
from react_frontend.coverage_engine.service import CoverageService

_PAGE = {"offset": 0, "limit": 50}


def _row(key: str = "alpha") -> dict[str, Any]:
    return {
        "key": key,
        "name": key.title(),
        "runState": "Delivered",
        "runSector": "Communications",
        "taxonomy": {"l1": "Communications", "l2": "Communications"},
        "ratingRank": 15,
        "ratios": {},
        "qualitativeText": "",
        "instruments": [],
    }


def _leaf(field: str, op: str = "eq", value: Any = "x") -> dict[str, Any]:
    return {"field": field, "op": op, "value": value}


def _spec(**kw: Any) -> dict[str, Any]:
    return {"page": dict(_PAGE), **kw}


def _refused(spec: dict[str, Any], code: str) -> None:
    with pytest.raises(qe.QueryError) as err:
        qe.evaluate_query([_row()], spec)
    assert err.value.code == code
    assert err.value.status == 400


def test_engine_unknown_ratio_field() -> None:
    _refused(_spec(filter=_leaf("cp1.ratio.nope", "gte", 1)), "unknown_field")


@pytest.mark.parametrize("period", ["FY2025", "Q:2024-Q3", "YTD/2024-Q3"])
def test_engine_unknown_period(period: str) -> None:
    _refused(_spec(periodKey=period, cohortMetric="gross_margin"), "unknown_period")


def test_engine_unknown_cohort_metric() -> None:
    _refused(_spec(cohortMetric="gm"), "unknown_field")


def test_engine_trend_not_supported() -> None:
    _refused(_spec(trend={"window": 4}), "trend_not_supported")


def test_engine_instrument_match_mode_unruled_in_issuers_mode() -> None:
    spec = _spec(
        mode="issuers",
        instrumentMatchMode="same_tranche",
        filter=_leaf("rv.mid_3y_dm", "gte", 100),
    )
    _refused(spec, "instrument_match_mode_unruled")


def test_engine_instrument_match_mode_accepted_in_instruments_mode() -> None:
    spec = _spec(
        mode="instruments",
        instrumentMatchMode="same_tranche",
        filter=_leaf("rv.mid_3y_dm", "gte", 100),
    )
    qe.evaluate_query([_row()], spec)


def test_engine_instrument_match_mode_accepted_with_run_state_only() -> None:
    spec = _spec(
        mode="issuers",
        instrumentMatchMode="same_tranche",
        filter=_leaf("run.state", "eq", "Delivered"),
    )
    qe.evaluate_query([_row()], spec)


def test_engine_tranche_key_requires_instruments_mode() -> None:
    _refused(
        _spec(mode="issuers", filter=_leaf("tranche.key", "eq", "t1")),
        "field_requires_instruments_mode",
    )


def test_engine_accepts_legacy_spread_filter() -> None:
    qe.evaluate_query([_row()], _spec(filter=_leaf("legacy:spread", "gte", 1)))


def _service_query(svc: CoverageService, principal: Any, filt: dict[str, Any]) -> Any:
    return svc.query(
        principal,
        {
            "recommendationReference": {"kind": "none"},
            "page": dict(_PAGE),
            "filter": filt,
        },
    )


@pytest.mark.parametrize(
    "filt",
    [
        _leaf("legacy:spread", "gte", 1),
        _leaf("rec.final", "eq", "Buy"),
        _leaf("trend.direction", "eq", "up"),
        _leaf("rv.tenor_bucket", "eq", "3Y"),
    ],
    ids=["legacy:spread", "rec.final", "trend.direction", "rv.tenor_bucket"],
)
def test_service_field_not_available(tmp_path: Path, filt: dict[str, Any]) -> None:
    svc, _store, _hist, ctx = _make_service(tmp_path)
    with pytest.raises(qe.QueryError) as err:
        _service_query(svc, ctx["p_a"], filt)
    assert err.value.code == "field_not_available"
    assert err.value.status == 400


def test_service_series_unknown_period(tmp_path: Path) -> None:
    svc, _store, _hist, ctx = _make_service(tmp_path)
    with pytest.raises(qe.QueryError) as err:
        svc.series(
            ctx["p_a"],
            {"entities": ["iss-00"], "metrics": ["net_leverage"], "periods": ["FY2025"]},
        )
    assert err.value.code == "unknown_period"
    assert err.value.status == 400


def test_service_meta_unavailable_fields(tmp_path: Path) -> None:
    svc, _store, _hist, ctx = _make_service(tmp_path)
    unavailable = svc.meta(ctx["p_a"])["data"]["unavailableFields"]
    text = repr(unavailable)
    assert "rec.final" in text
    assert "legacy:spread" in text


def test_service_query_default_instrument_basis(tmp_path: Path) -> None:
    svc, _store, _hist, ctx = _make_service(tmp_path)
    res = svc.query(
        ctx["p_a"],
        {"recommendationReference": {"kind": "none"}, "page": dict(_PAGE)},
    )
    assert res["data"]["instrumentBasis"] == "representative_tranche"
