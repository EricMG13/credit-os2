"""P10 R-11: the Model sheet's debt register reads `carrying <n>` as the library does (R-05).

A malformed figure in a secured row is refused (no total, COMPONENT_MISSING), never summed; a
well-formed figure is read exactly. Answer key: probe r1-defects-carrying-malformed (P10).
"""

from decimal import Decimal

import pytest

from deploy_workflow import model_handoff_delivery as m
from deploy_workflow.credit_os import cashflow as lib
from deploy_workflow.handoff_delivery import HandoffInput

HEADERS = ["Instrument", "Dec 31, 2023"]


class _Reader(m._AnnualReader):
    """The reader `_secured_register` takes, over fixed rows; the parts it never reads are unset."""

    def __init__(self, rows: list[list[str]]) -> None:
        self.spec = HandoffInput(path="annual.md", sha256="0" * 64)
        self.citations = {}
        self.rows = rows

    def table_at(self, anchor: str) -> tuple[list[str], list[tuple[int, str, list[str]]]]:
        return HEADERS, [(i + 3, "|", r) for i, r in enumerate(self.rows)]


def _register(term: str, extra: list[list[str]] | None = None) -> m._Register:
    rows = [["Term loans aggregate", f"carrying {term}"]]
    rows.append(["Trade receivable securitization", "carrying 100"])
    rows.extend(extra or [])
    return m._secured_register(_Reader(rows), "anchor")


@pytest.mark.parametrize("term", ["1,0", "1,2345", "1,,000", "12,34,567"])
def test_malformed_carrying_in_secured_row_is_not_summed(term: str) -> None:
    got = _register(term)
    assert got.total.value is None
    assert got.total.reason == "COMPONENT_MISSING"


@pytest.mark.parametrize(
    "term", ["1.5,000", "1,000.5,000", "1.500,00", "1,000.5.5", "1,0 (prior carrying 2,000)"]
)
def test_backtracked_or_later_read_is_refused(term: str) -> None:
    assert _register(term).total.value is None


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        ("1,000", "1100"),
        ("1000", "1100"),
        ("1,000.5", "1100.5"),
        ("250", "350"),
        ("1,000, maturing 2029", "1100"),
        ("1,000.", "1100"),
        ("1,000 (FY2023 carrying 900)", "1100"),
    ],
)
def test_well_formed_carrying_reads_exactly(term: str, expected: str) -> None:
    assert _register(term).total.value == Decimal(expected)


def test_malformed_figure_in_unclassified_row_still_flags_it() -> None:
    got = _register("1,000", [["Mystery facility", "carrying 1,0"]])
    assert got.total.reason == "UNCLASSIFIED_ROW"
    assert got.total.note == "Mystery facility"


def test_twin_uses_the_librarys_carrying_patterns() -> None:
    """M1: one definition, so the two readers cannot drift apart."""
    assert m.CARRYING_STATED is lib.CARRYING_STATED
    assert m.strict_carrying is lib.strict_carrying


@pytest.mark.parametrize(
    ("term", "source_text"),
    [
        ("1,000, maturing 2029", "carrying 1,000,"),
        ("250,", "carrying 250,"),
        ("1,000.5", "carrying 1,000.5"),
        ("1,000", "carrying 1,000"),
    ],
)
def test_source_text_is_the_stated_figure_as_written(term: str, source_text: str) -> None:
    """L1: the published source text is byte-identical to the parent's (the stated match)."""
    assert _register(term).total.sources[0].cell_text == source_text


MALFORMED_GROUPS = [
    "6,\u0660\u0660\u0660",  # a non-ASCII digit group after a comma
    "\u0666\u0662\u0666",  # non-ASCII digits only
    "4,\uff10\uff10\uff10",
    "438,\u200b916",  # a zero-width space after a comma
    "283,\u00ad177",  # a soft hyphen after a comma
    "28, 469",
    "276 133",
    "276\u00a0133",
    "259\u2009555",
    "535\u202f216",
    "260'288",
    "864\u2019204",
    "763\u066c283",
    "978\uff0c115",
    "953\ufe50867",
    "651\u00b7547",
    "547_067",
    "0,100",
    "0,000",
    "01,000",
    "000,000",
]


def _library(term: str) -> lib.SecuredDebt | None:
    text = "\n".join(
        [
            "| Instrument | Dec 31, 2023 |",
            "| --- | --- |",
            f"| Term loans aggregate | carrying {term} |",
            "| Trade receivable securitization | carrying 100 |",
        ]
    )
    return lib.secured_debt(lib.markdown_tables(text, "annual.md"))


@pytest.mark.parametrize("term", MALFORMED_GROUPS)
def test_a_digit_group_continued_by_a_separator_is_refused_in_both_readers(term: str) -> None:
    """P2: the first group is never summed alone; the figure is missing."""
    got = _register(term)
    assert got.total.value is None
    assert got.total.reason == "COMPONENT_MISSING"
    found = _library(term)
    assert found is None or found[1] is None


@pytest.mark.parametrize("term", ["0", "0.00", "100", "1,000. 2029", "5 x"])
def test_well_formed_figures_are_still_read(term: str) -> None:
    assert _register(term).total.value is not None
    found = _library(term)
    assert found is not None
    assert found[1] is not None
