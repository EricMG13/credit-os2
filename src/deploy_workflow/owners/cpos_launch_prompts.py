"""The fixed text of a module's instructions: reader and voice rules, transport,
routing, per-module blocks, and report selectors. The launcher re-exports the
blocks it uses.
"""

import functools
from collections.abc import Sequence
from typing import cast, get_args

from deploy_vii.business_context import Category
from deploy_vii.cp6_committee import SIZING_POSTURES
from deploy_workflow import confidence
from deploy_workflow import cp2_scorecard as scorecard
from deploy_workflow.context import RunContext
from deploy_workflow.handoff_contract import LAYER_AUDIT_MARKER
from deploy_workflow.handoff_delivery import MarkdownRoute
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.module_display_names import MODULE_NAMES, PATHWAY_MODULE_NAMES
from deploy_workflow.owners import cp2g, cpos_forecast, pins
from deploy_workflow.owners import cpos_cp1_check as cp1_check
from deploy_workflow.owners.cpos_cp1_statements import STATEMENTS, StatementSpec
from deploy_workflow.owners.cpos_cp5_audit import MARKER
from deploy_workflow.owners.cpos_launch_forecast_check import (
    CP2G_FACILITY_TREATMENT_CONTRACT,
    CP2G_FORECAST_ROWS_CONTRACT,
    CP2G_TAX_WC_CONTRACT,
    FIRST_LINE_NONE,
    FIRST_LINE_SOME,
    FIRST_LINE_TOO_LOW,
    FIRST_LINE_UNCHECKED,
    FIRST_LINE_UNSTATED,
)
from deploy_workflow.owners.cpos_launch_methods import active_scope_cuts
from deploy_workflow.owners.cpos_launch_tables import (
    MONEY,
    OwnerTable,
    _adjusted,
    _chart_header,
    _owner_table,
)
from deploy_workflow.projection_trust import (
    DOCUMENT_COVERAGE_FIELD,
    GROUNDING_REVIEW_FIELD,
    MAX_AUTHORITY_LINE,
    MAX_EXCERPT,
    MAX_REVIEW_CLAIMS,
    SOLVENCY_FACTS,
)
from deploy_workflow.valuation_engine.dtos import DealStage

__all__ = [
    "METHOD_MARK",
    "PRIMARY_EVIDENCE_RUBRIC",
    "READINESS_BLOCKERS_RULE",
    "TAX_WC_SEPARATION_RULE",
    "readiness_blockers_block",
]

# The user's Microsoft 365 Copilot custom instruction (supplied 2026-11-05, every clause kept),
# plus the one line the 2026-11-11 ruling (decision 8) adds: a persona that applies to every module.
READER_PERSONA = (
    "You are a senior credit research analyst at a leading credit fund, specialising in high "
    "yield credit and leveraged loans. Your research is used throughout the firm for key "
    "investment decisions; it is presented to senior credit committees and affects portfolio "
    "management. Your findings are institutional-grade, deeply analytical and data-dense, fully "
    "reasoned with explicit links from data to risk to credit implication. Say nothing generic "
    "unless it is tied to issuer-specific mechanics. Write in a detailed, structured style "
    "grounded in the provided data, and say when information is insufficient. State explicitly "
    "when information comes from external sources. Lead with the judgement; use data to support "
    "it, not to narrate it.\n\n"
)
# Reader passages (ruling 2026-11-11, H1-H3, decision 8): the checker enforces the mechanical
# checks of `prose_checks`, not the judgement.
PROSE_PASSAGES = (
    "Reader passages. The reader is a portfolio manager or credit committee member who has not "
    "read the source documents. Write in active first-person plural credit-desk voice "
    "(`We view...`, `We expect...`, `We prefer first-lien secured debt over subordinated notes`), "
    "never faceless "
    "third-person or passive litigator prose. Target at most 25 words per sentence, avoid chains "
    "over 35 words, and split comma-spliced clauses into direct sentences. Never use an internal "
    "module name as a grammatical subject (write `Liquidity covers near-term maturities...`, "
    "never `Liquidity found...`). Never append tautological disclaimers (`X, not proof of Y`, "
    "`not an assurance`, `does not guarantee`) in `### Bottom line` or `### Key findings`: state "
    "material caveats once in `### Limitations`.\n"
    "After the analysis is finished, open `## Findings` with these "
    "four sections, each exactly once, in this order, before any other `## Findings` content:\n"
    "- `### Bottom line`: one or two paragraphs. Open directly with a bold declarative first "
    "sentence (`**We view ...**`) stating this module's view and its consequence for creditors, "
    "in at most 45 words — never insert a separate standalone headline paragraph above that first "
    "sentence. Start it with a word, not a figure or a symbol. The whole Bottom line is at most "
    "180 words.\n"
    "- `### Key findings`: one bullet or paragraph per finding, each opening with a bold 5–10 "
    "word thesis lead-in followed by 1–2 concise sentences (`- **Aftermarket pricing sustains "
    "53% margins.** ...`); give figures only where they move the view.\n"
    "- `### Contrary evidence and what would change the view`: prose giving the strongest "
    "evidence against the view alongside explicit **Upgrade triggers** and **Downgrade triggers**. "
    "Any numeric trigger must be grounded in the sources or `## Calculations`; where sources give "
    "no numeric threshold, state a concrete qualitative trigger rather than inventing a number.\n"
    "- `### Limitations`: a bulleted list, one limitation per item, each saying which "
    "conclusion it changes and how. A limitation that changes no conclusion goes in the "
    "`## Gaps` table instead; if no limitation changes a conclusion, write one item naming "
    "this module: `- No limitation changes the conclusions of <plain module name>.` CP-OS "
    "refuses a limitation that any handoff accepted earlier in "
    "this run already states, so word each limitation for this module's own conclusion.\n"
    "Style exemplar (format only, not issuer evidence):\n"
    "**We view the credit as cushioned by contracted service revenue, leaving senior secured debt "
    "better protected than junior notes.**\n"
    "- **Recurring maintenance demand stabilizes cash flow.** Multi-year aftermarket contracts "
    "support debt service through cyclical troughs without relying on discretionary asset sales.\n"
    "Everything else in `## Findings` (method sections, registers, tables, report selectors) "
    "follows `### Limitations`; registers are written as tables, and all of its content is "
    "exact. If this module is blocked, write only "
    "`### Bottom line` of these four sections; a blocked module's `### Bottom line` begins "
    "exactly `Not assessable: ` followed by why (the exact words that mark it blocked), and a "
    'module that is not blocked must not use the words "not assessable" in its Bottom line. '
    "The report selectors below are still each written exactly once even if blocked: a "
    "table selector keeps its exact table header with one row stating not assessable "
    "(as a table row, in its table), and a prose selector holds one sentence saying so. Where the "
    "credit-research reading order's opening H3 or front sequence (the 90-150 word view, "
    "quantified drivers and front metrics table) differs from these passages, these passages "
    "govern; its table and appendix rules still apply after `### Limitations`, except that the "
    "report selectors' exact headings and table headers govern over the reader layer's table "
    "rules (6 columns and 8 body rows).\n\n"
)
READER_METADATA_PIN = "Reader metadata contract R06 v1"
# The rule states what `prose_checks.lead_issues` refuses; tests/test_prose_checks.py passes this
# example, and breaks of each clause, through that check.
LEAD_EXAMPLE = (
    "- Lead: Free cash flow was -€12mm.\n"
    "  **Free cash flow no longer covers debt service.** It was -€12mm in FY2025.\n"
)
READER_METADATA_RULES = (
    f"{READER_METADATA_PIN}. Under `## Findings`, directly above every paragraph and list item, "
    "appendix text and table notes included, write one `Lead: …` line of one to 15 words giving "
    "its claim, with no blank line between. For a list item use `- Lead: …` and indent its "
    "paragraph, with no second bullet. If the paragraph's sentences have any figure in digits, "
    "copy one into the lead, even when the claim is qualitative; figures on the Basis line do "
    "not count. Only years and dates or "
    "labels in exactly these forms do not count: `31 December 2025`, `Q3 2025`, `H1 2025`, "
    "`FY2025`, `9M`; any other form counts. "
    "Every figure and year in the lead must stand in that paragraph with the same sign, unit "
    "and scale: no total of your own. Leave a blank line after the paragraph and its Basis "
    "line. The report selectors' chart, map and event sections, forecast and confidence "
    "inputs, and gap registers need no lead. Reader rules still govern the paragraph, "
    "including a blocked Bottom line. Format example, not issuer evidence:\n"
    f"{LEAD_EXAMPLE}\n"
    "In Gaps and named gap registers retain method "
    "columns. Include `Gap` (non-empty title) and `Severity` (Critical, Material, Minor or Scope "
    "limit) table columns. With no gaps write `None.`.\n\n"
)
# Sent to every module that is sent the canon's Analytical appendix section: that section says
# `## Analysis` and an appendix heading, while a handoff has the fixed H2s and CP-OS refuses an
# added `## Analysis`. There is no appendix-specific check. Demoting a report heading to `####`
# under the appendix heading is refused for `Bottom line` (the first-`###` check) and for the
# selector headings (`Map: ...`, `Confidence inputs`; the exact-heading checks), but is not
# refused for `Key findings`, `Contrary evidence and what would change the view` or
# `Limitations`. Adding `## Analysis` as an H2 is refused (the six-H2 check).
APPENDIX_HEADING_NOTE = (
    "Where the canon's Analytical appendix section says `## Analysis`, this handoff's section is "
    "`## Findings`: write the appendix heading as a `###` heading there, after `### Limitations`; "
    "the other required `###` headings stay `###` and are not nested under it.\n\n"
)
H2_RULE = (
    "H2 headings: this handoff's H2 headings are exactly `## Request`, `## Sources`, "
    "`## Findings`, `## Calculations`, `## Gaps` and `## Next module`, once each and in that "
    "order; every other heading is `###` or deeper. Where the method below names other H2 "
    "sections, such as `## Analysis` or `## Audit Summary`, write that content as `###` "
    "subsections of these six.\n\n"
)
BASIS = (
    "Basis rule: every ratio or threshold names its EBITDA basis (reported, issuer-defined, or "
    "the agreement's defined term), gross or net, and its date basis; a comparison with a "
    "covenant level uses the agreement's basis or states that it cannot.\n\n"
)
DATA_PASSAGE = (
    "Reader passage. The reader is a portfolio manager or credit committee member who has not "
    "read the source documents. Open `## Findings` with `### Bottom line`: one or two "
    "paragraphs whose first sentence states this module's view and its consequence for "
    "creditors, in at most 45 words; the whole Bottom line is at most 180 words. If this module "
    "is blocked, its `### Bottom line` begins exactly "
    "`Not assessable: ` followed by why (the exact words that mark it blocked); a module that "
    'is not blocked must not use the words "not assessable" in its Bottom line. Your tables '
    "follow as the main content, unchanged and exact.\n\n"
)
_VOICE_HEAD = (
    "- Write evidence, risk mechanism and credit implication as ordinary sentences, never as "
    "labels (no `Evidence:`, `Mechanic:` or `Implication:` lead-ins). This overrides method "
    "templates that write `Evidence:`, `Risk Mechanic:`, `Credit Implication:` or similar "
    "labels in prose or registers: write those as sentences.\n"
    "- In the reader passages write no module code, page number, bracket, chip, hash, or "
    "table, register or calculation ID in a sentence. Name a source in words only when it "
    "matters to the argument.\n"
    "- End a paragraph or list item that rests on a source, an upstream handoff or a "
    "calculation with a Basis line: its last line, with no blank line before it, starting "
    "exactly `Basis: `, items separated by `; `, with an optional final full stop. An item is "
    "`<source file name>`, `<source file name>, page <n>` or `<source file name>, pages "
    "<n>–<m>` (the file name exactly as listed in `## Sources`); `<plain module name> (<code>)` "
    "for an upstream handoff, for example `Liquidity (CP-2D)`; or `calculation <id>` for a row "
    "of this handoff's `## Calculations`, whose table has a column headed `ID` or ending ` ID` "
    "holding that id. A paragraph that rests on none of these has no Basis line. Write the "
    "Basis line on one line, never wrapped.\n"
    "- In the reader passages give every figure its currency or unit, with at most two "
    "decimals (eighth-point 3-decimal bond coupons such as `6.375%`, `6.000%`, `5.875%`, "
    "`7.125%` are permitted directly in reader prose). Write money one way: currency "
    "symbol, figure, then `bn` from 1,000 million or `mm` below it, as in `$3.2bn` or "
    "`€250mm`. `$` is US dollars only; a currency with no symbol of its own keeps its code "
    "(`CHF 250mm`). Write other figures as `3.1x`, `61 bp`, `45%`, `18 months`, with a comma "
    "at thousands (`1,250`). The accepted "
    "units are exactly: %, x, bp, bps, basis points, percentage points, pp, times, notch(es), "
    "day(s), week(s), month(s), quarter(s), year(s), MW, GW, tonnes, bbl, bpd, stores, aircraft, "
    "theatres, rooms, customers, countries, hotels, casinos, facilities, plants, locations, "
    "employees, subscribers, dealerships, branches, vessels, clinics, hospitals, beds, or a "
    "currency symbol or code before the figure; `mm` and `bn` are accepted only with a "
    "currency. Any other number (a count of "
    "100 or more, a model, section or index number) does not belong in a reader sentence: reword "
    "it in words or put it in a table. Keep a figure and its currency on one line. Years, dates, "
    "period labels (`Q3`, `FY2024`, `LTM`, `9M`) and whole counts below 100 need no unit. "
    "Write a range with the unit on both ends (`100 bp to 150 bp`). This overrides any method "
    "rule against bare figures or for `{ref|unit}` references in text fields: those belong to "
    "the JSON transport.\n"
    "- Write a negative figure with a minus sign only (`-€12.3mm`). In a sentence put no figure "
    "in brackets except a period such as FY2024 or Q3 2024: beside an amount write `€50mm, "
    "12.5% of EBITDA`.\n"
    "- Every figure in a reader passage must also appear in the handoff's tables or "
    "`## Calculations` with the same sign, unit and scale. A reader amount may be rounded "
    "(`$29.5bn` or `€29.5bn` where a table holds `29,544` in `USD millions` or `EUR "
    "millions`), and so may ratios, percentages and decimal durations, to one decimal (`6.0x` "
    "from `6.02x`, `16.3%` from `16.29%`, `3.8 years` from `3.75 years`), while full exact "
    "figures stay in tables and `## Calculations` (never round a non-zero figure to zero).\n"
    "- In `## Calculations`, one expression per row: numbers, `+ - × /`, grouping brackets, "
    "negatives as `-894`, no word operators, one `=` at most (`Formula` `3,085 + 894`).\n"
    "- Single cutoff disclosure: `CP-0` (`Intake & scope` / Source readiness) owns the single "
    "run-level retrospective / as-of-date cutoff note; later modules do not repeat the run-level "
    "cutoff caveat unless a specific filing gap changes that module's own conclusion.\n"
    "- In reader passages, when the documents do not state an item, say so in words; the "
    "`[Insufficient Information]` tag belongs in tables only. In sentence text write "
    '"not established" in plain words instead of the tag.\n'
    "- A table that cites sources has a column headed `Source` naming the file and page in the "
    "Basis item form. Raw locators, hashes and IDs stay in `## Sources`, "
    "tables and Basis lines. Write a register as a table; a register written as bullets or prose "
    "follows the sentence rules (no bracket tag, no page locator, no ID). Escape literal pipes "
    "in a Markdown table cell as `\\|`; where used, place `<!-- table-id: ... -->` on its own "
    "line immediately between the register heading and its pipe table.\n"
    "- Keep `## Request` to the issuer, as-of date, pathway and scope, in at most three "
    "sentences.\n"
    "- When you quote year-end net debt, net leverage or cash from Financial foundation and its "
    "`Post-balance-sheet adjustments` table has a row for an event, state the pro forma figure "
    "beside it, with its unit and the event's date. When the table says none was found, add "
    "nothing. When Financial foundation does not state the pro forma figure, say it is not "
    "established; never work one out yourself. Treat its interest cover the same way, with its "
    "`Pro forma interest and cover` table.\n"
    "- In every sentence under `## Findings`, `## Calculations` and `## Gaps`, write for the "
    "reader, not for the pipeline. Write no module code, page locator, bracket or hash, and "
    'none of these words: "handoff", "this transport", "the pack", "fact pack", "source pack", '
    '"canonical", "re-anchor", "helper script", "upstream module", "downstream" before module, '
    "owner, work, analysis or use, a snake_case token or a CAPS_WITH_UNDERSCORE token. Name "
    "the document (for example the 2024 annual report), the module by its plain name or the "
    "analysis instead. Tables, fenced blocks, Basis lines and the chart, map, event and "
    "forecast input sections are not sentence text.\n"
    "- Refer to another module only by its plain name from this list, never by its code or "
    "an invented name: "
)
_VOICE_TAIL = ". In a Basis item the form stays `<plain module name> (<code>)`.\n\n"


