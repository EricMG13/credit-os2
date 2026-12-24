"""Synthetic coverage of the valuation market input and its preparation boundary."""

import hashlib
import json
import os
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from test_ae1_primary_scoring_valuation_answer_key import (
    BOND_SPREADS,
    SCORED,
    _assert_unrounded,
    _bond_subject,
    _bond_talk,
    _loan_subject,
    _loan_talk,
    _loan_universe,
    _peers,
    _primary_context,
)
from test_cp2_scorecard import ASSESSMENT_ROWS, RULED_FACTORS, handoff, scorecard_rows
from test_cpos_cash_bridge_record import workspace

from deploy_vii.context import RunContext, load_context
from deploy_workflow.owners.cpos_launch import LaunchRefused, prepare, read_documents
from deploy_workflow.projection_market import valuation_projection
from deploy_workflow.run_start.submissions import Refused, _verify_plan_parity


def _market(context: RunContext, when: str) -> dict[str, Any]:
    issuer = context.identity.issuer_id
    loan, bond = _loan_subject(), _bond_subject()
    return {
        "schema": "valuation-market/1",
        "issuer_id": issuer,
        "observation_date": when,
        "source": "Synthetic desk observations, AE-1 fixture",
        "subjects": [
            {
                **replace(tranche, issuer_id=issuer, instrument_id=facility).to_dict(),
                "primary_talk": talk.to_dict(),
            }
            for tranche, facility, talk in (
                (loan, "1l-loan", _loan_talk()),
                (bond, "unsecured-bond", _bond_talk()),
            )
        ],
        "peers": [
            *(peer.to_dict() for peer in _loan_universe()),
            *(
                replace(peer, instrument_id=f"bond-{peer.instrument_id}").to_dict()
                for peer in _peers(bond, BOND_SPREADS)
            ),
        ],
    }


def _cp2() -> dict[str, bytes]:
    levels = [3 if factor in SCORED else "Not scored" for factor in RULED_FACTORS]
    return {"CP-2": handoff(scorecard_rows(levels), ASSESSMENT_ROWS).encode()}


def test_dated_primary_observations_project_the_frozen_ae1_calls() -> None:
    context = load_context(json.dumps(_primary_context()).encode())
    market = _market(context, context.run.cutoff or context.run.as_of)
    for row, tranche in zip(market["subjects"], (_loan_subject(), _bond_subject()), strict=True):
        row.update(facility_id=row["instrument_id"], instrument_id=tranche.instrument_id)
    market["peers"][-1]["figi"] = " bbg000blnnh6 "
    proposals = valuation_projection(context, _cp2(), json.dumps(market).encode())
    assert proposals is not None
    loan, bond = proposals
    assert (loan.instrument_id, bond.instrument_id) == (
        _loan_subject().instrument_id,
        _bond_subject().instrument_id,
    )
    for proposal in proposals:
        assert proposal.uncapped_call == "Hold"
        assert proposal.credit_score.status == "Provisional"
        assert proposal.credit_score.composite_score == Decimal("3.00")
        assert (proposal.valuation.valuation_band, proposal.valuation.wide_band) == (
            "Fair",
            "Cheap",
        )
    assert loan.valuation.peer_issuer_count == 5
    assert bond.valuation.peer_issuer_count == 4
    tight, wide = loan.valuation.spread_diff_bps, loan.valuation.wide_diff_bps
    assert tight is not None and wide is not None
    _assert_unrounded(tight, "1.666666666666666666666667", "1.666667")
    _assert_unrounded(wide, "43.333333333333333333333333", "43.333333")
    assert (bond.valuation.spread_diff_bps, bond.valuation.wide_diff_bps) == (20, 45)


