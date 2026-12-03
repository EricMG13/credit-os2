"""CP-4: a threshold number split by a space, a mark or an invisible character is refused (D80).

Ordinary dated grid rows, list numbering and sentence ends keep reading as they do on main."""

from decimal import Decimal

import pytest

from deploy_vii.cp4_legal import parse_threshold
from tests.test_cp4_legal_threshold import _row, _step_issues, _threshold_issues

ZW = "\u200b"
READ = [
    ("shall not exceed 4.50 to 1.00 while Indebtedness exceeds €1 000 000", "multiple", "4.50"),
    (
        "shall not exceed 4.50 to 1.00 while Indebtedness exceeds EUR 250 000 000",
        "multiple",
        "4.50",
    ),
    ("Schedule 1 100% of Excess Cash Flow", "percent", "100"),
    ("Article 1 234 ... 4.50x", "multiple", "4.50"),
    ("4.50:1.00", "multiple", "4.50"),
    ("June 30, 2025 4.50 to 1.00", "multiple", "4.50"),
    ("Ratio····4 to 1", "multiple", "4"),
    ("approx. .5x", "multiple", "0.5"),
    ("Ratio . . . . .4 to 1", "multiple", "4"),
    ("7.1. .50x", "multiple", "0.50"),
    ("Section 7.11 ... 4.50 to 1.00", "multiple", "4.50"),
    ("for the four fiscal quarters ending 30 June 2025, 4.75 to 1.00", "multiple", "4.75"),
    # round-3 labelled grid rows
    ("FY25 4.50x", "multiple", "4.50"),
    ("Test Date 1 4.50x", "multiple", "4.50"),
    ("Year 1 4.50:1.00", "multiple", "4.50"),
    ("Year 2 4.25 to 1.00", "multiple", "4.25"),
    ("Period 2 5.00x", "multiple", "5.00"),
    ("Level 1 4.50x", "multiple", "4.50"),
    ("Step 3 4.00x", "multiple", "4.00"),
    ("Tier 2 5.25x", "multiple", "5.25"),
    ("7.10 4.50 to 1.00", "multiple", "4.50"),
    ("Total Net Leverage Ratio 1 4.50x", "multiple", "4.50"),
    ("FY25 60%", "percent", "60"),
    ("Year 1 65 per cent", "percent", "65"),
    # round-1
    ("5.00 to 1.00", "multiple", "5.00"),
    ("1,000x", "multiple", "1000"),
    ("5.00 . . . . 1.0x", "multiple", "1.0"),
    # D80 dated grid rows
    ("3/31/2026 4.50:1.00", "multiple", "4.50"),
    ("Q4'25 5.00x", "multiple", "5.00"),
    ("year 1 4.50x", "multiple", "4.50"),
    ("fiscal year 2026 4.50x", "multiple", "4.50"),
    ("Test date 12/31/2025 5.25:1.00", "multiple", "5.25"),
    ("2026 50%", "percent", "50"),
    ("Q4'25 50%", "percent", "50"),
    ("Q4'25: 5.00x", "multiple", "5.00"),
    ("Q4'25 to Q1'26 5.00x", "multiple", "5.00"),
    ("FY25'26: 4.50x", "multiple", "4.50"),
    ("Section 7.11 . . 4.50 to 1.00", "multiple", "4.50"),
    ("4 to 1. 21.3 Financial testing", "multiple", "4"),
    ("4.00:1. 21.3 Financial testing", "multiple", "4.00"),
    ("FY2026 4.50x", "multiple", "4.50"),
    ("Q4 2025 5.00x", "multiple", "5.00"),
    ("31 March 2026 4.50x", "multiple", "4.50"),
    # list numbering and sentence ends
    ("3. 4.50x", "multiple", "4.50"),
    ("1. 50% of Excess Cash Flow", "percent", "50"),
    ("2. 5x", "multiple", "5"),
    ("(a) 1. 4 to 1", "multiple", "4"),
    ("Section 7. 50% of Net Proceeds", "percent", "50"),
    ("Year 1. 50%", "percent", "50"),
    ("until 31 March 2026. 5x thereafter", "multiple", "5"),
    ("FY2026. 50%", "percent", "50"),
    ("Year 1 .50x", "multiple", "0.50"),
    ("March 31, 50%", "percent", "50"),
    ("shall not exceed 4.50 to 1. 50% of cash is swept", "multiple", "4.50"),
    ("shall not exceed 4 to 1. 100% of Net Proceeds", "percent", "100"),
    ("from 2025 to 2026. 50% of Excess Cash Flow", "percent", "50"),
    ("prior to 2027. 5x thereafter", "multiple", "5"),
    ("Year: 1 .50x", "multiple", "0.50"),
    ("Tier 2 · 25%", "percent", "25"),
    ("FY2026 · 4.50x", "multiple", "4.50"),
    ("FY2026·4.50x", "multiple", "4.50"),
    ("2026 . 4.50x", "multiple", "4.50"),
    ("31 March 2026 · 4.50 to 1.00", "multiple", "4.50"),
    ("2. 10.00 to 1.00", "multiple", "10.00"),
    (f"December 31,{ZW}2025 4.50x", "multiple", "4.50"),
    (f"2025{ZW}, 4.50x", "multiple", "4.50"),
    (f"2026{ZW}4.50x", "multiple", "4.50"),
    ("shall not exceed 4.50 to 1.00. 50% of cash is swept", "multiple", "4.50"),
]
REFUSED = [
    ("4 . 50x", "multiple"),
    ("4. 50 to 1.00", "multiple"),
    ("4.\n50 to 1.00", "multiple"),
    ("4·50 to 1·00", "multiple"),
    ("4·50x", "multiple"),
    ("4⋅50x", "multiple"),
    ("4•50x", "multiple"),
    ("5․0x", "multiple"),
    ("5．0x", "multiple"),
    (f"5{ZW}.0x", "multiple"),
    ("5\u0301.0x", "multiple"),
    ("5\u034f.0x", "multiple"),
    ("5\u3164.0x", "multiple"),
    ("4\ufe0f.50 to 1.00", "multiple"),
    (f"1{ZW},500 x", "multiple"),
    (f"1{ZW},500.5x", "multiple"),
    (f"4{ZW}50x", "multiple"),
    ("12·5%", "percent"),
    ("12 . 5 per cent", "percent"),
    ("3.00 to 1. 50", "multiple"),
    ("4.50 to 1 .50", "multiple"),
    ("4.50 to 1·50", "multiple"),
    ("4. 50 to 1.00 and 2x", "multiple"),
    ("4 \uff0e 50x", "multiple"),
    ("4.50 to 1.\u200b50", "multiple"),
    ("4.50:1.\u200b50", "multiple"),
    ("4. 50x", "multiple"),
    ("4 . . 50x", "multiple"),
    (f"1{ZW}2.5%", "percent"),
    ("4'50x", "multiple"),
    ("4'50:1.00", "multiple"),
    ("2. 10 to 1", "multiple"),
    ("1. 15 to 1.00", "multiple"),
    ("Year 1. 12:1", "multiple"),
    ("Year 1•5x", "multiple"),
]


