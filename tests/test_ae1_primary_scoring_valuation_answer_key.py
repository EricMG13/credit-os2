"""AE-1 sealed key: a marketed 5y first-lien loan and a 5y senior unsecured bond, both on talk.

Every expected value is a literal of the frozen AE-1 case, never computed by production code. The
C5 contract tests pass today. Each strict xfail calls a planned P2 entry point and is unsealed by
the slice it names.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from deploy_vii.context import load_context
from deploy_workflow import confidence, recommendation, valuation_engine
from deploy_workflow.cp2_scorecard import ASSESSMENTS, FACTORS, Assessment, FactorScore, Scorecard
from deploy_workflow.recommendation import LimitReading
from deploy_workflow.reference_portfolios import Limit
from deploy_workflow.run_expectations import Guess, expectations, no_legal_documents
from deploy_workflow.valuation_engine.dtos import (
    SCHEMA_VERSION,
    CohortProposalDto,
    CreditScoreSummaryDto,
    EvidenceAxisDto,
    GroundingAxisDto,
    InstrumentDto,
    PeerCohortDto,
    PrimaryTalkRangeDto,
    ReadinessAxisDto,
    ReadinessBlocker,
    TrustStripDto,
    ValuationResultDto,
)

ROOT = Path(__file__).resolve().parents[1]
LOAN_SPREADS = (310, 325, 340, 360, 405)
BOND_SPREADS = (365, 380, 400, 420)
NO_FINDINGS = {"critical": 0, "material": 0, "minor": 0}
# The nine factors AE-1 scores, all 3; the first seven are the case below the scoring minimum.
# These are the exact `cp2_scorecard.FACTORS` names; spec section 9 paraphrases five of them.
SCORED = (
    "Liquidity",
    "Maturity profile",
    "Scale",
    "Leverage",
    "Free cash flow",
    "Interest cover",
    "Market position",
    "Barriers to entry",
    "Financial policy",
)


def _planned(name: str) -> Callable[..., Any]:
    """The planned P2 entry point, from whichever of these modules owns it once it lands."""
    homes = (valuation_engine, recommendation, confidence)
    home = next((module for module in homes if hasattr(module, name)), valuation_engine)
    symbol: Callable[..., Any] = getattr(home, name)
    return symbol


def _blockers() -> tuple[ReadinessBlocker, ...]:
    return (
        ReadinessBlocker(
            "executed-agreement", "Executed credit agreement pending", "conditional", "CP-4", ""
        ),
        ReadinessBlocker("final-pricing", "Final pricing pending", "conditional", "CP-3", ""),
    )


def _trust_strip() -> TrustStripDto:
    return TrustStripDto(
        schema_version=SCHEMA_VERSION,
        evidence=EvidenceAxisDto("marketed", "Preliminary", 4, 4, 0, 4, solvency_core_ok=True),
        grounding=GroundingAxisDto("Strong", 16, 15, 0, 0, 0, 2, 2),
        readiness=ReadinessAxisDto("Conditional", 0, 2, _blockers()),
    )


def _loan_subject() -> InstrumentDto:
    return InstrumentDto(
        issuer_id="subject",
        instrument_id="subject-1l-loan",
        currency="USD",
        rating_bucket="B",
        seniority_bucket="first_lien",
        asset_class="loan",
        spread_measure="discount_margin",
        spread_bps=None,  # Not supplied: the loan has a margin and an OID on talk only.
        price=None,
        tenor_years=Decimal(5),
        outstanding_face_usd=None,
        tenor_band="5y",
    )


def _bond_subject() -> InstrumentDto:
    return replace(
        _loan_subject(),
        instrument_id="subject-unsecured-bond",
        seniority_bucket="senior_unsecured",
        asset_class="bond",
        spread_measure="oas",
        spread_bps=Decimal(410),
    )


def _loan_talk() -> PrimaryTalkRangeDto:
    return PrimaryTalkRangeDto(
        tight_spread_bps=Decimal(325),
        wide_spread_bps=Decimal(350),
        price_high=Decimal("99.5"),
        price_low=Decimal(99),
        tenor_years=Decimal(5),
    )


def _bond_talk() -> PrimaryTalkRangeDto:
    """Direct OAS talk. It keeps the loan's prices below par: an OID adjustment would show."""
    return replace(_loan_talk(), tight_spread_bps=Decimal(410), wide_spread_bps=Decimal(435))


