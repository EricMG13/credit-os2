"""Q-013-r2: currency names and codes match in any case, on word boundaries, so a row in a
different currency from the book never matches
(docs/rulings/2026-11-16-reporting-currency-from-sources.md)."""

import pytest

from deploy_workflow import statement_compose as sc


@pytest.mark.parametrize(
    ("book", "text", "expected"),
    [
        ("EUR", "in usd millions", False),
        ("USD", "Yen in millions", False),
        ("USD", "in eur millions", False),
        ("USD", "Canadian dollars, CAD millions", False),
        ("EUR", "in gbp thousands", False),
        ("USD", "USD millions", True),
        ("USD", "in US$ m", True),
        ("USD", "in usd millions", True),
        ("EUR", "in eur millions", True),
        ("JPY", "Yen in millions", True),
        ("USD", "$ in millions, Yen Nguyen, CFO", True),
        ("USD", "in millions, the cad and the all of it", True),
        ("USD", "nok sek and Sek ordinary words, $ millions", True),
    ],
)
def test_currency_matching_is_case_insensitive_on_word_boundaries(
    book: str, text: str, expected: bool
) -> None:
    assert sc._currency_matches(book, text) is expected


@pytest.mark.parametrize(
    ("book", "text", "expected"),
    [
        ("USD", "USD millions, FY2023 Aud", True),
        ("USD", "Yen MM", False),
        ("USD", "Yen Mln", False),
        ("USD", "Yen Tn", False),
        ("USD", "Yen Trillions", False),
        ("USD", "AUD millions", False),
    ],
)
def test_aud_uppercase_only_and_yen_scale_words(book: str, text: str, expected: bool) -> None:
    assert sc._currency_matches(book, text) is expected