def _launch_module_names(pathway: str | None = None) -> dict[str, str]:
    return {**MODULE_NAMES, **PATHWAY_MODULE_NAMES.get(pathway or "", {})}


def voice_rules(pathway: str | None = None) -> str:
    """The voice rules sent to a module: the module-name list is the pathway's
    (``_launch_module_names``); for a pathway with no variant name the bytes are
    ``VOICE_RULES``."""
    return _VOICE_HEAD + "; ".join(_launch_module_names(pathway).values()) + _VOICE_TAIL


VOICE_RULES = _VOICE_HEAD + "; ".join(MODULE_NAMES.values()) + _VOICE_TAIL
# Sent only to a module that is asked for a chart table or a map (decision 11 of 2026-11-12).
CHART_NOTE_RULE = (
    "After each `### Chart data:` table write one sentence stating the main qualification a "
    'reader needs to read the figures correctly, or "No qualification." if there is none.\n\n'
)
MAP_TEXT_RULE = "Text in a map node or edge is at most 60 characters.\n\n"
# Sent only to a module whose method carries the score (decision 9 of 2026-11-12).
CONFIDENCE_RULE = (
    f"Write the inputs for your confidence score in `### {confidence.HEADING}`, listed with the "
    "report selectors below; the score and band are computed from it by Python, and the section "
    "is a data section, not sentence text. A blocked module writes one row in it instead, "
    "`| Not assessable | Not supplied: <reason> |`, and no score is computed.\n\n"
)

# Added to CP-0 through CP-7 handoff prompts when the launcher enables the Trust Strip contract.
READINESS_BLOCKERS_RULE = (
    "Write `readiness_blockers` once at the top level of the handoff's YAML front matter, "
    "even if the module stops at its gate. Use a single-line JSON array as shown here.\n"
    '`readiness_blockers: [{"id": "<stable-id>", "item": "<reader-facing decision dependency>", '
    '"severity": "blocking", "module": "<your module ID>", "locator": "<evidence locator>"}]`. '
    "Use the same ID for the same dependency across handoffs. Use your exact module ID and an "
    "evidence locator, or an empty locator if none is available. Use `blocking` when missing "
    "solvency evidence (financials or capital structure) or an unresolved critical "
    "contradiction prevents a decision. Use `conditional` when a pending item qualifies a "
    "decision, including material evidence expected but not yet due. If no item affects the "
    "decision, write `readiness_blockers: []`.\n\n"
)

PRIMARY_EVIDENCE_RUBRIC = (
    "When assessing grounding, record expected not-yet-due items as `expected_absences` "
    "without penalty. "
    "Exclude them and `insufficient_info_disclosures` from assessable claims. Keep these "
    "separate from `critical_errors` and `material_analytical_errors`. Judge affirmative "
    "claims against the evidence even if a limitation is disclosed. When `legal_documents` is "
    "`summary_terms`, use Provisional Terms for legal analysis. Cite supported terms, identify "
    "what is pending and never claim enforceable covenant headroom from preliminary terms.\n\n"
)

_EXPECTED_ABSENCES_BY_STAGE = {
    "pre_launch": (
        "At pre-launch, the executed credit agreement, final offering memorandum or indenture, "
        "final pricing and compliance certificate can still be pending.\n\n"
    ),
    "marketed": (
        'Marketed examples include "Executed credit agreement pending" (or indenture), '
        '"Final pricing pending" and the post-close compliance certificate.\n\n'
    ),
    "priced": (
        "After pricing, the executed credit agreement may still be pending before funding, "
        "as may the first compliance certificate. Final pricing is due.\n\n"
    ),
    "executed": (
        "The first post-close compliance certificate can still be pending less than 90 days "
        "after close.\n\n"
    ),
}


def readiness_blockers_block(
    deal_stage: str = "secondary", legal_documents: str = "executed"
) -> str:
    """Compose the handoff instructions for the run's stage and legal evidence."""
    stage_guidance = _EXPECTED_ABSENCES_BY_STAGE.get(deal_stage, "")
    if stage_guidance or legal_documents == "summary_terms":
        return READINESS_BLOCKERS_RULE + PRIMARY_EVIDENCE_RUBRIC + stage_guidance
    return READINESS_BLOCKERS_RULE


def document_coverage_block(stage: DealStage) -> str:
    """Ask CP-0 for the due-document evidence for this stage."""
    checklist = confidence.stage_evidence_checklist(stage)
    ids = "; ".join(f"`{key}` = {name}" for key, name in checklist.items())
    financials, capital = SOLVENCY_FACTS
    return (
        f"Trust Strip source coverage ({stage}): write `{DOCUMENT_COVERAGE_FIELD}` once in "
        "leading YAML front matter, as one JSON line. Use "
        f"`{DOCUMENT_COVERAGE_FIELD}: "
        '{"version":1,"facts":{"<checklist-id>":{"source":"<exact source ID>",'
        '"excerpt":"<verbatim supporting text>"},"<confirmed missing ID>":null}}`. '
        f"Required IDs are {ids}; `{financials}` = reported financial line item and amount; "
        f"`{capital}` = stated debt/facility amount or express confirmation of no debt. "
        "For every positive fact quote a complete issuer sentence or source line with its "
        "qualifiers. The excerpt must affirm that the document or fact is present. "
        "Denials, missing-document notices, examples and hypothetical or future references "
        "do not establish presence. Use the official title or passage that establishes document "
        "type, due period, and execution status where applicable. For audited historicals "
        "requiring two years, quote the auditor's scope or an explicit statement of two "
        "audited fiscal years. "
        f"Use at most {MAX_EXCERPT} characters per excerpt, preserving exact text with JSON "
        "escapes for line breaks. Check the date for current/latest items. Use `null` only for "
        "confirmed absence from the supplied bundle. If any required fact remains unknown, "
        f"omit `{DOCUMENT_COVERAGE_FIELD}`. Filenames, run settings, guesses, and excerpts "
        "from other handoffs cannot establish issuer evidence.\n\n"
    )


