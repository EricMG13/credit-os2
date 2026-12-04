"""D-MOD3-001 review round: retained interest-cover wordings, a coupon rate in a row name, and
percentages that only look like multiples."""

import pytest

from deploy_workflow import method_scripts as ms
from tests.quality_loop.test_f_mod3_010 import HEADER

COUPON_NAME = "EBITDA (Reported) / annual cash coupon on the 4.0% Senior Notes"
COUPON_FORMULA = "EBITDA (Reported) / annual cash interest on the notes"
FFO_FORMULA = "(FFO + cash interest paid) / cash interest paid"


@pytest.mark.parametrize(
    ("name", "formula", "operands", "stated", "status"),
    [
        # By hand 2,500 / 400 = 6.25. Wordings of retained CP-1 handoffs.
        ("FFO interest cover", FFO_FORMULA, ("2,500", "400"), "625", "disagreed"),
        ("FFO interest cover", "Numerator / Denominator", ("2,500", "400"), "625", "disagreed"),
        (
            "FFO proxy interest cover",
            "(FFO proxy + cash interest) / cash interest",
            ("2,500", "400"),
            "625",
            "disagreed",
        ),
        ("FFO interest cover", FFO_FORMULA, ("2,500", "400"), "6.25", "agreed"),
        ("FFO / cash interest", "FFO / cash interest", ("2,500", "400"), "625", "disagreed"),
        ("FFO / cash interest", "Numerator / Denominator", ("2,500", "400"), "625", "disagreed"),
        # By hand 1,538.5 / 90 = 17.0944. A coupon rate in the name is not the row saying percent.
        (COUPON_NAME, COUPON_FORMULA, ("1,538.5", "90"), "1709", "disagreed"),
        (COUPON_NAME, COUPON_FORMULA, ("1,538.5", "90"), "17.09", "agreed"),
        (
            "Principal / EBITDA, 4 per cent notes",
            "Numerator / Denominator",
            ("2,500", "400"),
            "625",
            "disagreed",
        ),
        # Percentages by nature. By hand 400 / 2,500 = 0.16 and 100 / 400 = 0.25.
        (
            "EBITDA / interest-bearing debt",
            "EBITDA / interest-bearing debt",
            ("400", "2,500"),
            "16",
            "agreed",
        ),
        (
            "Debt service / EBITDA",
            "(Cash interest + scheduled principal) / EBITDA",
            ("100", "400"),
            "25",
            "agreed",
        ),
        (
            "Debt maturities within 12 months / EBITDA",
            "Debt maturities within 12 months / EBITDA",
            ("100", "400"),
            "25",
            "agreed",
        ),
    ],
)
def test_review_rows(
    name: str, formula: str, operands: tuple[str, str], stated: str, status: str
) -> None:
    n, d = operands
    row = (
        f"| {name} | {formula} | {n} | S1 | {d} | S1 | FY2024 | USD | millions | {stated} "
        "| Calculated | A | — |"
    )
    text = f"### T4.9 Calculation register\n{HEADER}\n{'|---' * 13}|\n{row}\n"
    (found,) = [o for o in ms.run("CP-1", text) if o.register == "T4.9"]
    assert found.status == status, found.reason
