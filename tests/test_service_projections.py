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
    assert sp.delta(r_unavail, r_unavail, "FY2025") == {"cp1.ratio.net_debt_to_ebitda": Decimal(0)}

    with pytest.raises(ValueError, match="sector"):
        sp.sector_matches({"runSector": "Tech"}, {"kind": "sector", "values": 123})
    with pytest.raises(ValueError, match="sector"):
        sp.sector_matches({"runSector": "Tech"}, {"kind": "sector", "values": "Tech and Media"})
    assert sp.sector_matches({"runSector": "Tech"}, {"kind": "sector", "values": ["Tech"]})

    res_t = sp.transform(
        {
            ("e", "net_leverage"): {
                "p0": {"value": Decimal(3), "unit": "x"},
                "p1": {"value": Decimal(1), "unit": "x"},
            }
        },
        ["p0", "p1"],
        {"transform": "indexed_100"},
        lambda _: "t1",
    )
    assert res_t["series"][0]["transformedValues"] == ["100.00", "33.33"]


def test_net_leverage_series_and_delta_aliases() -> None:
    live, legacy = "net_debt_to_ebitda", "net_leverage"
    metric, period = "cp1.ratio.net_lev", "FY2025"
    for key in (live, legacy):
        row = {"cp1": {"series": {key: [{"period": period, "value": "3.25"}]}}}
        assert sp.series_points(row, metric) == {period: Decimal("3.25")}
    short = {"cp1": {"ratio": {"net_lev": {"value": "3.25", "unit": "x"}}}}
    older = {"cp1": {"ratio": {legacy: {"value": "2.50", "unit": "x"}}}}
    assert sp.delta(short, older, None) == {f"cp1.ratio.{live}": Decimal("0.75")}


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


def test_currency_rv_fallback_is_limited_to_rv_fields() -> None:
    row = {"key": "a", "rv": {"Currency": "usd"}}
    assert sp._currency(row, "cp1.revenue", None, "millions") == ""
    assert sp._currency(row, "rv.Coupon", None, "percent") == "USD"
    assert sp._currency({**row, "currency": "eur"}, "cp1.revenue", None, "millions") == "EUR"
    assert sp._currency(row, "cp1.revenue", {"Currency": "gbp"}, "millions") == "GBP"


def _cell(value: str) -> dict[str, object]:
    return {"value": Decimal(value), "unit": "%"}


def _issuer(key: str, periods: dict[str, str]) -> dict[str, object]:
    ratios = {p: {"gross_margin": _cell(v)} for p, v in periods.items()}
    return {"key": key, "ratios": ratios, "cp1": {"ratio": next(reversed(ratios.values()))}}


def test_delta_without_period_compares_the_same_kind_and_end_quarter() -> None:
    a = _issuer("a", {"FY:2024-Q4": "42.00", "LTM:2025-Q1": "41.74"})
    b = _issuer("b", {"FY:2024-Q4": "55.00"})
    assert sp.delta(a, b, None) == {"cp1.ratio.gross_margin": Decimal("-13.00")}
    assert sp.delta_period(a, b, None) == ("FY:2024-Q4", None)
    only_ltm = _issuer("c", {"LTM:2025-Q1": "41.74"})
    assert sp.delta(only_ltm, b, None) == {}
    period, gap = sp.delta_period(only_ltm, b, None)
    assert period is None and gap and "common period" in gap


def test_default_series_periods_mix_kinds_in_chronological_order() -> None:
    observed = ["LTM:2025-Q1", "FY:2024-Q4", "FQ:2025-Q1", "FY:2023-Q4"]
    assert sp.default_periods(observed) == ["FY:2023-Q4", "FY:2024-Q4", "LTM:2025-Q1", "FQ:2025-Q1"]
    assert sp.default_periods(["FY24", "FY23"]) == ["FY24", "FY23"]
    with pytest.raises(ValueError, match="cannot be ordered"):
        sp.default_periods(["FY24", "FY:2023-Q4"])