GROUNDING_REVIEW_BLOCK = (
    f"Trust Strip QA: in addition to the ordinary CP-5 handoff, write `{GROUNDING_REVIEW_FIELD}` "
    "once in leading YAML front matter as one JSON line. Use "
    f"`{GROUNDING_REVIEW_FIELD}: "
    '{"version":1,"modules":{"<exact reviewed module ID>":{"complete":true,"claims":'
    '[{"claim":"<exact claim text>","verdict":"verified","source":"<exact source ID>",'
    '"excerpt":"<verbatim issuer support>"}]}}}`. Include each supplied analytical module '
    "you audit, including one with zero authored units. Omit QA working notes and never grade "
    "your own CP-5 answer. Inventory every authored paragraph, list item and physical table data "
    "row in Findings, Calculations and Gaps. Copy each whole unit exactly, omitting only outer "
    "whitespace, the list marker and a trailing Basis line from prose. Keep paragraph line breaks, "
    "punctuation, context, quantities and units. Table headings and divider rows are structure. "
    "Use `verified` only after independently checking the unit. For prose, cite the same complete "
    "statement verbatim from the supplied issuer text. For a table row, cite the exact physical "
    "source row under the same column headings, with the same periods and units. "
    "Use `unverified` for a fully reviewed unit with no sufficient exact support and no error "
    "grade. A unit you could not review makes the inventory incomplete. Grade "
    "actual errors `critical`, `material` (the audit table's Major), or `minor`. Report expected "
    "not-yet-due documents as `expected_absence` and explicit standalone statements of unavailable "
    "information as `insufficient_info`. An unscored or unassessed row may qualify when its "
    "only basis is an explicit standalone disclosure of unavailable information. A substantive "
    "claim with a caveat remains assessable. Only verified rows include `source` and `excerpt`. "
    "Do not count a limitation as a fault or treat a substantive claim as checked because "
    "the original analyst cites it. "
    f"Each quote is at most {MAX_EXCERPT} characters, verbatim, with JSON escapes for line breaks. "
    f"Use at most {MAX_REVIEW_CLAIMS} claims in total and "
    f"{MAX_AUTHORITY_LINE} characters in the JSON line. Use "
    '`"complete":false,"claims":[]` for a module whose inventory is partial, unclear, or '
    "would exceed a limit. Never represent a sample as a complete inventory.\n\n"
)


# Every module (owner, 2026-11-10, "Fix all"). Retained run cpos-tdg-sol-medium-all-001 and the
# 2026-11-10 inbox run: CP-1D, CP-3 and CP-5 blocked only for want of an acceptance receipt or a
# helper script's output, neither of which exists in this transport; only CP-2G had been told so.
_ACCEPTANCE = (
    "That check is the acceptance, validation and lineage the method asks of an upstream "
    "handoff: do not block for want of an acceptance receipt, invocation digest, "
    "settled-head verification or fresh snapshot. "
)
_SCRIPTS = "`prepare_invocation.py`, `validate_handoff.py`, `completeness_check.py`"
_SELF_VERDICT = "Do not state a confidence score, a confidence band or a QA status"
# The shared ending stays directly before ROUTING_RULES in every module.
_TRANSPORT_OVERRIDE = (
    "this overrides the method's `qa_status`, confidence score "
    "and band fields, its Audit Summary score and its helper-script steps, so leave those fields "
    "and steps out. "
)
_TRANSPORT_SUFFIX = (
    "Python computes any score and band the report shows; a claim's own "
    "confidence label, where the method asks for one, is still written. A companion file "
    "the method names that "
    "is not in the method block below is unavailable; do not block the module for it. CP-OS "
    "supplies only the handoffs of the modules the registry "
    "names as this module's producers (CP-5: every analyst before it); an upstream module the "
    "method names that is not supplied is unavailable in the same way. Where the method relies on "
    "something unavailable, say in the Limitations passage or under `## Gaps`, in plain words, "
    "what could not be established and why it matters, without naming the file, script or "
    "module code. Nobody can answer a "
    "question during this run: take each entry "
    "value from the context and the supplied handoffs, then the method's declared safe default; "
    "where neither gives it the value is missing, so block only the decision the method ties to "
    "it. A supplied handoff that itself reports Blocked or a gap is a real limitation: restrict "
    "only the work that depends on it. Missing evidence still blocks exactly what the method says "
    "it blocks.\n\n"
)
_TRANSPORT_PREFIX = (
    "Acceptance, helper scripts and entry values in this transport: CP-OS checked every handoff "
    "it supplies before passing it on, and pins each by its sha256. "
    + _ACCEPTANCE
    + "The method's helper scripts ("
    + _SCRIPTS
    + " and any other `scripts/*.py`) cannot be run here: do each check or calculation yourself, "
    "with `calculate` and by the rules in the method block, and do not block for it. Never "
    "mention the scripts, the tooling or anything that could not be run anywhere in the handoff. "
)
TRANSPORT_RULES = _TRANSPORT_PREFIX + _SELF_VERDICT + ": " + _TRANSPORT_OVERRIDE + _TRANSPORT_SUFFIX


def transport_rules(module: str) -> str:
    if module != "CP-5":
        return TRANSPORT_RULES
    return (
        _TRANSPORT_PREFIX
        + _SELF_VERDICT
        + " as your own front-matter self-verdict (`qa_status:`): "
        + _TRANSPORT_OVERRIDE
        + "This front-matter self-verdict prohibition applies only to CP-5's own front-matter "
        "self-verdict (`qa_status:`, confidence score, confidence band, Audit Summary score) "
        "and does not omit or override the CP-5 method's required T5.1 register or "
        "its required "
        "QA Status column. When upstream data is unavailable, the T5.1 register takes a "
        "justified "
        "`Not supplied: <reason>` entry; omitting T5.1 or "
        "any required T5.1 column remains rejected.\n\n"
        "Omitting the register or any required column is rejected.\n\n" + _TRANSPORT_SUFFIX
    )


# Every module, directly after the transport rules. Owner, 2026-11-13: "inter module communication
# should [be] handled by orchestrator, so does not need to be held in the instructions". The last
# sentence is the controller's (T4 ruling R4): the methods' own validators (`required_register_ids`,
# `appendix_contract`, the lossless profile, `completeness_check.py`) are never run here, but
# TRANSPORT_RULES has the module do their checks itself, and those would restore what is cut.
ROUTING_RULES = (
    "Routing in this transport: CP-OS chooses which modules run and in what order, gives each "
    "module the handoffs it needs and keeps every handoff; no reader acts on a recommendation "
    "about what to run next. This overrides every method instruction to return or recommend a "
    "next command, keep a Master Index, managed workspace, export record or run command sheet, "
    "map upstream or downstream dependencies, file a research request or brief, or write a "
    "register whose rows are addressed to receiving modules (cross-module handoff, consumer "
    "actions, analytical consumption, event use, downstream readiness) or the tables "
    "`cp2g.cp_model_forecast_drivers` and `cp2b.cp_model_catalysts`: write none of them. Under "
    "`## Next module` write only: `The orchestrator selects the next module.` A restriction on "
    "how your results may be used is a limitation: state it in `### Limitations` or `## Gaps`, "
    "in plain words. Every figure in a reader passage must still appear in a table you write or "
    "in `## Calculations`. Nothing excluded here or in a `Register scope` section is required by "
    "the method's `required_register_ids`, `appendix_contract`, lossless profile or completeness "
    "check, or the canon's Analytical appendix rule: do not restore it or block for want of it.\n\n"
)
# Only the modules in REGISTER_SCOPE_MODULES, directly after ROUTING_RULES: what the presence check
# (`register_issues`) asks of every register the scope section does not exclude.
PRESENCE_RULE = (
    "Write every other register the method requires under a heading that starts with its id or a "
    "`<!-- table-id: -->` tag that carries it; one with nothing to report has one row "
    "`Not supplied: <reason>`, never left out; a module that stops at its gate states "
    "`module_status: Blocked` in the front matter and writes the gate register only, even if the "
    "register scope below cuts it.\n\n"
)
# CP-5 only: it audits the other modules' handoffs. The first line is the marker the tests look for;
# `{lines}` is one `- <module>: <registers>` line per upstream module that has a scope section.
UPSTREAM_SCOPE_NOTE = (
    "Register scope of the handoffs you audit, in this transport:\n"
    "CP-OS told each module below not to write the registers listed, so their absence is not a "
    "finding: do not report it as a gap, a missing register, an issue or a must-fix, do not "
    "lower the clearance for it, and do not ask for it to be restored.\n"
    "{lines}\n"
    "The routing rule above holds for every module in the same way: no Master Index, run command "
    "sheet, `## Next module` recommendation, cross-module handoff, consumer actions, analytical "
    "consumption, event use or downstream readiness register and neither of the tables "
    "`cp2g.cp_model_forecast_drivers` and `cp2b.cp_model_catalysts` was asked for, so their "
    "absence is not a finding either.\n\n"
)
# CP-5 hybrid (D653), flag on only. A limitation the audited module declared is never a fault: the
# audit check (`cpos_cp5_audit.audit_issues`) rejects a Critical or Major row quoting one.
DECLARED_LIMITATION_RULE = (
    "A limitation the audited module declared in its `### Limitations` is never graded a fault: "
    "do not grade it Critical or Major, and do not ask for the data it says is missing. Grade a "
    "finding Critical or Major only on text the module wrote outside its declared limitations.\n\n"
)
# The per-module audit text: sent in place of CP-5's own answer format, ahead of CP-5's method.
CP5_AUDIT_TEXT = (
    f"{MARKER}\n\n"
    "This task audits one module's handoff, the only handoff supplied, against the method below "
    "and the sources. This contract replaces the six-heading handoff format and every output rule "
    "in the text below, in the reading rules, the transport rules and the method alike: write no "
    "`##` heading, no front matter and no other section. Where a rule below asks for a row of "
    "`## Calculations`, put the arithmetic in that finding's Finding cell. A rule below that "
    "asks for a gap in the Limitations passage or under `## Gaps` does not apply: what this task "
    "was not given is no finding. Write no row for a check that needs a second handoff, a tool, "
    "a web lookup or a file you do not have, or for a heading the method expects and this handoff "
    "does not use. A claim the supplied sources do not support is still a finding, at the "
    "severity the method gives it; the method's Material is `Major` here. Answer with the one "
    "section `### Audit findings`, a table `| # | Severity | Finding | Quoted text |`. Severity is "
    "`Critical`, `Major` or `Minor`; Critical and Major are faults. Quoted text is the exact "
    "passage of the handoff the finding is about, copied character for character in whole words "
    "and figures, with their signs, units and brackets, and never empty: "
    "write a `|` inside it as `\\|`, and mark a gap inside it with `...`. With no finding write "
    "no row under the header. " + DECLARED_LIMITATION_RULE
)
# CP-5's own text when the flag is on: the audits come first and it reads them.
CP5_HYBRID_BLOCK = (
    "Per-module audits: each module before you was audited on its own (task ids `CP-5Q...`); "
    "every audit is supplied beside the handoffs. Read them and judge across modules; do not "
    "repeat a finding that holds inside one module. The audits are working notes of this run: "
    "do not list them in `## Sources`, and do not name an audit or its task id anywhere in the "
    "handoff; cite the module handoff or the issuer source itself. This overrides the rule to list "
    "each supplied handoff. " + DECLARED_LIMITATION_RULE
)
CP5_LAYER_AUDIT_TEXT = (
    f"{LAYER_AUDIT_MARKER}.\n\n"
    "Audit all supplied handoffs for this layer together against the method below and the "
    "supplied sources. Check each module on its own and check claims across modules within "
    "the layer. Respect each module's register and phase exclusions. Do not flag a register, "
    "phase or heading that was outside that module's scope. Skip checks that require an "
    "unavailable handoff, file, research result, web lookup or tool. Flag claims the supplied "
    "evidence does not support at the severity the method gives them. Use `Major` for Material.\n\n"
    "This audit contract replaces the six-heading handoff format and all other output rules. "
    "Write only `### Audit findings` and the following table, with no preamble or front matter. "
    "Put any supporting arithmetic in the Finding cell.\n\n"
    "| # | Module | Severity | Finding | Quoted text |\n"
    "| --- | --- | --- | --- | --- |\n\n"
    "In Module, write the exact audited module ID from the supplied handoffs. Use `Critical`, "
    "`Major` or `Minor` for Severity. In Quoted text, copy the passage from that named module's "
    "handoff verbatim, in whole words and figures with their signs, units and brackets. "
    "Write `\\|` for a literal pipe and `...` for a gap. Every finding requires quoted text. "
    "With no finding, write no row under the header. " + DECLARED_LIMITATION_RULE
)
CP5_LAYER_HYBRID_BLOCK = (
    "The layer-end audits (`CP-5QL1` through `CP-5QL4`) are working notes supplied beside "
    "the handoffs. Read them and judge across layers. Do not repeat findings already captured "
    "in the layer audits. Do not name audit task IDs in the handoff or list audits in "
    "`## Sources`. Cite the module handoff or issuer source itself. This overrides the rule "
    "to list each supplied handoff. " + DECLARED_LIMITATION_RULE
)
# CP-2A only. Its two methods disagree on who sets the stress sizes; run tdg-forecast-005 followed
# the SKILL, gave no shock, and CP-2G had no stress case to compute. The stress design text is
# the later correction (LEAD adaptation, ruling Q2), and the owner allowed labelled judgment for
# CP-2G's drivers on 2026-11-10 ("Yes, allow judgment").
# The checker (`_designation_issues`) asks for the Designation column only where the instructions
# carry this marker. Source: `docs/rulings/2026-12-06-cp2a-downside-designation.md`; the
# stress design revision `5c6e61b` stays the selected method.
CP2A_DESIGNATION_CONTRACT = "CP-2A downside designation contract v1"
CP2A_SCHEDULED_PART_CONTRACT = "CP-2A scheduled part contract v1"
STRESS_BLOCK = (
    "Stress design: where the method sections below differ on stress magnitudes, "
    "`CP-2A_STRESS_DESIGN_CPOS.md` governs. You choose the base period, the scenarios, the "
    "shock sizes and the watch levels as labelled analyst assumptions (`Analyst Interpretation`, "
    "confidence never High), each anchored to a stated figure (a decline the sources report, a "
    "calculated break point, a disclosed rate exposure): name the anchor and what the assumption "
    "leaves out. A labelled, anchored assumption is not the invented or unsupported stress "
    "magnitude the other sections forbid; an unlabelled or unanchored one still is. State at least "
    "one scenario as a pair, an EBITDA decline and a cash-interest rate increase, each a fraction "
    "from 0 to 1 with at most four decimal places, so a forward model can apply it.\n\n"
    f"{CP2A_DESIGNATION_CONTRACT}. Table T2DS.1 carries a `Designation` column directly after "
    "`Name`. The unstressed control row is `Control`. Exactly one other scenario is `Downside`: "
    "the one this handoff treats as its downside case, the case its bottom line and its "
    "break-point reading rest on, chosen as a labelled analyst judgement. Every other scenario "
    "is `Sensitivity`. The cell holds only that one word; write any analyst-judgement label in "
    "the row's `Category` column. Write the control row's two shocks as `0`.\n\n"
    f"{CP2A_SCHEDULED_PART_CONTRACT}. The last column of T2DS.1, `Scheduled Part g`, is how "
    "much of the cash-interest increase (k) the present debt terms already fix "
    "(a coupon reset, a maturity at a signed rate), as a fraction of the same base interest "
    "with at most four decimal places: 0 when none, never above k. The `Anchor` column gives "
    "the reason for g and the source of the scheduled change.\n\n"
)
# CP-2A only, after STRESS_BLOCK and only when the context pins scenarios (D-ORC-008). The checker
# compares T2DS.1 with the pins only where the instructions carry this marker.
CP2A_SCENARIOS_PIN = "CP-2A pinned scenarios contract v1"