@pytest.mark.parametrize(("text", "unit", "expected"), READ)
def test_an_ordinary_phrasing_is_read(text: str, unit: str, expected: str) -> None:
    assert parse_threshold(text, unit) == (Decimal(expected), None)


@pytest.mark.parametrize(("text", "unit"), REFUSED)
def test_a_split_number_is_refused_with_a_reason(text: str, unit: str) -> None:
    value, reason = parse_threshold(text, unit)
    assert value is None
    assert reason is not None and "split" in reason


_SPLIT_QUOTE = "The Leverage Ratio shall not exceed 4. 50 to 1.00"


@pytest.mark.parametrize(("text", "value"), [("4. 50 to 1.00", "50"), ("4. 50 to 1.00", "4.50")])
def test_the_validator_refuses_a_split_threshold(text: str, value: str) -> None:
    row = _row(_SPLIT_QUOTE, text, value, "<=")
    assert any("split" in issue for issue in _threshold_issues("c", row, []))


def test_the_validator_reports_the_split_tail() -> None:
    issues = _step_issues(_SPLIT_QUOTE, _SPLIT_QUOTE, "50 to 1.00", "50", "multiple")
    assert any("split" in issue for issue in issues)


def test_a_split_step_in_the_sentence_is_still_reported() -> None:
    quote = "The Leverage Ratio shall not exceed 4.50 to 1.00"
    span = f"{quote} until 31 March 2026 and 4. 25 to 1.00 thereafter."
    assert _step_issues(span, quote, "4.50 to 1.00", "4.50", "multiple")


