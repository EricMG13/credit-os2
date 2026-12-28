"""Host projection from the sealed AE-1 values and the v1 authority lines."""

import json
from pathlib import Path

import pytest
from test_cpos_launch import BASE, layer1_block, named_forecast_block, printed

from deploy_vii.context import RunContext, load_context
from deploy_workflow.owners import cpos_forecast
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
    return {SOURCE: "\n\n".join((*due, FINANCIALS, CAPITAL, *CLAIMS[:15], *additional)).encode()}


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
            "\n\n".join((*CLAIMS, *EXPECTED, *INSUFFICIENT)),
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
        ("core_3", "No summary of principal terms was supplied."),
        ("core_3", "The term sheet is missing from the package."),
        ("core_4", "If price talk appears, the lender will review it."),
        ("supporting_1", "The management financial projections would be supplied after launch."),
        ("supporting_2", "Rating agency presale: None."),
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


@pytest.mark.parametrize(
    ("denial", "excerpt"),
    [
        ("No deal summary was supplied.", "No deal summary was supplied."),
        (
            "The deal summary was excluded from the package.",
            "The deal summary was excluded from the package.",
        ),
        pytest.param(
            "The deal summary\nwas excluded from the package.",
            "The deal summary",
            id="wrapped-exclusion",
        ),
        ("The cover note excluded the\nDeal summary.", "Deal summary."),
        pytest.param(
            "The package does not include\nany version of the\nDeal Summary.",
            "Deal Summary.",
            id="three-line-denial",
        ),
    ],
)
def test_no_deal_summary_is_not_positive_prelaunch_coverage(
    marketed: RunContext, denial: str, excerpt: str
) -> None:
    run = marketed.run.model_copy(update={"deal_stage": "pre_launch"})
    context = marketed.model_copy(update={"run": run})
    teaser = "Investor presentation for Northbridge."
    management = "Management overview for Northbridge."
    facts = {
        "core_1": citation(teaser),
        "supporting_1": citation(SUPPORTING[2]),
        "supporting_2": citation(management),
        "solvency_financials": citation(FINANCIALS),
        "solvency_capital_structure": citation(CAPITAL),
    }
    sources = source_text(teaser, denial, management, supporting=True)
    answers = handoffs(full=True)
    for summary in (citation(excerpt), None):
        answers["CP-0"] = handoff(
            readiness_blockers=[],
            document_coverage={"version": 1, "facts": {**facts, "core_2": summary}},
        )
        strip = trust_projection(context, answers, sources, AUDITED)
        assert strip is not None and strip.grounding.band == "Strong"
        if summary is not None:
            assert strip.evidence is None and strip.readiness.band == "Not Decidable"
        else:
            assert strip.evidence is not None and strip.evidence.band == "Preliminary"


@pytest.mark.parametrize(
    ("issuer_text", "excerpt"),
    [
        ("\nSummary of Principal Terms\n", "Summary of Principal Terms"),
        pytest.param(
            "\nSummary of Principal\nTerms\nMay 2026\n",
            "Summary of Principal\nTerms",
            id="wrapped-title-and-cover-date",
        ),
        (
            "### Summary of Principal Terms\nsee the following entries.",
            "### Summary of Principal Terms",
        ),
        ("| Summary of Principal Terms | Included |", "| Summary of Principal Terms | Included |"),
        (
            "The summary of principal terms\nis included in the package.",
            "The summary of principal terms\nis included in the package.",
        ),
        (
            "The package is complete. The summary of principal terms is included.",
            "The summary of principal terms is included.",
        ),
    ],
)
def test_document_coverage_accepts_complete_titles_and_statements(
    marketed: RunContext, issuer_text: str, excerpt: str
) -> None:
    sources = source_text(supporting=True)
    sources[SOURCE] = sources[SOURCE].replace(CORE[2].encode(), issuer_text.encode())
    answers = handoffs(full=True)
    answers["CP-0"] = handoff(
        readiness_blockers=[],
        document_coverage={
            "version": 1,
            "facts": {**coverage(supporting=True), "core_3": citation(excerpt)},
        },
    )
    strip = trust_projection(marketed, answers, sources, AUDITED)
    assert strip is not None and strip.evidence is not None
    assert strip.evidence.band == "Full"
    assert strip.readiness.band == "Ready"