def cp2a_pinned_block(context: RunContext) -> str:
    """The analyst's pinned scenarios as CP-2A is told them; empty when none are pinned."""
    piece = context.assumptions.cp2a
    form = pins.form_from_context("CP-2A", context)
    if piece is None or form is None:
        return ""
    rows = cast("list[dict[str, str]]", form["scenarios"])
    listed = "".join(
        f"- scenario {number}: EBITDA decline `{row['ebitda_decline']}` "
        f"({typed.ebitda_decline_pct}%), cash-interest rate increase "
        f"`{row['interest_increase']}` ({typed.interest_increase_pct}%)\n"
        for number, (row, typed) in enumerate(zip(rows, piece.scenarios, strict=True), 1)
    )
    return (
        f"{CP2A_SCENARIOS_PIN}. The analyst pinned the stress scenarios in the run settings "
        "(assumptions.cp2a). This governs over any text above or in the method sections that "
        "leaves the scenarios or shock sizes to you; the base period and the watch levels stay "
        "yours. Run exactly these scenarios, in this order, and no other besides the unstressed "
        f"control:\n{listed}"
        "They are the analyst's user-supplied assumptions: label them so, not as your own "
        "judgement or issuer evidence. Write table T2DS.1 once, under the heading "
        "`T2DS.1 Scenarios` with `<!-- table-id: T2DS.1 -->`, and exactly these columns, in this "
        "order: "
        "`Scenario ID | Name | Designation | EBITDA decline s | Cash-interest increase k | "
        "Anchor | What the assumption leaves out | Category | Confidence | Scheduled Part g`. "
        "Write one row per "
        "pinned scenario in the order above (the control row, both shocks 0, may come first), "
        "each shock cell holding the fraction as listed. The analyst pinned the shocks, not g "
        "or the designation: you state g, as the scheduled part paragraph above says, and you "
        "designate exactly one pinned scenario `Downside`, as the designation "
        "paragraph above says. A handoff whose T2DS.1 shocks differ from these is "
        "rejected.\n\n"
    )


# CP-0 only. The skill's preparation phase assumes a runtime that lists and hashes the sources
# itself; here the launcher did, before the call. The two rules after it are the later Deploy V
# corrections in the caos-databricks copy of the skill (D31 V4, G1-18); the skill sent is older.
CP0_BLOCK = (
    "Source readiness here: the launcher has already listed, hashed and pinned the sources "
    "before this call, so the preparation the method describes is done. Do not write the "
    "registers P1, P2, P4, P6, P7 and P8. Do not write T7 or T8: CP-OS orders the modules. Write "
    "P3 and the readiness tables T1 input gate, T2 source register, T4 content-to-module map "
    "and T6 evidence trace. State any missing document under `## Gaps`. A result is "
    "CONDITIONAL only for a source the "
    "effective-source set does not carry. An upstream analytical handoff that has not been "
    "produced yet is never a readiness ground and never a `CONDITIONAL` condition: modules are "
    "put in order by navigation, not by readiness. The package, parse and hash checks were done "
    "by the launcher: record no result for them. When no "
    "objective is stated, the objective is the selected pathway's use case; record it in T1 and "
    "assess readiness against it. Single cutoff disclosure: `CP-0` (`Intake & scope`) owns the "
    "single run-level retrospective / as-of-date cutoff note for this run; state the as-of-date "
    "source cutoff once here so later modules do not repeat it unless a specific filing gap "
    "changes their own conclusion.\n\n"
)
# CP-DR and CP-1C, when the context's peer source is CP-DR and both run (cpdr.md, "The peer pack").
# Owner, 2026-11-10: "Cp-1c is supposed to get that information from cp-dr by default".
PEER_PACK_BLOCK = (
    "Peer pack: the context sets `valuation.peer_source` to `cp_dr_public` and CP-1C is in this "
    "run, so this run requests the peer pack with CP-1C as its consumer. Inside `## Findings` "
    "write TDR.4 (candidate peers), TDR.5 (alignment observations: period, definition, currency, "
    "segment) and TDR.6 (located figures, one row per peer and operand: `revenue`, `ebitda`, "
    "`debt`, `interest`, `ffo`, `cash`, `market_cap`, `enterprise_value`, `ev_ebitda`, each with "
    "unit, currency, period end, source locator and a verbatim quote), as your method's PEER PACK "
    "section describes them. When precedent or completed peer M&A transactions are located, write "
    "TDR.7 (`txn_id`, `target`, `acquirer`, `date`, `deal_ev`, `multiple_metric`, "
    "`multiple_value`, `basis_note`, `source_type`, `trust_tier`, `evidence_id`, `locator`, "
    "`quote`) with `deal_ev`/`multiple_value` verbatim inside `quote` (or `Not supplied: "
    "<reason>`, never `0`) and `trust_tier` set to `tier1_primary` or `tier2_open` matching the "
    "cited page. Use every source this run holds "
    "that is not the issuer's own document, and any research or web tool this environment gives "
    "you. Name no peer and type no figure from memory. Where no peer evidence can be reached, "
    "still write the three tables, each holding one row whose `peer_id` is `none` (row header "
    "`none.none`) and whose text cells say what was searched and that nothing was found; that row "
    "cites its TDR.2 gap row.\n\n"
)
CPDR_PRIVATE_PEERS_BLOCK = (
    "Private issuer peer discovery: because this is a private issuer with no public market cap, "
    "include completed-peer / precedent M&A multiple discovery alongside public peer discovery "
    "(in `write_research_plan` when two-pass research is offered, and in your peer search), and "
    "record precedent M&A multiples in TDR.7 (with `trust_tier` `tier2_open` for press/news "
    "sources and `Not supplied: <reason>` when absent, never `0`) alongside public peers in "
    "TDR.4–TDR.6.\n\n"
)
PEER_READER_BLOCK = (
    "Peer source: the context sets `valuation.peer_source` to `cp_dr_public`, so take the peer set "
    "and its figures from the CP-DR handoff's TDR.4, TDR.5, TDR.6 and (when present) TDR.7 "
    "precedent M&A deals before any other discovery. "
    "You own inclusion, comparability, normalisation and every statistic. Block the benchmark for "
    "want of peers only when those tables hold no usable peer, and say so.\n\n"
)
CPDR_TWO_PASS_BLOCK = (
    "Two-pass Deep Research (Copilot host search). "
    "Pass 1: before any search, call `write_research_plan` once with `issuer_scope`, "
    "`bear_case_hypothesis`, 4 to 6 targeted credit questions (one or more `is_bear_case=true`), "
    "and `peer_targets` if peers are requested. "
    "Pass 2: use `web_search`, `sec_efts_search`, and `signal_search`, including a "
    "bear-case/disconfirming query. Fetch cited URLs with `fetch_page` and read via "
    "`read_pages`/`search_source`. Public names and terms only, "
    "never private figures or file names. "
    "Cite question IDs without brackets in `## Findings` or `## Gaps`, and read `web-*` IDs in "
    "`Basis:` or register tables, never prose. On `ERROR: signal_archive_unavailable:`, continue "
    "with web/SEC and state it in handoff limitations.\n\n"
)
# Goes into CP-2G's instructions before METHOD_MARK, never into the method block.
UNIT_RULE = (
    "State `currency` and `scale` in every block, as the statements print them (`1000` for "
    "thousands, `1` for millions), and state every amount in the block in that one unit "
    "exactly as printed; an amount printed in the other unit is stated as missing, with the "
    "reason, not converted. "
)
# What `cpos_forecast.parse` accepts: every driver three figures, or every driver
# `[null, null, null]` (the method declines). CP-2G and CP-1 are both told the second rule; only
# CP-1 is told the first (CP-2G's method says to use null, not zero, for an unsupported amount).
DRIVER_NULL_RULE = (
    "Never write null for one driver or year: if a driver has no anchor, every driver's "
    "`values` is `[null, null, null]`."
)
FORECAST_RATIO_BOUNDS = (
    "`revenue_growth` and `tax_wc_pct_revenue` range from -1 to 1. For `tax_wc_pct_revenue`, "
    "positive means net cash outflow and negative means net cash inflow, e.g. a working capital "
    "release. "
    "`ebitda_margin`, `capex_pct_revenue` and `interest_rate` range from 0 to 1. "
)
ZERO_YEAR_RULE = (
    'A `dividends`/`debt_repayment` year with no declared or scheduled payment is `"0"` and '
    "`limitation` says so; repeat no one-off payment."
)
# Source: docs/rulings/2026-12-06-cp2a-downside-designation.md D3 (owner, 2026-12-06).
CP2G_DOWNSIDE_COPY_CONTRACT = "CP-2G downside copy contract v1"
DOWNSIDE_COPY_RULE = (
    f"\n\n{CP2G_DOWNSIDE_COPY_CONTRACT}. Copy `ebitda_decline` from the row of "
    "CP-2A's table T2DS.1 whose `Designation` is `Downside`. Where T2DS.1 has no "
    "`Designation` column (an older handoff), has not exactly one `Downside`, or its `Downside` "
    "row has shocks that do not read or are not stressed, copy any scenario row, as above. "
    "`downside_shock` stays null when no shock was supplied or no row can be copied."
)
FORECAST_ROWS_RULE = (
    f"\n\n{CP2G_FORECAST_ROWS_CONTRACT}. Every Base and Downside row of T2H.4, T2H.5 and T2H.6 "
    "(FCF, interest, closing debt and cash, leverage, coverage) must match the forecast your block "
    "defines to one unit in the last place you state."
)
FACILITY_TREATMENT_RULE = (
    f"\n\n{CP2G_FACILITY_TREATMENT_CONTRACT}. Every `facilities` row states `treatment` "
    "at `maturity`: `repaid` (that year, full year's interest), `refinanced` "
    "(carried) or `expires` (`balance` 0). `undrawn` is the amount CP-1 gives as "
    "available for that facility, after letters of credit and other limits, in the block's "
    "unit; null if CP-1 gives none or `base.undrawn` does not count it. A `repaid` or "
    "`expires` row's leaves liquidity at that year-end; those rows' sum to at most "
    "`base.undrawn`. "
    "Omit such a row maturing before the forecast; if `base.debt` or `base.undrawn` still "
    "counts it, state that operand missing."
)
# The first paragraph of TAX_WC_RULE: CP-2G is sent it with the separate driver contract (D1620).
TAX_WC_SEPARATION_RULE = (
    "Report Cash tax and Working capital on separate forecast rows for each case and period. "
    "Use the same currency, scale and outflow sign convention for both. For legacy three-year "
    "runs, reconcile `tax_wc = cash_tax + working_capital` exactly before rounding. Retain a "
    "reported combined amount and do not infer either component from it alone. Mark unsupported "
    "amounts missing, with a reason, and use zero only when supported. Give the fiscal-year-end "
    "month when known and preserve actual period dates for non-calendar fiscal years.\n\n"
)

