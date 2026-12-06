"""Unit and security-invariant tests for Coverage service_projections (PR 2E-1a-2)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from react_frontend.coverage_engine import query_engine as qe
from react_frontend.coverage_engine import service_projections as sp
from react_frontend.coverage_engine.snapshot_store import SnapshotEntry, SnapshotKey


def _entry(payload: dict[str, object]) -> SnapshotEntry:
    key = SnapshotKey("l", None, 1, 1, "s", (), "g", "2026-12-05T12", "w")
    return SnapshotEntry("r1", key, 1.0, "2026-12-05T12:00:00Z", 1, payload)


def test_namespace_isolation_and_complete_none_clearing() -> None:
    row = {
        "key": "iss-00",
        "creditScore": 2,
        "status": "proposed",
        "referenceKey": "CLO",
        "valuationScore": 3,
        "chosenInstrumentId": "tr-1",
        "finalRecommendation": "Modest OW",
        "recommendations": {
            "run:run-a:fund1": {"finalRecommendation": "Strong OW"},
            "standing:CLO": {"finalRecommendation": "MW"},
        },
        "tranches": [
            {
                "key": "tr-1",
                "recommendations": {"run:run-a:fund1": {"finalRecommendation": "Strong OW"}},
            }
        ],
    }
    assert "finalRecommendation" not in sp.recommended(
        row, {"kind": "standing", "key": "run:run-a:fund1"}
    )
    assert "finalRecommendation" not in sp.recommended(
        row,
        {
            "kind": "watchlist",
            "watchlistId": "wl-b",
            "key": "run:run-a:fund1",
            "runFolder": "run-a",
        },
    )
    cleared = sp.recommended(row, {"kind": "none"})
    for field in (
        "status",
        "referenceKey",
        "valuationScore",
        "chosenInstrumentId",
        "finalRecommendation",
    ):
        assert field not in cleared
    assert cleared["creditScore"] == 2
    assert "recommendations" not in cleared["tranches"][0]

    standing_pick = sp.recommended(row, {"kind": "standing", "key": "CLO"})
    assert standing_pick["finalRecommendation"] == "MW"
    assert (
        list(
            sp.portfolio_rows(
                [{"key": "iss-00"}],
                _entry({"portfolioMembers": {"run:run-a:fund1": ["iss-00"]}}),
                {"kind": "portfolio", "portfolioScope": "standing", "key": "run:run-a:fund1"},
            )
        )
        == []
    )


def test_instrument_expansion_deltas_sector_validation_and_exact_rounding() -> None:
    issuer_with_legs = {
        "key": "iss-00",
        "currency": "USD",
        "rv": {"mid_3y_dm": Decimal(300), "bloomberg": "ISS0", "figi": "FIGI0"},
        "tranches": [
            {"key": "tr-1", "rv": {"mid_3y_dm": Decimal(450), "figi": "FIGI1"}},
            {"key": "tr-2", "rv": {"mid_3y_dm": Decimal(500), "figi": "FIGI2"}},
        ],
    }
    legs = list(sp.project_rows([issuer_with_legs], {"kind": "none"}, instruments=True))
    assert [leg["key"] for leg in legs] == ["tr-1", "tr-2"]
    assert [leg["rv"]["mid_3y_dm"] for leg in legs] == [Decimal(450), Decimal(500)]
    assert (
        list(
            sp.project_rows([{"key": "empty", "tranches": []}], {"kind": "none"}, instruments=True)
        )
        == []
    )

    r_usd = {"key": "u", "currency": "USD", "rv": {"mid_3y_dm": Decimal(300)}}
    r_eur = {"key": "e", "currency": "EUR", "rv": {"mid_3y_dm": Decimal(200)}}
    assert sp.delta(r_usd, r_eur, None) == {}
    r_no_unit_a = {"key": "a", "cp1": {"ratio": {"gross_margin": Decimal("0.59")}}}
    r_no_unit_b = {"key": "b", "cp1": {"ratio": {"gross_margin": Decimal(59)}}}
    assert sp.delta(r_no_unit_a, r_no_unit_b, None) == {}

    r_unavail = {
        "key": "a",
        "cp1": {"ratios": "unavailable"},
        "ratios": {"FY2025": {"net_leverage": Decimal("4.5")}},
        "units": {"cp1.ratio.net_leverage": "x"},
    }
    assert sp.delta(r_unavail, r_unavail, "FY2025") == {"cp1.ratio.net_leverage": Decimal(0)}

    with pytest.raises(ValueError, match="sector"):
        sp.sector_matches({"runSector": "Tech"}, {"kind": "sector", "values": 123})
    with pytest.raises(ValueError, match="sector"):
        sp.sector_matches({"runSector": "Tech"}, {"kind": "sector", "values": "Tech and Media"})
    assert sp.sector_matches({"runSector": "Tech"}, {"kind": "sector", "values": ["Tech"]})

    res_t = sp.transform(
        {("e", "m"): {"p0": Decimal(3), "p1": Decimal(1)}},
        ["p0", "p1"],
        {"transform": "indexed_100"},
        lambda _: "t1",
    )
    assert res_t["series"][0]["transformedValues"] == ["100.00", "33.33"]


def test_instrument_projection_checks_deadline_before_each_leg(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = {
        "key": "issuer",
        "tranches": [
            {"key": "leg-1", "rv": {"mid_3y_dm": Decimal(450)}},
            {"key": "leg-2", "rv": {"mid_3y_dm": Decimal(500)}},
        ],
    }
    original = sp.recommended
    projected: list[str] = []
    checks = 0

    def check_deadline() -> None:
        nonlocal checks
        checks += 1
        if checks == 2:
            raise RuntimeError("simulated deadline")

    def recommended(row: dict[str, object], ref: dict[str, str], instruments: bool = False):
        if row.get("key") in ("leg-1", "leg-2"):
            projected.append(str(row["key"]))
        return original(row, ref, instruments)

    monkeypatch.setattr(sp, "check_deadline", check_deadline, raising=False)
    monkeypatch.setattr(sp, "recommended", recommended)
    with pytest.raises(RuntimeError, match="simulated deadline"):
        list(sp.project_rows([source], {"kind": "none"}, instruments=True))
    assert projected == ["leg-1"]

    monkeypatch.setattr(sp, "check_deadline", lambda: None)
    projected.clear()
    assert [row["key"] for row in sp.project_rows([source], {"kind": "none"}, True)] == [
        "leg-1",
        "leg-2",
    ]
    assert projected == ["leg-1", "leg-2"]


def test_round3_measures_tuples_parent_rv_and_rec() -> None:
    wc = {"cp1.ratio.working_capital": "millions"}
    r_wc = {"working_capital": Decimal(250)}
    u_wc = {"key": "a", "currency": "USD", "units": wc, "cp1": {"ratio": r_wc}}
    e_wc = dict(u_wc, key="b", currency="EUR", cp1={"ratio": {"working_capital": Decimal(100)}})
    assert sp.delta(u_wc, e_wc, None) == {}
    assert sp.delta(u_wc, dict(u_wc, key="c", currency=None), None) == {}
    u2 = dict(u_wc, key="d", cp1={"ratio": {"working_capital": Decimal(100)}})
    assert sp.delta(u_wc, u2, None) == {"cp1.ratio.working_capital": Decimal(150)}
    gm = {"cp1.ratio.gross_margin": "%"}
    u_gm = {"key": "a", "currency": "USD", "units": gm, "cp1": {"ratio": {"gross_margin": 54}}}
    e_gm = dict(u_gm, key="b", currency="EUR", cp1={"ratio": {"gross_margin": 45}})
    assert sp.delta(u_gm, e_gm, None) == {"cp1.ratio.gross_margin": Decimal(9)}
    c1 = {"key": "a", "rv": {"Coupon": Decimal("0.59"), "Currency": "USD"}}
    c2 = {"key": "b", "rv": {"Coupon": Decimal(59), "Currency": "USD"}}
    assert sp.delta(c1, c2, None) == {}
    cu = {"rv.Coupon": "%"}
    c2u = {"key": "b", "rv": {"Coupon": Decimal("0.09"), "Currency": "USD"}, "units": cu}
    assert sp.delta(dict(c1, units=cu), c2u, None) == {"rv.Coupon": Decimal("0.5")}
    rm = {"standing:CLO": {"finalRecommendation": "OW"}}
    leg = {"key": "t1", "Bloomberg": "BB", "figi": "F", "recommendations": rm}
    tup = sp.recommended({"key": "i", "tranches": (leg,)}, {"kind": "none"})
    assert set(tup["tranches"][0]) == {"key"}
    ts = [{"key": "T1", "quoteDate": "2026-12-01"}, {"mid_3y_dm": Decimal(400)}]
    rows = [{"key": "iss", "rv.quote_date": "2026-11-01", "tranches": ts}]
    legs = list(sp.project_rows(rows, {"kind": "none"}, instruments=True))
    assert legs[0]["quoteDate"] == "2026-12-01" and "rv.quote_date" not in legs[0]
    assert "rv.quote_date" not in legs[1] and legs[1]["key"] == "iss:1"
    r0 = {"key": "A", "rec": {"valuation_score": 3, "final": "MW"}, "rec.final": "MW"}
    rec_row = sp.recommended(r0, {"kind": "none"})
    assert "rec" not in rec_row and "rec.final" not in rec_row
    flt = {"op": "eq", "field": "rec.valuation_score", "value": 3}
    assert qe.evaluate_query([rec_row], qe.validate_query_spec({"filter": flt})).total_count == 0
