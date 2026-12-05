"""Unit and security-invariant tests for Coverage service_projections (PR 2E-1a-2)."""

from __future__ import annotations

from decimal import Decimal

import pytest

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
