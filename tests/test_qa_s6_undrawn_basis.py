"""D1010: the settled facility-undrawn rule, expected figures worked by hand (made-up figures).

Base undrawn is 50 (millions; thousands are the same figures times 1000). Three forecast years,
the second ends 2028-03-31, so a maturity of 2027-09-30 leaves liquidity at the end of FY2027
(the second year) and one of 2028-09-30 at the end of FY2028 (the third). The published undrawn
is [50, x, y]: base undrawn less the stated amounts of the facilities that LEAVE (`repaid` or
`expires`, maturing inside the forecast), never below 0. Debt rows give commitment less drawn.

Rule 1: any facility's undrawn is at most its row's commitment less drawn (0 when over-drawn);
equal is accepted, lower must be printed in CP-1. Rule 2: the leaving facilities total at most
base undrawn plus half of the last written place of each amount and of base undrawn (integers
here, so 0.5 each). Rule 3: null is always accepted, and 0.

Worked rows (N = North Revolver, S = South Line; "row" is commitment less drawn):
    fault shape   N row 40 stays at 35 (refinanced), S row 15 leaves at 15     -> 50, 35, 35
    same, N as 40 N stays at 40 (equal to its row), S leaves at 15               -> 50, 35, 35
    F1  N row 55 leaves 5 -> 45; 50 -> 0; 55 -> total 55 > 50.5; null -> 50
    F1b N row 40 leaves 35 -> 15; 40 -> 10
    F2  N row 40 leaves 36, S stays 15 -> 14;  N leaves 35 -> 15
    F3  thousands: N row 40,000 leaves 34,000 printed -> 50 - 34 = 16; 35,000 -> 15; 36,000 -> 14;
        34,000 not printed -> refused
    F4  N row 55 leaves 50 -> 0 (S drawn 25 on 20, row floor 0); N 55 -> total 55 > 50.5 refused
    L0  N row 40 leaves 5, S (row 45) stays 45 -> 45
    L1  N row 40 leaves 40, S (row 45) stays 10 -> 10;  L2 S null -> 10
    last year's 30 and this year's 35 printed, row 40: 35 -> 15; 30 -> 20
    two leave: N 35 (FY2027) and S 15 (FY2028) -> 50, 15, 0; N 40 and S 15 -> 55 > 51.5 refused
    both leave, same year: 36 + 15 = 51 <= 50 + 3 x 0.5 = 51.5 -> 0 (not -1); 40 + 15 = 55 refused
    thousands: 36,000 + 15,000 = 51,000 > 50,001.5 refused; 35,001 + 15,000 = 50,001 <= 50,001.5
        -> published 0 (the allowance is half a thousand, not half a million); 35,002 + 15,000
        = 50,002 > 50,001.5 refused
    one decimal: N row 55 leaves 50.5: 50.5 <= 50 + 0.05 + 0.5 = 50.55 -> 0; 50.6 > 50.55 refused
"""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.owners import cpos_forecast
from deploy_workflow.owners.cpos_launch import _forecast_issues
from tests.test_qa_s6_facilities import (
    MATURITY,
    _block,
    _cp1,
    _facility,
    _limits_naming,
    _reference,
    _task,
)
from tests.test_qa_s6_facility_rows import _exact, _files, _register

N, S = "North Revolver", "South Line"
LATE = "2028-09-30"  # inside the third forecast year, FY2028
BEYOND = "2029-09-30"  # after the forecast
NO_BASE = {"amount": None, "reason": "CP-1 states no base undrawn commitment."}

ASK_ONE = (
    "Write the amount CP-1 gives as available for this facility, after letters of credit and "
    "other limits, or null if it gives none or base undrawn does not count the facility."
)
ASK_EACH = (
    "Write the amount CP-1 gives as available for each, after letters of credit and other "
    "limits, or null where it gives none or base undrawn does not count the facility."
)
ADVICE = "Correct the facilities; if you cannot, write `facilities` as null and keep the drivers."
FULL = (
    "That is its full commitment less what is drawn. If letters of credit or other limits "
    "reduce what can be borrowed, or the starting liquidity does not count this facility, too "
    "much is removed."
)
LOWER = (
    "Its commitment less what is drawn is {row}. Letters of credit or other limits may explain "
    "the difference; if {undrawn} is not the amount the starting liquidity counts for it, the "
    "wrong amount is removed."
)
ZERO = (
    "The forward credit model states nothing undrawn for it, so none is removed from accessible "
    "liquidity. Its commitment less what is drawn is {row}; if the starting liquidity counts any "
    "of that, too little is removed."
)
NULL_SENTENCE = (
    "No undrawn commitment is stated for it, so none is removed from accessible liquidity."
)
BALANCE_ONLY = (
    "facility North Revolver balance 0 disagrees with its CP-1 debt row: write balance as 20 and "
    "state `repaid` or `refinanced`: `expires` is only for a facility with nothing drawn"
)


def _above(name: str, undrawn: Any, row: Any) -> str:
    return (
        f"CP-2G: facility {name} undrawn {undrawn} is more than its commitment less drawn, "
        f"{row}, in CP-1's debt table. {ASK_ONE}"
    )


def _unprinted(name: str, undrawn: Any) -> str:
    return f"CP-2G: facility {name} undrawn {undrawn} is not printed in CP-1. {ASK_ONE}"


