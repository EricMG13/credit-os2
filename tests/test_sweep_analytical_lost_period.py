"""lost_values reports a changed period label and accepts `mn` (ANALYTICAL-Q-027)."""

import pytest

from deploy_workflow.prose_checks import lost_values


@pytest.mark.parametrize(
    ("old", "new"),
    [("Q3 2023", "Q4 2023"), ("FY2023", "FY2022"), ("2023", "2022")],
)
def test_changed_period_label_is_lost(old: str, new: str) -> None:
    before = f"Revenue was USD 1,250 million in {old}."
    after = f"Revenue was USD 1,250 million in {new}."
    assert [d["value"] for d in lost_values(before, after)] == [old]


def test_unchanged_period_label_is_kept() -> None:
    text = "Revenue was USD 1,250 million in Q3 2023."
    assert lost_values(text, text + " Debt was lower.") == []


def test_mn_is_an_accepted_million_form() -> None:
    assert lost_values("Revenue USD 100 million.", "Revenue USD 100 mn.") == []


def test_mn_does_not_hide_a_changed_amount() -> None:
    assert lost_values("Revenue USD 100 million.", "Revenue USD 200 mn.") != []


def test_period_label_left_out_is_not_a_relabel() -> None:
    before = "Revenue was USD 1,250 million in FY2023."
    assert lost_values(before, "Revenue was USD 1,250 million.") == []
