"""S6-RC2 Fault 1: facility undrawn is on CP-1's base-undrawn basis, letters of credit included.

Hand arithmetic (made-up figures, millions). Base undrawn is 50. North Revolver: drawn 0,
commitment 40. South Line: drawn 20, commitment 35. The debt rows give 40 - 0 = 40 and
35 - 20 = 15, total 55; 5 of letters of credit sit on North, so after them 35 + 15 = 50.
Both mature 2027-09-30, the second forecast year, so the amount that leaves is the stated one:
    35 `refinanced` / 15 `repaid`   -> undrawn 50, 50 - 15 = 35, 35
    35 `expires` / 15 `refinanced`  -> undrawn 50, 50 - 35 = 15, 15
Amounts that cannot total 50: 5 + 15 = 20, 20 + 15 = 35, 25 + 15 = 40 (below base undrawn);
40 + 15 = 55 (above it). Thousands are the same figures times 1000.
"""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.owners.cpos_launch import _forecast_issues
from tests.test_qa_s6_facilities import MATURITY, _block, _cp1, _facility, _reference, _task
from tests.test_qa_s6_facility_rows import _exact, _files, _register

NORTH, SOUTH = "North Revolver", "South Line"
LOW_BASIS = (
    "facility North Revolver undrawn {written} disagrees with its CP-1 debt row, {row} before "
    "letters of credit. Base undrawn {base} is after them: write each facility's own amount as "
    "CP-1 prints it, none above its commitment less drawn, so that they total {base}"
)
TOTAL_TOO_HIGH = (
    "CP-2G: stated facility undrawn amounts total 55, more than base undrawn 50. State each "
    "facility's own amount, after letters of credit where base undrawn is, so that they total no "
    "more than base undrawn; write null only for one that base undrawn does not count."
)


def _answer(
    north: Any, south: Any, treatments: tuple[str, str], scale: int = 1, **base: Any
) -> str:
    rows = [
        _facility(NORTH, 0, "4.00", MATURITY, scale, treatment=treatments[0], undrawn=north),
        _facility(SOUTH, 20, "5.00", MATURITY, scale, treatment=treatments[1], undrawn=south),
    ]
    return _block(rows, k=scale, **base)


def _cp1_text(scale: int = 1, south_commitment: str = "35", extra=(35, 5, 20, 25)) -> str:
    commitment = south_commitment if scale == 1 else f"{35 * scale:,}"
    drawn = f"{20 * scale:,}"
    rows = (
        f"| {NORTH} | USD | 0 | 0 | {40 * scale:,} | 4.00% | - | - |",
        f"| {SOUTH} | USD | {drawn} | {drawn} | {commitment} | 5.00% | - | - |",
    )
    return _cp1(scale, extra=extra) + _register(*rows)


def _refusals(tmp_path: Path, text: str, cp1: str) -> tuple[str, str]:
    """The refusal when the block is built, and the issue sent back to the model."""
    with pytest.raises(ValueError) as refused:
        _files(text, cp1)
    task = replace(_task(tmp_path, ""), handoffs={"CP-1": cp1.encode()})
    return str(refused.value), "\n".join(_forecast_issues(task, text))


@pytest.mark.parametrize(
    ("north", "south", "treatments", "scale", "undrawn"),
    [
        (35, 15, ("refinanced", "repaid"), 1, [50, 35, 35]),  # A1
        (35, 15, ("expires", "refinanced"), 1, [50, 15, 15]),  # A2
        (35, 15, ("refinanced", "repaid"), 1000, [50, 35, 35]),  # A3
        (35, 15, ("expires", "refinanced"), 1000, [50, 15, 15]),  # A3
    ],
    ids=["A1", "A2", "A3-repaid", "A3-expires"],
)
def test_amounts_after_letters_of_credit_are_accepted(north, south, treatments, scale, undrawn):
    exact = _exact(_answer(north, south, treatments, scale), _cp1_text(scale))
    assert _reference(exact, "undrawn") == [Decimal(x) for x in undrawn]