def _peer(subject: InstrumentDto, name: str, spread: int, face_m: int = 500) -> InstrumentDto:
    """A tranche `<issuer>/<tranche>` in the subject's currency, buckets, measure and tenor."""
    return replace(
        subject,
        issuer_id=name.partition("/")[0],
        instrument_id=name,
        spread_bps=Decimal(spread),
        outstanding_face_usd=Decimal(face_m * 1_000_000),
    )


def _peers(subject: InstrumentDto, spreads: tuple[int, ...]) -> tuple[InstrumentDto, ...]:
    return tuple(_peer(subject, f"peer-{n}/a", spread) for n, spread in enumerate(spreads, 1))


def _loan_universe() -> tuple[InstrumentDto, ...]:
    """Peer 3 has one USD 600m tranche at 340 and four USD 150m tranches at 280. The small ones
    come first and total 600m, so neither input order nor summed face can pick 340."""
    subject = _loan_subject()
    small = tuple(_peer(subject, f"peer-3/{n}", 280, 150) for n in range(1, 5))
    large = list(_peers(subject, LOAN_SPREADS))
    large[2] = replace(large[2], outstanding_face_usd=Decimal(600_000_000))
    return (*small, *large)


def _loan_cohort() -> PeerCohortDto:
    return PeerCohortDto(
        currency="USD",
        rating_bucket="B",
        seniority_bucket="first_lien",
        asset_class="loan",
        spread_measure="discount_margin",
        tenor_band="5y",
        representatives=_loan_universe()[4:],
        median_spread_bps=Decimal(340),
        peer_issuer_count=5,
    )


def _scorecard(scored: tuple[str, ...]) -> Scorecard:
    factors = tuple(FactorScore(n, 3 if n in scored else None, "AE-1 row") for n in FACTORS)
    return Scorecard(factors, tuple(Assessment(name, None, "Not yet due") for name in ASSESSMENTS))


def _credit_summary(score: int = 3) -> CreditScoreSummaryDto:
    return CreditScoreSummaryDto(
        status="Provisional",
        scored_count=9,
        total_factors=17,
        composite_score=Decimal(f"{score}.00"),
        liquidity_scored=True,
        maturity_scored=True,
    )


def _loan_valuation() -> ValuationResultDto:
    return ValuationResultDto(
        instrument_id="subject-1l-loan",
        valuation_band="Fair",
        wide_band="Cheap",
        spread_diff_bps=Decimal("1.666667"),
        wide_diff_bps=Decimal("43.333333"),
        indicative_badge="Indicative (Talk)",
        peer_issuer_count=5,
    )


def _bond_valuation() -> ValuationResultDto:
    return ValuationResultDto(
        instrument_id="subject-unsecured-bond",
        valuation_band="Fair",
        wide_band="Cheap",
        spread_diff_bps=Decimal(20),
        wide_diff_bps=Decimal(45),
        indicative_badge="Indicative (n=4, Talk)",
        peer_issuer_count=4,
    )


def _proposal(score: int, valued: ValuationResultDto, call: str) -> CohortProposalDto:
    return CohortProposalDto(
        instrument_id=valued.instrument_id,
        uncapped_call=call,
        valuation=valued,
        credit_score=_credit_summary(score),
        provisional=True,
        indicative_badge=valued.indicative_badge,
    )


def _label(proposal: CohortProposalDto) -> str:
    assert proposal.provisional
    return f"{proposal.uncapped_call} — Provisional · {proposal.indicative_badge}"


def _primary_context() -> dict[str, Any]:
    """The primary fixture restated as AE-1: marketed, on summary terms, with two tranches on
    talk whose sizes, maturities and call terms are not supplied."""
    path = ROOT / "cases/context/primary-full.json"
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    data["run"]["deal_stage"] = "marketed"
    data["attachments"]["legal_documents"] = "summary_terms"
    terms = dict.fromkeys(data["deal_terms"][0], "")
    terms |= {"currency": "USD", "tenor_years": "5", "talk_oid_low": "99", "talk_oid_high": "99.5"}
    data["deal_terms"] = [
        {**terms, "facility_id": name, "talk_spread_bps_low": low, "talk_spread_bps_high": high}
        for name, low, high in (("1l-loan", "325", "350"), ("unsecured-bond", "410", "435"))
    ]
    data["quotes"] = []
    return data