@pytest.mark.parametrize(
    ("update", "peer_update", "reason"),
    [
        ({"instrument_id": "different-tranche"}, {}, "Unmatched Facility"),
        ({"instrument_id": "Unsecured-Bond"}, {}, "Unmatched Facility"),
        ({"facility_id": "unknown"}, {}, "Unmatched Facility"),
        ({"currency": "EUR"}, {"currency": "EUR"}, "Conflicting Facility Terms"),
        (
            {
                "tenor_years": "7",
                "tenor_band": "7y",
                "primary_talk": {**_bond_talk().to_dict(), "tenor_years": "7"},
            },
            {"tenor_years": "7", "tenor_band": "7y"},
            "Conflicting Facility Terms",
        ),
        (
            {"primary_talk": {**_bond_talk().to_dict(), "wide_spread_bps": "455"}},
            {},
            "Conflicting Facility Terms",
        ),
        (
            {"primary_talk": {**_bond_talk().to_dict(), "price_low": "98"}},
            {},
            "Conflicting Facility Terms",
        ),
        ({"tenor_years": None, "primary_talk": None}, {}, "Missing Tenor"),
        ({"tenor_band": "7y"}, {}, "Conflicting Tenor Band"),
    ],
)
def test_subject_conflicts_cannot_inherit_the_approved_tranches_call(
    update: dict[str, object], peer_update: dict[str, object], reason: str
) -> None:
    context = load_context(json.dumps(_primary_context()).encode())
    market = _market(context, context.run.as_of)
    market["subjects"][1].update(update)
    for peer in market["peers"]:
        if peer["asset_class"] == "bond":
            peer.update(peer_update)

    proposals = valuation_projection(context, _cp2(), json.dumps(market).encode())
    assert proposals is not None
    loan, bond = proposals
    assert loan.uncapped_call == "Hold"
    assert bond.uncapped_call == "Withheld"
    assert bond.valuation.withheld_reason == reason


def test_exact_facility_id_allows_dated_market_terms_when_context_omits_them() -> None:
    raw = _primary_context()
    raw["deal_terms"][1].update(currency="", tenor_years="", talk_oid_low="", as_of="2026-10-28")
    context = load_context(json.dumps(raw).encode())
    market = _market(context, "2026-10-30")
    proposals = valuation_projection(context, _cp2(), json.dumps(market).encode())
    assert proposals is not None
    bond = proposals[1]
    assert bond.instrument_id == "unsecured-bond"
    assert bond.uncapped_call == "Hold"
    assert (bond.valuation.spread_diff_bps, bond.valuation.wide_diff_bps) == (20, 45)


def _two_bond_peers(market: dict[str, Any]) -> list[dict[str, Any]]:
    return [row for row in market["peers"] if row["asset_class"] == "bond"][:2]


@pytest.mark.parametrize(
    ("identifier", "value"), [("figi", "BBG000BLNNH6"), ("isin", "US0378331005")]
)
def test_peer_aliases_cannot_count_the_same_security_twice(identifier: str, value: str) -> None:
    context = load_context(json.dumps(_primary_context()).encode())
    market = _market(context, context.run.as_of)
    first, second = _two_bond_peers(market)
    first[identifier] = value
    alias = first | {identifier: value.lower(), "instrument_id": "vendor-b", "issuer_id": "alias-a"}
    market["peers"] = [first, second, alias]
    assert valuation_projection(context, _cp2(), json.dumps(market).encode()) is None


def test_peer_with_a_mismatched_tenor_band_cannot_be_the_third_comparable() -> None:
    context = load_context(json.dumps(_primary_context()).encode())
    market = _market(context, context.run.as_of)
    first, second = _two_bond_peers(market)
    unrelated = second | {"issuer_id": "other", "instrument_id": "other-a", "tenor_years": "2"}
    market["peers"] = [first, second, unrelated]
    proposals = valuation_projection(context, _cp2(), json.dumps(market).encode())
    assert proposals is not None
    bond = proposals[1]
    assert bond.uncapped_call == "Withheld"
    assert bond.valuation.withheld_reason == "Sparse Cohort"
    assert bond.valuation.peer_issuer_count == 2


