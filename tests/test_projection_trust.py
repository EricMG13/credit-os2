"""Host projection from the sealed AE-1 values and the v1 authority lines."""

import json
from pathlib import Path

import pytest

from deploy_vii.context import RunContext, load_context
from deploy_workflow.projection_trust import trust_projection
from deploy_workflow.valuation_engine.dtos import TrustStripDto

SOURCE = "issuer.txt"
AUDIT = "We have audited the consolidated financial statements for the last two fiscal years."
CORE = (
    "Preliminary Offering Memorandum",
    AUDIT,
    "Summary of Principal Terms",
    "Price talk: S+325–350.",
)
SUPPORTING = (
    "Management financial projections",
    "Rating agency presale",
    "Current peer RV book",
    "Historical quarterly financial bridge",
)
FINANCIALS = "FY2025 revenue was USD 115 million."
CAPITAL = "The issuer has term loans of USD 70 million."
CLAIMS = tuple(f"Facility {number} pays interest on the tenth day." for number in range(1, 17))
EXPECTED = ("Final pricing is still pending.", "Executed credit agreement is pending.")
INSUFFICIENT = ("No capex breakdown was supplied.", "The sponsor history is unknown.")
PENDING_AGREEMENT = {
    "id": "executed-agreement",
    "item": "Executed credit agreement pending",
    "severity": "conditional",
    "module": "CP-4",
    "locator": "",
}
PENDING_PRICING = {
    **PENDING_AGREEMENT,
    "id": "final-pricing",
    "item": "Final pricing pending",
    "module": "CP-3",
}
AUDITED = frozenset({"CP-0", "CP-3", "CP-4"})


@pytest.fixture
def marketed() -> RunContext:
    path = Path(__file__).resolve().parents[1] / "cases/context/primary-full.json"
    context = json.loads(path.read_text(encoding="utf-8"))
    context["run"].pop("deal_stage", None)
    context["attachments"]["legal_documents"] = "summary_terms"
    return load_context(json.dumps(context).encode())


def source_text(*additional: str, supporting: bool = False) -> dict[str, bytes]:
    due = (*CORE, *SUPPORTING) if supporting else CORE
    return {SOURCE: "\n".join((*due, FINANCIALS, CAPITAL, *CLAIMS[:15], *additional)).encode()}


def citation(excerpt: str) -> dict[str, str]:
    return {"source": SOURCE, "excerpt": excerpt}


def coverage(*, supporting: bool = False) -> dict[str, object]:
    facts: dict[str, object] = {
        f"core_{index}": citation(text) for index, text in enumerate(CORE, 1)
    }
    facts.update(
        {
            f"supporting_{index}": citation(text) if supporting else None
            for index, text in enumerate(SUPPORTING, 1)
        }
    )
    return {
        **facts,
        "solvency_financials": citation(FINANCIALS),
        "solvency_capital_structure": citation(CAPITAL),
    }


def review() -> dict[str, dict[str, object]]:
    claims = [{"claim": text, "verdict": "verified", **citation(text)} for text in CLAIMS[:15]]
    excluded = [
        {"claim": text, "verdict": verdict}
        for verdict, texts in (("expected_absence", EXPECTED), ("insufficient_info", INSUFFICIENT))
        for text in texts
    ]
    return {
        "CP-0": {"complete": True, "claims": []},
        "CP-3": {"complete": True, "claims": []},
        "CP-4": {
            "complete": True,
            "claims": [*claims, {"claim": CLAIMS[-1], "verdict": "unverified"}, *excluded],
        },
    }


def handoff(body: str = "", **front_matter: object) -> bytes:
    lines = "\n".join(f"{key}: {json.dumps(value)}" for key, value in front_matter.items())
    return f"---\n{lines}\n---\n## Findings\n{body}\n".encode()


def handoffs(*, full: bool = False) -> dict[str, bytes]:
    return {
        "CP-0": handoff(
            readiness_blockers=[],
            document_coverage={"version": 1, "facts": coverage(supporting=full)},
        ),
        "CP-3": handoff(readiness_blockers=[] if full else [PENDING_PRICING]),
        "CP-4": handoff(
            "\n".join((*CLAIMS, *EXPECTED, *INSUFFICIENT)),
            readiness_blockers=[] if full else [PENDING_AGREEMENT, PENDING_AGREEMENT],
        ),
        "CP-5": handoff(
            readiness_blockers=[], grounding_review={"version": 1, "modules": review()}
        ),
    }


def test_ae1_projection_from_source_and_qa_authorities(marketed: RunContext) -> None:
    strip = trust_projection(marketed, handoffs(), source_text(), AUDITED)
    assert strip is not None and strip.evidence is not None
    assert strip.legacy_archive is False
    evidence = strip.evidence
    assert (evidence.deal_stage, evidence.band, evidence.solvency_core_ok) == (
        "marketed",
        "Preliminary",
        True,
    )
    assert (evidence.core_present, evidence.core_due, evidence.supp_present, evidence.supp_due) == (
        4,
        4,
        0,
        4,
    )
    grounding = strip.grounding
    assert (grounding.band, grounding.verified_assessable, grounding.assessable) == (
        "Strong",
        15,
        16,
    )
    assert (grounding.expected_absences, grounding.insufficient_info_disclosures) == (2, 2)
    assert strip.readiness.band == "Conditional"
    assert strip.readiness.conditional_count == 2
    assert {row.item for row in strip.readiness.blockers} == {
        "Executed credit agreement pending",
        "Final pricing pending",
    }