_Q = "shall not exceed 4.50 to 1.00"
_LEAD = f"The Leverage Ratio {_Q}"
_JOINED = [
    f"{_LEAD} from Q4'25: tested quarterly.",
    f"{_LEAD} for the 2025'26 to 2026'27 years.",
    f"{_LEAD} for the period from 2025 to 2026. 30 days after delivery the Agent shall notify.",
    f"{_LEAD}, tested by 17:00. 10 Business Days after each Quarter Date the Borrower delivers.",
    f"{_LEAD} as set out in Clauses 21. 10 to 21.14 hereof.",
    f"{_LEAD} (see paragraphs 2 to 3. 10 days notice applies).",
]


@pytest.mark.parametrize("span", _JOINED)
def test_an_ordinary_sentence_join_beside_the_quote_is_no_split(span: str) -> None:
    assert _step_issues(span, _Q, "4.50 to 1.00", "4.50", "multiple") == []


def test_step_down_beside_a_grouped_amount_is_still_caught() -> None:
    quote = "shall not exceed 4.50 to 1.00"
    span = (
        f"The Borrower shall procure that the Leverage Ratio {quote} for the Test Period ending "
        "31 March 2026 and 4.00 to 1.00 thereafter, unless Commitments exceed EUR 50 000 000."
    )
    assert _step_issues(span, quote, "4.50 to 1.00", "4.50", "multiple")


def test_a_sentence_end_after_a_written_denominator_is_no_split() -> None:
    text = "shall not exceed 4.50 to 1.00. 50% of cash is swept"
    assert parse_threshold(text, "multiple") == (Decimal("4.50"), None)


@pytest.mark.parametrize("ratio", ["4 to 1", "4.00:1"])
def test_a_ratio_then_a_clause_number_is_no_split(ratio: str) -> None:
    span = f"The Leverage Ratio shall not exceed {ratio}. 21.3 Financial testing"
    assert _step_issues(span, span, ratio, "4", "multiple") == []


# No `1.<ZWSP>50` variant: `sentence_context` drops invisible characters, so it reads 1.50 (D89).
@pytest.mark.parametrize("tail", ["1 . 50", "1. 50", "1 .50"])
def test_a_second_step_with_a_split_denominator_is_refused(tail: str) -> None:
    span = (
        "The Leverage Ratio shall not exceed 4.50 to 1.00 until 31 March 2026 "
        f"and 4.50 to {tail} thereafter."
    )
    issues = _step_issues(span, "4.50 to 1.00", "4.50 to 1.00", "4.50", "multiple")
    assert any("split" in issue for issue in issues)


_RAW_LEAD = "The Leverage Ratio shall not exceed "


def _raw_issues(quote: str, text: str, value: str) -> list[str]:
    span = quote + ". The Borrower shall deliver a Compliance Certificate."
    return _step_issues(span, quote, text, value, "multiple")


@pytest.mark.parametrize(
    ("token", "text", "value"),
    [
        ("5\u200b.0x", ".0x", "0.0"),
        ("4\u200b50x", "50x", "50"),
        ("4\u200b.50 to 1.00", ".50 to 1.00", "0.50"),
        ("4\u2060.50 to 1.00", ".50 to 1.00", "0.50"),
        ("4\ufeff.50x", ".50x", "0.50"),
    ],
)
def test_an_invisible_character_split_in_the_raw_quote_is_refused(
    token: str, text: str, value: str
) -> None:
    issues = _raw_issues(_RAW_LEAD + token, text, value)
    assert any("split" in issue for issue in issues)


@pytest.mark.parametrize(
    ("quote", "text"),
    [
        ("The Leverage\u200bRatio shall not exceed 4.50x", "4.50x"),
        ("\ufeffThe Leverage Ratio shall not exceed 4.50x", "4.50x"),
        ("The Leverage Ratio shall not exceed\u200b 4.50x", "4.50x"),
        ("The Leverage Ratio shall not exceed \u20604.50 to 1.00", "4.50 to 1.00"),
        ("The Leverage Ratio shall not exceed 4.50x\u200b", "4.50x"),
    ],
)
def test_an_invisible_character_away_from_a_number_is_no_split(quote: str, text: str) -> None:
    assert _raw_issues(quote, text, "4.50") == []