def _total(total: Any, base: Any) -> str:
    return (
        f"CP-2G: the facilities that leave have undrawn amounts totalling {total}, more than "
        f"base undrawn {base}. {ASK_EACH}"
    )


def _head(name: str, treatment: str, due: str) -> tuple[str, str]:
    """Today's opening of a leaving facility's limit and the joint before 'undrawn'."""
    if treatment == "expires":
        return f"{name} expires on {due}", "; its"
    repaid = (
        f"{name} is repaid at maturity {due} (FY{due[:4]}), as the forward credit model "
        "states; that year bears a full year's interest"
    )
    return repaid, ". Its"


def _line(
    name: str, treatment: str, undrawn: int | None, row: int | None, due: str = MATURITY
) -> str:
    """The facility's scope limit: today's sentence, then the settled reader line when the
    facility leaves, states an amount and has a readable debt row (`row` is commitment less
    drawn in millions; None or 0 when there is none to speak of). Written out, not read from src."""
    head, joint = _head(name, treatment, due)
    if undrawn is None:
        return f"{head}. {NULL_SENTENCE}"
    if undrawn == 0:
        return f"{head}." + (f" {ZERO.format(row=row)}" if row else "")
    fy = due[:4]
    text = f"{head}{joint} undrawn {undrawn} leaves accessible liquidity from the end of FY{fy}."
    if not row:
        return text
    return f"{text} " + (FULL if row == undrawn else LOWER.format(row=row, undrawn=undrawn))


def _row(name: str, drawn: Any, commitment: Any, k: int = 1) -> str:
    def cell(value: Any) -> str:
        return value if isinstance(value, str) else f"{value * k:,}"

    return f"| {name} | USD | {cell(drawn)} | {cell(drawn)} | {cell(commitment)} | 4.00% | - | - |"


def _fac(spec: tuple[Any, ...], k: int = 1) -> dict[str, Any]:
    """A facility from (name, drawn, treatment, undrawn[, maturity]); `undrawn` in millions
    (times k), or a string already in the block's unit."""
    name, drawn, treatment, undrawn, *rest = spec
    due = rest[0] if rest else MATURITY
    raw = undrawn if isinstance(undrawn, str) else None
    facility = _facility(
        name, drawn, "4.00", due, k, treatment=treatment, undrawn=None if raw else undrawn
    )
    if raw is not None:
        facility["undrawn"] = raw
    return facility


def _build(rows, facilities, k=1, printed=(), **base: Any) -> tuple[str, str]:
    """(CP-2G's block, CP-1); every amount in `printed` (millions times k) is printed in CP-1."""
    cp1 = _cp1(k) + _register(*(_row(n, d, c, k) for n, d, c in rows))
    cp1 += "\nThe stated rate of every facility is 4.00%.\n"  # prints the rate when no row does
    for amount in printed:
        shown = amount if isinstance(amount, str) else f"{amount * k:,}"
        cp1 += f"\nAvailable for a facility: {shown}\n"
    made = [_fac(f, k) for f in facilities]
    return _block(made, k=k, **base), cp1


def _published(rows, facilities, k=1, printed=(), **base: Any) -> dict[str, Any]:
    block, cp1 = _build(rows, facilities, k, printed, **base)
    return _exact(block, cp1)


def _refusal(tmp_path: Path, block: str, cp1: str) -> tuple[str, str]:
    """The ValueError text when the block is built, and the issue sent back to the model."""
    with pytest.raises(ValueError) as refused:
        _files(block, cp1)
    task = replace(_task(tmp_path, ""), handoffs={"CP-1": cp1.encode()})
    (issue,) = _forecast_issues(task, block)
    return str(refused.value), issue


def _sent_back(message: str) -> str:
    return f"Forecast inputs: {message.removesuffix('.')}. {ADVICE}"


def _leaving_lines(exact: dict[str, Any], name: str) -> list[str]:
    return [
        limit
        for limit in _limits_naming(exact, name)
        if limit.startswith(name) and ("expires on" in limit or "repaid at" in limit)
    ]


NORTH_40 = (N, 0, 40)
SOUTH_35 = (S, 20, 35)
SOUTH_45 = (S, 20, 65)  # commitment less drawn 45

