"""ANALYTICAL-Q-028: each labelled date stays under its own label."""

import pytest

from deploy_workflow.intel import email_parsers as ep


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Pricing: TBC / Closing: 20 Mar 2026", (("2026-03-20", "Closing"),)),
        (
            "Pricing: 12 Mar 2026 and Closing: 20 Mar 2026",
            (("2026-03-12", "Pricing"), ("2026-03-20", "Closing")),
        ),
        (
            "Pricing: 12 Mar 2026 (Closing: 20 Mar 2026)",
            (("2026-03-12", "Pricing"), ("2026-03-20", "Closing")),
        ),
        (
            "Lender Call: TBC | Commitment Deadline: 12 Mar 2026",
            (("2026-03-12", "Commitment Deadline"),),
        ),
        ("Pricing: TBC", ()),
    ],
)
def test_dates_keep_their_own_label(text: str, expected: tuple[tuple[str, str], ...]) -> None:
    assert ep._cdates(text) == expected