def _assert_unrounded(actual: Decimal, exact: str, shown: str) -> None:
    """`actual` carries the repeating digits of `exact`; `shown` is its six-place display."""
    assert abs(actual - Decimal(exact)) < Decimal("1e-20")
    assert actual.quantize(Decimal("0.000001")) == Decimal(shown)


# D1591: the AE-1 prose puts "Hold to Buy" at Credit Score 3. That is a typo: the owner-approved
# `recommendation.TABLE[2]` is (2, 3, 3, 4, 4), so Cheap and Fair are both 3 (Hold) there. Only
# at Credit Score 2, `TABLE[1]` (2, 2, 3, 3, 4), is Fair 3 (Hold) and Cheap 2 (Buy).
STRADDLES = pytest.mark.parametrize(
    ("score", "valued", "call", "label"),
    [
        (3, _loan_valuation(), "Hold", "Hold — Provisional · Indicative (Talk)"),
        (3, _bond_valuation(), "Hold", "Hold — Provisional · Indicative (n=4, Talk)"),
        (2, _loan_valuation(), "Hold to Buy", "Hold to Buy — Provisional · Indicative (Talk)"),
    ],
    ids=["score-3-loan", "score-3-bond", "score-2-loan"],
)


# --- C5 contracts and the sealed inputs: passing today -------------------------------------------


@pytest.mark.parametrize(
    "make",
    [
        _trust_strip,
        _loan_subject,
        _bond_subject,
        _loan_talk,
        _bond_talk,
        _loan_cohort,
        _credit_summary,
        _loan_valuation,
        _bond_valuation,
    ],
)
def test_ae1_contract_round_trips_on_the_json_wire(make: Callable[[], Any]) -> None:
    dto = make()
    wire = json.loads(json.dumps(dto.to_dict(), allow_nan=False))
    assert type(dto).from_dict(wire) == dto


def test_ae1_trust_strip_carries_three_bands_and_two_conditional_blockers() -> None:
    strip = TrustStripDto.from_dict(json.loads(json.dumps(_trust_strip().to_dict())))
    bands = (strip.evidence.band, strip.grounding.band, strip.readiness.band)
    assert bands == ("Preliminary", "Strong", "Conditional")
    assert [(blocker.item, blocker.severity) for blocker in strip.readiness.blockers] == [
        ("Executed credit agreement pending", "conditional"),
        ("Final pricing pending", "conditional"),
    ]


def test_ae1_talk_and_bond_spread_are_decimal_strings_on_the_wire() -> None:
    assert _loan_talk().to_dict() == {
        "tight_spread_bps": "325",
        "wide_spread_bps": "350",
        "price_high": "99.5",
        "price_low": "99",
        "tenor_years": "5",
    }
    bond = _bond_subject().to_dict()
    assert (bond["spread_measure"], bond["spread_bps"]) == ("oas", "410")


@STRADDLES
def test_ae1_proposal_contract_holds_the_call_and_its_badges(
    score: int, valued: ValuationResultDto, call: str, label: str
) -> None:
    proposal = _proposal(score, valued, call)
    wire = json.loads(json.dumps(proposal.to_dict(), allow_nan=False))
    assert CohortProposalDto.from_dict(wire) == proposal
    assert _label(proposal) == label
    assert (wire["mandate_adjusted_call"], wire["credit_score"]["total_factors"]) == (None, 17)


def test_ae1_sealed_inputs_are_well_formed() -> None:
    """The xfail tests hide a mistyped input, so the inputs are held to the frozen counts here."""
    universe = _loan_universe()
    assert (len(universe), len({peer.issuer_id for peer in universe})) == (9, 5)
    assert [peer.spread_bps for peer in universe].count(Decimal(280)) == 4
    for scored, unscored in ((9, 8), (7, 10)):
        levels = [row.level for row in _scorecard(SCORED[:scored]).factors]
        assert (levels.count(3), levels.count(None)) == (scored, unscored)
    # D1591: the Cheap and Fair cells at Credit Score 3, then at Credit Score 2.
    assert (recommendation.TABLE[2][1:3], recommendation.TABLE[1][1:3]) == ((3, 3), (2, 3))
    landed = _primary_context()
    del landed["run"]["deal_stage"]
    landed["attachments"]["legal_documents"] = "draft"
    assert len(load_context(json.dumps(landed).encode()).deal_terms) == 2