@pytest.mark.parametrize(
    ("authored", "claim", "excerpt", "issuer_text"),
    [
        (
            "Revenue was USD 120 million.",
            "Revenue was USD 12",
            "Revenue was USD 12",
            "Revenue was USD 12 million.",
        ),
        (
            "Revenue was USD 120 million.",
            "Revenue was USD 120 million.",
            "Revenue was USD 120",
            "Revenue was USD 120 million.",
        ),
        (
            "Revenue was USD 120 million.",
            "Revenue was USD 120 million.",
            "Revenue was USD 120.",
            "Revenue was USD 120.",
        ),
        ("Revenue was 120.", "Revenue was 120.", "Revenue was 120.", "Revenue was 120."),
        (
            "Revenue was USD 120 million.",
            "Revenue was USD 120 million.",
            "EBITDA was USD 120 million.",
            "EBITDA was USD 120 million.",
        ),
    ],
)
def test_inexact_claim_or_evidence_withholds_grounding(
    marketed: RunContext, authored: str, claim: str, excerpt: str, issuer_text: str
) -> None:
    answers = handoffs(full=True)
    qa = review()
    qa["CP-4"]["claims"] = [{"claim": claim, "verdict": "verified", **citation(excerpt)}]
    answers["CP-4"] = handoff(authored, readiness_blockers=[])
    answers["CP-5"] = handoff(readiness_blockers=[], grounding_review={"version": 1, "modules": qa})
    strip = trust_projection(marketed, answers, source_text(issuer_text, supporting=True), AUDITED)
    assert strip is not None and strip.evidence is not None and strip.evidence.band == "Full"
    assert strip.grounding.band == "Not Assessed"
    assert strip.readiness.band == "Not Decidable"


@pytest.mark.parametrize(
    ("authored_unit", "source_heading", "complete", "band"),
    [
        (" (USD millions)", "| Line | FY2025 (USD millions) |", True, "Strong"),
        (" (USD millions)", "| Line | FY2025 (USD millions) |", False, "Not Assessed"),
        (" (USD millions)", "| Line | FY2025 |", True, "Not Assessed"),
        (" (USD millions)", "| Line | FY2024 (USD millions) |", True, "Not Assessed"),
        ("", "| Line | FY2025 |", True, "Not Assessed"),
    ],
)
def test_grounding_binds_the_physical_row_and_its_column_context(
    marketed: RunContext, authored_unit: str, source_heading: str, complete: bool, band: str
) -> None:
    row = "| Revenue | 120 |"
    header = f"| Line | FY2025{authored_unit} |\n|---|---|"
    recorded = f"{source_heading}\n|---|---|\n{row}"
    answers = handoffs(full=True)
    answers["CP-4"] = handoff(f"{header}\n{row}", readiness_blockers=[])
    qa = review()
    claim = row if complete else "| Revenue | 12"
    qa["CP-4"]["claims"] = [{"claim": claim, "verdict": "verified", **citation(claim)}]
    answers["CP-5"] = handoff(readiness_blockers=[], grounding_review={"version": 1, "modules": qa})
    strip = trust_projection(marketed, answers, source_text(recorded, supporting=True), AUDITED)
    assert strip is not None and strip.grounding.band == band