def test_series_defaults_anchor_at_the_earliest_period_across_kinds() -> None:
    from react_frontend.coverage_engine import authz, service, snapshot_store

    periods = ["FQ:2025-Q1", "FY:2023-Q4", "FY:2024-Q4", "LTM:2025-Q1"]
    values = ("5", "10", "20", "30")
    points = [{"period": p, "value": Decimal(v)} for p, v in zip(periods, values, strict=True)]
    row = {"key": "A", "cp1": {"series": {"gross_margin": points}}}
    svc = service.CoverageService(
        ring=snapshot_store.SnapshotRing(history_revision_fn=lambda: 1),
        authorizer=authz.CoverageAuthorizer(None),
        key_builder=lambda _p: snapshot_store.SnapshotKey("l", None, 1, 1, "s", (), "g", "d", "w"),
        universe_builder=lambda _p: {"universe": [row], "periods": sorted(periods)},
    )
    prin = authz.Principal(None, "local_user")
    payload = {"entities": ["A"], "metrics": ["gross_margin"], "transform": "indexed_100"}
    data = svc.series(prin, payload)["data"]
    assert data["periods"] == ["FY:2023-Q4", "FY:2024-Q4", "LTM:2025-Q1", "FQ:2025-Q1"]
    assert data["anchorPeriod"] == "FY:2023-Q4"
    mixed = ["FY:2023-Q4", "FY:2024-Q4", "FQ:2025-Q1"]
    assert svc.series(prin, payload | {"periods": mixed})["data"]["periods"] == mixed


def test_delta_period_prefers_the_longer_duration_at_one_end_quarter() -> None:
    def issuer(*kinds: str) -> dict[str, object]:
        return {"ratios": {f"{kind}:2024-Q4": {"gross_margin": Decimal(1)} for kind in kinds}}

    for kinds in (("FY", "H", "FQ"), ("FQ", "H", "FY"), ("H", "FQ", "FY")):
        assert sp.delta_period(issuer(*kinds), issuer(*kinds), None) == ("FY:2024-Q4", None)
    assert sp.delta_period(issuer("H", "FQ"), issuer("FQ", "H"), None) == ("H:2024-Q4", None)
    assert sp.delta_period(issuer("FY", "FQ"), issuer("FQ:2025-Q1"), None)[0] is None


_DELTA_PERIOD_SCRIPT = """
from decimal import Decimal
from react_frontend.coverage_engine import service_projections as sp
kinds = ("FY", "LTM", "FQ")
row = {"ratios": {f"{k}:2024-Q4": {"gross_margin": Decimal(1)} for k in kinds}}
print(sp.delta_period(row, row, None))
"""


