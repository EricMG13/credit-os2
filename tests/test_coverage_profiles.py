from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.cp2_scorecard import ScorecardError
from deploy_workflow.credit_os.source import parse_source
from react_frontend.coverage_engine.profiles import (
    RunEligibility,
    classify_run_state,
    drawn_display_names,
    extract_clearance,
    extract_posture,
    extract_reader_projection,
    extract_run_changes,
    extract_scorecard,
    weighted_rating_average,
)

PROOF = Path(__file__).resolve().parents[1] / "proof" / "handoffs"


def test_section_transport_leaves_register_validation_to_scorecard_parser() -> None:
    markdown = (PROOF / "CP-2.md").read_text(encoding="utf-8")
    assert extract_scorecard(markdown=markdown).factors["Leverage"] == 4
    alternate = markdown.replace("T2.13 - Credit scorecard", "T2.13 — Credit scorecard")
    for text in (markdown, alternate):
        assert extract_scorecard(sections=parse_source(text)) == extract_scorecard(markdown=text)
    misplaced = alternate.replace("### T2.13", "## Next module\n### T2.13")
    with pytest.raises(ScorecardError, match="must be in"):
        extract_scorecard(sections=parse_source(misplaced))
    markdown = markdown.removeprefix("## Findings\n")
    with pytest.raises(ScorecardError, match="must be in") as raw_error:
        extract_scorecard(markdown=markdown)
    with pytest.raises(ScorecardError) as section_error:
        extract_scorecard(sections=parse_source(markdown))
    assert str(section_error.value) == str(raw_error.value)


def test_published_reader_sections_filter_each_passage_and_event() -> None:
    event = "Restricted subsidiaries excluded from guarantor group"
    published = "Not supplied: no date"
    markdown = (
        "## Findings\n### Bottom line\nLead: Cash rose\nApproval should be withheld.\n"
        "**Basis:** accounts.pdf, page 4\n"
        "\n### Key findings\nFunding was secured.\n\nSee workbook.xlsx for the details.\n"
        "\n### Committee challenge\nCan liquidity fund the repayment?\n"
        "\n### Limitations\nForecast periods are not disclosed.\n"
        "\n### Events: Financing\n| Event | Status | **sOuRcE** | Published |\n| - | - | - | - |\n"
        f"| {event} | Complete | letter.pdf | {published} |\n"
        "| Withheld item | Scheduled | memo.md | 2026-12-01 |\n"
        "| Debt exchange | Excluded | memo.md | 2026-12-01 |\n"
        "| Not supplied: no event | Scheduled | memo.md | 2026-12-01 |\n"
        "| Refinancing | Not supplied: no status | memo.md | 2026-12-01 |\n"
        "| See 10-K.pdf p. 5 | Scheduled | memo.md | 2026-12-01 |\n"
        "\n## Next module\n### Key findings\nInternal handoff.\n"
    )
    sections = parse_source(markdown)
    result = extract_reader_projection(module_code="CP-4", sections=sections)
    assert result.bottom_line == "Approval should be withheld."
    assert result.key_findings == ("Funding was secured.",)
    assert result.committee_challenge == ("Can liquidity fund the repayment?",)
    assert result.events == ({"Event": event, "Status": "Complete", "Published": published},)
    assert (result.withheld_event_count, result.excluded_source_bearing_count) == (2, 2)
    summary = {
        "bottomLine": "Approval should be withheld.",
        "keyFindings": ("Funding was secured.",),
        "limitations": ("Forecast periods are not disclosed.",),
    }
    assert extract_run_changes(markdown=markdown) == summary
    assert extract_run_changes(sections=sections) == summary


def test_reader_excludes_paragraphs_with_source_locators() -> None:
    markdown = (
        "## Findings\n### Key findings\nMargin rose by 2 pp.\n\n"
        "See pages 4-5.\n\nSee p. 12.\n\nSee pp. 4-5.\n\n"
        "See annual.txt.\n\nSee filing.docx.\n\nSee filing.csv.\n\nSee https://example.com/evidence.\n\n"
        f"See {'a' * 64}.\n\nSee 20261201-143000-01.\n\nSee 12345678901234567890123456789012.\n\n"
        "See CP-4-GAP-01.\n\nSee register T4.9.\n\nSee register T4.\n\nSee CP-4-TRACE-01.\n\n"
        "See CP-2D.\n\nSee T2DS.4.\n\nSee CP-2A-TRACE-01.\n\nNot assessable: no schedule.\n"
    )
    result = extract_reader_projection(module_code="CP-4", markdown=markdown)
    assert result.key_findings == ("Margin rose by 2 pp.", "Not assessable: no schedule.")
    assert result.excluded_source_bearing_count == 17