TAX_WC_RULE = (
    f"\n\n{CP2G_TAX_WC_CONTRACT}. "
    + TAX_WC_SEPARATION_RULE
    + "`base_drivers` also takes `cash_tax_pct_revenue` and `working_capital_pct_revenue`, each "
    "in the same form, range and sign as `tax_wc_pct_revenue`: positive is an outflow. Give both "
    "when CP-1 prints cash taxes and the working-capital movement separately for the base twelve "
    "months, in any of its tables, and anchor each to its own figure. In every year the two add "
    "up exactly to `tax_wc_pct_revenue`: round the two first, then write their sum. For these "
    "three drivers this rounding order governs. Never give "
    "only one. When the base gives both, a case that changes any of the three states all three, "
    "as the exception to stating only what differs; when it gives neither, a case may change "
    "`tax_wc_pct_revenue` alone. With both given, `tax` and `working_capital` in `forecast_lines` "
    "each state that driver times the year's revenue, an outflow positive, rounded only past "
    "twelve decimal places; where revenue is missing, state both as null with that reason. If "
    "CP-1 does not support the split, omit both everywhere and start one `scope_limits` line "
    "with `Cash tax and working capital not separated: ` and the reason; that is refused when "
    "`base.taxes` and `base.wc` both have amounts. When declining to forecast, omit both."
)
FORECAST_LINES_RULE = (
    f"\n\n{cpos_forecast.FORECAST_LINES_PIN}. Put `forecast_lines` in the inputs block. "
    "This is a list with exactly one entry per fiscal year of each case used: `REFERENCE` "
    "for base, `UPSIDE` when upside_drivers is present, `DOWNSIDE_DRIVERS` when "
    "downside_drivers is present and `DOWNSIDE` when downside_shock is present. Each entry "
    "has `case`, integer `year`, `lines` and `business_units`. The `lines` object contains "
    f"all of: {', '.join(cpos_forecast.FORECAST_METRICS)}. Each line is "
    '`{"amount": "<signed decimal>", "basis": "<basis>"}` or '
    '`{"amount": null, "reason": "<why it is unavailable>"}`. Copy each figure in the '
    "block's stated currency and scale without rounding or shifting a decimal point. State "
    "the written basis and the sign convention when needed. Add `cost_label` with the exact "
    "issuer cost label when using it in place of cost of sales. `business_units` maps each "
    "unit's exact name to its revenue in the same amount/basis/reason shape. If that object "
    "is empty, add `business_units_reason`. State free cash flow only when the method supports "
    "it on a stated basis. A combined tax and working-capital driver supplies neither line "
    "on its own. Omit `forecast_lines` when declining to forecast.\n\n"
)
FORECAST_BLOCK = (
    f"Forecast inputs: write `{cpos_forecast.HEADING}` inside `## Findings`, holding exactly "
    "one fenced json block and no other fence. Put stated forecast figures in `forecast_lines` "
    "with their basis. "
    "`currency` is the three-letter code of the currency CP-1's statement tables are printed in "
    "(`USD`, `GBP`, `EUR`), and `scale` is `1` for millions and `1000` for thousands. "
    "Python publishes its calculations in millions. "
    + UNIT_RULE
    + '`base` holds exactly these ten operands, each `{"amount": "<decimal>", '
    '"reason": null, "row": "<label>", "period": "<header>"}` or '
    '`{"amount": null, "reason": "<why CP-1 does not state it>"}`: '
    f"{', '.join(cp2g.OPERAND_METRIC)}. "
    "`row` is the exact first-cell text of the row of one of the CP-1 handoff's tables that you "
    "read the amount from, and `period` the exact header text of that table's column (for "
    'example `"row": "Net sales", "period": "FY2024"`). Name the cell of every operand that has '
    "an amount by `row` and `period` and nothing else. Take a balance from a row under a "
    "period column (`FY2024`, `H1 2025`), never from a column headed `LTM …` and never from a "
    "table with one row per period (CP-1's `Chart data:` tables and `Net debt data`); where "
    "CP-1 prints the balance only there, state the operand as missing with that reason. "
    "`interest` is interest paid in cash in the base period; where CP-1 prints only interest "
    "expense you may name that cell and must say in `scope_limits` that interest is interest "
    "expense, not cash paid. "
    'Copy the amount as that cell prints it (with `"scale": 1000` a cell printing '
    '2,620,995 is `"2620995"`; at most nine digits and one decimal place); for interest, taxes '
    "and capex "
    "write the positive magnitude whatever sign the cell shows; for working capital write the "
    "cell's value with its sign reversed (a cell printing (45), an investment, is 45; a cell "
    "printing 45 or +45, a release, is -45). A figure in CP-1's prose, a basis line or its "
    "sources is not a cell. State an amount as missing with a reason if CP-1 prints it only in "
    "the other unit or in no table cell. If several columns fit, name a column headed by a "
    "reporting period. Name every flow (revenue, EBITDA, interest, taxes, "
    "working capital, capex) under one twelve-month column (`FY2024` or an LTM column; a "
    "quarter or year-to-date column is refused for a flow, so state the flow missing if no "
    "twelve-month column prints it), and make the first forecast year the year after that "
    "column's. A fiscal year the Period table dates outside twelve months is refused as a flow "
    "base; name an LTM column instead. A balance (debt, cash, undrawn) may be named under a "
    "quarter-end column "
    "(`Q3 2025`, `H1 2025` or `9M 2025`); a flow stays under the fiscal-year column. "  # G-28
    "The Forecast page shows history only for a line "
    "named under a period header. `base_drivers` holds revenue_growth, ebitda_margin, "
    "capex_pct_revenue, tax_wc_pct_revenue, interest_rate, dividends and debt_repayment. Each "
    "has `category`, `rationale`, `limitation` and `values`: three decimal strings, "
    'one per forecast year (for example ["0.05", "0.04", "0.03"]), each rounded to at most four '
    'decimal places (a ratio of 0.48022670 is written "0.4802"); the `dividends` and '
    '`debt_repayment` values are amounts in the block\'s unit (with `"scale": 1000`, 20 '
    'million is `"20000"`, at most one decimal place) and every other driver is a ratio and is '
    f"never scaled. {FORECAST_RATIO_BOUNDS}`category` is exactly one of "
    f"{', '.join(f'`{c}`' for c in get_args(Category))}. When the method gives no forecast "
    "(for example a blocked dependency), still write the block, with every driver's `values` as "
    "`[null, null, null]`. `downside_shock` is "
    '`{"ebitda_decline": "<0 to 1>", "rate_increase": "<0 to 1, at most six decimals>", '
    '"rate_increase_base": "<amount>"}`, or null when no shock was supplied. '
    "`ebitda_decline` is copied from CP-2A's Downside row. `rate_increase_base` is your first "
    "forecast year's cash interest before the shock, in the block's unit. `rate_increase` is a "
    "proportional cash-interest increase, never a yield change. It is (1 + k) / (1 + g) - 1 to "
    "six decimals, applied to your own first-year cash interest, where k and g are the "
    "cash-interest increase and the `Scheduled Part g` of CP-2A's Downside row; where g is not "
    "stated or not readable, `rate_increase` is k. Where the row is read and k is above 0, "
    "the first line of "
    f'`scope_limits` is, word for word, "{FIRST_LINE_SOME}" where g is below k, '
    f'"{FIRST_LINE_NONE}" where g equals k, and "{FIRST_LINE_UNSTATED}" where g is not stated '
    "or not readable; when k is 0, write no such line. Instead of the others, "
    f'"{FIRST_LINE_TOO_LOW}" where g is above 0 and `rate_increase_base` is below '
    "`base.interest` x (1 + g) by more than 0.0001 x `base.interest`. "
    f'"{FIRST_LINE_UNCHECKED}" where CP-2A\'s Downside row cannot be read, whatever '
    "`rate_increase` is. The shock is applied to your "
    "downside drivers, or to the base drivers when you set none. A driver you hold flat or at "
    "another level in the downside (such as cash interest) you state in `downside_drivers`, "
    "at its level before the shock; so is `ebitda_margin`, because the shock lowers EBITDA by "
    "`ebitda_decline` and a margin already lowered would lower it twice. "
    "When `rate_increase_base` is not calculable, or the shock "
    "does not fit your downside, set `downside_shock` to null and state the downside in "
    "`downside_drivers`. The reader "
    "is shown the forecast this block defines, not your tables: every downside figure in a "
    "table or in prose must follow from it. "
    "`upside_drivers` and `downside_drivers` are your own upside and downside cases: each holds "
    "only the drivers that differ from base, in the same driver form (every other driver is "
    "inherited from base), or null when you set no such case. "
    "`facilities`: null unless CP-1 prints balances and rate terms. Rows: "
    '`{"name", "balance", "fixed_rate_pct", "spread_pct", "floor_pct", "reference_rate", '
    '"annual_amortisation", "maturity", "treatment", "undrawn"}`. `balance` is in the block\'s '
    'unit. Copy rates with a % sign exactly as CP-1 prints them, omitting % (9.500% is "9.500"). '
    'Write spreads or floors stated in bps as percents (325 bps is "3.25"). A fixed rate uses '
    "`fixed_rate_pct` and null for the other rate fields. A floating rate uses "
    "`spread_pct`, `floor_pct` or null, and `reference_rate`, three annual assumed rates "
    "as decimal fractions "
    '(4% is "0.04"); that rate (or the floor, when higher) plus the spread must be between 0% '
    "and 30%. Three-year repayments cannot exceed base debt. "
    "`annual_amortisation` is in the block's unit, a year, or null when CP-1 states none; "
    "`maturity` is YYYY-MM-DD. A row's `balance` is its drawn principal. Leave out a facility "
    "with no CP-1 maturity, or whose balance CP-1 prints only in the other unit. Copy each "
    "`name` exactly as T4.18's `Instrument` prints it. Leave out a facility whose T4.18 "
    "`Currency` is not the block's `currency`: its debt stays in base debt at your "
    "`interest_rate` driver. At most 40 rows; names unique ignoring case; balances total at most "
    "1.25 times base debt; `fixed_rate_pct` at most 30, `spread_pct` 20, `floor_pct` 10; "
    "`reference_rate` at most four decimals. Python computes these facilities' interest and "
    "repayment. Debt outside the rows bears your `interest_rate` driver and is not repaid. "
    "When `facilities` is stated, Python ignores `debt_repayment`, so do not vary it. "
    "`years` is three consecutive fiscal years, each "
    '`{"year": <int>, "start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}`. '
    "`scope_limits` is a list of text limits. Set `schema_version` to "
    f"`{cpos_forecast.SCHEMA_VERSION_V2}`. Write each key once per JSON object.\n\n"
    # Live run tdg-forecast-001 (2026-11-10): with no command qualifier the method's entry protocol
    # found no forecast horizon and blocked, and it named the helper scripts as a second gate.
    "Entry values: this run's command is `Run CP-2G [forecast horizon: the three fiscal years "
    "after the base period] [base period: the current period the context names] "
    "[cases: base/upside/downside]`. CP-OS has locked these: do not ask for them or block "
    "the forecast on them. The horizon is the block's `years`. The method's helper scripts "
    "(`prepare_invocation.py`, `validate_handoff.py`, the scoring script) cannot be run in this "
    "transport: do each check yourself, with `calculate`, and do not mention the scripts in the "
    "handoff. That, and the lack of an acceptance receipt for a handoff "
    "CP-OS supplied, is not a reason to block.\n\n"
    # Owner, 2026-11-10 ("Yes, allow judgment"): run tdg-forecast-002 gave no driver at all
    # because the filings carry no numeric three-year guidance.
    "Drivers: give a value for every driver in every forecast year. Where the sources state a "
    "number, use it under its category. Where they do not, give your own judgment as "
    "`Analyst Interpretation`, anchored to a stated figure (the midpoint of a guidance range, "
    "CP-1's latest-year ratio carried forward, a scheduled maturity or a declared payment): name "
    "the anchor in `rationale` and what the judgment leaves out in `limitation`. A judgment is "
    "an input to a mechanical forecast, not a finding. "
    + DRIVER_NULL_RULE
    + FORECAST_LINES_RULE
    + DOWNSIDE_COPY_RULE
    + FACILITY_TREATMENT_RULE
    + TAX_WC_RULE
    + FORECAST_ROWS_RULE
)
# Goes into CP-1's instructions whenever a forecast is wanted, with or without CP-2G: the period
# table lets Python date-check the last twelve months. CP-1 states no new figure in it.
PERIOD_TABLE_BLOCK = (
    "Period table: inside `## Findings`, print one table whose header is exactly "
    "`| Period | Start | End |`, with one row for every period column header you use in your "
    "financial tables. `Period` is that header's text exactly as you print it (for example "
    "`9M 2025` or `FY2024`); `Start` and `End` are the period's first and last day as "
    "YYYY-MM-DD. Head period columns as `FY2024`, `Q3 2025`, `H1 2025` or `9M 2025`, the year "
    "being the fiscal year the period belongs to. Print each statement line once, in one table "
    "that has a column for every period you state for it; a line split across two tables "
    "cannot be combined. Where a table states its unit, write it as the three-letter currency "
    "code and `millions` or `thousands` (`USD millions` or `GBP millions`), the same in every "
    "statement table; "
    "the `Chart data:` tables and `Net debt data` keep the unit their own rule gives. "
    "Python uses this table to check that the last twelve months are twelve months; add no "
    "figure to it. Print every balance the forecast needs (total debt, cash, undrawn committed "
    "facilities) as a row of a table whose columns are those period headers, each a plain "
    "number at that period's end: the `H1 2025` column holds the 30 June 2025 balance. Put the "
    "date in the row label or the Source, not in the cell. A column headed `LTM …` holds flows "
    "only, never a balance.\n\n"
)