# rows (millions), facilities (name, drawn, treatment, undrawn[, maturity]), printed amounts,
# published undrawn, and each leaving facility's full scope limit.
ACCEPTED = {
    "fault-shape": (
        [NORTH_40, SOUTH_35],
        [(N, 0, "refinanced", 35), (S, 20, "repaid", 15)],
        (35,),
        [50, 35, 35],
        {S: _line(S, "repaid", 15, 15)},
    ),
    "fault-shape-north-written-as-40": (
        [NORTH_40, SOUTH_35],
        [(N, 0, "refinanced", 40), (S, 20, "repaid", 15)],
        (),
        [50, 35, 35],
        {S: _line(S, "repaid", 15, 15)},
    ),
    "F1-5": (
        [(N, 0, 55)],
        [(N, 0, "expires", 5)],
        (5,),
        [50, 45, 45],
        {N: _line(N, "expires", 5, 55)},
    ),
    "F1-50-printed-as-base-undrawn": (
        [(N, 0, 55)],
        [(N, 0, "expires", 50)],
        (),
        [50, 0, 0],
        {N: _line(N, "expires", 50, 55)},
    ),
    "F1-null": (
        [(N, 0, 55)],
        [(N, 0, "expires", None)],
        (),
        [50, 50, 50],
        {N: _line(N, "expires", None, 55)},
    ),
    "F1-null-refinanced": ([(N, 0, 55)], [(N, 0, "refinanced", None)], (), [50, 50, 50], {}),
    "F1b-35": (
        [NORTH_40],
        [(N, 0, "expires", 35)],
        (35,),
        [50, 15, 15],
        {N: _line(N, "expires", 35, 40)},
    ),
    "F1b-40": (
        [NORTH_40],
        [(N, 0, "expires", 40)],
        (),
        [50, 10, 10],
        {N: _line(N, "expires", 40, 40)},
    ),
    "F2-36": (
        [NORTH_40, SOUTH_35],
        [(N, 0, "expires", 36), (S, 20, "refinanced", 15)],
        (36,),
        [50, 14, 14],
        {N: _line(N, "expires", 36, 40)},
    ),
    "F2-35": (
        [NORTH_40, SOUTH_35],
        [(N, 0, "expires", 35), (S, 20, "refinanced", 15)],
        (35,),
        [50, 15, 15],
        {N: _line(N, "expires", 35, 40)},
    ),
    "F3-34-printed": (
        [NORTH_40],
        [(N, 0, "expires", 34)],
        (34,),
        [50, 16, 16],
        {N: _line(N, "expires", 34, 40)},
    ),
    "F3-35-printed": (
        [NORTH_40],
        [(N, 0, "expires", 35)],
        (35,),
        [50, 15, 15],
        {N: _line(N, "expires", 35, 40)},
    ),
    "F3-36-printed": (
        [NORTH_40],
        [(N, 0, "expires", 36)],
        (36,),
        [50, 14, 14],
        {N: _line(N, "expires", 36, 40)},
    ),
    "F4-50": (
        [(N, 0, 55), (S, 25, 20)],
        [(N, 0, "expires", 50), (S, 25, "refinanced", None)],
        (),
        [50, 0, 0],
        {N: _line(N, "expires", 50, 55)},
    ),
    "F4-listed-row-states-0": (
        [(N, 0, 55), (S, 25, 20)],
        [(N, 0, "expires", 50), (S, 25, "refinanced", 0)],
        (),
        [50, 0, 0],
        {N: _line(N, "expires", 50, 55)},
    ),
    "L0-5-and-45": (
        [NORTH_40, SOUTH_45],
        [(N, 0, "expires", 5), (S, 20, "refinanced", 45)],
        (5,),
        [50, 45, 45],
        {N: _line(N, "expires", 5, 40)},
    ),
    "L1": (
        [NORTH_40, SOUTH_45],
        [(N, 0, "expires", 40), (S, 20, "refinanced", 10)],
        (10,),
        [50, 10, 10],
        {N: _line(N, "expires", 40, 40)},
    ),
    "L2": (
        [NORTH_40, SOUTH_45],
        [(N, 0, "expires", 40), (S, 20, "refinanced", None)],
        (),
        [50, 10, 10],
        {N: _line(N, "expires", 40, 40)},
    ),
    "last-year-30-this-year-35-states-35": (
        [NORTH_40],
        [(N, 0, "expires", 35)],
        (30, 35),
        [50, 15, 15],
        {N: _line(N, "expires", 35, 40)},
    ),
    "last-year-30-this-year-35-states-30": (
        [NORTH_40],
        [(N, 0, "expires", 30)],
        (30, 35),
        [50, 20, 20],
        {N: _line(N, "expires", 30, 40)},
    ),
    "two-leave-in-different-years": (
        [NORTH_40, SOUTH_35],
        [(N, 0, "expires", 35), (S, 20, "repaid", 15, LATE)],
        (35,),
        [50, 15, 0],
        {N: _line(N, "expires", 35, 40), S: _line(S, "repaid", 15, 15, LATE)},
    ),
    "maturity-after-the-forecast-is-not-totalled": (
        [NORTH_40, SOUTH_35],
        [(N, 0, "expires", 40, BEYOND), (S, 20, "repaid", 15)],
        (),
        [50, 35, 35],
        {S: _line(S, "repaid", 15, 15)},
    ),
    "refinanced-is-not-totalled": (
        [NORTH_40, SOUTH_35],
        [(N, 0, "refinanced", 40), (S, 20, "repaid", 15)],
        (),
        [50, 35, 35],
        {S: _line(S, "repaid", 15, 15)},
    ),
    "zero-expires-with-a-positive-row": (
        [NORTH_40],
        [(N, 0, "expires", 0)],
        (),
        [50, 50, 50],
        {N: _line(N, "expires", 0, 40)},
    ),
    "zero-repaid-with-a-positive-row": (
        [SOUTH_35],
        [(S, 20, "repaid", 0)],
        (),
        [50, 50, 50],
        {S: _line(S, "repaid", 0, 15)},
    ),
    "zero-on-a-fully-drawn-row-adds-nothing": (
        [(S, 20, 20)],
        [(S, 20, "repaid", 0)],
        (),
        [50, 50, 50],
        {S: _line(S, "repaid", 0, 0)},
    ),
    "zero-on-an-over-drawn-row-adds-nothing": (
        [(S, 25, 20)],
        [(S, 25, "repaid", 0)],
        (),
        [50, 50, 50],
        {S: _line(S, "repaid", 0, 0)},
    ),
}


