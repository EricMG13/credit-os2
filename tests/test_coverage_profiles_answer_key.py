"""Frozen coordinator answer key for PR 2B-1 (coverage_engine.profiles).

DO NOT EDIT by implementers. Verified by SHA-256 against Spec 1.2, 2.2, 2.3, 2.4, 7 #4,
#368, and D216. Expected values are independent hand-computed literals.
"""

from __future__ import annotations

import ast
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from deploy_vii.inputs.portfolio_export import quantity
from deploy_workflow import recommendation
from deploy_workflow.cp2_scorecard import ASSESSMENTS, FACTORS, Assessment, FactorScore, Scorecard
from deploy_workflow.reference_portfolios import AssetType, Kind, Limit, Portfolio, Position
from react_frontend.coverage_engine.profiles import (
    classify_run_state,
    composite_rating_rank,
    drawn_display_names,
    evaluate_instrument_proposal,
    evaluate_portfolio_recommendation,
    extract_clearance,
    extract_posture,
    extract_reader_projection,
    extract_scorecard,
    is_rating_at_or_below_b2,
    rating_rank,
    weighted_rating_average,
)

REPO = Path(__file__).resolve().parent.parent
PROOF = REPO / "proof/handoffs"
AT = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def _scorecard(level: int, count: int = 17) -> Scorecard:
    factors = tuple(
        FactorScore(name, level if i < count else None, "basis" if i < count else "Not supplied: x")
        for i, name in enumerate(FACTORS)
    )
    assessments = tuple(Assessment(name, opts[0], "x") for name, opts in ASSESSMENTS.items())
    return Scorecard(factors, assessments)


def _pos(
    i: int, borrower: str, dm: str, *, asset: AssetType = "loan", bucket: str = "B"
) -> Position:
    return Position(
        row=i,
        borrower=borrower,
        asset_type=asset,
        rating_bucket=bucket,
        discount_margin=Decimal(dm) if asset == "loan" else None,
        ytm=Decimal(dm) if asset == "bond" else None,
        mid_price=Decimal(99),
    )


def _breach_limit(cat: str, param: str, text: str, cur: str, hr: str) -> Limit:
    return Limit(
        "Compliance_Monitor", 2, cat, param, text, "Hard", cur, hr, "Breach", "", quantity(text)
    )


def _book(
    *extra_limits: Limit,
    key: str = "clo",
    kind: Kind = "clo",
    extra_pos: tuple[Position, ...] = (),
) -> Portfolio:
    base = tuple(_pos(i + 1, f"Borr {i}", "300", bucket="B") for i in range(5))
    return Portfolio(
        key, key.upper(), kind, date(2026, 12, 5), AT, (), base + extra_pos, extra_limits
    )


def test_recommendation_sector_cap_and_single_name_ruled_out() -> None:
    """Spec 7 #4 (a)-(b): breached sector caps OW->MW; single-name limit is ruled_out."""
    loan_val1 = recommendation.Instrument("TL B", "loan", "B", Decimal(400), Decimal(99))
    sec_breach = _breach_limit("Sector", "Software", "≤ 15.0% NAV", "16.0%", "-1.0%")
    rec_a = evaluate_portfolio_recommendation(
        scorecard=_scorecard(2),
        instruments=[loan_val1],
        portfolio=_book(sec_breach),
        ref_scope="standing",
        ref_key="clo",
        ref_content_sha256="abc123",
        ref_as_of="2026-12-05",
        sector="Software",
    )
    assert rec_a["status"] == "proposed"
    assert (rec_a["creditScore"], rec_a["valuationScore"]) == (2, 1)
    assert (rec_a["rawCellRecommendation"], rec_a["finalRecommendation"]) == ("Modest OW", "MW")
    assert rec_a["capped"] is True and rec_a["capReason"]

    single = _breach_limit(
        "Single Name", "Max single issuer exposure", "≤ 2.5% NAV", "3.0%", "-0.5%"
    )
    rec_b = evaluate_portfolio_recommendation(
        scorecard=_scorecard(2),
        instruments=[loan_val1],
        portfolio=_book(single),
        ref_scope="standing",
        ref_key="clo",
        ref_content_sha256="abc123",
        ref_as_of="2026-12-05",
    )
    assert rec_b["status"] == "proposed"
    assert rec_b["finalRecommendation"] == "Modest OW" and rec_b["capped"] is False


