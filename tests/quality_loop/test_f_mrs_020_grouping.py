"""D-MRS-013: a figure written with dot, space, no-break space or apostrophe thousands separators
is read as the whole figure by the outgoing leak blocker. All data is synthetic."""

import pytest

from deploy_workflow.model.handoff import check_outgoing_query


@pytest.mark.parametrize(
    "written",
    [
        "37.481.926",
        "37 481 926",
        "37 481 926",
        "37 481 926",
        "37'481'926",
        "37’481’926",
        "EUR37.481.926m",
        "ratio 4.75 37 481 926",
        "37 481 926 112",
        "112 37 481 926",
    ],
)
def test_a_grouped_source_figure_is_private_as_a_whole(written: str) -> None:
    found = check_outgoing_query("37481926", {"lender-pack.txt": f"Cash EUR {written}."})
    assert found == ("source_figure", "matched source figure 37481926")


@pytest.mark.parametrize(
    "query",
    ["37 481 926", "37.481.926", "37'481'926", "37%20481%20926", "37+481+926", "x37.481.926"],
)
def test_a_figure_sent_grouped_is_blocked(query: str) -> None:
    assert check_outgoing_query(query, {"lender-pack.txt": "Cash 37481926."}) is not None


@pytest.mark.parametrize(
    ("written", "query"),
    [
        ("37.481.926,5", "37481926.5"),
        ("37 481 926.25", "37481926.25"),
        ("1'250,75", "1250.75"),
    ],
)
def test_a_decimal_tail_is_read_with_the_grouped_figure(written: str, query: str) -> None:
    assert check_outgoing_query(query, {"a-pack.txt": f"Total {written} due."}) is not None


@pytest.mark.parametrize(
    ("source", "query"),
    [
        ("Senior notes 4.125% due 2029.", "Northbridge office 4125 Main Street"),
        ("Leverage 4.125x.", "Northbridge 4125 employees"),
        ("Coupon 6.375%.", "https://news.example.com/a6375b"),
        ("Ratio 1.000x.", "Russell 1000 constituents"),
        ("See section 4.125 of the indenture.", "form 4125"),
        ("Capex 5,250.", "Peer Co 5.250% senior notes due 2030"),
        ("Revenue 1375.", "Peer Co 1.375% notes"),
        ("Capex 5,250.", "EUR/USD 1.085 and peer 5.250 coupon"),
        ("Price 99.500.", "99500"),
        ("Version 1.250.", "1250"),
    ],
)
def test_one_dot_and_three_digits_is_a_decimal(source: str, query: str) -> None:
    files = {"lender-pack.txt": source}
    assert check_outgoing_query(query, files, allowed_terms=("Northbridge",)) is None


@pytest.mark.parametrize("query", ["1250", "1250.75"])
def test_one_dot_with_a_comma_tail_is_a_grouping(query: str) -> None:
    assert check_outgoing_query(query, {"a-pack.txt": "Total 1.250,75 due."}) is not None


@pytest.mark.parametrize(
    ("written", "query"),
    [
        ("37 481.926", "37481926"),  # two separators: not one grouping
        ("37.48.192", "3748192"),  # groups of two
        ("0.125", "125"),  # a leading zero is a decimal, not a group of thousands
        ("04.12.2026", "4122026"),
        ("37\n481\n926", "37481926"),
        ("37-481-926", "37481926"),
    ],
)
def test_other_punctuation_is_not_read_as_a_grouping(written: str, query: str) -> None:
    assert check_outgoing_query(query, {"a-pack.txt": f"Value {written} stated."}) is None