@pytest.mark.parametrize("k", [1, 1000])
@pytest.mark.parametrize("case", sorted(ACCEPTED))
def test_accepted_undrawn_and_reader_lines(case: str, k: int) -> None:
    rows, facilities, printed, undrawn, lines = ACCEPTED[case]
    exact = _published(rows, facilities, k, printed)
    assert _reference(exact, "undrawn") == [Decimal(x) for x in undrawn]
    for name, line in lines.items():
        assert _leaving_lines(exact, name) == [line]
    for name in {f[0] for f in facilities} - set(lines):  # no reader line for the others
        assert not any("commitment less what is drawn" in x for x in _limits_naming(exact, name))


def test_the_four_reader_lines_word_for_word() -> None:
    """Pinned at the note's own figures (North, row 40), not through `_line`."""
    full = _published([NORTH_40], [(N, 0, "expires", 40)])
    assert _leaving_lines(full, N) == [
        (
            "North Revolver expires on 2027-09-30; its undrawn 40 leaves accessible liquidity "
            "from the end of FY2027. That is its full commitment less what is drawn. If letters "
            "of credit or other limits reduce what can be borrowed, or the starting liquidity "
            "does not count this facility, too much is removed."
        )
    ]
    lower = _published([NORTH_40], [(N, 0, "expires", 35)], printed=(35,))
    assert _leaving_lines(lower, N) == [
        (
            "North Revolver expires on 2027-09-30; its undrawn 35 leaves accessible liquidity "
            "from the end of FY2027. Its commitment less what is drawn is 40. Letters of credit "
            "or other limits may explain the difference; if 35 is not the amount the starting "
            "liquidity counts for it, the wrong amount is removed."
        )
    ]
    zero = _published([NORTH_40], [(N, 0, "expires", 0)])
    assert _leaving_lines(zero, N) == [
        (
            "North Revolver expires on 2027-09-30. The forward credit model states nothing "
            "undrawn for it, so none is removed from accessible liquidity. Its commitment less "
            "what is drawn is 40; if the starting liquidity counts any of that, too little is "
            "removed."
        )
    ]
    null = _published([NORTH_40], [(N, 0, "expires", None)])
    assert _leaving_lines(null, N) == [
        (
            "North Revolver expires on 2027-09-30. No undrawn commitment is stated for it, so "
            "none is removed from accessible liquidity."
        )
    ]


@pytest.mark.parametrize("treatment", ["repaid", "expires"])
def test_no_base_undrawn_draws_none_of_the_three_lines(treatment: str) -> None:
    drawn = 0 if treatment == "expires" else 20
    rows = [(N, drawn, drawn + 40)]
    head, _ = _head(N, treatment, MATURITY)
    zero = _published(rows, [(N, drawn, treatment, 0)], undrawn=NO_BASE)
    assert _leaving_lines(zero, N) == [f"{head}."]
    positive = _published(rows, [(N, drawn, treatment, 35)], printed=(35,), undrawn=NO_BASE)
    assert _leaving_lines(positive, N) == [
        f"{head}. Its undrawn 35 is not deducted, because the base undrawn is not stated."
    ]
    assert _reference(positive, "undrawn") == [None, None, None]


def test_no_base_undrawn_accepts_zero_and_a_printed_positive_amount() -> None:
    for undrawn in (0, 35):
        exact = _published([NORTH_40], [(N, 0, "expires", undrawn)], printed=(35,), undrawn=NO_BASE)
        assert _reference(exact, "undrawn") == [None, None, None]


def test_no_readable_debt_row_keeps_todays_line() -> None:
    """No row of that name: the amount must be printed and no reader sentence is added."""
    exact = _published([], [(N, 0, "expires", 20)], printed=(20,))
    assert _leaving_lines(exact, N) == [
        (
            "North Revolver expires on 2027-09-30; its undrawn 20 leaves accessible liquidity "
            "from the end of FY2027."
        )
    ]
    assert _reference(exact, "undrawn") == [50, 30, 30]


@pytest.mark.parametrize("treatment", ["expires", "repaid"])
@pytest.mark.parametrize("undrawn", [None, 0])
def test_null_and_zero_are_accepted_with_no_debt_row(treatment: str, undrawn: int | None) -> None:
    exact = _published([], [(N, 0 if treatment == "expires" else 20, treatment, undrawn)])
    assert _reference(exact, "undrawn") == [50, 50, 50]


@pytest.mark.parametrize("undrawn", [None, 0])
def test_expires_accepts_null_and_zero(undrawn: int | None) -> None:
    """The old refusal 'must state an undrawn commitment above 0' is gone."""
    exact = _published([NORTH_40], [(N, 0, "expires", undrawn)])
    assert _reference(exact, "undrawn") == [50, 50, 50]


# --- the three refusals, word for word, through the forecast and `_forecast_issues` -------------

