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


@pytest.mark.parametrize(
    "term", ["1.5,000", "1,000.5,000", "1.500,00", "1,000.5.5", "1,0 (prior carrying 2,000)"]
)
def test_backtracked_or_later_read_is_refused(term: str) -> None:
    assert _secured(term) is None


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        ("1,000 (FY2023 carrying 900)", "1100"),
        ("1,000.5.", "1100.5"),
        ("1,000 — 2029", "1100"),
        ("0", "100"),
        ("0.00", "100"),
    ],
)
def test_first_stated_figure_is_the_one_read(term: str, expected: str) -> None:
    got = _secured(term)
    assert got is not None
    assert got[1] == decimal.Decimal(expected)


@pytest.mark.parametrize("term", ["8,64 (FY2023 carrying 6,179)", "1,0 carrying 500"])
def test_malformed_first_figure_never_falls_through(term: str) -> None:
    assert _secured(term) is None


def _register(*rows: str) -> str:
    return "\n".join(["| Instrument | Dec 31, 2023 |", "| --- | --- |", *rows])


@pytest.mark.parametrize("figure", ["1,000", "1,0"])
def test_malformed_figure_still_counts_as_stated_unclassified(figure: str) -> None:
    text = _register(
        "| Term loans aggregate | carrying 5 |",
        "| Trade receivable securitization | carrying 100 |",
        f"| Revolving facility | carrying {figure} |",
    )
    got = c.secured_debt(c.markdown_tables(text, "x.md"))
    assert got is not None
    assert got[1] is None
    assert got[2] == "the debt register has a row that cannot be classified: Revolving facility"


@pytest.mark.parametrize("figure", ["5", "1,0"])
def test_malformed_figure_still_counts_as_stated_repeat(figure: str) -> None:
    text = _register(
        "| Term loans aggregate | carrying 5 |",
        "| Trade receivable securitization | carrying 100 |",
        f"| Term loans aggregate | carrying {figure} |",
    )
    got = c.secured_debt(c.markdown_tables(text, "x.md"))
    assert got is not None
    assert got[1] is None
    assert got[2] == "the debt register repeats a row label: Term loans aggregate"


def test_long_digit_comma_cell_is_refused() -> None:
    assert _secured("1," * 1999) is None
    assert _secured("1" * 3990) is not None


def test_long_digit_run_with_malformed_tail_is_refused() -> None:
    assert _secured("1" * 3980 + ",0") is None
