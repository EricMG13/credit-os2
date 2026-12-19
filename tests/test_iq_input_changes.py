"""Synthetic regressions for IQ input changes, from key A."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from deploy_workflow.iq.input_changes import Change, Cited, changes


@dataclass(frozen=True)
class Row:
    id: int
    state: str
    rev: int
    label: str = "public"


class NoLookup(Mapping[int, Row]):
    def __getitem__(self, key: int) -> Row:
        raise AssertionError("Current rows must not be looked up")

    def __iter__(self) -> Iterator[int]:
        return iter((0,))

    def __len__(self) -> int:
        return 1


def test_t4_01_withdrawn_synthetic_regression():
    """T4-1 synthetic regression for withdrawal without content."""
    cited = Cited(21, "published", "public", 1)
    result = changes([cited], {21: Row(21, "withdrawn", 2)})
    assert result == (Change(21, "withdrawn", 1, 2),)
    assert all(type(item) is Change for item in result)
    assert Change._fields == ("input_id", "kind", "was_rev", "rev")


def test_t4_02_replaced_synthetic_regression():
    """T4-2 synthetic regression for replacement."""
    cited = Cited(22, "published", "public", 1)
    result = changes([cited], {22: Row(22, "replaced", 2)})
    assert result == (Change(22, "replaced", 1, 2),)
    assert all(type(item) is Change for item in result)


def test_t4_03_unchanged_synthetic_regression():
    """T4-3 synthetic regression for an unchanged public input."""
    cited = Cited(23, "published", "public", 1)
    assert changes([cited], {23: Row(23, "published", 1)}) == ()


def test_t4_04_private_at_signing_not_looked_up_synthetic_regression():
    """T4-4 synthetic regression for a citation that was private at signing."""
    assert changes([Cited(24, "published", "private", 1)], NoLookup()) == ()


def test_t4_05_not_published_at_signing_not_looked_up_synthetic_regression():
    """T4-5 synthetic regression for a citation that was replaced at signing."""
    assert changes([Cited(25, "replaced", "public", 2)], NoLookup()) == ()


def test_t4_06_revised_does_not_exist_synthetic_regression():
    """T4-6 synthetic regression for a higher revision still published."""
    with pytest.raises(ValueError):
        changes([Cited(26, "published", "public", 1)], {26: Row(26, "published", 2)})


def test_t4_07_citation_order_synthetic_regression():
    """T4-7 synthetic regression for mixed citations in signing order."""
    cited = [
        Cited(21, "published", "public", 1),
        Cited(22, "published", "public", 1),
        Cited(23, "published", "public", 1),
        Cited(24, "published", "private", 1),
        Cited(25, "replaced", "public", 2),
    ]
    current = {23: Row(23, "published", 1), 22: Row(22, "replaced", 2), 21: Row(21, "withdrawn", 2)}
    result = changes(cited, current)
    assert result == (Change(21, "withdrawn", 1, 2), Change(22, "replaced", 1, 2))
    assert all(type(item) is Change for item in result)
    with pytest.raises(ValueError):
        changes(
            [*cited, Cited(26, "published", "public", 1)],
            {**current, 26: Row(26, "published", 2)},
        )


def test_t4_08_duplicates_after_the_filter_synthetic_regression():
    """T4-8 synthetic regression for duplicate checks after eligibility filtering."""
    cited = Cited(21, "published", "public", 1)
    current = {21: Row(21, "withdrawn", 2)}
    result = changes([cited, cited], current)
    assert result == (Change(21, "withdrawn", 1, 2),)
    assert all(type(item) is Change for item in result)
    with pytest.raises(ValueError):
        changes([cited, Cited(21, "published", "public", 2)], NoLookup())
    public = Cited(27, "published", "public", 1)
    private = Cited(27, "published", "private", 1)
    assert changes([public, private], {27: Row(27, "published", 1)}) == ()


@pytest.mark.parametrize(
    ("row", "error"),
    [
        (None, LookupError),
        (Row(28, "published", 1), ValueError),
        (Row(28, "published", 2, "private"), ValueError),
        (Row(28, "draft", 3), ValueError),
        (Row(28, "withdrawn", 2), ValueError),
    ],
)
def test_t4_09_broken_rows_raise_synthetic_regression(row: Row | None, error: type[Exception]):
    """T4-9 synthetic regression for a missing row and four integrity faults."""
    current = {} if row is None else {28: row}
    with pytest.raises(error):
        changes([Cited(28, "published", "public", 2)], current)


@settings(max_examples=200)
@given(
    input_id=st.one_of(st.sampled_from((21, 22)), st.integers()),
    state=st.one_of(st.sampled_from(("published", "replaced", "withdrawn")), st.text()),
    label=st.one_of(st.sampled_from(("public", "private")), st.text()),
    rev=st.integers(),
    position=st.integers(min_value=0, max_value=2),
)
def test_r8_ineligible_citations_do_not_change_result_synthetic_regression(
    input_id: int, state: str, label: str, rev: int, position: int
):
    """R-8 synthetic regression for inserting an ineligible citation at any position."""
    assume(state != "published" or label != "public")
    cited = [Cited(22, "published", "public", 1), Cited(21, "published", "public", 1)]
    cited.insert(position, Cited(input_id, state, label, rev))
    current = {21: Row(21, "withdrawn", 2), 22: Row(22, "replaced", 2)}
    result = changes(cited, current)
    assert result == (Change(22, "replaced", 1, 2), Change(21, "withdrawn", 1, 2))
    assert all(type(item) is Change for item in result)


def test_adv_mis_keyed_row_raises_synthetic_regression():
    """adversary Low-1, synthetic regression"""
    with pytest.raises(ValueError):
        changes([Cited(21, "published", "public", 1)], {21: Row(22, "withdrawn", 2)})


@pytest.mark.parametrize("state", ["replaced", "withdrawn"])
def test_r8b_lower_rev_with_changed_state_raises_synthetic_regression(state: str):
    """synthetic regression"""
    with pytest.raises(ValueError):
        changes([Cited(28, "published", "public", 2)], {28: Row(28, state, 1)})