# --- P2-01: trust strip --------------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-01")
def test_marketed_evidence_with_full_core_and_no_supporting_is_preliminary() -> None:
    axis = _planned("evidence_axis")("marketed", core=(4, 4), supp=(0, 4), solvency_core_ok=True)
    assert (axis.deal_stage, axis.band) == ("marketed", "Preliminary")
    assert (axis.core_present, axis.core_due, axis.supp_present, axis.supp_due) == (4, 4, 0, 4)
    assert axis.solvency_core_ok is True
    # The stage table owns the item names, so only presence is sealed: the due supporting items
    # are missing, and a marketed deal still has later-stage items to come.
    assert axis.missing_due
    assert axis.not_yet_due


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-01")
def test_fifteen_of_sixteen_assessable_claims_ground_strong() -> None:
    axis = _planned("grounding_axis")(
        total_claims=20,
        verified_assessable=15,
        expected_absences=2,
        insufficient_info_disclosures=2,
        findings=NO_FINDINGS,
    )
    assert axis == _trust_strip().grounding


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-01")
def test_no_assessable_claim_is_not_assessed() -> None:
    axis = _planned("grounding_axis")(
        total_claims=4,
        verified_assessable=0,
        expected_absences=2,
        insufficient_info_disclosures=2,
        findings=NO_FINDINGS,
    )
    assert (axis.band, axis.assessable) == ("Not Assessed", 0)


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-01")
def test_two_conditional_blockers_make_readiness_conditional() -> None:
    strip = _trust_strip()
    axis = _planned("readiness_axis")(strip.evidence, strip.grounding, _blockers())
    assert axis == strip.readiness


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-01")
@pytest.mark.parametrize(
    ("evidence", "grounding"),
    [
        (
            EvidenceAxisDto("marketed", "Sparse", 1, 4, 0, 4, solvency_core_ok=False),
            _trust_strip().grounding,
        ),
        (_trust_strip().evidence, GroundingAxisDto("Not Assessed", 0, 0, 0, 0, 0, 2, 2)),
    ],
    ids=["sparse-without-solvency-core", "grounding-not-assessed"],
)
def test_undecidable_axes_outrank_conditional_blockers(
    evidence: EvidenceAxisDto, grounding: GroundingAxisDto
) -> None:
    readiness_axis = _planned("readiness_axis")
    assert readiness_axis(evidence, grounding, ()).band == "Not Decidable"
    assert readiness_axis(evidence, grounding, _blockers()).band == "Not Decidable"


# --- P2-02: peer cohort and valuation ------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-02")
def test_loan_cohort_takes_the_largest_tranche_of_each_peer_issuer() -> None:
    cohort = _planned("build_peer_cohort")(_loan_subject(), _loan_universe())
    picked = sorted((peer.issuer_id, peer.spread_bps) for peer in cohort.representatives)
    assert picked == [
        ("peer-1", Decimal(310)),
        ("peer-2", Decimal(325)),
        ("peer-3", Decimal(340)),
        ("peer-4", Decimal(360)),
        ("peer-5", Decimal(405)),
    ]
    assert (cohort.median_spread_bps, cohort.peer_issuer_count) == (Decimal(340), 5)


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-02")
def test_loan_talk_is_valued_on_its_exact_three_year_discount_margin() -> None:
    result = _planned("value_instrument")(_loan_subject(), _loan_cohort(), _loan_talk())
    tight, wide = result.spread_diff_bps, result.wide_diff_bps
    _assert_unrounded(tight, "1.666666666666666666666667", "1.666667")
    _assert_unrounded(wide, "43.333333333333333333333333", "43.333333")
    _assert_unrounded(Decimal(340) + tight, "341.666666666666666666666667", "341.666667")
    _assert_unrounded(Decimal(340) + wide, "383.333333333333333333333333", "383.333333")
    assert (result.valuation_band, result.wide_band) == ("Fair", "Cheap")
    assert (result.indicative_badge, result.peer_issuer_count) == ("Indicative (Talk)", 5)


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-02")
def test_bond_talk_is_valued_on_direct_oas_against_four_peers() -> None:
    subject = _bond_subject()
    cohort = _planned("build_peer_cohort")(subject, _peers(subject, BOND_SPREADS))
    assert (cohort.median_spread_bps, cohort.peer_issuer_count) == (Decimal(390), 4)
    result = _planned("value_instrument")(subject, cohort, _bond_talk())
    assert (result.spread_diff_bps, result.wide_diff_bps) == (Decimal(20), Decimal(45))
    assert (result.valuation_band, result.wide_band) == ("Fair", "Cheap")
    assert (result.indicative_badge, result.peer_issuer_count) == ("Indicative (n=4, Talk)", 4)


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-02")
@pytest.mark.parametrize("tenor", [Decimal(0), Decimal(-1)])
def test_nonpositive_tenor_is_withheld(tenor: Decimal) -> None:
    subject, talk = _loan_subject(), _loan_talk()
    # The C5 contracts refuse this tenor when built, so it is set past them to reach the engine.
    object.__setattr__(subject, "tenor_years", tenor)
    object.__setattr__(talk, "tenor_years", tenor)
    result = _planned("value_instrument")(subject, _loan_cohort(), talk)
    assert f"{result.valuation_band} ({result.withheld_reason})" == "Withheld (Invalid Tenor)"
    assert (result.spread_diff_bps, result.wide_diff_bps) == (None, None)


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-02")
def test_oas_peers_are_refused_for_a_discount_margin_subject() -> None:
    value_instrument = _planned("value_instrument")
    cohort = _loan_cohort()
    first, *rest = cohort.representatives
    mixed = replace(cohort, representatives=(replace(first, spread_measure="oas"), *rest))
    for refused in (mixed, replace(cohort, spread_measure="oas")):
        with pytest.raises(ValueError, match="(?i)spread.measure"):
            value_instrument(_loan_subject(), refused, _loan_talk())


