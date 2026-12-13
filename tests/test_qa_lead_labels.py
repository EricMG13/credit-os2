"""Glued label numbers stay out of reader-passage figure checks."""

import pytest

from deploy_workflow.prose_checks import _figures, figure_issues, lead_issues

LABEL_PARAGRAPH = (
    "The codes follow the method. D1 product, D2 revenue model, D3 end markets, "
    "D4 geography, D5 customers, D6 contracts."
)
CONTEXT_LEAD = "Peer evidence gives sector context only."
MISSING_FIGURE = "include a stated figure from the paragraph in the lead."
MISMATCHED_FIGURE = "each figure in the lead must match the paragraph's sign, unit and scale."


def _findings(lead: str, paragraph: str) -> str:
    return f"## Findings\n\n### Bottom line\n\nLead: {lead}\n{paragraph}\n"


def test_labels_alone_do_not_require_a_figure_in_the_lead() -> None:
    assert lead_issues("CP-0", _findings(CONTEXT_LEAD, LABEL_PARAGRAPH)) == ()


def test_labels_alone_do_not_require_a_held_figure() -> None:
    assert figure_issues(_findings(CONTEXT_LEAD, LABEL_PARAGRAPH)) == ()


@pytest.mark.parametrize(
    ("phrase", "head_numbers", "expected_numbers"),
    [
        # Passage text       HEAD figures   Fixed figures
        ("5 customers", ("5",), ("5",)),
        ("USD5 million", ("5",), ("5",)),
        ("USD1,250", ("1250",), ("1250",)),
        ("US$5 customers", ("5",), ("5",)),
        ("A5%", ("5",), ("5",)),
        ("A5 bps", ("5",), ("5",)),
        ("A5pct", ("5",), ("5",)),
        ("A5.5 customers", ("5.5",), ("5.5",)),
        ("10.5x", ("10.5",), ("10.5",)),
        ("987mm", ("987",), ("987",)),
        ("B-1 customers", ("1",), ("1",)),
        ("2nd customer", (), ()),
        ("D4 geography", (), ()),
        ("D6 contracts", (), ()),
        ("D5 customers", ("5",), ()),
        ("T4 facilities", ("4",), ()),
        ("S2 stages", (), ()),
    ],
)
def test_passage_figures(
    phrase: str, head_numbers: tuple[str, ...], expected_numbers: tuple[str, ...]
) -> None:
    numbers = tuple(figure.number for figure in _figures(phrase, passage=True))
    assert numbers == expected_numbers, f"HEAD figures for {phrase!r}: {head_numbers}"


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