def test_delta_period_ties_prefer_ltm_over_fy_whatever_the_hash_seed() -> None:
    import os
    import subprocess
    import sys

    for seed in range(16):
        env = {**os.environ, "PYTHONHASHSEED": str(seed)}
        done = subprocess.run(
            [sys.executable, "-c", _DELTA_PERIOD_SCRIPT],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        assert done.stdout.strip() == "('LTM:2024-Q4', None)", f"seed {seed}"


def test_instrument_watchlist_lists_the_named_tranche_alone() -> None:
    legs = [{"key": f"figi:F{i}", "rv": {"FIGI": f"F{i}"}} for i in (1, 2, 3)]
    row = {"key": "iss", "rv": {"FIGI": "F1"}, "tranches": legs}
    for listed in ("F1", "F2", "F3"):
        got = list(sp.watchlist_rows([row], {"kind": "instruments", "items": [listed]}))
        assert [[leg["key"] for leg in r["tranches"]] for r in got] == [[f"figi:{listed}"]]
    by_key = {"kind": "instruments", "items": ["figi:F3"]}
    got = next(sp.watchlist_rows([row], by_key))
    assert [leg["key"] for leg in got["tranches"]] == ["figi:F3"]
    assert list(sp.watchlist_rows([row], {"kind": "instruments", "items": ["F9"]})) == []


# --- T2: projections read the one vocabulary ---------------------------------------------------


@pytest.mark.parametrize(
    "metric",
    [
        "net_leverage",
        "net_lev",
        "cp1.ratio.net_lev",
        "net_debt_to_ebitda",
        "cp1.ratio.net_leverage",
    ],
)
def test_series_points_find_one_series_under_every_spelling(metric: str) -> None:
    points = [{"period": "FY:2024-Q4", "value": "4.5"}]
    for stored in ("net_leverage", "net_debt_to_ebitda", "net_lev"):
        row = {"key": "a", "cp1": {"series": {stored: points}}}
        assert sp.series_points(row, metric) == {"FY:2024-Q4": Decimal("4.5")}


def test_series_points_refuse_an_unregistered_metric_by_name() -> None:
    with pytest.raises(qe.QueryError) as error:
        sp.series_points({"key": "a"}, "revenue")
    assert (error.value.code, error.value.detail) == ("unknown_field", "revenue")


def test_delta_keys_do_not_depend_on_the_alias_a_row_spells_a_field_with() -> None:
    a = {
        "key": "a",
        "rv": {"zSpread": Decimal(5), "Currency": "USD"},
        "units": {"rv.z_spread": "bps"},
    }
    b = {
        "key": "b",
        "rv": {"z_spread": Decimal(2), "Currency": "USD"},
        "units": {"rv.z_spread": "bps"},
    }
    assert sp.delta(a, b, None) == {"rv.z_spread": Decimal(3)}


def test_delta_still_enumerates_the_rows_own_unregistered_ratio_keys() -> None:
    a = {
        "key": "a",
        "cp1": {"ratio": {"working_capital": Decimal(5)}},
        "units": {"cp1.ratio.working_capital": "x"},
    }
    b = {
        "key": "b",
        "cp1": {"ratio": {"working_capital": Decimal(2)}},
        "units": {"cp1.ratio.working_capital": "x"},
    }
    assert sp.delta(a, b, None) == {"cp1.ratio.working_capital": Decimal(3)}


def test_csv_cell_reads_an_identifier_from_the_leg_by_its_row_keys() -> None:
    leg = {"key": "t", "bloomberg": "LN1", "figi": "F1"}
    assert sp.csv_cell(leg, "rv.bloomberg", None) == "LN1"
    assert sp.csv_cell(leg, "rv.Bloomberg", None) == "LN1"
    assert sp.csv_cell({"key": "t", "rv": {"FIGI": "F1"}}, "rv.figi", None) == "F1"
    assert sp.csv_cell({"key": "t"}, "rv.FIGI", None) is None


def test_unavailable_fields_list_every_non_live_id_with_its_reason() -> None:
    listed = {item["id"]: item["reason"] for item in sp.unavailable_fields()}
    assert listed["rec.final"] == "gated:W-02"
    assert listed["legacy:spread"].startswith("not_supplied:")
    assert "cp1.ratio.net_lev" not in listed


def test_require_supplied_names_the_field_and_its_gate() -> None:
    sp.require_supplied(["issuer.name", "cp1.ratio.net_lev"])
    with pytest.raises(qe.QueryError) as error:
        sp.require_supplied(["issuer.name", "rec.final"])
    assert (error.value.code, error.value.status) == ("field_not_available", 400)
    assert "rec.final" in error.value.detail and "gated:W-02" in error.value.detail


def test_series_period_text_is_converted_or_must_be_carried() -> None:
    carried = {"FY23"}
    assert sp.series_period("Q/2024-Q3", carried) == "FQ:2024-Q3"
    assert sp.series_period("FY:2024-Q4", carried) == "FY:2024-Q4"
    assert sp.series_period("FY23", carried) == "FY23"
    with pytest.raises(qe.QueryError) as error:
        sp.series_period("FY2025", carried)
    assert (error.value.code, error.value.detail) == ("unknown_period", "FY2025")


def test_compare_delta_needs_one_currency_when_neither_row_states_a_unit() -> None:
    """Pins `_field_unit`'s currency-free fallback for market figures: same currency, delta."""

    def row(key: str, currency: str | None, dm: int) -> dict[str, object]:
        base: dict[str, object] = {"key": key, "rv": {"mid_3y_dm": Decimal(dm)}}
        return base | ({"currency": currency} if currency else {})

    same = sp.delta(row("a", "USD", 300), row("b", "USD", 250), None)
    assert same == {"rv.mid_3y_dm": Decimal(50)}
    assert sp.delta(row("a", "USD", 300), row("b", "EUR", 250), None) == {}
    assert sp.delta(row("a", None, 300), row("b", None, 250), None) == {}


def test_instruments_mode_issuer_row_without_legs_carries_issuer_key() -> None:
    row = {"key": "iss-a", "name": "A"}
    (out,) = sp.project_rows([row], {"kind": "none"}, instruments=True)
    assert (out["key"], out["issuerKey"]) == ("iss-a", "iss-a") and "issuerKey" not in row
    (out,) = sp.project_rows([row], {"kind": "none"}, instruments=False)
    assert "issuerKey" not in out
    (out,) = sp.project_rows(
        [{"key": "figi:X", "issuerKey": "id:a"}], {"kind": "none"}, instruments=True
    )
    assert (out["key"], out["issuerKey"]) == ("figi:X", "id:a")
