"""Glued label numbers stay out of reader-passage figure checks."""

from itertools import product

import pytest

from deploy_workflow.prose_checks import _figures, figure_issues, lead_issues

LABEL_PARAGRAPH = (
    "The codes follow the method. D1 product, D2 revenue model, D3 end markets, "
    "D4 geography, D5 customers, D6 contracts."
)
CONTEXT_LEAD = "Peer evidence gives sector context only."
SPREAD_PARAGRAPH = "The spread widened by _125 basis points_."
MISSING_FIGURE = "include a stated figure from the paragraph in the lead."
MISMATCHED_FIGURE = "each figure in the lead must match the paragraph's sign, unit and scale."


def _findings(lead: str, paragraph: str) -> str:
    return f"## Findings\n\n### Bottom line\n\nLead: {lead}\n{paragraph}\n"


def test_labels_alone_do_not_require_a_figure_in_the_lead() -> None:
    assert lead_issues("CP-0", _findings(CONTEXT_LEAD, LABEL_PARAGRAPH)) == ()


def test_labels_alone_do_not_require_a_held_figure() -> None:
    assert figure_issues(_findings(CONTEXT_LEAD, LABEL_PARAGRAPH)) == ()


@pytest.mark.parametrize(
    ("phrase", "expected_numbers"),
    [
        ("5 customers", ("5",)),
        ("USD5 million", ("5",)),
        ("USD1,250", ("1250",)),
        ("US$5 customers", ("5",)),
        ("A5%", ("5",)),
        ("A5 bps", ("5",)),
        ("A5pct", ("5",)),
        ("A5.5 customers", ("5.5",)),
        ("10.5x", ("10.5",)),
        ("987mm", ("987",)),
        ("B-1 customers", ("1",)),
        ("2nd customer", ()),
        ("D4 geography", ()),
        ("D6 contracts", ()),
        ("D5 customers", ()),
        ("T4 facilities", ()),
        ("S2 stages", ()),
        (SPREAD_PARAGRAPH, ("125",)),
        ("Net debt rose by EUR _1,250 million_.", ("1250",)),
        ("The issuer serves _1,250 customers_.", ("1250",)),
        ("CO₂5 tonnes", ("5",)),
        ("The TRY1,250 facility expires in June.", ("1250",)),
        ("RUB5,000 facility", ("5000",)),
        ("TRY 5 times", ("5",)),
    ],
)
def test_passage_figures(phrase: str, expected_numbers: tuple[str, ...]) -> None:
    numbers = tuple(figure.number for figure in _figures(phrase, passage=True))
    assert numbers == expected_numbers


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("D4 geography, D5 customers, D6 contracts", []),
        ("_D5 customers_", []),
        ("T4 facilities", []),
        ("S2 stages", []),
        ("5 customers", ["5"]),
        ("CO₂5 tonnes", ["5"]),
        ("¹5 customers", ["5"]),
        ("Δ5 %", ["5"]),
        ("D5 %", ["5"]),
        ("D5 million customers", ["5"]),
        ("TRY 5 times", ["5"]),
        ("A5 bps", ["5"]),
        ("D5 days", ["5"]),
        ("widened by125 basis points", ["125"]),
        ("The spread widened by _125 basis points_.", ["125"]),
        ("Δ125 basis points", ["125"]),
        ("EUR _1,250 million_", ["1250"]),
        ("TRY1,250 facility", ["1250"]),
        ("cad1,250 facility", ["1250"]),
        ("RMB1,250 facility", ["1250"]),
        ("c10 % of revenue", ["10"]),
        ("TRY500 million¹", ["500"]),
        ("RMB500 million¹", ["500"]),
        ("D5.5 customers", ["5.5"]),
        ("D100 customers", ["100"]),
        ("C10 customers", []),
        ("R50 facility", []),
        ("DR5 customers", ["5"]),
    ],
)
def test_round_two_passage_figures(phrase: str, expected: list[str]) -> None:
    assert [figure.number for figure in _figures(phrase, passage=True)] == expected


def test_only_short_single_capital_labels_drop_counted_nouns() -> None:
    label_prefixes = ("A", "D", "R", "T", "_D", "(S")
    figure_prefixes = ("", "d", "DR", "aD", "9D", "Δ", "ΔD", "¹", "¹D", "RMB")
    label_numbers = ("0", "5", "10", "99")
    figure_numbers = ("100", "500")
    tails = (
        " stores",
        " aircraft",
        " THEATRES",
        " theaters",
        " screens",
        " room",
        " customers",
        " countries",
        " facility",
        " facilities",
        " employees",
        " beds",
    )
    expected_labels = {
        f"{prefix}{number}{tail}"
        for prefix, number, tail in product(label_prefixes, label_numbers, tails)
    }
    actual_labels = {
        f"{prefix}{number}{tail}"
        for prefix, number, tail in product(
            (*label_prefixes, *figure_prefixes), (*label_numbers, *figure_numbers), tails
        )
        if not _figures(f"{prefix}{number}{tail}", passage=True)
    }
    assert actual_labels == expected_labels


def test_spread_figure_requires_a_figure_in_the_lead() -> None:
    assert lead_issues("CP-0", _findings(CONTEXT_LEAD, SPREAD_PARAGRAPH)) == (
        f"CP-0 Lead, line 5 in `Bottom line`: {MISSING_FIGURE}",
    )


def test_spread_figure_requires_a_held_figure() -> None:
    expected = (
        'Fidelity check, line 6: "125" does not appear elsewhere in the handoff '
        "(tables, calculations or other findings), with the same sign, unit and scale: "
        "add it as a sourced table value outside the reader passages or remove it from the "
        "passage."
    )
    assert figure_issues(_findings(CONTEXT_LEAD, SPREAD_PARAGRAPH)) == (expected,)


@pytest.mark.parametrize(
    ("lead", "problem"),
    [
        (CONTEXT_LEAD, MISSING_FIGURE),
        ("The register covers 5 customers.", MISMATCHED_FIGURE),
        ("The register covers 12 contracts.", None),
    ],
)
def test_lead_matches_the_real_count(lead: str, problem: str | None) -> None:
    paragraph = f"{LABEL_PARAGRAPH} The register covers 12 contracts."
    expected = () if problem is None else (f"CP-0 Lead, line 5 in `Bottom line`: {problem}",)
    assert lead_issues("CP-0", _findings(lead, paragraph)) == expected
