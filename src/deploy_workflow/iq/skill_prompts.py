"""Credit research checklists distilled from docs/reuse/selected-methods/skills."""

from typing import Final

DIRECT_QA_INSTRUCTION: str = (
    "Answer direct questions plainly. Use the four-part memo structure only for a formal skill "
    "or a Research Note draft. When you use COS evidence, cite the exact source and preserve the "
    "reported figure, unit, and period."
)

_CHECKLISTS: Final[dict[str, str]] = {
    "set-up-issuer": """\
1. Confirm the issuer, legal perimeter, reporting date and intended instrument.
2. Map the business, ownership and debt structure using the admitted evidence.
3. Separate established facts from context the analyst still needs to confirm.""",
    "whats-changed": """\
1. Find the current and preceding comparable run and state both reporting periods.
2. Compare earnings, cash flow, leverage, liquidity and events on like-for-like bases.
3. Separate operating changes from scope, accounting and source revisions.""",
    "frame-question": """1. State the credit decision, issuer or instrument, and time horizon.
2. Identify the material operating and financing drivers and competing explanations.
3. Name the observations that would distinguish those explanations and ask about gaps.""",
    "check-evidence": """\
1. Match runs and files to the issuer, period, instrument and terms version requested.
2. Check source dates, required figures and locators and flag mismatches or gaps.
3. Say whether existing evidence answers the question and what evidence is still needed.""",
    "draft-run": """\
1. Identify the decision, issuer scope, evidence gaps and appropriate analysis purpose.
2. Use the draft tool with the selected issuer and applicable source files.
3. Explain the draft and its limitations. Leave submission to the analyst on Start run.""",
    "earnings-refresh": """\
1. Reconcile like-for-like revenue, earnings and cash flow to the prior period and plan.
2. Separate recurring performance, one-offs and perimeter changes and check guidance.
3. Explain what moved leverage or liquidity and which disclosures could change that view.""",
    "earnings-quality": """\
1. Bridge reported to adjusted earnings and verify the basis of each material add-back.
2. Test recurrence, cash conversion and the evidence for synergies and timing.
3. Compare reported leverage with leverage on supported earnings where evidence allows.""",
    "liquidity": """\
1. Separate unrestricted cash and drawable committed capacity from conditional sources.
2. Bridge operating cash, working capital, capex, interest and maturities by period.
3. Identify the tightest funding window under base and downside, and any refinancing gaps.""",
    "covenants": """\
1. Identify the governing instrument, terms version, testing date and defined ratio.
2. Review thresholds, scope, adjustments, exceptions and cure rights from the terms.
3. Report tested headroom only on matching definitions and flag missing legal evidence.""",
    "relative-value": """\
1. Match securities by currency, seniority, tenor, structure and quote date.
2. Compare the same spread or yield measures and isolate liquidity and structural effects.
3. Explain which credit risks or catalysts could justify the differential.""",
    "doubt-check": """1. Trace the most material claims and calculations to exact source entries.
2. Seek conflicting evidence and identify the strongest case against the current view.
3. Rank unresolved gaps by decision impact and name the evidence that would resolve them.""",
    "tear-sheet": """1. State the credit stance, issuer and instrument, and evidence as-of date.
2. Condense the business and financial drivers, liquidity, capital structure and valuation.
3. Present the main challenge, near-term catalysts and what would change the view.""",
}
_HEADER = "SKILL: "


def prompt_for(skill_id: str, topic_key: str | None = None, *, user_text: str | None = None) -> str:
    """Build the mandatory checklist followed by the analyst's supplementary request."""
    topic = f" {topic_key}" if topic_key else ""
    prompt = f"{_HEADER}/{skill_id}{topic}\n\nInstructions:\n{_CHECKLISTS[skill_id]}"
    return f"{prompt}\n\nAnalyst request:\n{user_text}" if user_text else prompt


def header_key(prompt: str) -> str | None:
    """Read the deterministic first-line key used by scripted runtimes."""
    if prompt.startswith("SKILL: /"):
        return prompt.partition("\n")[0].removeprefix(_HEADER)
    return None


def header_topic(prompt: str) -> str | None:
    return (header_key(prompt) or "").partition(" ")[2] or None
