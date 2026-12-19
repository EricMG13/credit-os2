"""D954 stated-kind T3D.2 paths of the D666 maturity review (ANALYTICAL-Q-047).

Oracle: the D666/D954 comments in recommendation_review.py and
docs/rulings/2026-12-12-qa-root-cause.md. Liquidity is 3,550.1 GBP m throughout; amounts are
hand-added. The Maturity profile is scored 1 of 5 by the fixture.
"""

from datetime import date

from test_qa_s7_recommendation_review import _handoffs

from deploy_workflow import recommendation_review as rr

AS_OF = date(2026, 3, 31)
STATED = ("|Instrument|Amount|Currency|Scale|Maturity Date|Row kind|", "|---|---|---|---|---|---|")
KINDLESS = ("|Instrument|Amount|Currency|Scale|Maturity Date|", "|---|---|---|---|---|")
TERM_LOAN = "| Term Loan A | 4,000.0 | GBP | m | 2027-09-30 |"


def _review(header: tuple[str, str], rows: list[str], liq: str = "3,550.1") -> rr.Review:
    handoffs = _handoffs(maturity=1, liq=liq)
    handoffs["CP-3C"] = "\n".join(["## T3D.2", *header, *rows])
    return rr.review(handoffs, AS_OF)


def test_blank_adjustment_amount_is_not_run_as_not_supplied() -> None:
    result = _review(
        STATED,
        [
            f"{TERM_LOAN} drawn |",
            "| Cash netting | Not supplied | GBP | m | 2027-09-30 | adjustment |",
        ],
    )
    assert not result.ran
    assert result.contradictions == ()
    assert result.label == "proposed"
    assert "Cash netting: amount is not supplied" in result.reason


def test_negative_adjustment_below_liquidity_is_inconclusive_and_stays_proposed() -> None:
    # 4,000.0 drawn - 500.0 adjustment = 3,500.0, which does not exceed 3,550.1.
    result = _review(
        STATED,
        [f"{TERM_LOAN} drawn |", "| Cash netting | -500.0 | GBP | m | 2027-09-30 | adjustment |"],
    )
    assert not result.ran
    assert result.contradictions == ()
    assert result.label == "proposed"


def test_negative_adjustment_above_liquidity_is_still_a_contradiction() -> None:
    # 4,000.0 - 300.0 = 3,700.0 exceeds 3,550.1, so the drawn figure is flagged.
    result = _review(
        STATED,
        [f"{TERM_LOAN} drawn |", "| Cash netting | -300.0 | GBP | m | 2027-09-30 | adjustment |"],
    )
    assert result.ran
    (found,) = result.contradictions
    assert found.factor == "Maturity profile"
    assert "dated debt due within 24 months 4,000.0 GBP m," in found.figures[0]
    assert result.label == "proposed · to review"


def test_negative_kindless_row_inside_window_is_not_counted_as_due() -> None:
    # No Row kind column: 4,000.0 is due; the -300.0 row is an adjustment, never drawn debt.
    result = _review(
        KINDLESS,
        [TERM_LOAN, "| Less: scheduled paydown | -300.0 | GBP | m | 2027-06-30 |"],
    )
    assert result.ran
    (found,) = result.contradictions
    assert "dated debt due within 24 months 4,000.0 GBP m," in found.figures[0]


def test_undrawn_row_is_not_read_or_counted() -> None:
    # An undrawn commitment in another currency would make the review unreadable if it were
    # read; as it is not due, the drawn 4,000.0 is flagged without a lower bound.
    result = _review(
        STATED,
        [f"{TERM_LOAN} drawn |", "| Revolver | 2,000.0 | EUR | m | 2027-03-31 | undrawn |"],
    )
    assert result.ran
    (found,) = result.contradictions
    assert "dated debt due within 24 months 4,000.0 GBP m," in found.figures[0]
    assert "at least" not in found.figures[0]