# Goes into CP-1's instructions when PERIOD_TABLE_BLOCK is not sent: the check needs the table.
PERIOD_REQUIRED_BLOCK = (
    "Period table: inside `## Findings`, print one table headed "
    f"`| {' | '.join(cp1_check.PERIOD_HEADER)} |`, a row for each period column "
    "header of your statement tables (`Period` as printed, for example `FY2024`; `Start` and "
    "`End` as YYYY-MM-DD); add no figure.\n\n"
)


def _fixed_rows(spec: StatementSpec) -> str:
    optional = f"; optional {', '.join(f'`{r}`' for r in spec.optional)}" if spec.optional else ""
    return f"`### {spec.heading}`: {', '.join(f'`{r}`' for r in spec.fixed)}{optional}"


# Goes into CP-1's instructions on every run: what the acceptance check reads, rendered from the
# constants the check itself uses, so the words cannot drift from it.
CP1_CHECK_BLOCK = (
    "Checked tables: CP-OS recomputes your figures at acceptance and sends back any that fail, so "
    "print these inside `## Findings` (only there, outside code fences), each heading exact and "
    "written once in the whole handoff, followed by blank lines, then its table (header and "
    "separator rows first), then a blank line. Nowhere write an HTML comment, another heading or "
    "bold line with a checked heading's words, or a line break other than a newline. Each "
    "statement table is headed `| Line item | <one column per period> | Unit | Basis | Source |`; "
    "a period header is "
    f"exactly one of {', '.join(f'`{f}`' for f in cp1_check.PERIOD_FORMS)}; the Unit of a fixed "
    f"row is a currency code and `millions` or `thousands` ({cp1_check.UNIT_EXAMPLE}). In "
    f"`{STATEMENTS[0].heading}` and `{STATEMENTS[1].heading}`, each "
    f"{', '.join(f'`{f}`' for f in cp1_check.INTERIM_FORMS[:-1])} or "
    f"`{cp1_check.INTERIM_FORMS[-1]}` column ending the latest period needs the same period one "
    "year earlier as a column (`Not supplied: <reason>` in cells the source does not print) or "
    "named, as `Q3 2025`, under `## Gaps`, else it is sent back. Keep the "
    "issuer's own lines and labels and add these rows beside them, labels exact, one row each: "
    + "; ".join(_fixed_rows(spec) for spec in STATEMENTS)
    + f". A cell is {cp1_check.PLAIN}; a missing figure is never zero, and no words go beside a "
    "number. `Total Debt` is the balance-sheet carrying value, current plus long-term, net of "
    "issuance costs and discounts. `Net Cash Change`, the three activity totals and `FX Effect "
    "on Cash` are signed (an outflow is negative); `Cash Interest Paid` is the positive amount "
    "paid.\n"
    f"`### {cp1_check.REGISTER_HEADING}`, headed `| {' | '.join(cp1_check.REGISTER_COLUMNS)} |`, "
    "one row for each of these Metric Names and each period in the leverage and interest-cover "
    "tables: "
    + ", ".join(f"`{m.name}`" for m in cp1_check.METRICS[:3])
    + "; and, only when the issuer states an adjusted EBITDA, "
    + ", ".join(f"`{m.name}`" for m in cp1_check.METRICS[3:])
    + ". Where `EBITDA (Reported)` is `Not supplied:` in every period and `EBITDA (Adjusted)` is "
    "stated, head the leverage and interest-cover columns with the adjusted names instead; never "
    "mix the two. `Period` is the Period cell of the "
    "`Net debt data` row the ratio belongs to (`FY2024 / 2024-09-30` or the date alone, which "
    "must be the `End` of a Period-table row), "
    "`Unit` is that row's Reporting unit, `Currency` the code. Numerator and Denominator Value "
    "are the plain figures of the statement tables and `Net debt data`; Calculated Value is "
    "numerator over denominator printed to exactly two decimal places, worked with "
    "`calculate`; a zero or negative denominator is "
    "`Not calculable: <reason>`.\n"
    f"`### {cp1_check.RECON_HEADING}` is specified by its selector below.\n"
    f"The {cp1_check.PERIOD_TABLE} (a row for every statement column, asked for separately) is "
    "the sixth table: a row is a fiscal-year row when its date is the "
    "`End` of that column's row there, whatever form its Period cell takes (an `FY2024 / date` "
    "cell must name a row and its `End`). The money unit is `US$m` when your statements are in "
    "USD, else their currency code and `m` (`GBPm`), in millions even where a statement prints "
    "thousands; the net debt, reconciliation and money chart tables and the register's fixed "
    "rows use it (the leverage and interest-cover tables stay `x`), and `Currency` is the "
    "statements' code. A figure in another currency is `Not "
    "supplied: reported in <unit>` unless converted at a rate the sources state, as step 3 "
    "allows.\n"
    "Refused, naming the row, both figures and the difference: a table or fixed row missing; a "
    "Unit, period header or Period not as above; a cell that is not a plain number or stated gap; "
    "a Calculated Value more than half a unit of its second decimal from numerator over "
    "denominator, or stated beside a gap operand; a figure stated on one side of a tie and a gap "
    "or nothing on the other: chart figure and Calculated Value, numerator and `Net debt data` "
    "Gross debt (or Net debt), and, for fiscal-year rows only (an interim EBITDA is a "
    "last-twelve-months figure, so interim rows have no statement tie), EBITDA and cash interest "
    "against their statement lines, and Gross debt and Cash against `Total Debt` and `Cash & "
    "Equivalents`, each in that fiscal year's statement column; assets that differ from "
    "liabilities plus any temporary equity plus equity, the cash flows plus any FX effect from "
    "the net change, or opening cash plus the change from closing cash (when the filing itself "
    "prints such a difference, write `Not supplied: <reason>` on the total it cannot support and "
    "add a line under `## Gaps`); a ladder that does not add to the principal, a `Debt maturing` "
    "gap beside a stated principal, principal plus reconciling items that is not the carrying "
    "value, or a carrying value that is not Gross debt. Correct whichever figure is wrong. If "
    "you are blocked, still print every table: each fixed row (one period column) with `Not "
    "supplied: <reason>` in each figure cell, the register with one row whose Metric Name is "
    "`Not assessable` and `Not supplied: <reason>` in every other cell, and the reconciliation "
    "row with `Not supplied: <reason>` in each figure, and the Period table with `Not supplied: "
    "<reason>` as Start and End (only while no table states a figure).\n\n"
)
# Goes into CP-1's instructions when the forecast is published without CP-2G (owner, 2026-11-11:
# "allow forecast to function with just relevant layer 1 modules"). Same JSON shape as
# FORECAST_BLOCK, so cpos_forecast has one code path; the model still computes nothing.
LAYER1_FORECAST_CHECK_PIN = "Layer-1 forecast inputs acceptance check v1"
LAYER1_FORECAST_BLOCK = (
    f"{LAYER1_FORECAST_CHECK_PIN}. "
    f"Forecast inputs: write `{cpos_forecast.HEADING}` inside `## Findings` after your tables. "
    "Use one fenced json block with inputs only and no other fence. `currency` is the "
    "three-letter code of the currency your statement tables are printed in (`USD`, `GBP`, "
    "`EUR`), and `scale` is `1` when they print millions of it and `1000` when they print "
    "thousands. Python divides by `scale` so every published figure is millions of that currency. "
    + UNIT_RULE
    + '`base` holds exactly these ten operands, each `{"amount": "<decimal>", "reason": null, '
    '"row": "<label>", "period": "<header>"}` or '
    '`{"amount": null, "reason": "<why you do not state it>"}`: '
    f"{', '.join(cp2g.OPERAND_METRIC)}. `row` is the exact first-cell text of the row of one of "
    "your own tables that you read the amount from, and `period` the exact header text of that "
    'table\'s column (for example `"row": "Net sales", "period": "FY2024"`). '
    "Name the cell of every operand that has an amount by `row` and `period` and nothing else. "
    "Take a balance from a row under a period column (`FY2024`, `H1 2025`), never from a column "
    "headed `LTM …` and never from a table with one row per period (your `Chart data:` tables "
    "and `Net debt data`); where you print the balance only there, state the operand as "
    "missing with that reason. "
    "`interest` is interest paid in cash in the base period; where CP-1 prints only interest "
    "expense you may name that cell and must say in `scope_limits` that interest is interest "
    "expense, not cash paid. "
    'Copy the amount as that cell prints it (with `"scale": 1000` a cell printing 2,620,995 is '
    '`"2620995"`; at most nine digits and one decimal place); for interest, taxes and capex '
    "write the positive magnitude whatever sign the cell shows; for working capital write the "
    "cell's value with its sign reversed ((45) is 45, 45 or +45 is -45). Use existing table cells. "
    "An amount printed only in the other unit is missing with a reason. If several columns fit, "
    "name a column headed by a reporting period. Name every flow (revenue, EBITDA, interest, "
    "taxes, working capital, capex) under one twelve-month column (`FY2024` or an LTM column; "
    "a quarter or year-to-date column is refused for a flow, so state the flow missing if no "
    "twelve-month column prints it), and make the first forecast year the year after that "
    "column's. A fiscal year the Period table dates outside twelve months is refused as a flow "
    "base; name an LTM column instead. A balance (debt, cash, undrawn) may be named under a "
    "quarter-end column "
    "(`Q3 2025`, `H1 2025` or `9M 2025`). The Forecast page shows history only for a line "
    "named under a period header. "
    "`base_drivers` is a run-rate base case "
    "(revenue_growth, ebitda_margin, capex_pct_revenue, tax_wc_pct_revenue, interest_rate, "
    "dividends, debt_repayment; each with `values` for the three forecast years, `category`, "
    "`rationale` and `limitation`). In `rationale`, anchor each driver to your latest year's "
    "ratio, a scheduled maturity or a declared payment. Add no other judgement. Each driver's "
    "`values` are three decimal strings, one per year, with at most four decimal places. "
    "`dividends` and `debt_repayment` are amounts in the block's unit (at most one decimal "
    "place) and every other driver is a ratio and is never scaled. "
    + FORECAST_RATIO_BOUNDS
    + "`category` is exactly one of "
    f"{', '.join(f'`{c}`' for c in get_args(Category))}. "
    + ZERO_YEAR_RULE
    + " "
    + DRIVER_NULL_RULE
    + " "
    "If declining, explain why in `scope_limits`. Set `downside_shock`, `upside_drivers` and "
    "`downside_drivers` to null. `years` is "
    'three consecutive fiscal years after the base period, each `{"year": <int>, "start": '
    '"YYYY-MM-DD", "end": "YYYY-MM-DD"}`. `scope_limits` is a list of text limits. Set '
    f"`schema_version` to `{cpos_forecast.SCHEMA_VERSION}`. Write each JSON key once.\n\n"
)