def test_archive_and_current_unavailable_are_distinct(marketed: RunContext) -> None:
    assert trust_projection(marketed, {"CP-0": handoff()}, {}, ()) is None
    current = trust_projection(marketed, {"CP-0": handoff(readiness_blockers=[])}, {}, ())
    assert current is not None
    assert current.evidence is None and current.legacy_archive is False
    assert current.grounding.band == "Not Assessed"
    assert current.readiness.band == "Not Decidable"
    assert TrustStripDto.from_dict(current.to_dict()) == current


@pytest.mark.parametrize(
    ("key", "invalid"),
    [
        ("core_2", "We have audited the FY2025 financial statements. Close is in two years."),
        ("core_2", "We have audited the financial statements. Forecast covers two fiscal years."),
        ("core_2", "We have audited the financial statements for years ended 2025 and 2025."),
        ("core_2", "Unaudited financial statements, years ended 2025 and 2024."),
        ("solvency_financials", "Revenue 2025"),
        ("solvency_financials", "Projections assume revenue of USD 115 million."),
        ("solvency_capital_structure", "A discussion of the capital structure will follow."),
        ("core_4", "Minimum liquidity covenant is USD 50 million."),
    ],
)
def test_matching_but_unsupported_excerpt_withholds_evidence(
    marketed: RunContext, key: str, invalid: str
) -> None:
    answers = handoffs(full=True)
    answers["CP-0"] = handoff(
        readiness_blockers=[],
        document_coverage={
            "version": 1,
            "facts": {**coverage(supporting=True), key: citation(invalid)},
        },
    )
    strip = trust_projection(marketed, answers, source_text(invalid, supporting=True), AUDITED)
    assert strip is not None and strip.evidence is None
    assert strip.grounding.band == "Strong"
    assert strip.readiness.band == "Not Decidable"


def test_qualifiers_cannot_be_clipped_from_source_excerpts(marketed: RunContext) -> None:
    sources = source_text()
    sources[SOURCE] = sources[SOURCE].replace(
        AUDIT.encode(), b"An example disclosure would say: " + AUDIT.encode()
    )
    strip = trust_projection(marketed, handoffs(), sources, AUDITED)
    assert strip is not None and strip.evidence is None


def test_confirmed_absence_yields_sparse_where_missing_facts_yield_null(
    marketed: RunContext,
) -> None:
    facts = dict.fromkeys(coverage())
    sources = {SOURCE: b"Investment committee dates and dial-in instructions."}
    answers = {
        "CP-0": handoff(readiness_blockers=[], document_coverage={"version": 1, "facts": facts})
    }
    strip = trust_projection(marketed, answers, sources, ())
    assert strip is not None and strip.evidence is not None
    assert (strip.evidence.band, strip.evidence.core_present, strip.evidence.solvency_core_ok) == (
        "Sparse",
        0,
        False,
    )
    del facts["core_1"]
    answers["CP-0"] = handoff(
        readiness_blockers=[], document_coverage={"version": 1, "facts": facts}
    )
    strip = trust_projection(marketed, answers, sources, ())
    assert strip is not None and strip.evidence is None


@pytest.mark.parametrize("bad_part", ["request", "partial", "quote", "source", "conflict"])
def test_unknown_qa_never_gets_run_grounding(marketed: RunContext, bad_part: str) -> None:
    answers = handoffs(full=True)
    qa = review()
    sources = source_text(supporting=True)
    audited = AUDITED
    if bad_part == "request":
        audited = AUDITED - {"CP-4"}
    elif bad_part == "partial":
        qa["CP-3"]["complete"] = False
    elif bad_part == "quote":
        answers["CP-4"] = answers["CP-4"].replace(CLAIMS[0].encode(), b"Replaced handoff text.")
    elif bad_part == "source":
        sources[SOURCE] = sources[SOURCE].replace(CLAIMS[0].encode(), b"Different issuer text.")
    else:
        claims = qa["CP-4"]["claims"]
        assert isinstance(claims, list)
        claims.append({"claim": CLAIMS[0], "verdict": "critical"})
    answers["CP-5"] = handoff(readiness_blockers=[], grounding_review={"version": 1, "modules": qa})
    strip = trust_projection(marketed, answers, sources, audited)
    assert strip is not None and strip.evidence is not None and strip.evidence.band == "Full"
    assert strip.grounding.band == "Not Assessed"
    assert strip.readiness.band == "Not Decidable"


def test_only_exact_module_blockers_count_and_missing_blocks_ready(marketed: RunContext) -> None:
    answers = handoffs(full=True)
    sources = source_text(supporting=True)
    ready = trust_projection(marketed, answers, sources, AUDITED)
    assert ready is not None and ready.readiness.band == "Ready"
    answers["CP-3"] = handoff(readiness_blockers=[PENDING_AGREEMENT])
    strip = trust_projection(marketed, answers, sources, AUDITED)
    assert strip is not None and strip.readiness.blockers == ()
    assert strip.readiness.band == "Not Decidable"
    answers["CP-3"] = handoff()
    strip = trust_projection(marketed, answers, sources, AUDITED)
    assert strip is not None and strip.readiness.band == "Not Decidable"


def test_repeated_review_rows_count_once_and_keep_severity(marketed: RunContext) -> None:
    answers = handoffs()
    qa = review()
    claims = qa["CP-4"]["claims"]
    assert isinstance(claims, list)
    critical = {"claim": CLAIMS[-1], "verdict": "critical"}
    claims[15:16] = [critical, critical]
    answers["CP-5"] = handoff(readiness_blockers=[], grounding_review={"version": 1, "modules": qa})
    strip = trust_projection(marketed, answers, source_text(), AUDITED)
    assert strip is not None
    assert (strip.grounding.band, strip.grounding.assessable, strip.grounding.critical_errors) == (
        "Unusable",
        16,
        1,
    )