# rows, facilities, printed, the message at scale k, and the amount (millions) that must not be
# printed anywhere in CP-1 for the refusal to be the 'not printed' one.
REFUSED: dict[str, tuple[Any, ...]] = {
    "above-the-row": (
        [NORTH_40],
        [(N, 0, "expires", 50)],
        (),
        lambda k: _above(N, 50 * k, 40 * k),
        None,
    ),
    "above-the-row-for-a-facility-that-stays": (
        [NORTH_40],
        [(N, 0, "refinanced", 45)],
        (),
        lambda k: _above(N, 45 * k, 40 * k),
        None,
    ),
    "above-the-row-repaid": (
        [SOUTH_35],
        [(S, 20, "repaid", 20)],
        (),
        lambda k: _above(S, 20 * k, 15 * k),
        None,
    ),
    "above-an-over-drawn-row": (
        [(S, 25, 20)],
        [(S, 25, "repaid", 5)],
        (),
        lambda k: _above(S, 5 * k, 0),
        None,
    ),
    "above-a-row-with-nothing-undrawn": (
        [(N, 0, 0)],
        [(N, 0, "expires", 30)],
        (30,),
        lambda k: _above(N, 30 * k, 0),
        None,
    ),
    "not-printed": (
        [NORTH_40],
        [(N, 0, "expires", 34)],
        (),
        lambda k: _unprinted(N, 34 * k),
        34,
    ),
    "not-printed-for-a-facility-that-stays": (
        [NORTH_40],
        [(N, 0, "refinanced", 34)],
        (),
        lambda k: _unprinted(N, 34 * k),
        34,
    ),
    "cp1-prints-no-undrawn-and-cp2g-worked-it-out": (
        [NORTH_40],
        [(N, 0, "expires", 35)],
        (),
        lambda k: _unprinted(N, 35 * k),
        35,
    ),
    "F1-total-55": (
        [(N, 0, 55)],
        [(N, 0, "expires", 55)],
        (),
        lambda k: _total(55 * k, 50 * k),
        None,
    ),
    "F4-total-55": (
        [(N, 0, 55), (S, 25, 20)],
        [(N, 0, "expires", 55), (S, 25, "refinanced", None)],
        (),
        lambda k: _total(55 * k, 50 * k),
        None,
    ),
    "two-leave-in-different-years-north-as-40": (
        [NORTH_40, SOUTH_35],
        [(N, 0, "expires", 40), (S, 20, "repaid", 15, LATE)],
        (),
        lambda k: _total(55 * k, 50 * k),
        None,
    ),
    "both-leave-in-one-year-north-as-40": (
        [NORTH_40, SOUTH_35],
        [(N, 0, "expires", 40), (S, 20, "repaid", 15)],
        (),
        lambda k: _total(55 * k, 50 * k),
        None,
    ),
}


@pytest.mark.parametrize("k", [1, 1000])
@pytest.mark.parametrize("case", sorted(REFUSED))
def test_refusals_word_for_word_and_sent_back(tmp_path: Path, case: str, k: int) -> None:
    rows, facilities, printed, message, unprinted = REFUSED[case]
    block, cp1 = _build(rows, facilities, k, printed)
    if unprinted is not None:  # the fixture is sound: the amount is printed nowhere in CP-1
        assert not cpos_forecast._printed(cp1, str(unprinted * k))
    refused, issue = _refusal(tmp_path, block, cp1)
    assert refused == message(k)
    # `_FACILITY_REFUSAL` gives the new total message the facility advice the others get.
    assert issue == _sent_back(message(k))


@pytest.mark.parametrize("k", [1, 1000])
@pytest.mark.parametrize("case", sorted(REFUSED))
def test_following_each_refusal_to_null_is_accepted(case: str, k: int) -> None:
    rows, facilities, printed, _, _ = REFUSED[case]
    nulled = [(f[0], f[1], f[2], None, *f[4:]) for f in facilities]
    exact = _published(rows, nulled, k, printed)
    assert _reference(exact, "undrawn") == [50, 50, 50]


def test_total_message_is_in_the_blocks_unit_without_the_dividing_words() -> None:
    """55000 and 50000 at scale 1000 (the block's thousands), no 'after dividing'."""
    block, cp1 = _build([(N, 0, 55)], [(N, 0, "expires", 55)], 1000)
    with pytest.raises(ValueError) as refused:
        _files(block, cp1)
    message = str(refused.value)
    assert message == _total(55000, 50000)
    assert "after dividing" not in message


# --- rule 2's allowance: half the last written place, never below 0 -----------------------------


def test_both_leaving_in_one_year_may_exceed_base_undrawn_by_rounding_and_leave_zero() -> None:
    """36 + 15 = 51 <= 50 + 3 x 0.5 = 51.5: accepted, and the undrawn left is 0, not -1."""
    exact = _published(
        [NORTH_40, SOUTH_35], [(N, 0, "expires", 36), (S, 20, "repaid", 15)], printed=(36,)
    )
    assert _reference(exact, "undrawn") == [50, 0, 0]
    assert _leaving_lines(exact, N) == [_line(N, "expires", 36, 40)]
    assert _leaving_lines(exact, S) == [_line(S, "repaid", 15, 15)]


