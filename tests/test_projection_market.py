"""Synthetic coverage of the valuation market input and its preparation boundary."""

import hashlib
import json
import os
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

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


def _market(context: RunContext, when: str) -> dict[str, object]:
    issuer = context.identity.issuer_id
    loan, bond = _loan_subject(), _bond_subject()
    return {
        "schema": "valuation-market/1",
        "issuer_id": issuer,
        "observation_date": when,
        "source": "Synthetic desk observations, AE-1 fixture",
        "subjects": [
            {
                **replace(tranche, issuer_id=issuer).to_dict(),
                "primary_talk": talk.to_dict(),
            }
            for tranche, talk in ((loan, _loan_talk()), (bond, _bond_talk()))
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
    proposals = valuation_projection(context, _cp2(), json.dumps(market).encode())
    assert proposals is not None
    loan, bond = proposals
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
    assert loan.valuation.spread_diff_bps is not None
    _assert_unrounded(loan.valuation.spread_diff_bps, "1.666666666666666666666667", "1.666667")
    assert bond.valuation.spread_diff_bps == 20


def test_secondary_uses_the_direct_bond_quote_and_withholds_talk_only_loan() -> None:
    context = load_context(json.dumps(_primary_context()).encode())
    run = context.run.model_copy(update={"run_type": "secondary", "deal_stage": "secondary"})
    context = context.model_copy(update={"run": run})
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
