from pathlib import Path

import pytest

from deploy_workflow.cp2_scorecard import ScorecardError
from deploy_workflow.credit_os.source import parse_source
from react_frontend.coverage_engine.profiles import (
    RunEligibility,
    classify_run_state,
    extract_clearance,
    extract_posture,
    extract_reader_projection,
    extract_run_changes,
    extract_scorecard,
)

PROOF = Path(__file__).resolve().parents[1] / "proof" / "handoffs"


def test_published_scorecard_and_clearance_sections() -> None:
    cp2 = (PROOF / "CP-2.md").read_text(encoding="utf-8")
    profile = extract_scorecard(sections=parse_source(cp2))
    assert profile == extract_scorecard(markdown=cp2)
    assert profile.factors["Leverage"] == 4

    cp5 = (PROOF / "CP-5.md").read_text(encoding="utf-8")
    assert extract_clearance(sections=parse_source(cp5)) == "Restricted"


def test_section_transport_leaves_register_validation_to_scorecard_parser() -> None:
    markdown = (PROOF / "CP-2.md").read_text(encoding="utf-8")
    alternate = markdown.replace("T2.13 - Credit scorecard", "T2.13 — Credit scorecard")
    assert extract_scorecard(sections=parse_source(alternate)) == extract_scorecard(
        markdown=alternate
    )
    misplaced = alternate.replace("### T2.13", "## Next module\n### T2.13")
    with pytest.raises(ScorecardError, match="must be in"):
        extract_scorecard(sections=parse_source(misplaced))


def test_scorecard_sections_reject_missing_findings_heading() -> None:
    markdown = (PROOF / "CP-2.md").read_text(encoding="utf-8").removeprefix("## Findings\n")
    with pytest.raises(ScorecardError, match="must be in") as raw_error:
        extract_scorecard(markdown=markdown)
    with pytest.raises(ScorecardError) as section_error:
        extract_scorecard(sections=parse_source(markdown))
    assert str(section_error.value) == str(raw_error.value)


def test_published_reader_sections_filter_each_passage_and_event() -> None:
    sections = parse_source(
        "## Findings\n### Bottom line\nCash conversion improved.\n**Basis:** accounts.pdf, page 4\n"
        "\n### Key findings\nFunding was secured.\n\nSee workbook.xlsx for the details.\n"
        "\n### Committee challenge\nCan liquidity fund the repayment?\n"
        "\n### Events: Financing\n| Event | Status | Source |\n| --- | --- | --- |\n"
        "| Repayment | Scheduled | letter.pdf |\n"
        "| Internal item | Not disclosed | memo.md |\n"
        "\n## Next module\n### Key findings\nInternal handoff.\n"
    )
    result = extract_reader_projection(module_code="CP-4", sections=sections)
    assert result.bottom_line == "Cash conversion improved."
    assert result.key_findings == ("Funding was secured.",)
    assert result.committee_challenge == ("Can liquidity fund the repayment?",)
    assert result.events == ({"Event": "Repayment", "Status": "Scheduled"},)
    assert (result.withheld_event_count, result.excluded_source_bearing_count) == (1, 1)


@pytest.mark.parametrize(
    "locator",
    [
        "pages 4-5 of the filing",
        "p. 12 for segment breakdown",
        "pp. 4-5 for cash flow details",
        "annual.txt",
        "filing.docx",
        "a" * 64,
        "20261201-143000-01",
        "CP-4-GAP-01",
        "register T4.9",
        "filing.csv",
        "CP-4-TRACE-01",
        "12345678901234567890123456789012",
        "https://example.com/evidence",
    ],
)
def test_reader_excludes_paragraphs_with_source_locators(locator: str) -> None:
    markdown = f"## Findings\n### Key findings\nMargin rose by 2 pp.\n\nSee {locator}.\n"
    result = extract_reader_projection(module_code="CP-4", markdown=markdown)
    assert result.key_findings == ("Margin rose by 2 pp.",)
    assert result.excluded_source_bearing_count == 1


def test_reader_keeps_source_free_proof_handoffs() -> None:
    for path in sorted(PROOF.glob("*.md")):
        result = extract_reader_projection(
            module_code=path.stem, markdown=path.read_text(encoding="utf-8")
        )
        assert result.excluded_source_bearing_count == 0, path.name


@pytest.mark.parametrize("posture", ["`Avoid`", "*Avoid*", "_Avoid_", "**Avoid**"])
def test_posture_extraction_strips_markdown_emphasis(posture: str) -> None:
    markdown = f"## Findings\n### Portfolio posture\nFinal Sizing Posture: {posture}.\n"
    assert extract_posture(markdown=markdown) == "Avoid"
    assert extract_posture(sections=parse_source(markdown)) == "Avoid"


def test_run_changes_only_return_published_summary() -> None:
    markdown = (
        "## Findings\n### Bottom line\nLiquidity is unchanged.\n"
        "\n### Key findings\nDebt fell by €20 million.\n"
        "\n### Limitations\nForecast periods differ.\n"
        "\n### Other material\nNo portfolio comparison was published.\n"
    )
    want = {
        "bottomLine": "Liquidity is unchanged.",
        "keyFindings": ("Debt fell by €20 million.",),
        "limitations": ("Forecast periods differ.",),
    }
    assert extract_run_changes(markdown=markdown) == want
    assert extract_run_changes(sections=parse_source(markdown)) == want


def test_verified_partial_and_delivered_runs_are_cohort_eligible() -> None:
    assert classify_run_state({"publicationVerified": True, "assessmentScope": "partial"}) == (
        RunEligibility("Partial", True, True)
    )
    assert classify_run_state({"publicationVerified": True, "assessmentScope": "standard"}) == (
        RunEligibility("Delivered", True, True)
    )


@pytest.mark.parametrize(
    "scope", [{}, {"assessmentScope": "unverified"}, {"assessmentScope": " Unverified "}]
)
def test_verified_publication_requires_verified_assessment_scope(scope: dict[str, str]) -> None:
    record = {"publicationVerified": True, **scope}
    assert classify_run_state(record) == RunEligibility("Unverified", False, True)
    assert classify_run_state(record, preview=True) == RunEligibility("Test preview", True, False)