# --- P2-03: provisional score, cohort proposal and mandate cap -----------------------------------


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-03")
def test_nine_scored_factors_give_a_provisional_three() -> None:
    assert _planned("credit_score_summary")(_scorecard(SCORED)) == _credit_summary()


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-03")
def test_seven_scored_factors_are_not_scored_and_the_call_is_withheld() -> None:
    summary = _planned("credit_score_summary")(_scorecard(SCORED[:7]))
    assert (summary.status, summary.scored_count) == ("Not Scored", 7)
    assert summary.composite_score is None
    proposal = _planned("cohort_instrument_proposal")(summary, _loan_valuation())
    assert proposal.uncapped_call == "Withheld"


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-03")
@STRADDLES
def test_straddling_talk_proposes_a_provisional_call(
    score: int, valued: ValuationResultDto, call: str, label: str
) -> None:
    summary = _credit_summary(score)
    proposal = _planned("cohort_instrument_proposal")(summary, valued)
    assert (proposal.uncapped_call, _label(proposal)) == (call, label)
    assert (proposal.valuation, proposal.credit_score) == (valued, summary)
    assert (proposal.mandate_adjusted_call, proposal.mandate_cap_reason) == (None, None)


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-03")
def test_mandate_cap_keeps_the_uncapped_call_beside_the_adjusted_one() -> None:
    breach = LimitReading(
        Limit("constraints.csv", 2, "Rating", "B", "<= 40%", "Hard", "41%", "-1%", "Breach", ""),
        "breached",
        "B (<= 40%) is breached: headroom is -1%.",
    )
    proposal = _proposal(2, _loan_valuation(), "Hold to Buy")
    capped = _planned("apply_mandate_cap")(proposal, (breach,))
    assert (capped.uncapped_call, capped.mandate_adjusted_call) == ("Hold to Buy", "Hold")
    assert "B (<= 40%)" in capped.mandate_cap_reason
    assert _label(capped) == "Hold to Buy — Provisional · Indicative (Talk)"
    assert (capped.valuation, capped.credit_score) == (proposal.valuation, proposal.credit_score)


# --- P2-04a: primary context on summary terms ----------------------------------------------------


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-04a")
def test_marketed_summary_terms_validate_without_a_full_facility_register() -> None:
    context = load_context(json.dumps(_primary_context()).encode()).model_dump()
    assert context["run"]["deal_stage"] == "marketed"
    assert context["attachments"]["legal_documents"] == "summary_terms"
    assert [term["size_m"] for term in context["deal_terms"]] == ["", ""]


@pytest.mark.xfail(strict=True, reason="AE-1 awaits P2-04a")
def test_summary_terms_run_cp4_on_provisional_terms() -> None:
    context = load_context(json.dumps(_primary_context()).encode())
    assert not no_legal_documents(context)
    term_sheet = Guess("term_sheet", "cover says term sheet", None, None)
    rows = expectations(("CP-4",), (term_sheet,), context, {})
    legal = [row for row in rows if row["scope"] == "CP-4"]
    assert {row["outcome"] for row in legal} == {"limited"}
    assert any("Provisional Terms" in row["reason"] for row in legal)
