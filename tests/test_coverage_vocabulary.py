"""Implementer tests for `deploy_workflow.coverage_vocabulary` (T1).

The answer key is `tests/test_coverage_vocabulary_answer_key.py`. These tests hold the registry to
its sources (the drift tests), the alias rows, the codec and the full supply table. Each task Tn
that makes live rows carry a value flips its own `gated:Tn` entries here.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Mapping
from datetime import date

import pytest

from deploy_vii.inputs import portfolio_export as workbook
from deploy_workflow import coverage_vocabulary as cv
from deploy_workflow import cp2_scorecard, rv_book
from deploy_workflow.accounts import screens_v2
from deploy_workflow.accounts.screens import ScreenError
from deploy_workflow.coverage_vocabulary import (
    FieldSpec,
    UnknownField,
    UnknownPeriod,
    fields,
    from_v1,
    group_id,
    period_key,
    resolve,
    resolve_metric,
    row_record,
    to_v1,
)
from deploy_workflow.sector_taxonomy import TaxonomyClassification
from react_frontend import screens as v1_screens
from react_frontend.coverage_engine import query_engine, statements
from react_frontend.coverage_typed import OLDER_CHART_TO_TYPED

# --- alias rows of section 3.1 --------------------------------------------------

ALIASES = [
    ("cp1.ratio.net_debt_to_ebitda", "cp1.ratio.net_lev"),
    ("cp1.ratio.net_leverage", "cp1.ratio.net_lev"),
    ("cp1.ratio.total_debt_to_ebitda", "cp1.ratio.gross_lev"),
    ("cp1.ratio.gross_leverage", "cp1.ratio.gross_lev"),
    ("cp1.ratio.ebitda_to_cash_interest", "cp1.ratio.int_cov"),
    ("cp1.ratio.interest_cover", "cp1.ratio.int_cov"),
    ("rv.zSpread", "rv.z_spread"),
    ("rv.size", "rv.Size"),
    ("rv.quote_date", "rv.quoteDate"),
    ("rv.bloomberg", "rv.Bloomberg"),
    ("rv.figi", "rv.FIGI"),
    ("rv.company", "rv.Company"),
    ("rv.sub-sector", "rv.Sub-Sector"),
    ("legacy:dm", "rv.mid_3y_dm"),
    ("legacy:yield", "rv.mid_ytm"),
    ("legacy:cp-1/coverage-data/net-leverage", "cp1.ratio.net_lev"),
    ("legacy:cp-1/leverage/net-debt-ebitda", "cp1.ratio.net_lev"),
    ("legacy:cp-1/coverage-data/gross-leverage", "cp1.ratio.gross_lev"),
    ("legacy:cp-1/leverage/total-debt-ebitda", "cp1.ratio.gross_lev"),
    ("legacy:cp-1/coverage-data/interest-cover", "cp1.ratio.int_cov"),
    ("legacy:cp-1/interest-cover/ebitda-cash-interest", "cp1.ratio.int_cov"),
]


@pytest.mark.parametrize(("given", "canonical"), ALIASES)
def test_alias_rows_resolve(given: str, canonical: str) -> None:
    assert resolve(given).id == canonical


def test_oas_and_z_spread_never_alias_each_other() -> None:
    assert resolve("rv.oas").id == "rv.oas"
    assert resolve("rv.z_spread").id == "rv.z_spread"
    assert all("rv.oas" not in s.aliases for s in fields() if s.id == "rv.z_spread")
    assert all("rv.z_spread" not in s.aliases for s in fields() if s.id == "rv.oas")


def test_every_canonical_id_resolves_to_itself() -> None:
    assert all(resolve(s.id) is s for s in fields())


def test_ids_and_aliases_are_unique() -> None:
    seen = [s.id for s in fields()] + [a for s in fields() for a in s.aliases]
    assert len(seen) == len(set(seen))


@pytest.mark.parametrize(
    "text",
    [
        "cp1.ratio.nope",
        "legacy:cp-1/coverage-data/revenue",
        "",
        "rv.",
        "taxonomy.l9",
        " issuer.key",
        "cp2.factor.Nope",
    ],
)
def test_unknown_field_carries_the_text(text: str) -> None:
    with pytest.raises(UnknownField) as caught:
        resolve(text)
    assert isinstance(caught.value, ValueError)
    assert str(caught.value) == text


def test_resolve_metric_error_carries_the_text_as_sent() -> None:
    with pytest.raises(UnknownField) as caught:
        resolve_metric("gm")
    assert str(caught.value) == "gm"
    with pytest.raises(UnknownField) as caught:
        resolve_metric("rv.oas")
    assert str(caught.value) == "rv.oas"


def test_resolve_metric_accepts_the_prefixed_form() -> None:
    assert resolve_metric("cp1.ratio.gross_margin").id == "cp1.ratio.gross_margin"


# --- codec ------------------------------------------------------------------------

FIVE = ("cp-1/coverage-data/net-leverage", "cp-1/coverage-data/gross-leverage",
        "cp-1/coverage-data/interest-cover", "dm", "yield")  # fmt: skip
UNKNOWN = ("spread", "cp-1/coverage-data/revenue", "legacy:x")


@pytest.mark.parametrize("column", [False, True])
@pytest.mark.parametrize("v1", [*FIVE, *UNKNOWN])
def test_codec_round_trip_from_v1(v1: str, column: bool) -> None:
    assert to_v1(from_v1(v1, column=column), column=column) == v1


# The five ids of the screen store, as the store wrote them before the vocabulary existed.
STORED_FIELDS = {
    "cp-1/coverage-data/net-leverage": "cp1.ratio.net_lev",
    "cp-1/coverage-data/gross-leverage": "cp1.ratio.gross_lev",
    "cp-1/coverage-data/interest-cover": "cp1.ratio.int_cov",
    "dm": "rv.mid_3y_dm",
    "yield": "rv.mid_ytm",
}
STORED_COLUMNS = {
    "fact:cp-1/coverage-data/net-leverage": "cp1.ratio.net_lev",
    "fact:cp-1/coverage-data/gross-leverage": "cp1.ratio.gross_lev",
    "fact:cp-1/coverage-data/interest-cover": "cp1.ratio.int_cov",
    "mkt:dm": "rv.mid_3y_dm",
    "mkt:yield": "rv.mid_ytm",
}


@pytest.mark.parametrize("column", [False, True])
def test_codec_round_trip_to_v1(column: bool) -> None:
    table = STORED_COLUMNS if column else STORED_FIELDS
    for v2 in (*table.values(), "legacy:spread"):
        assert from_v1(to_v1(v2, column=column), column=column) == v2


def test_codec_equals_the_stored_tables() -> None:
    for v1, v2 in STORED_FIELDS.items():
        assert from_v1(v1) == v2
    for v1, v2 in STORED_COLUMNS.items():
        assert from_v1(v1, column=True) == v2
    for v1 in (*UNKNOWN, "dm:x", "mkt:spread", "fact:dm"):
        assert from_v1(v1) == f"legacy:{v1}"
        assert from_v1(v1, column=True) == f"legacy:{v1}"


def test_screens_v2_codec_is_the_vocabulary_codec() -> None:
    for v1, v2 in STORED_FIELDS.items():
        assert screens_v2._field(v1) == v2
        assert screens_v2._legacy_field(v2) == v1
    for v1, v2 in STORED_COLUMNS.items():
        assert screens_v2._field(v1, column=True) == v2
        assert screens_v2._legacy_field(v2, column=True) == v1
    assert screens_v2._field("spread") == "legacy:spread"
    assert screens_v2._legacy_field("legacy:spread") == "spread"


def test_codec_is_exactly_the_five_ids() -> None:
    mapped = {s.id for s in fields() if s.v1_column}
    assert mapped == set(STORED_FIELDS.values())


def test_to_v1_refuses_a_non_legacy_id_outside_the_five() -> None:
    for text in ("run.state", "rv.oas", "dm", "cp1.ratio.gross_margin", ""):
        with pytest.raises(UnknownField) as caught:
            to_v1(text)
        assert str(caught.value) == text
        with pytest.raises(UnknownField):
            to_v1(text, column=True)
    assert to_v1("legacy:x") == "x"


def test_codec_never_raises() -> None:
    for text in ("", "   ", "legacy:", "Δ", "x" * 500):
        assert to_v1(from_v1(text)) == text


# --- drift against sources ----------------------------------------------------------

RENAMES = {
    "total_debt_to_ebitda": "gross_lev",
    "net_debt_to_ebitda": "net_lev",
    "ebitda_to_cash_interest": "int_cov",
}


def test_cp1_ratio_set_equals_statements() -> None:
    expected = {RENAMES.get(metric, metric) for metric in statements._RATIOS}
    assert {s.id.removeprefix("cp1.ratio.") for s in fields() if s.periodic} == expected


def test_cp1_ratio_row_keys_start_with_the_statements_key() -> None:
    for metric in statements._RATIOS:
        spec = resolve(f"cp1.ratio.{RENAMES.get(metric, metric)}")
        assert spec.row_keys[0] == metric
        assert spec.unit == statements._RATIOS[metric][2]


def test_cp1_stated_only_ratios_match_statements() -> None:
    stated = {m for m in statements._RATIOS if m in statements._STATED_ONLY}
    assert {RENAMES[m] for m in stated} == {
        s.id.removeprefix("cp1.ratio.") for s in fields() if "stated only" in s.source
    }


def test_cp2_factors_equal_scorecard() -> None:
    names = {s.id.removeprefix("cp2.factor.") for s in fields() if s.id.startswith("cp2.factor.")}
    assert names == set(cp2_scorecard.FACTORS)
    assert len(names) == len(cp2_scorecard.FACTORS)


def _rv_key(header: str) -> str:
    if header in rv_book.PRICING_HEADERS:
        return header.lower().replace(" ", "_").replace("-", "_")
    return {"Quote Date": "quoteDate"}.get(header, header)


def test_rv_covers_row_columns_with_numbers_equal_to_numeric() -> None:
    rv = {s.row_keys[0]: s for s in fields() if s.row_path == "rv"}
    for header in rv_book._ROW_COLUMNS:
        assert _rv_key(header) in rv, header
    numeric = {_rv_key(h) for h in rv_book._ROW_COLUMNS if h in rv_book._NUMERIC}
    assert {key for key, s in rv.items() if s.kind == "number"} == numeric


# The aliases the query engine read rows by before the vocabulary replaced its table.
ENGINE_ALIASES = {
    "deskGroup": "desk_group",
    "subGroup": "sub_group",
    "quote_date": "quoteDate",
    "zSpread": "z_spread",
    "net_lev": "net_leverage",
    "bloomberg": "Bloomberg",
    "figi": "FIGI",
}


def test_former_engine_aliases_are_row_keys_of_one_spec() -> None:
    for key, alias in ENGINE_ALIASES.items():
        assert any(key in s.row_keys and alias in s.row_keys for s in fields()), (key, alias)


def test_query_engine_rv_pricing_keys_match() -> None:
    for header, key in query_engine._RV_PRICING.items():
        assert resolve(f"rv.{key}").row_keys[0] == key, header


def test_screens_v2_lists_equal_v1_filters() -> None:
    expected = {**screens_v2._LISTS, "completeness.signal_7d": "news7d"}
    assert {s.id: s.v1_filter for s in fields() if s.v1_filter} == expected
    assert screens_v2._LISTS == {
        "run.state": "state",
        "run.sector": "sector",
        "taxonomy.l1": "sectorL1",
        "taxonomy.l2": "sectorL2",
        "rating.bucket": "rating",
        "rv.tenor_bucket": "tenor",
        "run.pathway": "pathway",
    }


def test_screens_v2_rating_basis_equals_v1_basis() -> None:
    assert {s.id: s.v1_basis for s in fields() if s.v1_basis} == screens_v2._RATINGS
    assert screens_v2._RATINGS == {
        "rating.bucket": "composite",
        "rating.moodys": "moodys",
        "rating.sp": "sp",
        "rating.fitch": "fitch",
    }


def test_legacy_ids_are_registered_in_react_frontend() -> None:
    same = {s.v1_same_measure for s in fields() if s.v1_same_measure}
    assert same <= set(OLDER_CHART_TO_TYPED)
    assert same <= v1_screens.ENDPOINT_RULE_FIELDS
    plain = {s.v1_column.partition(":")[2] for s in fields() if s.v1_column}
    assert {p for p in plain if p.startswith("cp-1/")} <= v1_screens.ENDPOINT_RULE_FIELDS
    assert {"dm", "yield"} <= set(v1_screens.MARKET_MEASURES)
    assert "spread" in v1_screens.MARKET_MEASURES


def test_tranche_fields_are_every_rv_field_and_the_bound_columns() -> None:
    bound = {s.id for s in fields() if s.tranche_bound}
    assert {s.id for s in fields() if s.id.startswith("rv.")} <= bound
    assert {"rating.rank", "rating.bucket", "rating.moodys", "rating.sp", "rating.fitch",
            "maturity", "asset_class"} <= bound  # fmt: skip


# --- row reading ---------------------------------------------------------------------


def test_row_record_reads_the_first_key_present() -> None:
    row = {"rv": {"zSpread": 5}}
    assert row_record(row, resolve("rv.z_spread"), None) == 5
    assert row_record({"rv": {"z_spread": 6, "zSpread": 5}}, resolve("rv.z_spread"), None) == 6


def test_row_record_missing_is_none() -> None:
    assert row_record({}, resolve("rv.bid"), None) is None
    assert row_record({"rv": "text"}, resolve("rv.bid"), None) is None
    assert row_record({}, resolve("issuer.name"), None) is None


def test_row_record_size_reads_lower_case_key() -> None:
    assert row_record({"rv": {"size": "7"}}, resolve("rv.Size"), None) == "7"


def test_row_record_dotted_row_key_wins_like_query_engine() -> None:
    row = {"rv.quote_date": "2026-11-01", "rv": {"quoteDate": "2020-01-01"}}
    assert row_record(row, resolve("rv.quoteDate"), None) == "2026-11-01"


def test_row_record_ratio_latest_and_periodic_paths() -> None:
    spec = resolve("cp1.ratio.gross_margin")
    latest = {"cp1": {"ratio": {"gross_margin": 1}, "ratios": {"FY:2024-Q4": {"gross_margin": 2}}}}
    assert row_record(latest, spec, None) == 1
    assert row_record(latest, spec, "") == 1
    assert row_record(latest, spec, "FY:2024-Q4") == 2
    assert row_record(latest, spec, "FY:2023-Q4") is None
    assert row_record({"ratios": {"FY:2024-Q4": {"gross_margin": 3}}}, spec, "FY:2024-Q4") == 3
    assert row_record({}, spec, None) is None
    assert row_record({}, spec, "FY:2024-Q4") is None


def test_row_record_factor_and_taxonomy_and_flags() -> None:
    row = {"factors": {"Market position": 2}, "taxonomy": {"sub_group": "x"},
           "completeness": {"report": True}}  # fmt: skip
    assert row_record(row, resolve("cp2.factor.Market position"), None) == 2
    assert row_record(row, resolve("taxonomy.subGroup"), None) == "x"
    assert row_record(row, resolve("completeness.report"), None) is True


def test_row_record_computed_fields_are_not_on_rows() -> None:
    assert row_record({"x": 1}, resolve("bench.oas"), None) is None


# --- period grammars ---------------------------------------------------------------


def test_period_round_trip_over_every_kind() -> None:
    for stored, key in (("FY", "FY"), ("LTM", "LTM"), ("Q", "FQ"), ("H", "H"), ("9M", "9M")):
        assert period_key(f"{stored}/2025-Q2") == f"{key}:2025-Q2"
        assert group_id(f"{key}:2025-Q2") == f"{stored}/2025-Q2"
        assert group_id(f"{stored}/2025-Q2") == f"{stored}/2025-Q2"
        assert period_key(f"{key}:2025-Q2") == f"{key}:2025-Q2"


@pytest.mark.parametrize(
    "text", ["FY/2024-Q4\n", "FY/２０２４-Q4", "Q1", "FY:2024-Q4 ", "fy/2024-Q4"]
)
def test_periods_refuse_near_misses(text: str) -> None:
    for fn in (period_key, group_id):
        with pytest.raises(UnknownPeriod) as caught:
            fn(text)
        assert str(caught.value) == text


# --- units, display places, modes ------------------------------------------------------


def test_units_and_places() -> None:
    assert resolve("rv.oas").unit == "bps" and resolve("rv.oas").display_places == 1
    assert resolve("cp1.ratio.gross_margin").unit == "%"
    assert resolve("cp1.ratio.gross_margin").display_places == 2
    assert resolve("rv.Size").unit == "money"
    assert resolve("rv.Margin").unit is None and resolve("rv.Coupon").unit is None
    assert resolve("cp2.factor.Scale").unit == "level"
    assert resolve("rating.rank").unit == "rank"
    for span in ("1D", "1W", "1M", "3M", "6M", "1YR", "YTD"):
        assert resolve(f"rv.Δ{span}").unit == "pts"
        assert resolve(f"rv.Δ{span}").kind == "number"


def test_kinds() -> None:
    assert resolve("rating.rank").kind == "integer"
    assert resolve("rv.quoteDate").kind == "date"
    assert resolve("maturity").kind == "date"
    assert resolve("completeness.report").kind == "flag"
    assert resolve("rec.credit_score").kind == "integer"
    assert all(s.kind in ("number", "integer", "string", "date", "flag") for s in fields())
    assert all(s.unit in (None, "%", "x", "bps", "pts", "money", "level", "rank") for s in fields())


def test_modes_and_export() -> None:
    instruments = {s.id for s in fields() if tuple(s.modes) == ("instruments",)}
    assert instruments == {
        *("tranche.key", "tranche.identity", "rv.Bloomberg", "rv.FIGI"),
        *("rv.Peer 3Y DM", "rv.DM vs Peer", "rv.Peer Basis", "rv.RV Signal"),
    }
    assert {s.id for s in fields() if not s.export} == {
        "issuer.key",
        "tranche.key",
        "tranche.identity",
    }
    assert all(tuple(s.modes) in (("issuers", "instruments"), ("instruments",)) for s in fields())


def test_fields_is_a_tuple_of_specs() -> None:
    assert isinstance(fields(), tuple) and all(isinstance(s, FieldSpec) for s in fields())
    assert cv.fields() is cv.fields()


# --- the full supply table ---------------------------------------------------------------

GATED = {
    "rating.moodys": "gated:T4",
    "rating.sp": "gated:T4",
    "rating.fitch": "gated:T4",
    "maturity": "gated:T4",
    "asset_class": "gated:T4",
    "rv.tenor_bucket": "gated:T4",
    "rv.seniority_group": "gated:T4",
    "completeness.signal_7d": "gated:T4",
    "rec.credit_score": "gated:T11",
    "rec.valuation_score": "gated:W-02",
    "rec.final": "gated:W-02",
    "trend.direction": "gated:PR-3A",
    "portfolio.weight": "gated:T7",
    "rv.bid_ask": "gated:T9",
    **{f"bench.{m}": "gated:T9" for m in ("mid_3y_dm", "oas", "z_spread", "mid_ytm", "ytw")},
    **{f"hist.as_of_{m}": "gated:T10" for m in ("mid_3y_dm", "oas", "z_spread", "mid_ytm", "bid")},
}


def test_every_non_live_entry_is_in_the_table() -> None:
    flagged = {s.id: s.supply for s in fields() if s.supply != "live"}
    expected = {**GATED, "legacy:spread": flagged["legacy:spread"]}
    assert flagged == expected
    assert flagged["legacy:spread"].startswith("not_supplied:")


def test_gated_entries_carry_their_flag() -> None:
    for field, flag in GATED.items():
        assert resolve(field).supply == flag, field


def test_live_entries() -> None:
    live = {
        "issuer.key", "tranche.key", "tranche.identity", "issuer.name", "run.state", "run.sector",
        "run.pathway", "currency", "clearance.status", "posture.status", "qualitative.text",
        "rating.rank", "rating.bucket", "cp1.ratio.net_lev", "cp1.ratio.gross_margin",
        "cp2.factor.Scale", "taxonomy.l1", "taxonomy.deskGroup", "rv.bid", "rv.ask", "rv.Mid",
        "rv.mid_3y_dm", "rv.oas", "rv.z_spread", "rv.mid_ytm", "rv.ytw", "rv.Δ3M", "rv.Size",
        "rv.Margin", "rv.Coupon", "rv.quoteDate", "rv.Company", "rv.Bloomberg", "rv.FIGI",
        "completeness.report", "completeness.forecast", "completeness.covenants",
        "completeness.market", "completeness.signal",
    }  # fmt: skip
    for field in live:
        assert resolve(field).supply == "live", field


def test_supply_flags_are_well_formed() -> None:
    shape = re.compile(r"live|gated:(T\d+|W-02|PR-3A)|not_supplied:.+")
    assert all(shape.fullmatch(s.supply) for s in fields())


def test_tranche_bound_flags() -> None:
    assert all(s.tranche_bound for s in fields() if s.id.startswith("rv."))
    assert not any(s.tranche_bound for s in fields() if s.id.startswith(("cp1.", "cp2.", "run.")))


def test_mapping_types_are_not_leaked() -> None:
    assert isinstance(resolve("rv.bid").row_keys, tuple)
    assert not isinstance(resolve("rv.bid").row_keys, Mapping)


# --- fix round 1 -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "canonical"),
    [
        ("legacy:cp-1/leverage/net-debt-ebitda", "cp1.ratio.net_lev"),
        ("legacy:cp-1/coverage-data/net-leverage", "cp1.ratio.net_lev"),
        ("cp1.ratio.net_leverage", "cp1.ratio.net_lev"),
        ("net_debt_to_ebitda", "cp1.ratio.net_lev"),
    ],
)
def test_resolve_metric_is_as_resolve(given: str, canonical: str) -> None:
    assert resolve_metric(given).id == canonical


@pytest.mark.parametrize("name", ["gm", "issuer.name", "legacy:dm", "legacy:spread", "nope.x"])
def test_resolve_metric_still_refuses_non_ratios(name: str) -> None:
    with pytest.raises(UnknownField) as caught:
        resolve_metric(name)
    assert str(caught.value) == name


@pytest.mark.parametrize("measure", ["mid_3y_dm", "oas", "z_spread", "mid_ytm", "ytw"])
def test_bench_is_bps_one_place_and_tranche_bound(measure: str) -> None:
    spec = resolve(f"bench.{measure}")
    assert (spec.unit, spec.display_places, spec.tranche_bound) == ("bps", 1, True)


def test_computed_places_follow_ruling_1_7() -> None:
    assert resolve("rv.bid_ask").display_places == 2
    places = {
        "mid_3y_dm": 1,
        "oas": 1,
        "z_spread": 1,
        "mid_ytm": 2,
        "bid": 2,
    }
    for measure, expected in places.items():
        assert resolve(f"hist.as_of_{measure}").display_places == expected, measure


def test_legacy_column_forms_are_registered_not_cross_family() -> None:
    assert resolve("legacy:fact:cp-1/leverage/net-debt-ebitda").id == "cp1.ratio.net_lev"
    assert resolve("legacy:mkt:spread").id == "legacy:spread"
    for bad in ("legacy:fact:dm", "legacy:mkt:cp-1/leverage/net-debt-ebitda", "legacy:fact:spread"):
        with pytest.raises(UnknownField):
            resolve(bad)


def test_codec_tables_are_still_the_five_ids() -> None:
    assert from_v1("fact:cp-1/leverage/net-debt-ebitda", column=True) == (
        "legacy:fact:cp-1/leverage/net-debt-ebitda"
    )
    assert from_v1("mkt:spread", column=True) == "legacy:mkt:spread"


@pytest.mark.parametrize("bad", [None, 7, ("a",)])
def test_resolve_refuses_non_text(bad: object) -> None:
    for fn in (resolve, resolve_metric):
        with pytest.raises(UnknownField) as caught:
            fn(bad)  # type: ignore[arg-type]
        assert str(caught.value) == str(bad)


def test_taxonomy_first_row_keys_are_classification_fields() -> None:
    names = {f.name for f in dataclasses.fields(TaxonomyClassification)}
    for spec in fields():
        if spec.row_path == "taxonomy":
            assert spec.row_keys[0] in names, spec.id
    assert resolve("taxonomy.subGroup").row_keys == ("sub_group", "subGroup")
    assert resolve("taxonomy.deskGroup").row_keys == ("desk_group", "deskGroup")


def test_date_kinds_equal_rv_book_dates() -> None:
    cell = workbook.Cell("2024-01-31")
    read = {h for h in rv_book._ROW_COLUMNS if isinstance(rv_book._value(h, cell).value, date)}
    assert {_rv_key(h) for h in read} == {
        s.row_keys[0] for s in fields() if s.row_path == "rv" and s.kind == "date"
    }
    assert read == {"Maturity", "Next Call Date", "Quote Date", "Issue Date"}


def test_index_build_leaks_no_loop_variables() -> None:
    # The names the build and index loops bind; none may survive as a module attribute.
    loop_names = {
        "spec", "name", "column", "same", "old", "out", "add", "short", "stated", "other", "v1",
        "factor", "measure", "agency", "key", "header", "span", "filter_id", "keys", "index",
        "legacy", "kind", "found", "pattern",
    }  # fmt: skip
    assert not loop_names & vars(cv).keys()


def test_duplicate_legacy_id_raises() -> None:
    twin = FieldSpec("x.a", "string", v1_same_measure="cp-1/leverage/net-debt-ebitda")
    with pytest.raises(RuntimeError):
        cv._indexes((*fields(), twin))


@pytest.mark.parametrize("bad", [None, 7, b"FY/2024-Q4", ("FY", 1)])
def test_period_functions_refuse_non_text(bad: object) -> None:
    for fn in (period_key, group_id):
        with pytest.raises(UnknownPeriod) as caught:
            fn(bad)  # type: ignore[arg-type]
        assert str(caught.value) == str(bad)


@pytest.mark.parametrize("v1", ["spread", "cp-1/coverage-data/revenue", "x" * 40, "a b"])
def test_to_v1_legacy_matches_screens_v2(v1: str) -> None:
    assert to_v1(from_v1(v1)) == v1
    assert screens_v2._legacy_field(f"legacy:{v1}") == v1


def test_to_v1_leaves_text_validation_to_the_caller() -> None:
    # screens_v2._legacy_field refuses an empty or over-long legacy id; this module is
    # standard-library only and cannot raise ScreenError, so the caller keeps that check.
    assert to_v1("legacy:") == ""
    with pytest.raises(ScreenError, match="printable"):
        screens_v2._legacy_field("legacy:")


def test_unregistered_field_is_refused_not_read_from_the_row() -> None:
    with pytest.raises(UnknownField):
        resolve("rating.not_a_field")


def test_computed_field_is_not_read_from_a_row_group() -> None:
    assert row_record({"bench": {"oas": 3}}, resolve("bench.oas"), None) is None


# --- T2: row_record guards ---------------------------------------------------------------------


def test_row_record_treats_a_non_mapping_ratios_as_absent() -> None:
    spec = resolve("cp1.ratio.net_lev")
    row = {"ratios": "unavailable", "cp1": {"ratio": {"net_leverage": 4}, "ratios": ["x"]}}
    assert row_record(row, spec, None) == 4
    assert row_record(row, spec, "FY:2024-Q4") is None
    assert row_record({"ratios": 7}, spec, "FY:2024-Q4") is None


def test_row_record_reads_the_stated_key_before_the_others() -> None:
    spec = resolve("cp1.ratio.net_lev")
    both = {"ratios": {"FY:2024-Q4": {"net_leverage": 9, "net_debt_to_ebitda": 4}}}
    assert row_record(both, spec, "FY:2024-Q4") == 4


def test_issuer_key_of_an_instrument_row_is_never_the_tranche_key() -> None:
    spec = resolve("issuer.key")
    assert row_record({"key": "t1", "issuerKey": "iss"}, spec, None, instruments=True) == "iss"
    assert row_record({"key": "t1"}, spec, None, instruments=True) is None
    assert row_record({"key": "iss"}, spec, None) == "iss"


def test_taxonomy_snake_case_spellings_stay_aliases() -> None:
    assert resolve("taxonomy.desk_group").id == "taxonomy.deskGroup"
    assert resolve("taxonomy.sub_group").id == "taxonomy.subGroup"
