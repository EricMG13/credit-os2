"""T1 answer key: the Coverage vocabulary module (`deploy_workflow.coverage_vocabulary`).

Every expected value is a literal taken from the plan, never from production code.
Sources: spec 4.4 literal (the five stored-screen codec ids) and the coverage-wiring plan
section 3.1 (one vocabulary) and section 3.3 (period ids), with the T1 "Answer key" list.
The implementer does not edit this file. Only supply flags no task flips are pinned here;
no `gated:Tn` flag is asserted.
"""

from __future__ import annotations

import pytest

from deploy_workflow.coverage_vocabulary import (
    UnknownField,
    UnknownPeriod,
    from_v1,
    group_id,
    period_key,
    resolve,
    resolve_metric,
    row_record,
    to_v1,
)

# --- codec (spec 4.4 literal) -------------------------------------------------

CODEC = [
    ("cp-1/coverage-data/net-leverage", "cp1.ratio.net_lev"),
    ("cp-1/coverage-data/gross-leverage", "cp1.ratio.gross_lev"),
    ("cp-1/coverage-data/interest-cover", "cp1.ratio.int_cov"),
    ("dm", "rv.mid_3y_dm"),
    ("yield", "rv.mid_ytm"),
]


@pytest.mark.parametrize(("v1", "v2"), CODEC)
def test_from_v1_and_back(v1: str, v2: str) -> None:
    assert from_v1(v1) == v2
    assert to_v1(v2) == v1


@pytest.mark.parametrize(
    ("column", "v2"),
    [
        ("fact:cp-1/coverage-data/net-leverage", "cp1.ratio.net_lev"),
        ("mkt:dm", "rv.mid_3y_dm"),
    ],
)
def test_from_v1_column_form(column: str, v2: str) -> None:
    assert from_v1(column, column=True) == v2
    assert to_v1(v2, column=True) == column


def test_bare_dm_as_column_is_legacy() -> None:
    assert from_v1("dm", column=True) == "legacy:dm"
    assert to_v1("legacy:dm", column=True) == "dm"


def test_spread_is_legacy() -> None:
    assert from_v1("spread") == "legacy:spread"
    assert to_v1("legacy:spread") == "spread"


# --- resolver -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "canonical"),
    [
        ("legacy:cp-1/leverage/net-debt-ebitda", "cp1.ratio.net_lev"),
        ("cp1.ratio.net_debt_to_ebitda", "cp1.ratio.net_lev"),
        ("rv.zSpread", "rv.z_spread"),
        ("rv.oas", "rv.oas"),
    ],
)
def test_resolve(given: str, canonical: str) -> None:
    assert resolve(given).id == canonical


@pytest.mark.parametrize(
    ("given", "canonical"),
    [
        ("gross_margin", "cp1.ratio.gross_margin"),
        ("net_leverage", "cp1.ratio.net_lev"),
    ],
)
def test_resolve_metric(given: str, canonical: str) -> None:
    assert resolve_metric(given).id == canonical


@pytest.mark.parametrize("name", ["issuer.name", "gm"])
def test_resolve_metric_refuses_non_ratio(name: str) -> None:
    with pytest.raises(UnknownField):
        resolve_metric(name)


# --- periods (section 3.3) ----------------------------------------------------


@pytest.mark.parametrize(
    ("given", "key"),
    [
        ("FY/2024-Q4", "FY:2024-Q4"),
        ("Q/2024-Q3", "FQ:2024-Q3"),
        ("H/2024-Q2", "H:2024-Q2"),
        ("9M/2024-Q3", "9M:2024-Q3"),
        ("LTM/2024-Q2", "LTM:2024-Q2"),
        ("FQ:2026-Q3", "FQ:2026-Q3"),
    ],
)
def test_period_key(given: str, key: str) -> None:
    assert period_key(given) == key


@pytest.mark.parametrize(
    ("given", "stored"),
    [
        ("FQ:2026-Q3", "Q/2026-Q3"),
        ("H:2024-Q2", "H/2024-Q2"),
        ("FY/2024-Q4", "FY/2024-Q4"),
    ],
)
def test_group_id(given: str, stored: str) -> None:
    assert group_id(given) == stored


BAD_PERIODS = [
    "FY23",
    "FY2025",
    "Q:2024-Q3",
    "FQ/2024-Q3",
    "YTD/2024-Q3",
    "PF:2024-Q4",
    "FY/2024-Q5",
    "FY/24-Q4",
    " FY/2024-Q4",
    "",
]


@pytest.mark.parametrize("text", BAD_PERIODS)
def test_period_key_refuses(text: str) -> None:
    with pytest.raises(UnknownPeriod):
        period_key(text)


@pytest.mark.parametrize("text", BAD_PERIODS)
def test_group_id_refuses(text: str) -> None:
    with pytest.raises(UnknownPeriod):
        group_id(text)