def test_reader_keeps_source_free_proof_handoffs() -> None:
    for path in sorted(PROOF.glob("*.md")):
        result = extract_reader_projection(module_code=path.stem, markdown=path.read_text("utf-8"))
        assert result.excluded_source_bearing_count == 0, path.name


@pytest.mark.parametrize("posture", ["`Avoid`", "*Avoid*", "_Avoid_", "**Avoid**"])
def test_posture_extraction_preserves_decimal_cap(posture: str) -> None:
    markdown = f"## Findings\n### Portfolio posture\nFinal Sizing Posture: {posture} — 2.5% cap.\n"
    assert extract_posture(markdown=markdown) == "Avoid — 2.5% cap"
    assert extract_posture(sections=parse_source(markdown)) == "Avoid — 2.5% cap"


@pytest.mark.parametrize("sep", [" ", " - ", " – ", " — ", ": "])
def test_integrity_verdict_strips_emphasis(sep: str) -> None:
    md = f"## Findings\n### T5B.8{sep}Integrity verdict\n| **Item** | **Value** |\n| - | - |\n"
    sections = parse_source(md + "| `Status` | **Restricted** |\n")
    sections[-1]["blocks"][0]["rows"].insert(0, {"cells": ["Status"]})
    assert extract_clearance(sections=sections) == "Restricted"


def test_clearance_decision_prefers_table_status() -> None:
    md = "## Findings\n### Clearance decision\nCLEARANCE DECISION: Fail — reason.\n"
    table = "\n| Item | Value |\n| - | - |\n| Status | Restricted |\n"
    for suffix, expected in (("", "Fail"), (table, "Restricted")):
        assert extract_clearance(markdown=md + suffix) == expected


def test_verified_partial_and_delivered_runs_are_cohort_eligible() -> None:
    record = {"publicationVerified": True, "assessmentScope": "standard"}
    assert classify_run_state(record) == RunEligibility("Delivered", True, True)
    partial = {**record, "assessmentScope": "partial"}
    assert classify_run_state(partial) == RunEligibility("Partial", True, True)
    assert classify_run_state({**record, "pathway": "earnings_update"}).state == "Partial"
    assert classify_run_state({**record, "pathway": "credit_snapshot"}).state == "Partial"


@pytest.mark.parametrize(
    "scope", [{}, {"assessmentScope": "unverified"}, {"assessmentScope": " Unverified "}]
)
def test_verified_publication_requires_verified_assessment_scope(scope: dict[str, str]) -> None:
    record = {"publicationVerified": True, **scope}
    assert classify_run_state(record) == RunEligibility("Unverified", False, True)
    assert classify_run_state(record, preview=True) == RunEligibility("Test preview", False, False)


def test_weighted_rating_counts_only_qualifying_observations() -> None:
    samples = [(Decimal(1), rank) for rank in (21, 22, True)] + [(Decimal("1e1000"), 1), (True, 21)]
    assert weighted_rating_average(samples) == (None, "NR")
    assert weighted_rating_average(samples, min_count=2) == (22, "SD/RD")


@pytest.mark.parametrize("plain", ["A", "**A**"])
def test_display_names_number_codes_and_reserve_plain_spelling(plain: str) -> None:
    coded = ["**A (A US) / BL1**", "A (A US), BL1", "A (A LN)", "A (A US) / BL2"]
    written = [*coded, "B (9988 HK)", "C (UK LP)", plain, " A (A US) · 2 "]
    expected = ["A · 2", "A · 2", "A · 3", "A · 4", "B", "C (UK LP)", "A", "A (A US) · 2"]
    assert drawn_display_names(written) == dict(zip(written, expected, strict=True))