def test_allowance_is_half_a_thousand_at_scale_1000_not_half_a_million(tmp_path: Path) -> None:
    rows = [NORTH_40, SOUTH_35]
    # 36,000 + 15,000 = 51,000 > 50,000 + 3 x 0.5 = 50,001.5: refused.
    block, cp1 = _build(rows, [(N, 0, "expires", 36), (S, 20, "repaid", 15)], 1000, (36,))
    refused, issue = _refusal(tmp_path, block, cp1)
    assert refused == _total(51000, 50000)
    assert issue == _sent_back(_total(51000, 50000))
    # 35,001 + 15,000 = 50,001 <= 50,001.5: accepted; 50 - 50.001 is negative, so 0.
    exact = _published(
        rows, [(N, 0, "expires", "35001"), (S, 20, "repaid", 15)], 1000, printed=("35,001",)
    )
    assert _reference(exact, "undrawn") == [50, 0, 0]


def test_one_unit_over_the_allowance_at_scale_1000_is_refused(tmp_path: Path) -> None:
    """35,002 + 15,000 = 50,002 > 50,001.5."""
    block, cp1 = _build(
        [NORTH_40, SOUTH_35],
        [(N, 0, "expires", "35002"), (S, 20, "repaid", 15)],
        1000,
        printed=("35,002",),
    )
    refused, _ = _refusal(tmp_path, block, cp1)
    assert refused == _total(50002, 50000)


def test_allowance_follows_the_last_written_place_of_the_amount(tmp_path: Path) -> None:
    """50.5 has one decimal: allowance 0.05 + 0.5 (base 50) = 0.55, so 50.5 passes, 50.6 not."""
    exact = _published([(N, 0, 55)], [(N, 0, "expires", "50.5")], printed=("50.5",))
    assert _reference(exact, "undrawn") == [50, 0, 0]
    block, cp1 = _build([(N, 0, 55)], [(N, 0, "expires", "50.6")], printed=("50.6",))
    refused, _ = _refusal(tmp_path, block, cp1)
    assert refused == _total("50.6", 50)


# --- the rest of the list -----------------------------------------------------------------------


@pytest.mark.parametrize("stated", [0, 5])
def test_an_over_drawn_row_is_floored_at_zero(tmp_path: Path, stated: int) -> None:
    """Drawn 25 on 20: commitment less drawn is 0, not -5. Zero is accepted, 5 is above it."""
    block, cp1 = _build([(S, 25, 20)], [(S, 25, "repaid", stated)], printed=(5,))
    if stated == 0:
        assert _reference(_exact(block, cp1), "undrawn") == [50, 50, 50]
    else:
        refused, _ = _refusal(tmp_path, block, cp1)
        assert refused == _above(S, 5, 0)


def test_expires_with_a_drawn_balance_names_only_the_balance(tmp_path: Path) -> None:
    """Row: 20 drawn on 50. The refusal asks for the balance and says nothing of undrawn."""
    block, cp1 = _build([(N, 20, 50)], [(N, 0, "expires", 5)], printed=(5,))
    refused, issue = _refusal(tmp_path, block, cp1)
    assert refused == f"CP-2G: {BALANCE_ONLY}"
    assert BALANCE_ONLY in issue and "undrawn" not in issue


def test_expires_on_a_fully_drawn_row_names_only_the_balance(tmp_path: Path) -> None:
    """Row: 20 drawn on 20 (nothing undrawn); the stated 30 is not also refused."""
    block, cp1 = _build([(N, 20, 20)], [(N, 0, "expires", 30)], printed=(30,))
    refused, _ = _refusal(tmp_path, block, cp1)
    assert refused == f"CP-2G: {BALANCE_ONLY}"


def test_a_row_with_a_fraction_at_scale_1000_is_accepted_without_leaving_it_out() -> None:
    """10,000 drawn on 50,000.25 (undrawn 40,000.25: no block amount can copy it): 35,000
    printed is accepted; no `does not fit the facility amount format` refusal for undrawn."""
    cp1 = _cp1(1000) + _register(_row(N, "10,000", "50,000.25"))
    cp1 += "\nAvailable for a facility: 35,000\n"
    block = _block([_fac((N, 10, "repaid", 35), 1000)], k=1000)
    exact = _exact(block, cp1)
    assert _reference(exact, "undrawn") == [50, 15, 15]
    (line,) = _leaving_lines(exact, N)
    assert line.startswith(
        "North Revolver is repaid at maturity 2027-09-30 (FY2027), as the forward credit model "
        "states; that year bears a full year's interest. Its undrawn 35 leaves accessible "
        "liquidity from the end of FY2027. Its commitment less what is drawn is 40"
    )
    assert "if 35 is not the amount the starting liquidity counts for it" in line


def test_an_unrepresentable_balance_still_asks_to_leave_the_facility_out() -> None:
    cp1 = _cp1(1000) + _register(_row(N, "20,000.25", "50,000.25"))
    block = _block([_fac((N, 20, "repaid", 30), 1000)], k=1000)
    with pytest.raises(ValueError) as refused:
        _files(block, cp1)
    assert str(refused.value) == (
        "CP-2G: facility North Revolver CP-1 debt row balance 20000.25 "
        "does not fit the facility amount format: leave the facility out"
    )