@pytest.mark.parametrize(
    ("claim", "issuer_text", "grounding"),
    [
        ("Revenue was USD 120", "Revenue was USD 120\nmillion.", "Not Assessed"),
        ("Revenue was $120mm", "Revenue was $120mm\nbelow budget.", "Not Assessed"),
        ("Revenue was $120mm.", "Revenue was $120mm.\nbelow budget.", "Not Assessed"),
        (
            "Revenue was $120mm.",
            "In an illustrative scenario,\nRevenue was $120mm.",
            "Not Assessed",
        ),
        ("Revenue was\n$120mm below budget.", "Revenue was\n$120mm below budget.", "Strong"),
        ("Revenue was $120mm.", "Revenue was $120mm.\nInterest was paid.", "Strong"),
    ],
)
def test_grounding_requires_the_whole_wrapped_statement(
    marketed: RunContext, claim: str, issuer_text: str, grounding: str
) -> None:
    answers = handoffs(full=True)
    answers["CP-4"] = handoff(claim, readiness_blockers=[])
    qa = review()
    qa["CP-4"]["claims"] = [{"claim": claim, "verdict": "verified", **citation(claim)}]
    answers["CP-5"] = handoff(readiness_blockers=[], grounding_review={"version": 1, "modules": qa})
    sources = source_text(issuer_text, supporting=True)
    strip = trust_projection(marketed, answers, sources, AUDITED)
    assert strip is not None and strip.grounding.band == grounding


@pytest.mark.parametrize(
    ("module", "case", "band"),
    [
        ("CP-1", "complete", "Strong"),
        ("CP-2G", "complete", "Strong"),
        ("CP-2G", "missing prose review", "Not Assessed"),
        ("CP-2G", "extra fence", "Not Assessed"),
        ("CP-2G", "wrong payload", "Not Assessed"),
        ("CP-2G", "wrong section", "Not Assessed"),
        ("CP-4", "wrong module", "Not Assessed"),
    ],
)
def test_grounding_accounts_for_prose_around_the_forecast_wire_block(
    marketed: RunContext, module: str, case: str, band: str
) -> None:
    rows = [f"| {key} | {printed(key, amount)} | USD millions |" for key, amount in BASE.items()]
    table = "\n".join(("| Base | FY2025 | Unit |", "|---|---|---|", *rows))
    block = (
        layer1_block(currency="USD", scale=1)
        if module == "CP-1"
        else named_forecast_block(currency="USD", scale=1, downside_shock=None)
    )
    cpos_forecast.parse(block, table, source="CP-1" if module == "CP-1" else "CP-2G")
    if case == "extra fence":
        block += "```text\nInterest was not paid.\n```\n"
    elif case == "wrong payload":
        block = (
            f"{cpos_forecast.HEADING}\n"
            '```json\n{"schema_version":"cpos-forecast-inputs/2"}\n```\n'
        )
    elif case == "wrong section":
        block = f"## Calculations\n{block}"
    body = f"{CLAIMS[0]}\n{block}{CLAIMS[1]}"
    body = f"{table}\n\n{body}" if module == "CP-1" else body
    answers = {"CP-1": handoff(table, readiness_blockers=[])}
    answers[module] = handoff(body, readiness_blockers=[])
    reviewed = list(CLAIMS[:1] if case == "missing prose review" else CLAIMS[:2])
    units = {"CP-1": rows}
    units[module] = [*rows, *reviewed] if module == "CP-1" else reviewed
    qa = {
        name: {
            "complete": True,
            "claims": [{"claim": text, "verdict": "verified", **citation(text)} for text in claims],
        }
        for name, claims in units.items()
    }
    answers["CP-5"] = handoff(readiness_blockers=[], grounding_review={"version": 1, "modules": qa})
    strip = trust_projection(marketed, answers, source_text(table), units.keys())
    assert strip is not None and strip.grounding.band == band
    if band == "Strong":
        assert strip.grounding.verified_assessable == strip.grounding.assessable == 12