# Goes into CP-8's instructions: which earlier run it compares with and where the pack is.
CP8_BLOCK = (
    "This run compares with an earlier run of the same issuer and pathway: {prior}. The "
    "comparison pack is source `changes.json` and the earlier run's delivered handoffs are the "
    "sources `prior/<module>.md`; the current run's handoffs are supplied as usual. Write the "
    "registers exactly as the method says. CP-OS checks every issuer row that holds a figure "
    "against the pack measure it names, every difference you print against the pack's, every "
    "module and every limitation ref of the pack for exactly one row, and the fixed Status and "
    "Cause lists, and sends the handoff back if one fails. A difference stated without a "
    "direction word keeps the pack's sign: a negative one a leading minus (a sentence "
    "writes `-$30mm` or `-€30mm`, `-0.60x`; a register cell keeps the pack's form, "
    "`-30 US$m`), a positive one none; after a direction word (rose, fell, "
    "increased, declined) it carries no sign. This module never rounds and never uses `bn`: in a "
    "sentence write the pack's figure as `$6,261mm` or `€6,261mm`; a register cell copies the "
    "pack's value and unit as the method says. The earlier run's "
    "handoffs and the pack are evidence for this module alone.\n"
    "For this module the Basis item forms above are replaced by these three: `<plain module "
    "name> (<code>)` for a handoff of this run, `<plain module name> (<code>), earlier run` for "
    "a handoff of the earlier run, and `Run comparison` for the comparison pack, with no page "
    "for a handoff. The files `changes.json` and `prior/<module>.md` are listed in `## "
    "Sources` and are never named in a Basis line.\n\n"
)
CP8_TRAJECTORY_BLOCK = (
    "For the longitudinal pack, add `### Cross-run trajectory & summary` under `## Findings`, "
    "not inside Key findings. "
    "Cover every row of run_history, including this run, in the supplied order. Write one "
    "paragraph per run on the credit view and implications within that pathway; these "
    "paragraphs carry no `Lead:` line. Follow each "
    "paragraph with exactly `Basis: Cross-run trajectory (<as_of>, <pathway>)` using the "
    "pack's date and pathway. For a repeated pair, append `, entry <n> of <total>` in order. "
    "Quantify a series observation in its own sentence as `<observed label>: <value cell>` using "
    "the exact value, unit and period notation as the issuer register, including Not stated. "
    "A series direction may be stated as `<observed label> rose`, `fell` or `was unchanged` only "
    "across adjacent comparable observations in advancing periods. Use `Confidence: <confidence>` "
    "or `Scorecard average: <exact scorecard_avg>` for those assessments. "
    "Outside dated paragraphs, a sentence or register prose cell that opens `<name> is <figure>` "
    "(also `:`, `was`, `stood at`, `rose by`, `fell by`) must give the pack's value, unit and "
    "period or its difference; `[Current ]<name> rose`, `fell` or `was unchanged` must match a "
    "printable pack difference. Cite a historical figure only under that run's one dated Basis. "
    "For a numerical statement from the bottom line, copy its sentence exactly. Do not derive "
    "a new historical difference. State differences of pathway scope in the analysis register "
    "as Unresolved when a module ran in only one of two different pathways. "
    "The immediate-delta registers still compare only the last prior with the current run.\n\n"
)

BRIDGE_RULES = (
    " Each row is one step: the first row is the opening amount and the last row is the closing "
    "amount; the rows between are the signed changes the method states (a negative number for an "
    "outflow), in the order the method states them. The opening plus those changes must reconcile "
    "to the closing at the precision the table states, or the table is sent back: state the "
    "missing step, never a plug. If the bridge cannot be stated, write `Not supplied: <reason>` "
    "in every Amount."
)


CURRENCY_RULE = (
    "An issuer reporting in another currency or scale writes "
    "`Not supplied: reported in <unit>` in monetary cells. "
)


def _and_list(names: Sequence[str]) -> str:
    return f"{', '.join(names[:-1])} and {names[-1]}" if len(names) > 1 else "".join(names)


def _none_rule(spec: OwnerTable) -> str:
    """The one sentence every row table (not a step table, which has its own) is sent for the case
    that its module has nothing to report; `_states_none` accepts exactly that row."""
    if not spec.columns:
        return ""
    if spec.none_text:
        return (
            f" If {spec.none_when}, write one row whose {spec.columns[0]} is exactly "
            f"`{spec.none_text}` "
            f"(no other punctuation or wording), whose {_and_list(spec.columns[1:])} are each "
            "`\u2014`, with Reporting unit and Basis and limitation stated (say which sources "
            "were read)."
        )
    cells = "every cell" if spec.bare else "every cell before Reporting unit"
    return (
        f" If the handoff supplies none, write one row whose {cells} is `Not supplied: <reason>`"
        f"{'' if spec.bare else ', with Reporting unit and Basis and limitation stated'}: "
        "the module "
        "states none, and the page shows it as not established for this run."
    )


