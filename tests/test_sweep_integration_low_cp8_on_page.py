"""Low batch item 9: `cp8._on_page` checks the figure at EVERY occurrence of the quote on the page.
A page occurrence laid out differently from the quote (its bracket after a line break, so an
accounting negative under the reader ruling 2026-11-11 Amendment item 2, condition (1)) is checked
and refuses; it is not skipped. Answer key: probe q27r3_on_page_mixed_occurrences (scratchpad)."""

import pytest

from deploy_workflow.owners import cp8

QUOTE = "Total leverage 6.5021 (6.50x) as of April 1, 2026"
ONE_LINE = QUOTE
BROKEN = "Total leverage 6.5021\n(6.50x) as of April 1, 2026"


@pytest.mark.parametrize(
    ("name", "page", "accepted"),
    [
        ("only the one-line occurrence", f"Summary.\n{ONE_LINE}\n", True),
        ("only the line-break occurrence", f"Summary.\n{BROKEN}\n", False),
        ("one-line first, line-break second", f"Summary.\n{ONE_LINE}\nTable.\n{BROKEN}\n", False),
        ("line-break first, one-line second", f"Summary.\n{BROKEN}\nTable.\n{ONE_LINE}\n", False),
        ("two one-line occurrences", f"{ONE_LINE}\nAgain.\n{ONE_LINE}\n", True),
    ],
)
def test_every_occurrence_of_the_quote_is_checked(name: str, page: str, accepted: bool) -> None:
    assert cp8._on_page("6.50", QUOTE, page) is accepted, name