def test_unknown_errors_are_value_errors_carrying_the_text() -> None:
    assert issubclass(UnknownPeriod, ValueError)
    assert issubclass(UnknownField, ValueError)
    with pytest.raises(UnknownPeriod) as period:
        period_key("FY23")
    assert "FY23" in str(period.value)
    with pytest.raises(UnknownField) as field:
        resolve("cp1.ratio.nope")
    assert "cp1.ratio.nope" in str(field.value)


# --- rows ---------------------------------------------------------------------


def test_row_record_instrument_row_keys() -> None:
    row = {"key": "figi:X", "issuerKey": "id:a"}
    assert row_record(row, resolve("issuer.key"), None) == "id:a"
    assert row_record(row, resolve("tranche.key"), None) == "figi:X"


def test_row_record_issuer_row_falls_back_to_key() -> None:
    assert row_record({"key": "id:a"}, resolve("issuer.key"), None) == "id:a"


@pytest.mark.parametrize("present", ["net_debt_to_ebitda", "net_leverage"])
def test_row_record_net_lev_reads_whichever_key_is_present(present: str) -> None:
    row = {"ratios": {"FY:2024-Q4": {present: 3.4}}}
    assert row_record(row, resolve("cp1.ratio.net_lev"), "FY:2024-Q4") == 3.4


# --- units and flags ----------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "unit"),
    [
        ("rv.mid_3y_dm", "bps"),
        ("rv.mid_ytm", "%"),
        ("rv.bid", "pts"),
        ("cp1.ratio.net_lev", "x"),
    ],
)
def test_units(field: str, unit: str) -> None:
    assert resolve(field).unit == unit


def test_delta_3m_is_a_number() -> None:
    assert resolve("rv.Δ3M").kind == "number"


@pytest.mark.parametrize("field", ["issuer.key", "tranche.key"])
def test_not_exportable(field: str) -> None:
    assert resolve(field).export is False


@pytest.mark.parametrize("field", ["rv.FIGI", "tranche.key"])
def test_instruments_only(field: str) -> None:
    assert tuple(resolve(field).modes) == ("instruments",)


@pytest.mark.parametrize("field", ["rv.mid_3y_dm", "rating.bucket", "maturity"])
def test_tranche_bound(field: str) -> None:
    assert resolve(field).tranche_bound is True


@pytest.mark.parametrize("field", ["cp1.ratio.net_lev", "run.state"])
def test_not_tranche_bound(field: str) -> None:
    assert resolve(field).tranche_bound is False


# --- permanent supply flags (no gated:Tn asserted) ----------------------------


@pytest.mark.parametrize(
    ("field", "supply"),
    [
        ("rec.final", "gated:W-02"),
        ("rec.valuation_score", "gated:W-02"),
        ("trend.direction", "gated:PR-3A"),
        ("issuer.name", "live"),
        ("cp1.ratio.net_lev", "live"),
        ("rv.mid_3y_dm", "live"),
        ("tranche.key", "live"),
    ],
)
def test_permanent_supply(field: str, supply: str) -> None:
    assert resolve(field).supply == supply


def test_legacy_spread_is_not_supplied() -> None:
    assert resolve("legacy:spread").supply.startswith("not_supplied:")


# --- bench units (ruling 2026-12-05 item 1.5; plan 3.1) ------------------------


@pytest.mark.parametrize("measure", ["mid_3y_dm", "mid_ytm", "ytw", "oas", "z_spread"])
def test_bench_output_is_bps_one_place(measure: str) -> None:
    spec = resolve(f"bench.{measure}")
    assert spec.unit == "bps"
    assert spec.display_places == 1


# --- column-form legacy ids (plan 3.1 same-measure ids) -------------------------


@pytest.mark.parametrize(
    ("given", "canonical"),
    [
        ("legacy:fact:cp-1/leverage/net-debt-ebitda", "cp1.ratio.net_lev"),
        ("legacy:fact:cp-1/leverage/total-debt-ebitda", "cp1.ratio.gross_lev"),
        ("legacy:fact:cp-1/interest-cover/ebitda-cash-interest", "cp1.ratio.int_cov"),
        ("legacy:mkt:spread", "legacy:spread"),
    ],
)
def test_resolve_column_form_legacy(given: str, canonical: str) -> None:
    assert resolve(given).id == canonical


def test_resolve_column_form_legacy_spread_is_not_supplied() -> None:
    assert resolve("legacy:mkt:spread").supply.startswith("not_supplied:")


@pytest.mark.parametrize(
    "given",
    ["legacy:fact:dm", "legacy:mkt:cp-1/leverage/net-debt-ebitda"],
)
def test_resolve_column_form_wrong_prefix_refused(given: str) -> None:
    with pytest.raises(UnknownField):
        resolve(given)


# --- non-string input -----------------------------------------------------------


@pytest.mark.parametrize("value", [None, 7])
def test_resolve_refuses_non_string(value: object) -> None:
    with pytest.raises(UnknownField):
        resolve(value)  # type: ignore[arg-type]


def test_resolve_metric_refuses_none() -> None:
    with pytest.raises(UnknownField):
        resolve_metric(None)  # type: ignore[arg-type]
