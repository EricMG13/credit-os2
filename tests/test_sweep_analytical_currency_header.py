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


@pytest.mark.parametrize(
    ("book", "header", "expected"),
    [
        ("CNY", "¥ in millions", True),
        ("CNY", "RMB ¥ millions", True),
        ("JPY", "¥ in millions", True),
        ("USD", "¥ in millions", False),
        ("USD", "$ in millions, Yen Nguyen, CFO", True),
        ("USD", "$ in millions, nok sek and Sek ordinary words", True),
        ("USD", "in millions, amounts in yen", False),
        ("SEK", "SEK millions", True),
        ("USD", "CNH millions", False),
        ("CNH", "CNH millions", True),
        ("USD", "MXN millions", False),
        ("USD", "PLN millions", False),
        ("USD", "CZK millions", False),
        ("USD", "HUF millions", False),
        ("USD", "TRY millions", False),
        ("USD", "ZAR millions", False),
        ("USD", "try to reconcile, USD millions", True),
    ],
)
def test_yen_sign_and_whole_uppercase_codes(book: str, header: str, expected: bool) -> None:
    assert sc._currency_matches(book, header) is expected
