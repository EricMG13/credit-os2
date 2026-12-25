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


@pytest.mark.parametrize(
    ("instrument", "asset_class", "seniority", "expected_call"),
    [
        ("First-lien term loan", "bond", "senior_unsecured", "Withheld"),
        ("Term Loan B", "bond", "senior_unsecured", "Withheld"),
        ("Term Loan Facility", "bond", "senior_unsecured", "Withheld"),
        ("Term Loan Facility", "loan", "first_lien", "Hold"),
        ("Term Loan B 2031", "bond", "senior_unsecured", "Withheld"),
        ("Term Loan B due 2031", "bond", "senior_unsecured", "Withheld"),
        ("Term Loan B 2031", "loan", "first_lien", "Hold"),
        ("First-lien term loan", "loan", "second_lien", "Withheld"),
        ("1L Term Loan B-1 2031", "loan", "second_lien", "Withheld"),
        ("Senior unsecured notes", "bond", "senior_secured", "Withheld"),
        ("Senior unsecured notes", "loan", "senior_unsecured", "Withheld"),
        ("First Lien Notes due 2031", "loan", "first_lien", "Withheld"),
        ("First Lien Notes due 2031", "bond", "first_lien", "Hold"),
        ("Sr. Unsecured Notes 2032", "loan", "senior_unsecured", "Withheld"),
        ("1L Loan", "loan", "first_lien", "Hold"),
        ("Sr Unsecured Bond", "bond", "senior_unsecured", "Hold"),
        ("Note", "loan", "first_lien", "Hold"),
        ("Loan or bond", "bond", "senior_unsecured", "Hold"),
        ("Loan or bond 2031", "bond", "senior_unsecured", "Hold"),
    ],
)
def test_approved_facility_class_and_seniority_apply_without_talk(
    instrument: str, asset_class: str, seniority: str, expected_call: str
) -> None:
    raw = _primary_context()
    term = raw["deal_terms"][0]
    term.update(
        facility_id="tlb-2031",
        instrument=instrument,
        talk_spread_bps_low="",
        talk_spread_bps_high="",
        talk_oid_low="",
        talk_oid_high="",
    )
    raw["deal_terms"] = [term]
    context = load_context(json.dumps(raw).encode())
    market = _market(context, context.run.as_of)
    subject = next(row for row in market["subjects"] if row["asset_class"] == asset_class)
    subject.update(
        facility_id="tlb-2031",
        seniority_bucket=seniority,
        primary_talk=None,
        spread_bps="410" if asset_class == "bond" else "340",
    )
    market["subjects"] = [subject]
    for peer in market["peers"]:
        if peer["asset_class"] == asset_class:
            peer["seniority_bucket"] = seniority

    proposals = valuation_projection(context, _cp2(), json.dumps(market).encode())
    assert proposals is not None
    (proposal,) = proposals
    assert proposal.uncapped_call == expected_call
    reason = "Conflicting Facility Terms" if expected_call == "Withheld" else None
    assert proposal.valuation.withheld_reason == reason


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


def test_peer_figi_and_durable_key_share_one_identity() -> None:
    context = load_context(json.dumps(_primary_context()).encode())
    market = _market(context, context.run.as_of)
    first, second = _two_bond_peers(market)
    first["figi"] = "BBG000BLNNH6"
    alias = second | {"instrument_id": "figi:bbg000blnnh6", "issuer_id": "alias-b"}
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


@pytest.mark.parametrize(
    ("loan_id", "peer_ids", "expected_count", "subject_ids"),
    [
        ({"figi": "BBG000BLNNH6"}, {"figi": " bbg000blnnh6 "}, 2, {}),
        ({"figi": " bbg000blnnh6 "}, {"instrument_id": "bbg000blnnh6"}, 2, {}),
        ({"figi": "BBG000BLNNH6"}, {"instrument_id": "figi:BBG000BLNNH6"}, 2, {}),
        (None, {"instrument_id": "figi:BBG000BLNNH6"}, 2, {"figi": "BBG000BLNNH6"}),
        (
            None,
            {"instrument_id": "BL4471234"},
            2,
            {"instrument_id": "bbg:BL4471234 CORP", "facility_id": "1l-loan"},
        ),
        ({"figi": " bbg000blnnh6 "}, {"instrument_id": "FIGI:bbg000blnnh6"}, 2, {}),
        ({"bloomberg_id": " bl4471234 Corp "}, {"instrument_id": "BL4471234"}, 2, {}),
        ({"bloomberg_id": " bl4471234 Corp "}, {"instrument_id": "bbg:BL4471234"}, 2, {}),
        ({"figi": "BBG000BLNNH6"}, {"instrument_id": "figi:BBG000BLNNH7"}, 3, {}),
        ({"bloomberg_id": "BL4471234"}, {"instrument_id": "vendor:BL4471234"}, 3, {}),
        ({"bloomberg_id": "BBG000BLNNH6"}, {"figi": "BBG000BLNNH6"}, 3, {}),
        ({"figi": "vendor-id", "bloomberg_id": "vendor-id"}, {"instrument_id": "vendor-id"}, 3, {}),
    ],
)
def test_context_loan_identity_cannot_supply_the_third_comparable(
    loan_id: dict[str, str] | None,
    peer_ids: dict[str, str],
    expected_count: int,
    subject_ids: dict[str, str],
) -> None:
    raw = _primary_context()
    raw["identity"]["loan_ids"] = [] if loan_id is None else [loan_id]
    context = load_context(json.dumps(raw).encode())
    dimensions = {
        "currency": "USD",
        "rating_bucket": "B",
        "seniority_bucket": "first_lien",
        "asset_class": "loan",
        "spread_measure": "discount_margin",
        "tenor_years": "5",
        "tenor_band": "5y",
    }
    peers = [
        dimensions
        | {
            "issuer_id": f"comparable-{number}",
            "instrument_id": f"comparable-{number}/a",
            "spread_bps": spread,
            "outstanding_face_usd": "500000000",
        }
        for number, spread in enumerate(("310", "350", "390"), 1)
    ]
    peers[2].update(peer_ids)
    issuer = context.identity.issuer_id
    market = {
        "schema": "valuation-market/1",
        "issuer_id": issuer,
        "observation_date": context.run.as_of,
        "source": "Synthetic desk observations, three-peer minimum",
        "subjects": [
            dimensions
            | {"issuer_id": issuer, "instrument_id": "1l-loan", "spread_bps": "340"}
            | subject_ids
        ],
        "peers": peers,
    }

    proposals = valuation_projection(context, _cp2(), json.dumps(market).encode())
    assert proposals is not None
    (loan,) = proposals
    assert loan.valuation.peer_issuer_count == expected_count
    if expected_count == 2:
        assert loan.uncapped_call == "Withheld"
        assert loan.valuation.to_dict() == {
            "instrument_id": subject_ids.get("instrument_id", "1l-loan"),
            "valuation_band": "Withheld",
            "wide_band": None,
            "spread_diff_bps": None,
            "wide_diff_bps": None,
            "indicative_badge": None,
            "withheld_reason": "Sparse Cohort",
            "peer_issuer_count": 2,
        }
    else:
        # Three independent issuers give a 350-bps median and a -10-bps subject difference.
        assert loan.uncapped_call == "Hold"
        assert loan.valuation.valuation_band == "Fair"
        assert loan.valuation.spread_diff_bps == Decimal(-10)
        assert loan.indicative_badge == "Indicative (n=3)"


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
