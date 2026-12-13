import pytest

from deploy_workflow.prose_checks import _figures, figure_issues, lead_issues, lost_values

ISSUES = "CP5-001: correct the funding fields. CP5-002: correct the test ranking."
LEAD = "Correct funding and covenant defects before committee use."
AMOUNT = "The gap is USD 12 million."


def _findings(lead: str, paragraph: str) -> str:
    return f"## Findings\n\n### Key findings\n\nLead: {lead}\n{paragraph}\n"


def test_issue_codes_do_not_require_a_figure_in_the_lead() -> None:
    assert lead_issues("CP-5", _findings(LEAD, ISSUES)) == ()


def test_issue_codes_do_not_require_figure_evidence() -> None:
    assert figure_issues(_findings(LEAD, ISSUES)) == ()


def test_issue_codes_do_not_satisfy_the_lead_figure_requirement() -> None:
    paragraph = f"{ISSUES} {AMOUNT}"
    (missing,) = lead_issues("CP-5", _findings(LEAD, paragraph))
    assert "include a stated figure from the paragraph in the lead" in missing
    for number in ("1", "001"):
        (mismatch,) = lead_issues("CP-5", _findings(f"Correct {number} findings.", paragraph))
        assert "each figure in the lead must match the paragraph's sign, unit and scale" in mismatch
    assert lead_issues("CP-5", _findings(AMOUNT, paragraph)) == ()


@pytest.mark.parametrize("passage", [True, False])
@pytest.mark.parametrize("code", ["CP5-001", "CP2D-01", "CP3C-12", "CP3CD-1", "CP5-001."])
def test_issue_codes_are_not_figures(code: str, passage: bool) -> None:
    assert _figures(code, passage=passage) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("USD 5-10 million", ["5", "10"]),
        ("CP-5", []),
        ("T4.9", []),
        ("10-K", []),
        ("B-1", []),
        ("FY2024-25", ["25"]),
        ("CP5 001", ["001"]),
        ("CP5-0010", ["0010"]),
        ("CP5-001.5", ["001.5"]),
        ("CP5-001,500", ["001500"]),
        ("XCP5-001", ["001"]),
        ("ACP5-10", ["10"]),
        ("5-001", ["5", "001"]),
        ("EUR 1,250 million", ["1250"]),
    ],
)
def test_passage_figure_readings_stay_the_same(text: str, expected: list[str]) -> None:
    assert [f.number for f in _figures(text, passage=True)] == expected


def test_held_long_suffix_stays_a_figure() -> None:
    assert [f.number for f in _figures("CP5-0010", passage=False)] == ["5", "0010"]


def test_lost_amount_beside_a_removed_issue_code_is_reported() -> None:
    previous = f"CP5-001: {AMOUNT}"
    assert lost_values(previous, "Correct the funding fields.") == [
        {"value": "USD 12 million", "previous_line": 1, "context": previous}
    ]
