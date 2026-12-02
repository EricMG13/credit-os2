"""V4-Q-04 round 2 (F-V4-29): a split or lookalike number is refused where it stands, only there."""

from decimal import Decimal

import pytest

from deploy_vii.cp4_legal import parse_threshold
from tests.test_cp4_legal_threshold import _step_issues

READ = [
    ("shall not exceed 4.50 to 1.00 while Indebtedness exceeds €1 000 000", "multiple", "4.50"),
    (
        "shall not exceed 4.50 to 1.00 while Indebtedness exceeds EUR 250 000 000",
        "multiple",
        "4.50",
    ),
    ("Schedule 1 100% of Excess Cash Flow", "percent", "100"),
    ("Article 1 234 ... 4.50x", "multiple", "4.50"),
    ("5\u200b.0x", "multiple", "5.0"),
    ("1\u200b,500 x", "multiple", "1500"),
    ("4.50:1.00", "multiple", "4.50"),
    ("June 30, 2025 4.50 to 1.00", "multiple", "4.50"),
    ("Ratio\u00b7\u00b7\u00b7\u00b74 to 1", "multiple", "4"),
    ("approx. .5x", "multiple", "0.5"),
    ("Ratio . . . . .4 to 1", "multiple", "4"),
    ("7.1. .50x", "multiple", "0.50"),
    ("Section 7.11 ... 4.50 to 1.00", "multiple", "4.50"),
    ("for the four fiscal quarters ending 30 June 2025, 4.75 to 1.00", "multiple", "4.75"),
    ("4️.50 to 1.00", "multiple", "4.50"),
    ("5́.0x", "multiple", "5.0"),
    ("5͏.0x", "multiple", "5.0"),
]
REFUSED = [
    ("4. 50 to 1.00", "multiple"),
    ("4.\n50 to 1.00", "multiple"),
    ("5. 0x", "multiple"),
    ("12. 5%", "percent"),
    ("4.5 0x", "multiple"),
    ("4.5 0 to 1.00", "multiple"),
    ("1 2.5%", "percent"),
    ("1 5x", "multiple"),
    ("3.00 to 1. 50", "multiple"),
    ("4·50 to 1·00", "multiple"),
    ("12·5%", "percent"),
    ("4.50 to 1·50", "multiple"),
    ("5․0x", "multiple"),
    ("5．0x", "multiple"),
    ("5٫0x", "multiple"),
    ("٤.50 to 1.00", "multiple"),
    ("５.0x", "multiple"),
    ("1５.0x", "multiple"),
    ("1 000.5x", "multiple"),
    ("5ㅤ.0x", "multiple"),
    ("5⠀.0x", "multiple"),
    ("5 .0x", "multiple"),
    ("1 000x", "multiple"),
]


@pytest.mark.parametrize(("text", "unit", "expected"), READ)
def test_a_legitimate_number_is_read(text: str, unit: str, expected: str) -> None:
    assert parse_threshold(text, unit) == (Decimal(expected), None)


@pytest.mark.parametrize(("text", "unit"), REFUSED)
def test_a_split_or_lookalike_number_is_refused_with_a_reason(text: str, unit: str) -> None:
    value, reason = parse_threshold(text, unit)
    assert value is None and reason


def test_step_down_beside_a_grouped_amount_is_still_caught() -> None:
    quote = "shall not exceed 4.50 to 1.00"
    span = (
        f"The Borrower shall procure that the Leverage Ratio {quote} for the Test Period ending "
        "31 March 2026 and 4.00 to 1.00 thereafter, unless Commitments exceed EUR 50 000 000."
    )
    assert _step_issues(span, quote, "4.50 to 1.00", "4.50", "multiple")


def test_a_reason_from_the_sentence_context_is_reported() -> None:
    quote = "shall not exceed 4.50 to 1.00"
    span = f"The Leverage Ratio {quote} and Cover shall not fall below 2 to 3."
    issues = _step_issues(span, quote, "4.50 to 1.00", "4.50", "multiple")
    assert any("ratio to other than one" in issue for issue in issues)


def test_a_sentence_end_after_a_written_denominator_is_no_split() -> None:
    text = "shall not exceed 4.50 to 1.00. 50% of cash is swept"
    assert parse_threshold(text, "multiple") == (Decimal("4.50"), None)