@pytest.mark.parametrize(
    ("fields", "band"),
    [
        pytest.param({"base": {}, "downside_shock": None}, "Strong", id="no-years"),
        pytest.param({}, "Strong", id="minimal"),
        pytest.param({"schema_version": None}, "Strong", id="omitted-schema"),
        pytest.param(
            {"base": None, "years": None, "facilities": None, "forecast_lines": None},
            "Strong",
            id="explicit-nulls",
        ),
        pytest.param(
            {"base": {}, "years": [], "downside_shock": None, "scope_limits": [" "]},
            "Not Assessed",
            id="blank-reason",
        ),
        pytest.param(
            {"base": {}, "years": [], "downside_shock": None, "upside_drivers": {}},
            "Not Assessed",
            id="non-null-case",
        ),
        pytest.param(
            {
                "base": {},
                "years": [],
                "downside_shock": None,
                "base_drivers": {"revenue_growth": {"values": [None, None, None]}},
            },
            "Not Assessed",
            id="missing-drivers",
        ),
    ],
)
def test_grounding_respects_cp1_forecast_decline_acceptance(
    marketed: RunContext, fields: dict[str, object], band: str
) -> None:
    drivers = (
        "revenue_growth",
        "ebitda_margin",
        "capex_pct_revenue",
        "tax_wc_pct_revenue",
        "interest_rate",
        "dividends",
        "debt_repayment",
    )
    document = {
        "schema_version": "cpos-forecast-inputs/1",
        "base_drivers": {key: {"values": [None, None, None]} for key in drivers},
        "scope_limits": ["There is no comparable historical period."],
        **fields,
    }
    if document["schema_version"] is None:
        del document["schema_version"]
    claim = CLAIMS[0]
    body = f"{claim}\n\n{cpos_forecast.HEADING}\n```json\n{json.dumps(document)}\n```"
    cp1 = handoff(body, readiness_blockers=[])
    if band == "Strong":
        cpos_forecast.require_layer1_acceptance(cp1.decode())
    else:
        with pytest.raises(ValueError, match="a layer-1 decline"):
            cpos_forecast.require_layer1_acceptance(cp1.decode())
    qa = {
        "CP-1": {
            "complete": True,
            "claims": [{"claim": claim, "verdict": "verified", **citation(claim)}],
        }
    }
    cp5 = handoff(readiness_blockers=[], grounding_review={"version": 1, "modules": qa})
    strip = trust_projection(marketed, {"CP-1": cp1, "CP-5": cp5}, source_text(), qa.keys())
    assert strip is not None and strip.grounding.band == band
    if band == "Strong":
        assert strip.grounding.verified_assessable == strip.grounding.assessable == 1


@pytest.mark.parametrize("verdict", [None, "expected_absence", "insufficient_info"])
def test_incomplete_or_falsely_excluded_unit_withholds_grounding(
    marketed: RunContext, verdict: str | None
) -> None:
    answers = handoffs(full=True)
    qa = review()
    claims = qa["CP-4"]["claims"]
    assert isinstance(claims, list)
    if verdict is None:
        claims.pop(15)
    else:
        claims[15] = {"claim": CLAIMS[-1], "verdict": verdict}
    answers["CP-5"] = handoff(readiness_blockers=[], grounding_review={"version": 1, "modules": qa})
    strip = trust_projection(marketed, answers, source_text(supporting=True), AUDITED)
    assert strip is not None and strip.grounding.band == "Not Assessed"
    assert strip.readiness.band == "Not Decidable"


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


def test_repeated_register_disclosure_counts_once_after_all_rows_are_reviewed(
    marketed: RunContext,
) -> None:
    answers = handoffs(full=True)
    gap = "The supporting assessment pack was not supplied."
    rows = [f"| {name} | Not scored | {gap} |" for name in ("Rating trend", "Market share")]
    table = "\n".join(("| Factor | Level | Basis |", "|---|---|---|", *rows))
    answers["CP-4"] = answers["CP-4"].rstrip() + f"\n\n{table}\n".encode()
    qa = review()
    claims = qa["CP-4"]["claims"]
    assert isinstance(claims, list)
    claims.extend({"claim": row, "verdict": "insufficient_info"} for row in rows)
    answers["CP-5"] = handoff(readiness_blockers=[], grounding_review={"version": 1, "modules": qa})
    strip = trust_projection(marketed, answers, source_text(supporting=True), AUDITED)
    assert strip is not None and strip.grounding.band == "Strong"
    assert strip.grounding.insufficient_info_disclosures == 3
    claims.pop()
    answers["CP-5"] = handoff(readiness_blockers=[], grounding_review={"version": 1, "modules": qa})
    strip = trust_projection(marketed, answers, source_text(supporting=True), AUDITED)
    assert strip is not None and strip.grounding.band == "Not Assessed"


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
