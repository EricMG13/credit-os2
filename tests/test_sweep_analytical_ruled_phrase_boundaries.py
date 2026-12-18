"""Boundary cases for three surviving recommendation mutants (ANALYTICAL-Q-048)."""

from datetime import date

import pytest
from test_qa_s7_recommendation_review import _handoffs
from test_recommendation import limit_row, reference

from deploy_workflow import recommendation_review as rr
from deploy_workflow.recommendation import read_limits


def _outcome(parameter: str, bucket: str) -> str:
    row = limit_row("Rating", parameter, "≤ 7.5% NAV", "-1.00%", "Breach")
    [reading] = read_limits(reference("clo", row), sector=None, rating_bucket=bucket, price=None)
    return reading.outcome


def test_single_borrower_row_limits_no_one_issuer_position() -> None:
    # Like "single issuer" and "single obligor", a single-borrower limit is ruled out even when
    # it names a rating bucket the instrument holds.
    assert _outcome("Max single borrower rated CCC", "CCC") == "does_not_apply"


@pytest.mark.parametrize(
    ("bucket", "outcome"),
    [("IG", "breached"), ("BB", "breached"), ("B", "breached"), ("CCC", "does_not_apply")],
)
def test_and_higher_after_a_bucket_adds_the_stronger_buckets(bucket: str, outcome: str) -> None:
    # "B and higher" covers B and every stronger bucket: IG, BB and B.
    assert _outcome("Max B and higher", bucket) == outcome


def test_total_match_tolerance_includes_its_exact_boundary() -> None:
    # Unstated kinds, all three rows due inside 24 months. 10 is written to the unit (half
    # place 0.5); 4.4 and 5.0 to a tenth (0.05 each). |10 - (4.4 + 5.0)| = 0.6 and the
    # tolerance is 0.5 + 0.05 + 0.05 = 0.6: equal, so 10 is read as the total of the others
    # and only 4.4 + 5.0 = 9.4 is due, a floor as a row was set aside. Liquidity is 9.0.
    handoffs = _handoffs(maturity=1, liq="9.0")
    handoffs["CP-3C"] = (
        "## T3D.2\n"
        "|Instrument|Amount|Currency|Scale|Maturity Date|\n"
        "|---|---|---|---|---|\n"
        "| Facility X | 10 | GBP | m | 2027-09-30 |\n"
        "| Facility Y | 4.4 | GBP | m | 2027-06-30 |\n"
        "| Facility Z | 5.0 | GBP | m | 2027-03-31 |"
    )
    result = rr.review(handoffs, date(2026, 3, 31))
    assert result.ran
    (found,) = result.contradictions
    assert "dated debt due within 24 months at least 9.4 GBP m," in found.figures[0]