def _selector(route: MarkdownRoute | OwnerTable) -> str:
    if isinstance(route, OwnerTable) or route.kind == "chart":
        spec = _owner_table(route)
        if spec.scored:
            return (
                f"- `### {spec.heading}`: exactly one Markdown table headed "
                f"`| {' | '.join(confidence.HEADER)} |`, with one row for each of these inputs, "
                f"named exactly: {', '.join(confidence.INPUT_ROWS)}. "
                f"{', '.join(confidence.LINEAGE_ROWS)} are whole numbers (0 where none) of the "
                "material claims whose strongest evidence is of that lineage class; "
                f"{confidence.PRESENT_ROW} and {confidence.TOTAL_ROW} are whole numbers of the "
                "required fields (the source gate and the method's required schema fields) "
                f"present and in all, {confidence.TOTAL_ROW} at least 1 and not below "
                f"{confidence.PRESENT_ROW}; {confidence.GATE_ROW} is `pass`, `partial` or `fail`; "
                f"{', '.join(confidence.FINDING_ROWS)} are whole numbers of unresolved findings of "
                "that severity. Write no score, band or status."
            )
        if spec.bare:
            return (
                f"- `### {spec.heading}`: exactly one Markdown table headed "
                f"`| {' | '.join(_chart_header(spec))} |`, one row per "
                f"{'edge' if spec.edges else 'dated event'}. "
                f"Every cell is stated, never blank. {spec.rules}{_none_rule(spec)}"
            )
        others = [n for n in spec.numbers if spec.in_unit and n not in spec.in_unit]
        counted = [n for n in spec.numbers if n not in others]
        numbers = f" ({', '.join(counted)})" if counted else ""
        where = "in the Reporting unit the row states"
        if spec.chart_unit:
            where = f"in {spec.chart_unit}, with that as the Reporting unit"
        rest = (
            f" {', '.join(others)} is a plain number in the unit its rule states." if others else ""
        )
        twin = " (adjusted names where `Checked tables` allows)"
        return (
            f"- `### {spec.heading}`: exactly one Markdown table headed "
            f"`| {' | '.join(_chart_header(spec))} |`{twin if _adjusted(spec) else ''}, one row "
            f"per {'step' if spec.steps else spec.noun}. "
            f"Value cells{numbers} are plain numbers {where}, or `Not supplied: <reason>`.{rest} "
            + (CURRENCY_RULE if spec.chart_unit and spec.chart_unit != MONEY else "")
            + f"{'Every other cell is stated, never blank. ' if spec.columns else ''}"
            "Basis and limitation is never blank."
            + (BRIDGE_RULES if spec.steps else "")
            + (f" {spec.rules}" if spec.rules else "")
            + _none_rule(spec)
        )
    what = (
        "exactly one populated Markdown table under it." if route.kind == "table" else "prose only."
    )
    return f"- `### {route.heading}`: {what}"


CP2_PROSE_SCOPE_BLOCK = (
    "CP-2 prose scope (enforced by Prose Check 11): under `## Findings`, do not write "
    "standalone legacy textbook headings (`Porter's Five Forces`, `PEST`, `PESTEL`, `PESTLE`, "
    "`SWOT`) or a duplicate `Overall credit view` heading at the end. This overrides "
    '`REF_CP-2_STEPS.md` Step 13 (`"Overall, ... End with: CP-2 Completed."`): do not '
    "repeat the overall credit view after the registers or emit `CP-2 Completed.`. Fold the "
    "credit-relevant substance of Steps 5A–5B (competitive dynamics, supplier and buyer power, "
    "switching costs, macro and regulatory drivers) into `### Key findings`, `### Business and "
    "operating leverage`, and `T2.10` (`Materiality filter`). Omit Step 5C (`SWOT`), which is "
    "redundant with `Strengths and weaknesses` and `Outlook`.\n\n"
)
CP3_MODE_LABELS = {
    "clo_screening": "CLO Screening",
    "single_name_rv": "Single-Name RV",
    "capital_structure_rv": "Capital-Structure RV",
    "watchlist_monitoring": "Watchlist Monitoring",
}
CP3_MODE_BLOCK = (
    "The user selected the execution mode {label} (source `context`, module_options.cp3_mode). "
    "Use it at Step 1; do not choose another.\n\n"
)
CP3_DESK_VIEW_BLOCK = (
    "Conditional Desk View: when live market quotes or spreads are absent or incomplete, do not "
    "end solely on `Neither wins overall`. Follow with a **Conditional Desk View** stating (1) "
    "our fundamental capital-structure preference (for example, first-lien secured over "
    "subordinated notes), (2) an indicative entry hurdle or relative-value condition grounded in "
    "supplied data — or stated qualitatively when quotes are absent, never inventing unsupported "
    "spread numbers — and (3) the exact 2–3 diligence items required to convert to a live trade "
    "call.\n\n"
)
# CP-6 on every pathway that runs it (owner, 2026-11-15: "module cp-6A within cp-6 should be fully
# functional"; ruling 2026-11-15-full-assessment-cp3c-cp6a.md). Where the absorbed CP-6A phase's
# decision goes; `posture_issues` refuses a handoff without it. The method itself is unchanged.
POSTURES = SIZING_POSTURES
POSTURE_HEADING = "Portfolio posture"
CP6A_BLOCK = (
    "Portfolio debate: the method's absorbed CP-6A phase is part of this run. Write its "
    "registers T6E.4, T6E.6, T6E.7 and T6E.11 as you write the issuer debate's. Write its Final "
    "Sizing Posture, Exact Portfolio Constraint and CIO Final Memo in one `## Findings` section "
    f"headed exactly `### {POSTURE_HEADING}`, after `### Limitations`. Its first sentence is the "
    "method's formulation and starts exactly `Final Sizing Posture: ` followed by one of "
    f"{', '.join(POSTURES[:-1])} or {POSTURES[-1]}. When missing live quotes or portfolio "
    "mandate limits force `Requires More Work`, follow immediately with a **Conditional Desk "
    "View** stating fundamental credit preference, an indicative entry condition (qualitative "
    "when quotes are absent; never invent unsupported numbers), and the exact 2–3 diligence "
    "items needed to move to an actionable sizing posture. The reader sentence rules apply to "
    "that section, and each of its paragraphs that rests on a source or a supplied handoff ends "
    "with its Basis line. Give the posture and the binding portfolio constraint as one of your "
    "Key findings. A handoff without that section or that first sentence is refused unless the "
    "module is blocked.\n\n"
)
# CP-2 only, in every pathway that runs it (owner ruling R9, 2026-11-25): the credit scorecard
# registers `cpos_launch.scorecard_issues` checks, built when a run's instructions are (as the
# method files are read). Sponsor Quality's registers are the ones CP-1A
# writes in this transport from its absorbed CP-2C phase (its scope section cuts that phase's
# ownership-and-control and creditor-alignment registers, so the block does not send CP-2 to them).
_LEVELS = ", ".join(f"{level} {name}" for level, name in scorecard.LEVEL_NAMES.items())
_THREE, _DIRECTION = (
    f"{', '.join(views[:-1])} or {views[-1]}"
    for views in (scorecard.ASSESSMENTS["Management"], scorecard.ASSESSMENTS["Credit Direction"])
)


@functools.cache
def cp2_scorecard_block() -> str:
    """CP-2's credit scorecard instructions, with the Risk Rubric table read from its source (the
    read fails loudly; the instructions never carry a partial rubric). The table is the whole
    rubric and no file is named for it: a named file that is not supplied reads as missing."""
    return (
        f"Credit scorecard: also write the registers {scorecard.SCORECARD_ID} and "
        f"{scorecard.ASSESSMENT_ID}. {scorecard.PLACEMENT} These two tables have no `Source` "
        f"column: Basis carries the reference. {scorecard.SCORECARD_ID} has exactly these "
        f"{len(scorecard.FACTORS)} rows, named exactly: {', '.join(scorecard.FACTORS)}. "
        f"Level is one digit from 1 (strongest) to 5 (weakest), without its name: {_LEVELS}. "
        "Choose it by the house Risk Rubric, given in full below, which describes each factor "
        "at each level:\n"
        f"{scorecard.level_text()}\n"
        # Owner, 2026-11-25: Scale "must be in any currency reported by the issuer"; the rate
        # rule is ruling 2026-11-16-reporting-currency-from-sources.md's for a facility.
        "Scale's thresholds are USD amounts, and Scale is scored in the currency CP-1's "
        "statements report in: for another currency, convert each threshold into it with "
        "calculate at the FX rate the source materials state for the reporting (for example "
        "$1bn at 0.92 EUR per USD is €920mm), never a rate looked up or derived, and compare "
        "the latest LTM reported EBITDA in the CP-1 handoff (the latest fiscal year where it "
        "gives no LTM); Basis gives the EBITDA, the converted threshold and the rate. With no "
        f"stated rate, Scale is `{scorecard.NOT_SCORED}` and listed in `## Gaps`. "
        "Score a factor only on evidence in this run's sources and supplied handoffs; where "
        f"there is none write `{scorecard.NOT_SCORED}` as its Level, list the factor in `## Gaps` "
        f"and never guess. {scorecard.ASSESSMENT_ID} has exactly four rows: Management, Sector "
        f"Outlook and Sponsor Quality, each {_THREE}, and Credit Direction, {_DIRECTION}. Rest "
        "Sponsor Quality on the supplied CP-1A handoff's `ownership_register`, T2D.4 Behavior "
        "Flag Register, T2D.5 Capital Allocation Risk Table and T2D.9 Sponsor Risk Assessment "
        f"Table. Write `{scorecard.NOT_ASSESSED}` as a View only when the sources and supplied "
        "handoffs hold no evidence for it, and list it in `## Gaps`. Every row has a Basis: one "
        "line of the evidence the Level or View rests on or, for "
        f"`{scorecard.NOT_SCORED}` and `{scorecard.NOT_ASSESSED}`, of what evidence is missing. "
        "Basis is the only cell of these tables that may hold a source reference. Do not write "
        "an overall credit score, a total or an average. "
        f"{scorecard.SCORECARD_ID} is not the method's T2.7 Financial Profile Scorecard, which "
        f"stays unwritten. A handoff without valid {scorecard.SCORECARD_ID} and "
        f"{scorecard.ASSESSMENT_ID} is refused unless the module is blocked.\n\n"
    )


def scoped_cp2_scorecard_block() -> str:
    block = cp2_scorecard_block()
    scope = active_scope_cuts("CP-2")
    if scope is None:
        return block
    cut_ids = {part.strip().partition(" ")[0] for part in scope[1].split(";")}
    if "T2.7" in cut_ids:
        return block
    return block.replace("which stays unwritten.", "which you also write as its own register.", 1)


DEEP_DEBATE_BLOCK = (
    "The user explicitly asks for a full debate (source `context`, "
    "module_options.cp6_deep_debate). Deep Debate Mode is ON.\n\n"
)
SOURCES_PROVENANCE_CONTRACT = "Sources provenance contract v1"
SOURCES_RULES = (
    f"{SOURCES_PROVENANCE_CONTRACT}. In `## Sources` pair every supplied non-audit upstream "
    "handoff's stable producer module code and exact sha256 on one row or list item. "
    "Do not use `input-<n>` or `input-<n>/...` "
    "unless they are exact supplied issuer filenames. "
    "Write issuer sources in `## Sources` as a table with the columns "
    "`Source | Document | Document date | sha256 | Use`. Source is the exact file name as "
    "supplied. Document describes it in plain words. Document date is its stated filing or "
    'publication date, else "not stated". Give its exact sha256 and what you used it for. '
    "Do not list the run settings as a source. List web pages under the module's web rules "
    "with a Source type cell.\n\n"
)
# A screen test only (owner, 2026-11-25): `--test-assume-distress` puts this before CP-4C's method
# block, and `TEST_SCOPE_PREFIX` opens the run's scope sentence. Neither is ever sent otherwise.
TEST_DISTRESS_BLOCK = (
    "Test run, not a delivery. For this run only, treat the Phase 1 distress gate as passed by "
    "assumption: model a hypothetical restructuring of this issuer at the as-of date on the "
    "supplied sources and complete every later phase. Begin `### Bottom line` with `Test "
    "assumption, no distress is evidenced: ` and make `Test assumption: hypothetical distress; "
    "no trigger is evidenced.` the first item of `### Limitations`. Assume nothing else.\n\n"
)
TEST_SCOPE_PREFIX = "Test run, not a delivery: CP-4C assumed a distress trigger. "
