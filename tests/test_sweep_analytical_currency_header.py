"""ANALYTICAL-Q-013: a header stating a currency other than the book's refuses typed rows."""

import pytest

from deploy_workflow import statement_compose as sc


@pytest.mark.parametrize(
    "header",
    [
        "HK$ in millions",
        "CHF in millions",
        "¥ in millions",
        "SEK millions",
        "NZ$ thousands",
        "S$000",
        "R$ in thousands",
        "₹ in crore",
        "NOK millions",
        "JPY millions",
    ],
)
def test_usd_book_refuses_other_currency_header(header: str) -> None:
    assert sc._currency_matches("USD", header) is False


@pytest.mark.parametrize(
    ("book", "header"),
    [
        ("USD", "US$ in millions"),
        ("USD", "$ in millions"),
        ("USD", "in millions"),
        ("EUR", "€m"),
        ("EUR", "Euro in millions"),
        ("GBP", "Sterling millions"),
        ("GBP", "GBP £m"),
        ("CHF", "CHF in millions"),
        ("SEK", "SEK millions"),
    ],
)
def test_book_currency_header_still_accepted(book: str, header: str) -> None:
    assert sc._currency_matches(book, header) is True
