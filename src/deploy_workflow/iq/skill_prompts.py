"""Credit research checklists distilled from docs/reuse/selected-methods/skills."""

from typing import Final

_CHECKLISTS: Final[dict[str, tuple[str, ...]]] = {
    # CP-0, CP-1A and CP-1.
    "set-up-issuer": (
        "Confirm the issuer, legal perimeter, reporting date and intended instrument.",
        "Map the business, ownership and debt structure using the admitted evidence.",
        "Separate established facts from context the analyst still needs to confirm.",
    ),
    # CP-1B and CP-L10.
    "whats-changed": (
        "Find the current and preceding comparable run and state both reporting periods.",
        "Compare earnings, cash flow, leverage, liquidity and events on like-for-like bases.",
        "Separate operating changes from scope, accounting and source revisions.",
    ),
    # CP-0 and CP-2.
    "frame-question": (
        "State the credit decision, issuer or instrument, and time horizon.",
        "Identify the material operating and financing drivers and competing explanations.",
        "Name the observations that would distinguish those explanations and ask about gaps.",
    ),
    # CP-0 and CP-5.
    "check-evidence": (
        "Match runs and files to the issuer, period, instrument and terms version requested.",
        "Check source dates, required figures and locators and flag mismatches or gaps.",
        "Say whether existing evidence answers the question and what evidence is still needed.",
    ),
    # CP-0 and CP-5.
    "draft-run": (
        "Identify the decision, issuer scope, evidence gaps and appropriate analysis purpose.",
        "Use the draft tool with the selected issuer and applicable source files.",
        "Explain the draft and its limitations. Leave submission to the analyst on Start run.",
    ),
    # CP-1B and CP-2.
    "earnings-refresh": (
        "Reconcile like-for-like revenue, earnings and cash flow to the prior period and plan.",
        "Separate recurring performance, one-offs and perimeter changes and check guidance.",
        "Explain what moved leverage or liquidity and which disclosures could change that view.",
    ),
    # CP-1D.
    "earnings-quality": (
        "Bridge reported to adjusted earnings and verify the basis of each material add-back.",
        "Test recurrence, cash conversion and the evidence for synergies and timing.",
        "Compare reported leverage with leverage on supported earnings where evidence allows.",
    ),
    # CP-2D and CP-3C.
    "liquidity": (
        "Separate unrestricted cash and drawable committed capacity from conditional sources.",
        "Bridge operating cash, working capital, capex, interest and maturities by period.",
        "Identify the tightest funding window under base and downside, and any refinancing gaps.",
    ),
    # CP-4.
    "covenants": (
        "Identify the governing instrument, terms version, testing date and defined ratio.",
        "Review thresholds, scope, adjustments, exceptions and cure rights from the terms.",
        "Report tested headroom only on matching definitions and flag missing legal evidence.",
    ),
    # CP-3 and CP-1C.
    "relative-value": (
        "Match securities by currency, seniority, tenor, structure and quote date.",
        "Compare the same spread or yield measures and isolate liquidity and structural effects.",
        "Explain which credit risks or catalysts could justify the differential.",
    ),
    # CP-5 and CP-6.
    "doubt-check": (
        "Trace the most material claims and calculations to exact source entries.",
        "Seek conflicting evidence and identify the strongest case against the current view.",
        "Rank unresolved gaps by decision impact and name the evidence that would resolve them.",
    ),
    # CP-2, CP-3, CP-4 and CP-6.
    "tear-sheet": (
        "State the credit stance, issuer and instrument, and evidence as-of date.",
        "Condense the business and financial drivers, liquidity, capital structure and valuation.",
        "Present the main challenge, near-term catalysts and what would change the view.",
    ),
}
_HEADER = "SKILL: "


def prompt_for(skill_id: str, topic_key: str | None = None, *, user_text: str | None = None) -> str:
    """Build the mandatory checklist followed by the analyst's supplementary request."""
    topic = f" {topic_key}" if topic_key else ""
    steps = "\n".join(f"{i}. {step}" for i, step in enumerate(_CHECKLISTS[skill_id], 1))
    prompt = f"{_HEADER}/{skill_id}{topic}\n\nInstructions:\n{steps}"
    return f"{prompt}\n\nAnalyst request:\n{user_text}" if user_text else prompt


def header_key(prompt: str) -> str | None:
    """Read the deterministic first-line key used by scripted runtimes."""
    if prompt.startswith("SKILL: /"):
        return prompt.partition("\n")[0].removeprefix(_HEADER)
    return None
