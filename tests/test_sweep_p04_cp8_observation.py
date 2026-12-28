"""CP-8 `_Checker._observation`: the refusals, their exact text and their order.

Expected strings are literals. Seams replaced, and only these: `_observation_source` (citation
lookup) and `_page` (the page text is the quote itself). Every refusal rule is the real code."""

from datetime import date

import pytest

from deploy_workflow.owners import cp8

AT = "April 1, 2026"
GOOD = f"Total leverage 6.50x as of {AT}"


def _issues(quote: str, *, value: str = "6.50", at: str = AT, source=()) -> list[str]:
    ref = cp8.QuoteRef(source_id="update", locator="p1", quote=quote)
    obs = cp8.ObservationEntry(
        side="expected", metric="total_leverage", value_text=value, as_of_text=at, quote=ref
    )
    checker = object.__new__(cp8._Checker)
    checker.decision_date = date(2026, 3, 31)
    checker._observation_source = lambda path, o: list(source)
    checker._page = lambda r: r.quote
    return checker._observation("p", obs)


def test_clean_observation_has_no_issue() -> None:
    assert _issues(GOOD) == []


def test_source_failure_is_returned_as_is_and_wins() -> None:
    assert _issues("Total leverage 7.10x", source=["boom"]) == ["boom"]


@pytest.mark.parametrize(
    ("quote", "value"),
    [
        (f"Total leverage 7.10x as of {AT}", "6.50"),  # token absent
        (f"Total leverage 6.50x and 6.50x as of {AT}", "6.50"),  # token twice
        (f"Total leverage 6.5x as of {AT}", "6.5"),  # not N.NN
    ],
)
def test_value_text_not_in_quote(quote: str, value: str) -> None:
    assert _issues(quote, value=value) == [f"p: value_text {value} does not occur in the quote"]


def test_value_not_labelled() -> None:
    quote = f"Total leverage 7.10x and net debt 6.50x as of {AT}"
    assert _issues(quote) == [
        "p: total_leverage value_text 6.50 is not labelled total_leverage in the quote"
    ]


def test_as_of_not_in_quote() -> None:
    assert _issues(GOOD, at="April 2, 2026") == [
        "p: as_of_text April 2, 2026 does not occur in the quote"
    ]


def test_as_of_not_the_only_date() -> None:
    assert _issues(f"{GOOD} and May 1, 2026") == [
        f"p: as_of_text {AT} is not the only date in the quote"
    ]


def test_first_applicable_refusal_wins() -> None:
    both = f"Total leverage 7.10x as of {AT} and May 1, 2026"  # value, label and date all fail
    assert _issues(both) == ["p: value_text 6.50 does not occur in the quote"]
    labelled = f"Total leverage 7.10x and net debt 6.50x as of {AT} and May 1, 2026"
    assert _issues(labelled) == [
        "p: total_leverage value_text 6.50 is not labelled total_leverage in the quote"
    ]
    assert _issues(f"{GOOD} and May 1, 2026", at="June 1, 2026") == [
        "p: as_of_text June 1, 2026 does not occur in the quote"
    ]
    unlabelled = "Total leverage 7.10x and net debt 6.50x"  # label fails and as_of is absent
    assert _issues(unlabelled) == [
        "p: total_leverage value_text 6.50 is not labelled total_leverage in the quote"
    ]