@pytest.mark.parametrize("treatment", ["repaid", None])
def test_no_readable_row_or_no_treatment_keeps_the_printed_check(
    tmp_path: Path, treatment: str | None
) -> None:
    """A facility with no debt row, and one with no treatment: today's check and words."""
    cp1 = _cp1() + _register(_row(S, 0, 40))  # a row, but not North's
    block = _block([_fac((N, 20, treatment, 23, MATURITY if treatment else None))])
    assert not cpos_forecast._printed(cp1, "23")
    refused, _ = _refusal(tmp_path, block, cp1)
    assert refused == "CP-2G: facility North Revolver undrawn 23 is not printed in CP-1"


def test_a_facility_outside_the_forecast_is_not_totalled_but_keeps_its_row(
    tmp_path: Path,
) -> None:
    """North expires after the forecast and South 15 leaves: only 15 counts. North is still
    held to its own row (rule 1) whatever its maturity: 45 on a row of 40 is refused."""
    block, cp1 = _build(
        [NORTH_40, SOUTH_35], [(N, 0, "expires", 45, BEYOND), (S, 20, "repaid", 15)], printed=(45,)
    )
    refused, _ = _refusal(tmp_path, block, cp1)
    assert refused == _above(N, 45, 40)


# --- D1047: three last fixes --------------------------------------------------------------------

ZERO_ALONE = (
    "The forward credit model states nothing undrawn for it, so none is removed from accessible "
    "liquidity."
)
UNREADABLE_ROWS = {
    "no-row-of-that-name": [(S, 0, 40)],
    "two-rows-of-that-name": [NORTH_40, (N, 0, 30)],
    "commitment-not-a-figure": [(N, "0", "n/a")],
}
UNREADABLE_REPAID_ROWS = dict(UNREADABLE_ROWS) | {"commitment-not-a-figure": [(N, "20", "n/a")]}
ZERO_BASE = {"amount": "0", "reason": None, "row": "undrawn", "period": "FY2025"}


def _zero_base(rows, facilities, printed=()) -> tuple[str, str]:
    """(block, CP-1) with base undrawn 0 in both: CP-1's `undrawn` row prints 0, not 50."""
    block, cp1 = _build(rows, facilities, 1, printed, undrawn=ZERO_BASE)
    assert "| undrawn | 50 |" in cp1
    return block, cp1.replace("| undrawn | 50 |", "| undrawn | 0 |")


@pytest.mark.parametrize("treatment", ["expires", "repaid"])
@pytest.mark.parametrize("case", sorted(UNREADABLE_ROWS))
def test_zero_with_no_readable_debt_row_gets_the_first_sentence_alone(
    case: str, treatment: str
) -> None:
    """Base undrawn 50, North states 0 and CP-1's debt table cannot be read for it: nothing is
    removed (published 50, 50, 50) and the reader line is today's opening, a full stop, then
    the single sentence 'The forward credit model states nothing undrawn for it, so none is
    removed from accessible liquidity.' with no 'commitment less what is drawn' clause."""
    drawn = 0 if treatment == "expires" else 20
    rows = (UNREADABLE_REPAID_ROWS if treatment == "repaid" else UNREADABLE_ROWS)[case]
    exact = _published(rows, [(N, drawn, treatment, 0)])
    head, _ = _head(N, treatment, MATURITY)
    assert _leaving_lines(exact, N) == [f"{head}. {ZERO_ALONE}"]
    assert _reference(exact, "undrawn") == [50, 50, 50]


@pytest.mark.parametrize("case", sorted(UNREADABLE_ROWS))
def test_null_with_no_readable_debt_row_keeps_todays_line(case: str) -> None:
    exact = _published(UNREADABLE_ROWS[case], [(N, 0, "expires", None)])
    assert _leaving_lines(exact, N) == [_line(N, "expires", None, None)]


@pytest.mark.parametrize("treatment", ["expires", "repaid"])
def test_zero_adds_nothing_where_the_readable_row_has_nothing_undrawn(treatment: str) -> None:
    """Row 20 drawn on 20 (commitment less drawn 0), no sentence beyond today's opening."""
    drawn = 0 if treatment == "expires" else 20
    exact = _published([(N, drawn, drawn)], [(N, drawn, treatment, 0)])
    head, _ = _head(N, treatment, MATURITY)
    assert _leaving_lines(exact, N) == [f"{head}."]


@pytest.mark.parametrize("treatment", ["expires", "repaid"])
def test_zero_with_no_base_undrawn_adds_nothing_even_with_no_readable_row(
    treatment: str,
) -> None:
    drawn = 0 if treatment == "expires" else 20
    exact = _published([], [(N, drawn, treatment, 0)], undrawn=NO_BASE)
    head, _ = _head(N, treatment, MATURITY)
    assert _leaving_lines(exact, N) == [f"{head}."]


