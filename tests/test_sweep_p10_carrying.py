"""P10 R-05: the debt register's `carrying <n>` reader refuses malformed thousands."""

import decimal

import pytest

from deploy_workflow.credit_os import cashflow as c


def _secured(term: str) -> tuple[str, decimal.Decimal | None, str | None] | None:
    text = "\n".join(
        [
            "| Instrument | Dec 31, 2023 |",
            "| --- | --- |",
            f"| Term loans aggregate | carrying {term} |",
            "| Trade receivable securitization | carrying 100 |",
        ]
    )
    return c.secured_debt(c.markdown_tables(text, "x.md"))


@pytest.mark.parametrize("term", ["1,0", "1,2345", "1,,000", "12,34,567"])
def test_malformed_carrying_is_not_summed(term: str) -> None:
    assert _secured(term) is None


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        ("1,000", "1100"),
        ("1000", "1100"),
        ("1,000.5", "1100.5"),
        ("250", "350"),
        ("1,000, maturing 2029", "1100"),
        ("1,000.", "1100"),
    ],
)
def test_well_formed_carrying_reads_exactly(term: str, expected: str) -> None:
    got = _secured(term)
    assert got is not None
    assert got[1] == decimal.Decimal(expected)
