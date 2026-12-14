import pytest

from deploy_workflow.owners.cp8 import _labelled, _token_once
from deploy_workflow.prose_checks import _Figure, _figures, figure_issues, lead_issues, lost_values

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


@pytest.mark.parametrize(
    "text",
    ["CP5-001", "CP5-001: correct the funding fields.", "(CP5-001, CP5-002)", "CP5-001."],
)
def test_issue_codes_are_not_passage_figures(text: str) -> None:
    assert _figures(text, passage=True) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("USD 5-10 million", [("5", None), ("10", "m")]),
        ("CP-5", []),
        ("T4.9", []),
        ("10-K", []),
        ("B-1", []),
        ("FY2024-25", [("25", None)]),
        ("CP5 001", [("001", None)]),
        ("CP5-0010", [("0010", None)]),
        ("CP5-001.5", [("001.5", None)]),
        ("CP5-001,500", [("001500", None)]),
        ("XCP5-001", [("001", None)]),
        ("ACP5-10", [("10", None)]),
        ("5-001", [("5", None), ("001", None)]),
        ("EUR 1,250 million", [("1250", "m")]),
        ("CP5-75%", [("75", "%")]),
        ("CP6-50%", [("50", "%")]),
        ("CP3M-25 bps", [("3", "m"), ("25", "bp")]),
        ("Recovery by scenario: CP5-75%; CP6-50%.", [("75", "%"), ("50", "%")]),
        ("The coupon resets at CP3M-25 bps.", [("3", "m"), ("25", "bp")]),
        ("CP5-001%", [("001", "%")]),
        ("(CP5-001)%", [("001", "%")]),
        ("CP5-001 bps", [("001", "bp")]),
        ("(CP5-001) bps", [("001", "bp")]),
        ("CP5-001 aircraft", [("001", None)]),
        ("CP2D-01", []),
        ("CP3C-12", []),
        ("CP5-01", [("01", None)]),
        ("CP5–001", [("001", None)]),
        ("éCP5-001", [("001", None)]),
        ("2CP5-001", [("2", None), ("001", None)]),
        ("CP5-٠٠١", [("٠٠١", None)]),
    ],
)
def test_passage_figure_readings_stay_the_same(
    text: str, expected: list[tuple[str, str | None]]
) -> None:
    assert [(f.number, f.unit) for f in _figures(text, passage=True)] == expected


def test_held_issue_code_has_the_base_reading() -> None:
    assert _figures("CP5-001", passage=False) == [
        _Figure("5", False, False, None, "5"),
        _Figure("001", False, False, None, "001"),
    ]


def test_held_long_suffix_stays_a_figure() -> None:
    assert [f.number for f in _figures("CP5-0010", passage=False)] == ["5", "0010"]


def test_held_coupon_with_module_prefix_supports_passage() -> None:
    text = _findings(LEAD, "The coupon resets at 25 bps.")
    text += "\n## Calculations\n\nThe coupon resets at CP3M-25 bps.\n"
    assert figure_issues(text) == ()


def test_held_table_amount_keeps_its_scale_beside_an_issue_code() -> None:
    text = _findings(LEAD, "The balance was USD 750 million.")
    text += (
        "\n## Calculations\n\n"
        "| Metric | Value (USD billions) |\n"
        "| --- | --- |\n"
        "| Balance | Note CP5-001 0.750 |\n"
    )
    assert figure_issues(text) == ()


def test_cp8_does_not_read_parenthesised_multiple_as_positive_after_glued_amount() -> None:
    quote = "total leverage CP5–001$500 (2.10x)"
    assert not _token_once("2.10", quote)
    assert not _labelled("total_leverage", "2.10", quote)


def test_lost_amount_beside_a_removed_issue_code_is_reported() -> None:
    previous = f"CP5-001: {AMOUNT}"
    assert lost_values(previous, "Correct the funding fields.") == [
        {"value": "USD 12 million", "previous_line": 1, "context": previous}
    ]