def test_secondary_uses_the_direct_bond_quote_and_withholds_talk_only_loan() -> None:
    raw = _primary_context()
    raw["run"].update(run_type="secondary", deal_stage="secondary")
    raw["deal_terms"].pop()
    raw["quotes"] = [
        {
            "facility_id": "unsecured-bond",
            "kind": "observed",
            "as_of": "2026-10-28",
            "provider": "Synthetic desk observation",
            "price": "98",
            "spread_bps": "485",
            "bid": "",
            "ask": "",
            "yield_pct": "",
        },
    ]
    context = load_context(json.dumps(raw).encode())
    market = _market(context, context.run.as_of)
    proposals = valuation_projection(context, _cp2(), json.dumps(market).encode())
    assert proposals is not None
    loan, bond = proposals
    assert loan.uncapped_call == "Withheld"
    assert loan.valuation.withheld_reason == "Missing Spread"
    assert bond.uncapped_call == "Hold"
    assert bond.valuation.spread_diff_bps == 20
    assert bond.valuation.wide_band is None
    assert bond.indicative_badge == "Indicative (n=4)"


@pytest.mark.parametrize(
    "update",
    [
        {"observation_date": "2025-04-30"},
        {"observation_date": "2025-04-1"},
        {"source": " "},
        {"peers": [{}]},
    ],
)
def test_invalid_market_authority_never_produces_a_call(
    tmp_path: Path, update: dict[str, object]
) -> None:
    context_path, _ = workspace(tmp_path)
    context = load_context(context_path.read_bytes())
    run = context.run.model_copy(update={"cutoff": "2025-04-29"})
    context = context.model_copy(update={"run": run})
    market = _market(context, "2025-04-29") | update
    assert valuation_projection(context, _cp2(), json.dumps(market).encode()) is None


def test_prepare_keeps_market_bytes_out_of_issuer_sources_and_refuses_resume_drift(
    tmp_path: Path,
) -> None:
    context_path, folder = workspace(tmp_path)
    context = load_context(context_path.read_bytes())
    market = folder / "valuation-market.json"
    raw = json.dumps(_market(context, context.run.as_of)).encode()
    market.write_bytes(raw)
    alias = folder / "market-copy.html"
    os.link(market, alias)
    out = tmp_path / "out"

    first = prepare(context_path, folder, out, config="host", cap=None, prior="none")
    pin = first.plan.valuation_market
    assert pin is not None
    assert pin.path == f"inputs/{hashlib.sha256(raw).hexdigest()}"
    assert (out / pin.path).read_bytes() == raw
    assert "valuation-market.json" not in first.plan.sources
    assert f"{alias.name}.jsonl" not in first.plan.sources
    assert all(row["source"] != "valuation-market.json" for row in first.documents)
    resumed = prepare(context_path, folder, out, config="host", cap=None, prior="none")
    assert resumed.plan.valuation_market == pin

    market.write_bytes(raw + b"\n")
    with pytest.raises(LaunchRefused, match="changed since this run started"):
        prepare(context_path, folder, out, config="host", cap=None, prior="none")
    with pytest.raises(Refused, match="source files"):
        successor = prepare(
            context_path, folder, tmp_path / "successor", config="host", cap=None, prior="none"
        )
        _verify_plan_parity(first.plan, successor)
    assert (out / pin.path).read_bytes() == raw


def test_prepare_omits_market_pin_without_an_exact_root_match(tmp_path: Path) -> None:
    context, folder = workspace(tmp_path)
    (folder / "Valuation-Market.json").write_text("{}", encoding="utf-8")
    nested = folder / "nested"
    nested.mkdir()
    (nested / "valuation-market.json").write_text("{}", encoding="utf-8")
    prepared = prepare(context, folder, tmp_path / "out", config="host", cap=None, prior="none")
    assert prepared.plan.valuation_market is None
    assert "valuation_market" not in json.loads(prepared.manifest.read_bytes())
    assert all("valuation-market.json" not in name.casefold() for name in prepared.plan.sources)


def test_market_file_alone_cannot_satisfy_document_minimum(tmp_path: Path) -> None:
    (tmp_path / "valuation-market.json").write_text("{}", encoding="utf-8")
    with pytest.raises(LaunchRefused, match="no readable issuer file"):
        read_documents(tmp_path)