@pytest.mark.parametrize(
    ("north", "scale"),
    [
        (5, 1),  # A4: 5 + 15 = 20
        (20, 1),  # A4: 20 + 15 = 35
        (25, 1),  # A4: 25 + 15 = 40
        (5, 1000),  # A9
    ],
    ids=["A4-total-20", "A4-total-35", "A4-total-40", "A9-thousands"],
)
def test_amounts_that_cannot_reach_base_undrawn_name_both_bases(tmp_path, north, scale):
    text = _answer(north, 15, ("refinanced", "repaid"), scale)
    message, issue = _refusals(tmp_path, text, _cp1_text(scale))
    sentence = LOW_BASIS.format(written=north * scale, row=40 * scale, base=50 * scale)
    assert f"CP-2G: {sentence}" in message
    assert sentence in issue


@pytest.mark.parametrize(
    ("south", "cp1", "named"),
    [
        (20, _cp1_text(), SOUTH),  # A5: 20 is above South's 15
        (None, _cp1_text(), NORTH),  # A6: 35 is not 50
        (15, _cp1_text(south_commitment="35.0", extra=(5, 20, 25)), NORTH),  # A7: 35 not printed
    ],
    ids=["A5-above-its-row", "A6-null-leaves-35", "A7-not-printed"],
)
def test_guards_still_refuse(tmp_path, south, cp1, named):
    message, issue = _refusals(tmp_path, _answer(35, south, ("refinanced", "repaid")), cp1)
    assert named in message and named in issue


def test_total_above_base_undrawn_asks_for_the_amounts_after_letters_of_credit(tmp_path):
    """A8 and A11: 40 + 15 = 55 is more than 50; the amounts come first, null only after."""
    text = _answer(40, 15, ("refinanced", "repaid"))
    message, issue = _refusals(tmp_path, text, _cp1_text())
    assert TOTAL_TOO_HIGH in message
    assert TOTAL_TOO_HIGH.removeprefix("CP-2G: ") in issue
    assert message.index("after letters of credit") < message.index("null")


def test_following_the_total_message_is_accepted():
    """A10: take North's 5 of letters of credit off, so 35 + 15 = 50; South's 15 leaves."""
    exact = _exact(_answer(35, 15, ("refinanced", "repaid")), _cp1_text())
    assert _reference(exact, "undrawn") == [Decimal(50), Decimal(35), Decimal(35)]


@pytest.mark.parametrize(
    ("commitment", "south", "undrawn"),
    [
        ("34.5", "14.5", ["50", "35.5", "35.5"]),  # 35 + 14.5 = 49.5, off by 0.5
        ("34", "14", ["50", "36", "36"]),  # 35 + 14 = 49, off by exactly one unit
    ],
)
def test_total_within_one_unit_of_base_undrawn_is_accepted(commitment, south, undrawn):
    """Rows 40 + (commitment - 20) exceed 50; the stated total reaches 50 to one unit."""
    exact = _exact(
        _answer(35, south, ("refinanced", "repaid")), _cp1_text(south_commitment=commitment)
    )
    assert _reference(exact, "undrawn") == [Decimal(x) for x in undrawn]


def test_total_more_than_one_unit_below_base_undrawn_is_refused(tmp_path):
    """35 + 13.5 = 48.5 is off by 1.5."""
    text = _answer(35, "13.5", ("refinanced", "repaid"))
    message, issue = _refusals(tmp_path, text, _cp1_text(south_commitment="33.5"))
    assert NORTH in message and NORTH in issue


def test_rows_that_do_not_exceed_base_undrawn_keep_the_old_wording(tmp_path):
    """Base undrawn 55 equals the rows' 40 + 15, so there is no letters-of-credit gap."""
    base = {"undrawn": {"amount": "55", "reason": None, "row": "undrawn", "period": "FY2025"}}
    text = _answer(35, 15, ("refinanced", "repaid"), **base)
    cp1 = _cp1_text().replace("| undrawn | 50 |", "| undrawn | 55 |")
    assert "| undrawn | 55 |" in cp1
    message, issue = _refusals(tmp_path, text, cp1)
    old = (
        "facility North Revolver undrawn 35 disagrees with its CP-1 debt row: write undrawn as "
        "40 (commitment less drawn, before letters of credit)"
    )
    assert old in message and old in issue
    assert "Base undrawn" not in message
