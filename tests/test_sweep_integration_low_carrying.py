"""Low batch item 3: a `carrying <n>` figure is refused when more digits follow it, whatever
separates them (any run of whitespace and invisible characters, at most one separator mark, then
a digit of any script), and read exactly when nothing numeric follows. Answer key: probe
rr59_p2_residual (scratchpad), whose 'adjacent' cases the fixed list missed."""

import pytest

from deploy_workflow.credit_os.cashflow import CARRYING_STATED, strict_carrying


def _read(cell: str) -> str | None:
    found = strict_carrying(CARRYING_STATED.search(cell), cell)
    return None if found is None else found.group(1)


_CONTINUED = [
    "1,\u2066000",  # isolates, embeddings and marks after a comma
    "1,\u2069000",
    "1,\u202a000",
    "1,\u202c000",
    "1,\u061c000",
    "1,\u2061000",
    "1,\u180e000",
    "1,\u034f000",  # default-ignorable, not Cf
    "1\u200b000",  # no comma
    "1\u2060000",
    "1\u00ad000",
    "1\ufeff000",
    "1\u200d000",
    "276  133",  # two spaces
    "276 \u00a0133",
    "260'\u200b288",  # a separator then an invisible character
    "260\u02bc288",  # apostrophe-like marks
    "260\uff07288",
    "260\u2032288",
    "1,000.\u200b5",  # a decimal continued invisibly or in another script
    "1,000.\u0665",
    "1,000\u0665",  # still refused: a digit of any script
    "28, 469",
    "438,\u200b916",
    "1, \u200b000",
    "1,000, 2029",
    "500 2031",
]


@pytest.mark.parametrize("figure", _CONTINUED)
def test_a_figure_whose_digits_continue_is_refused(figure: str) -> None:
    assert _read(f"carrying {figure}") is None


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("carrying 1,000", "1,000"),
        ("carrying 1,000, due 2029", "1,000"),
        ("carrying 1,000. Net of costs", "1,000"),
        ("carrying 486/649", "486"),
        ("carrying 1,000 (FY2023 carrying 900)", "1,000"),
        ("carrying 8,642 after issuance costs 25 and discount 35", "8,642"),
        ("carrying 1,000 \u200b notes", "1,000"),
    ],
)
def test_an_ordinary_wording_is_read_exactly(cell: str, expected: str) -> None:
    assert _read(cell) == expected


def test_a_full_stop_then_a_space_then_a_year_is_a_figure_then_a_year() -> None:
    assert _read("carrying 1,000. 2029 maturity") == "1,000"
