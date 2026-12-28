"""Q-052: publisher families compare after NFKC/casefold/whitespace; self-key is the same node."""

from datetime import UTC, datetime

import pytest

from deploy_workflow.intel.fusion import (
    Corroborator,
    FusionItem,
    LaneHit,
    count_independent_corroborators,
)

_T = datetime(2026, 1, 1, tzinfo=UTC)


def _item(family: str, corroborators: tuple[Corroborator, ...]) -> FusionItem:
    return FusionItem(
        "A", "Alpha lender amends loan", "m_and_a", family, _T, (LaneHit("news", 1),), corroborators
    )


@pytest.mark.parametrize(
    "other_family", ["Reuters ", " reuters", "REUTERS", "\uff32euters", "Reuters\u00a0"]
)
def test_same_publisher_spelling_variants_are_one_source(other_family: str) -> None:
    corr = (Corroborator("b", other_family, "Totally different words here", None),)
    assert count_independent_corroborators(_item("Reuters", corr)) == 1


def test_inner_whitespace_runs_collapse() -> None:
    corr = (Corroborator("b", "Dow   Jones", "unrelated headline tokens", None),)
    assert count_independent_corroborators(_item("Dow Jones", corr)) == 1


def test_corroborator_with_primary_item_key_is_same_node() -> None:
    corr = (Corroborator("A", "Bloomberg", "unrelated headline tokens", None),)
    assert count_independent_corroborators(_item("Reuters", corr)) == 1


def test_distinct_publishers_still_independent() -> None:
    corr = (Corroborator("b", "Bloomberg", "unrelated headline tokens", None),)
    assert count_independent_corroborators(_item("Reuters", corr)) == 2