@pytest.mark.parametrize("zeros", [0, 2])
def test_two_leaving_amounts_totalling_52_against_50_are_refused_with_or_without_zeros(
    tmp_path: Path, zeros: int
) -> None:
    """37 + 15 = 52. Allowance is 0.5 (base) + 0.5 + 0.5 = 1.5 for the two positive amounts
    only: 52 >= 50 + 1.5, refused. Two repaid loans stating 0 beside them add no allowance
    (counting them made it 2.5 and let 52 through)."""
    rows = [NORTH_40, SOUTH_35, (N + " 2", 20, 20), (S + " 2", 20, 20)]
    facilities: list[tuple[Any, ...]] = [(N, 0, "expires", 37), (S, 20, "repaid", 15)]
    if zeros:
        facilities += [(N + " 2", 20, "repaid", 0), (S + " 2", 20, "repaid", 0)]
    block, cp1 = _build(rows, facilities, printed=(37,))
    refused, issue = _refusal(tmp_path, block, cp1)
    assert refused == _total(52, 50)
    assert issue == _sent_back(_total(52, 50))


def test_base_undrawn_0_refuses_any_leaving_amount_above_0(tmp_path: Path) -> None:
    """Base 0, North leaves stating 1 (row 40): total 1 against 0 + 0.5 + 0.5 = 1, refused."""
    block, cp1 = _zero_base([NORTH_40], [(N, 0, "expires", 1)], (1,))
    refused, issue = _refusal(tmp_path, block, cp1)
    assert refused == _total(1, 0)
    assert issue == _sent_back(_total(1, 0))


def test_base_undrawn_0_refuses_a_leaving_half(tmp_path: Path) -> None:
    """0.5 < 0 + 0.5 + 0.05 = 0.55 by the plain allowance, but any amount above 0 is refused
    when base undrawn is 0: total 0.5, base 0."""
    block, cp1 = _zero_base([NORTH_40], [(N, 0, "expires", "0.5")], ("0.5",))
    refused, issue = _refusal(tmp_path, block, cp1)
    assert refused == _total("0.5", 0)
    assert issue == _sent_back(_total("0.5", 0))


@pytest.mark.parametrize("undrawn", [0, None])
def test_base_undrawn_0_accepts_a_leaving_zero_or_null(undrawn: int | None) -> None:
    exact = _exact(*_zero_base([NORTH_40], [(N, 0, "expires", undrawn)]))
    assert _reference(exact, "undrawn") == [0, 0, 0]


def test_base_undrawn_0_does_not_count_a_facility_that_stays() -> None:
    """South stays (refinanced) at 5, row 15: not counted; North leaves stating 0."""
    exact = _exact(
        *_zero_base([NORTH_40, SOUTH_35], [(N, 0, "expires", 0), (S, 20, "refinanced", 5)], (5,))
    )
    assert _reference(exact, "undrawn") == [0, 0, 0]


def test_51_alone_against_50_is_refused_and_36_plus_15_passes(tmp_path: Path) -> None:
    """51 alone: allowance 0.5 + 0.5 = 1, and 51 reaches 50 + 1, refused (row 55, so rule 1
    is not the cause). 36 + 15 = 51 against 50 + 1.5 passes."""
    block, cp1 = _build([(N, 0, 55)], [(N, 0, "expires", 51)], printed=(51,))
    refused, _ = _refusal(tmp_path, block, cp1)
    assert refused == _total(51, 50)
    exact = _published(
        [NORTH_40, SOUTH_35], [(N, 0, "expires", 36), (S, 20, "repaid", 15)], printed=(36,)
    )
    assert _reference(exact, "undrawn") == [50, 0, 0]


@pytest.mark.parametrize("amounts", [(50,), (35, 15), (20, 20, 10)])
def test_any_total_equal_to_base_undrawn_passes(amounts: tuple[int, ...]) -> None:
    rows = [(f"Loan {i}", 20, 70) for i, _ in enumerate(amounts)]
    facilities = [(f"Loan {i}", 20, "repaid", amount) for i, amount in enumerate(amounts)]
    exact = _published(rows, facilities, printed=amounts)
    assert _reference(exact, "undrawn") == [50, 0, 0]


def test_35001_plus_15000_passes_and_50001_alone_is_refused_at_scale_1000(
    tmp_path: Path,
) -> None:
    """Two positive amounts: allowance 3 x 0.5 = 1.5 (thousands), 50,001 < 50,001.5 passes.
    One amount of 50,001 alone: 50,000 + 2 x 0.5 = 50,001, reached, refused."""
    exact = _published(
        [NORTH_40, SOUTH_35],
        [(N, 0, "expires", "35001"), (S, 20, "repaid", 15)],
        1000,
        printed=("35,001",),
    )
    assert _reference(exact, "undrawn") == [50, 0, 0]
    block, cp1 = _build([(N, 0, 55)], [(N, 0, "expires", "50001")], 1000, printed=("50,001",))
    refused, _ = _refusal(tmp_path, block, cp1)
    assert refused == _total(50001, 50000)


def test_one_decimal_50_5_passes_and_50_6_is_refused(tmp_path: Path) -> None:
    """Allowance 0.05 + 0.5 = 0.55 above base 50 (written with no decimal, half is 0.5):
    50.5 < 50.55 passes; 50.6 >= 50.55 refused."""
    exact = _published([(N, 0, 55)], [(N, 0, "expires", "50.5")], printed=("50.5",))
    assert _reference(exact, "undrawn") == [50, 0, 0]
    block, cp1 = _build([(N, 0, 55)], [(N, 0, "expires", "50.6")], printed=("50.6",))
    refused, _ = _refusal(tmp_path, block, cp1)
    assert refused == _total("50.6", 50)