def test_recommendation_two_lien_worked_example_thin_book_and_instrument_proposal() -> None:
    """Spec 7 #4 (c)-(e): _two_lien_book ranking, 4-borrower blank, uncapped instrument_proposal."""
    loan_val1 = recommendation.Instrument("TL B", "loan", "B", Decimal(400), Decimal(99))
    ccc_lim = _breach_limit("Rating", "Max CCC+ and below", "≤ 7.5% NAV", "8.0%", "-0.5%")
    ccc_pos = tuple(_pos(20 + i, f"Ccc {i}", "300", bucket="CCC") for i in range(5))
    two_lien = _book(ccc_lim, extra_pos=ccc_pos)
    first = recommendation.Instrument("First lien TL", "loan", "B", Decimal(350), Decimal(99))
    second = recommendation.Instrument("Second lien TL", "loan", "CCC", Decimal(400), Decimal(97))
    rec_c = evaluate_portfolio_recommendation(
        scorecard=_scorecard(2),
        instruments=[second, first],
        portfolio=two_lien,
        ref_scope="standing",
        ref_key="clo",
        ref_content_sha256="sha2",
        ref_as_of="2026-12-05",
    )
    assert rec_c["status"] == "proposed" and rec_c["chosenInstrumentName"] == "First lien TL"
    assert rec_c["finalRecommendation"] == "Modest OW" and rec_c["capped"] is False

    four_names = tuple(_pos(i + 1, f"Borr {i % 4}", "300") for i in range(5))
    thin = Portfolio("clo", "CLO", "clo", date(2026, 12, 5), AT, (), four_names)
    rec_d = evaluate_portfolio_recommendation(
        scorecard=_scorecard(2),
        instruments=[loan_val1],
        portfolio=thin,
        ref_scope="standing",
        ref_key="clo",
        ref_content_sha256="sha3",
        ref_as_of="2026-12-05",
    )
    assert rec_d["status"] == "blank" and rec_d["finalRecommendation"] is None

    inst_blank = evaluate_instrument_proposal(
        scorecard=_scorecard(2), instrument=loan_val1, index_portfolio=None
    )
    assert inst_blank["status"] == "blank" and inst_blank["capped"] is False

    sec_breach = _breach_limit("Sector", "Software", "≤ 15.0% NAV", "16.0%", "-1.0%")
    lvln = _book(sec_breach, key="lvln", kind="loan_index")
    inst_ok = evaluate_instrument_proposal(
        scorecard=_scorecard(2), instrument=loan_val1, index_portfolio=lvln
    )
    assert inst_ok["status"] == "proposed"
    assert inst_ok["finalRecommendation"] == "Modest OW" and inst_ok["capped"] is False


def test_scorecard_clearance_posture_ratings_and_d216() -> None:
    """CP-2 17 factors, CP-5 Restricted, CP-6 posture, 1..23 ratings, D216, run-state."""
    sc = extract_scorecard(markdown=(PROOF / "CP-2.md").read_text(encoding="utf-8"))
    assert sc.scorecard is not None and len(sc.factors) == 17 and sc.factors["Leverage"] == 4
    assert (
        extract_clearance(markdown=(PROOF / "CP-5.md").read_text(encoding="utf-8")) == "Restricted"
    )
    posture = extract_posture(markdown=(PROOF / "CP-6.md").read_text(encoding="utf-8"))
    assert posture is not None and "Requires More Work" in posture

    assert (rating_rank("S&P", "B+"), rating_rank("S&P", "B")) == (14, 15)
    assert (rating_rank("S&P", "SD"), rating_rank("Fitch", "RD"), rating_rank("S&P", "D")) == (
        22,
        22,
        23,
    )
    assert is_rating_at_or_below_b2(14) is False and is_rating_at_or_below_b2(None) is False
    assert all(is_rating_at_or_below_b2(r) for r in (15, 21, 22, 23))
    avg = weighted_rating_average([(Decimal(1), 21), (Decimal(1), 22), (Decimal(1), 23)])
    assert avg == (22, "SD/RD")
    assert composite_rating_rank([("Moody's", "B2"), ("S&P", "B-")]) == (16, "B-")

    drawn = drawn_display_names(
        ["Acme Corp (ACME US)", "Acme Corp (ACME LN)", "Beta Inc (BETA US)"]
    )
    assert drawn["Beta Inc (BETA US)"] == "Beta Inc"
    assert "ACME US" not in drawn["Acme Corp (ACME US)"]
    assert drawn["Acme Corp (ACME US)"] != drawn["Acme Corp (ACME LN)"]

    unv = classify_run_state({"publicationVerified": False, "assessmentScope": "unverified"})
    assert unv.state == "Unverified" and unv.include_in_cohort_default is False
    prev = classify_run_state({"publicationVerified": True}, preview=True)
    assert prev.state == "Test preview" and prev.allow_saved_views is False


def test_reader_projection_and_no_credit_snapshot_import() -> None:
    """Reader projection strips Basis, Next module, source-bearing Findings; counts withheld."""
    ev_hdr = (
        "| Event date | Date precision | Published | Event | Status | Source | Credit relevance |"
    )
    md = (
        "## Findings\n### Bottom line\nLead: Solid cash flow\n"
        "Strong cash conversion supports deleveraging.\nBasis: 10-K.pdf, page 12\n\n"
        "### Key findings\nEBITDA grew 10% YoY.\nBasis: 10-K.pdf, page 14\n\n"
        "See `TDG_10K.pdf` page 5 and register T4.9 for source details.\n\n"
        f"### Events: Legal\n{ev_hdr}\n"
        "| --- | --- | --- | --- | --- | --- | --- |\n"
        "| 2026-06-30 | day | 2026-01-01 | Refinancing | Scheduled | Filing p.1 | Wall |\n"
        "| 2026-09-30 | day | 2026-01-01 | Secret item | Withheld | Filing p.2 | High |\n\n"
        "## Next module\nInternal handoff instruction to CP-2 only.\n"
    )
    proj = extract_reader_projection(module_code="CP-4", markdown=md)
    assert "Basis:" not in (proj.bottom_line or "")
    assert "Internal handoff instruction" not in " ".join(proj.key_findings)
    assert proj.excluded_source_bearing_count >= 1
    assert len(proj.events) == 1 and proj.withheld_event_count == 1

    engine_dir = REPO / "react_frontend/coverage_engine"
    for path in engine_dir.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all("credit_snapshot" not in alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert "credit_snapshot" not in node.module
