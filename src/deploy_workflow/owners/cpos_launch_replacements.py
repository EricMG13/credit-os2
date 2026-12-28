"""Exact adaptations of the archived method text for the Markdown handoff transport."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from deploy_workflow.owners.cpos_launch_methods import METHODS, READER_LAYER

STOP_NEW = (
    "Missing, Blocked or mismatched upstream: restrict only the work that depends on it, "
    "state the gap, infer nothing."
)
REANCHOR = (
    "Upstream re-anchor: at this gate, re-read the upstream module outputs this module consumes "
    "and restate the exact datapoints and period used. If a required upstream value is absent or "
    "its period differs from this run, mark [Insufficient Information], gate the dependent step, "
    "and do not re-derive the value."
)
UNRESOLVED = (
    "Write unresolved only after the phrase search and the all-words search of the same query "
    "both return nothing."
)
LEGAL_SOURCE_GAP = "Record a missing governing document as a gap under the gate."
NO_LOOKUP = f"> CP-4 has no lookup tool. {LEGAL_SOURCE_GAP}"
SCREENING_SECTION = "/cp-l10-financial-change-screen/SKILL.md"
_READER_MODULES = frozenset(
    module for module, sections in METHODS.items() if READER_LAYER[0] in sections
)
_LEGACY_LITE_BOUNDARY = (
    "This module remains a FULL run when the run profile is `LITE_CREDIT_22`; the retained "
    "input boundary is `NAMED_LITE_OBJECT_ACCEPTED`. A LITE object never completes this FULL "
    "module."
)
_ROUTED_SCREENING = (
    "Use only the named screening objects supplied by the route. "
    "A screening handoff never completes this module."
)

PRIMARY_REANCHOR = (
    "<!-- Upstream re-anchor (common_rules #10): at this gate, re-import and verify the "
    "specific upstream module outputs this module consumes (per declared Upstream); "
    "restate the exact datapoints/run_id/period used. If a required upstream value is "
    "absent or its run_id/period mismatches this run, mark [Insufficient Information] "
    "and gate the dependent step — do not re-derive or infer the upstream value from "
    "memory. -->"
)


@dataclass(frozen=True)
class Replacement:
    modules: frozenset[str]
    old: str
    new: str
    count: int = 1
    # Each absent phase companion removes one expected occurrence.
    phase_files: tuple[str, ...] = ()
    first_section_suffix: str = ""
    # Expected archived occurrences in paragraphs the transport removes as repeats.
    archive_extra: int = 0


REPLACEMENTS = (
    # Stop only the work that depends on an unavailable upstream.
    Replacement(
        frozenset(
            (
                "CP-0",
                "CP-1A",
                "CP-1B",
                "CP-1C",
                "CP-1D",
                "CP-2",
                "CP-2A",
                "CP-2E",
                "CP-2G",
                "CP-2H",
                "CP-3",
                "CP-3C",
                "CP-3D",
                "CP-5",
                "CP-6",
                "CP-DR",
            )
        ),
        "Missing/Blocked/mismatch→`[Insufficient Information]`+stop/no inference.",
        STOP_NEW,
    ),
    Replacement(
        frozenset(("CP-4", "CP-4C", "CP-2D")),
        (
            "Delivered but Blocked/mismatch→`[Insufficient Information] — ` reason+stop that "
            "step/no inference; an upstream the route does not include"
        ),
        STOP_NEW + " An upstream the route does not include",
    ),
    Replacement(
        frozenset(("CP-1",)),
        (
            "A delivered handoff that is Blocked or mismatched: say the information is "
            "insufficient, give the reason, stop that step and infer nothing."
        ),
        STOP_NEW,
    ),
    # Re-anchor visibly in the core step and each selected phase step.
    Replacement(
        frozenset(("CP-1A", "CP-1B", "CP-1C", "CP-2", "CP-2D", "CP-2E")),
        PRIMARY_REANCHOR,
        REANCHOR,
    ),
    Replacement(
        frozenset(("CP-2A",)),
        PRIMARY_REANCHOR,
        REANCHOR,
        count=2,
        phase_files=("REF_CP-2B_STEPS.md",),
    ),
    Replacement(
        frozenset(("CP-3",)),
        PRIMARY_REANCHOR,
        REANCHOR,
        count=3,
        phase_files=("REF_CP-3A_STEPS.md", "REF_CP-3B_STEPS.md"),
    ),
    Replacement(
        frozenset(("CP-4",)),
        (
            "<!-- Upstream re-anchor (common_rules #10): at this gate, re-import and verify the "
            "specific upstream module outputs this module consumes (per declared Upstream); "
            "restate the exact datapoints/run_id/period used. If a required upstream value is "
            "absent or its run_id/period mismatches this run, mark [Insufficient Information] — "
            "the absent or mismatched upstream value and gate the dependent step — do not "
            "re-derive or infer the upstream value from memory. -->"
        ),
        REANCHOR,
        count=3,
        phase_files=("REF_CP-4A_STEPS.md",),
    ),
    Replacement(
        frozenset(("CP-5",)),
        PRIMARY_REANCHOR,
        REANCHOR,
        count=2,
    ),
    Replacement(
        frozenset(("CP-6",)),
        PRIMARY_REANCHOR,
        REANCHOR,
        count=2,
    ),
    Replacement(
        frozenset(("CP-4",)),
        (
            "<!-- Upstream re-anchor (common_rules #10): re-import and verify the specific "
            "upstream outputs this module consumes (CP-1 debt-by-entity, CP-1A entity/ownership "
            "facts, CP-4 covenant findings); restate the exact datapoints/run_id/period used. If"
            " a required upstream value is absent or its run_id/period mismatches, mark "
            "[Insufficient Information] — the absent or mismatched upstream value and gate the "
            "dependent step — do not infer it. -->"
        ),
        REANCHOR,
        phase_files=("REF_CP-4B_STEPS.md",),
    ),
    Replacement(
        frozenset(("CP-2E",)),
        (
            "<!-- Upstream re-anchor (common_rules #10): re-import and verify the specific "
            "upstream outputs consumed (CP-1, CP-1A, CP-2); restate exact run_id/period. If a "
            "required upstream value is absent or mismatched, mark [Insufficient Information] "
            "and gate the dependent step — do not infer it. -->"
        ),
        REANCHOR,
    ),
    Replacement(
        frozenset(("CP-3C",)),
        (
            "<!-- Upstream re-anchor (common_rules #10): at this gate, re-import and verify the "
            "specific upstream module outputs this module consumes (CP-1/CP-1A financials, CP-2A"
            " downside, CP-2D liquidity bridge, CP-4/CP-4A legal/covenant, CP-2C sponsor) with "
            "their run_id/period. If a required upstream value is absent or its run_id/period "
            "mismatches this run, mark [Insufficient Information] and gate the dependent step — "
            "do not re-derive or infer the upstream value from memory. -->"
        ),
        REANCHOR,
    ),
    # Use the transport's headings to write and audit handoffs.
    Replacement(
        _READER_MODULES,
        "The front of `## Analysis` therefore uses decision-useful summary tables",
        "The front of `## Findings` therefore uses decision-useful summary tables",
    ),
    Replacement(
        _READER_MODULES,
        "The reader-facing portion of `## Analysis` follows this sequence:",
        "The reader-facing portion of `## Findings` follows this sequence:",
    ),
    Replacement(
        _READER_MODULES,
        "`### Analytical appendix — complete canonical registers` inside\n`## Analysis`.",
        "`### Analytical appendix — complete canonical registers` inside\n`## Findings`.",
    ),
    Replacement(
        frozenset(("CP-1C", "CP-2A", "CP-2H")),
        _LEGACY_LITE_BOUNDARY,
        _ROUTED_SCREENING,
    ),
    Replacement(
        frozenset(("CP-5",)),
        _LEGACY_LITE_BOUNDARY,
        _ROUTED_SCREENING,
        count=2,
    ),
    Replacement(
        frozenset(("CP-6",)),
        (
            "This module is not executable in `LITE_CREDIT_22`; its retained input boundary is "
            "`FULL_INPUTS_ONLY`. CP-L objects cannot satisfy or launch this FULL-only decision "
            "stage."
        ),
        "Only full analytical handoffs can satisfy this decision stage's inputs. "
        "A screening handoff cannot launch it.",
    ),
    Replacement(
        frozenset(
            (
                "CP-0",
                "CP-1A",
                "CP-1B",
                "CP-1C",
                "CP-1D",
                "CP-2",
                "CP-2A",
                "CP-2E",
                "CP-2G",
                "CP-2H",
                "CP-3",
                "CP-3C",
                "CP-3D",
                "CP-5",
                "CP-6",
                "CP-DR",
                "CP-4",
                "CP-4C",
                "CP-2D",
            )
        ),
        "six H2s. `## Analysis` leads",
        "the six H2s named above. `## Findings` leads",
    ),
    Replacement(
        frozenset(("CP-0",)),
        "Preserve the canonical YAML plus six H2 sections.",
        "Use the YAML front matter and the six H2 headings named above.",
    ),
    Replacement(
        frozenset(("CP-0",)),
        (
            "- `## Audit Summary`\n"
            "- `## Analysis`\n"
            "- `## Evidence Trace`\n"
            "- `## Source Registry`\n"
            "- `## Gaps & Conflicts`\n"
            "- `## QA Validation`"
        ),
        (
            "- `## Request`\n"
            "- `## Sources`\n"
            "- `## Findings`\n"
            "- `## Calculations`\n"
            "- `## Gaps`\n"
            "- `## Next module`"
        ),
    ),
    Replacement(
        frozenset(("CP-3C",)),
        (
            "`## Audit Summary` / `## Analysis` / `## Evidence Trace` / `## Source Registry` / "
            "`## Gaps & Conflicts` / `## QA Validation`"
        ),
        (
            "`## Request` / `## Sources` / `## Findings` / `## Calculations` / `## Gaps` / `## "
            "Next module`"
        ),
    ),
    Replacement(
        frozenset(("CP-5",)),
        (
            "`## Audit Summary`, `## Analysis`, `## Evidence Trace`, `## Source Registry`, `## "
            "Gaps & Conflicts`, `## QA Validation`"
        ),
        (
            "`## Request`, `## Sources`, `## Findings`, `## Calculations`, `## Gaps`, `## Next "
            "module`"
        ),
        count=2,
        archive_extra=2,
    ),
    Replacement(
        frozenset(("CP-5",)),
        (
            "## Audit Summary, ## Analysis, ## Evidence Trace, ## Source Registry, ## Gaps & "
            "Conflicts, ## QA Validation"
        ),
        "## Request, ## Sources, ## Findings, ## Calculations, ## Gaps, ## Next module",
        count=3,
    ),
    Replacement(
        frozenset(("CP-5",)),
        "incl `## Evidence Trace` and `## Source Registry`",
        "including claim Basis lines and `## Sources`",
    ),
    Replacement(
        frozenset(("CP-5",)),
        "with `## Evidence Trace` / `## Source Registry` headings populated",
        "with claim Basis lines and `## Sources` populated",
    ),
    Replacement(
        frozenset(("CP-5",)),
        "the `## Evidence Trace` section of each handoff",
        "the Basis lines, `## Calculations` and `## Sources` of each handoff",
    ),
    Replacement(
        frozenset(("CP-5",)),
        "consistent with the `## Analysis` section.",
        "consistent with the `## Findings` section.",
    ),
    Replacement(
        frozenset(("CP-2D", "CP-4", "CP-4C")),
        "`## Gaps & Conflicts`",
        "`## Gaps`",
    ),
    Replacement(
        frozenset(
            ("CP-0", "CP-1A", "CP-1C", "CP-2", "CP-2D", "CP-2G", "CP-2H", "CP-3D", "CP-4C", "CP-DR")
        ),
        "open `## Analysis` with",
        "in `## Findings`, after the reader passages, write",
    ),
    Replacement(
        frozenset(("CP-2A", "CP-2E")),
        "open `## Analysis` with",
        "in `## Findings`, after the reader passages, write",
        count=2,
    ),
    Replacement(
        frozenset(("CP-L10",)),
        "## Audit Summary; ## Analysis; ## Evidence Trace; ## Source Registry; "
        "## Gaps & Conflicts; ## QA Validation",
        "## Request; ## Sources; ## Findings; ## Calculations; ## Gaps; ## Next module",
        count=5,
        first_section_suffix=SCREENING_SECTION,
    ),
    Replacement(
        frozenset(("CP-L10",)),
        "exactly six canonical H2 sections",
        "the six H2 headings named above",
        count=5,
        first_section_suffix=SCREENING_SECTION,
    ),
    Replacement(
        frozenset(("CP-L10",)),
        "Open `## Analysis` with",
        "After the reader passages in `## Findings`, write",
        count=5,
        first_section_suffix=SCREENING_SECTION,
    ),
    # Keep the distinction between register gaps and typed value cells.
    Replacement(
        frozenset(("CP-1",)),
        (
            "- A missing value is `Not supplied: <reason>` (the source does not state it) or "
            "`Not calculable: <reason>` (an input is missing), in every table: never `null`, an "
            "empty cell or a dash, and never zero unless the source states zero. Each missing "
            "value in a value-bearing cell also has a gap line."
        ),
        (
            "- In registers such as T4.9, a missing value is `Not supplied: <reason>` when the "
            "source does not state it or `Not calculable: <reason>` when an input is missing. In"
            " the chart-data, net-debt, principal-to-carrying-value, post-balance-sheet and "
            "pro forma tables described above, each value cell takes a plain number or "
            "`Not supplied: <reason>`. Never write `null`, an empty cell or a dash, and never "
            "write zero unless the source states zero. Each missing value in a value-bearing "
            "cell also has a gap line."
        ),
    ),
    # Leave engineering notes out and keep acquisition within the available tools.
    Replacement(
        frozenset(("CP-2A",)),
        (
            "## Connection notes (Stage 2)\n"
            "- **Base periods offered.** The view offers a period only if CP-1 holds exactly one"
            " T4.10 fact for each of the nine operand and reported-ratio metrics for it and its "
            "label parses as `LTM Qn yy`, `FYyy` or `Qn yy`. A period that fails either test is "
            "not offered, so it cannot be chosen; the view's `kind` and the core's "
            "`offered_periods` come from the same derivation. CP-1 head integrity is not "
            "repaired here.\n"
            "- **Guard limits.** CP-2A takes no citations and has no tool-loop rules or "
            "precheck, so the rule W, B8, item 8 comma and blank support-quote limits of other "
            "owners do not apply. The `{ref|unit}` references and the free-text checks are "
            "`prose.issues`, `prose.bare_figures` and `prohibited_issues` over the analyst's "
            "text only; a figure written as a bare numeral is refused, never read.\n"
            "- **Issue lines.** A line that quotes the analyst's text (a scenario name, a prose "
            "issue) is cut at 600 characters (`execution.clipped`); the journal keeps at most 20"
            " lines.\n"
            "- **Staleness.** The step validator reports `Stale input CP-1: bound <status> <12 "
            "hex>, current <status> <12 hex>` when the bound CP-1 head is no longer current, as "
            "defence in depth; through the workflow a changed head refuses `stale_binding` "
            "first.\n"
            "- **Offer differs from Stage 1 on purpose (L6).** The Stage 1 tests hand the core "
            "the periods `(LTM, Q3, Q4)` their fixture states. The adapter offers only the "
            "periods the CP-1 head supports, in the head's order (`(LTM, Q3)` for the positive "
            "head, `(Q3, LTM)` for the gap head), so a base period the head cannot compose is "
            "refused as `not an offered period`, never raised. Every other `Inputs` field equals"
            " the Stage 1 object, and the composed result is the same.\n"
            "- **Units.** A base period is offered only if every known operand it reads (EBITDA,"
            " cash interest, free cash flow, total debt, cash) is in the run's reporting "
            "currency (the currency of CP-1's statements) millions (`unit` MILLIONS, `currency` "
            "that currency, `scale` 1000000), because the composer stamps every amount that way."
            " A base in another currency, or not in millions, is not offered, so it is refused "
            "as `not an offered period`.\n"
            "- **Derived-fact citations.** The lineage rule (rulings stage2 round 3 item 3, "
            "applied to this module at the Stage 2 close release, round 5 item 17): a calculated"
            " fact has one `Citation` per (source, page), quoting the first of its inputs' "
            "quotes on that page, in `derives_from` order "
            "(`deploy_workflow.owners.blank.one_per_page`). A copied CP-1 operand keeps CP-1's "
            "own citations. No quote is invented.\n"
            "\n"
        ),
        "",
    ),
    Replacement(
        frozenset(("CP-4",)),
        (
            "> **Free acquisition lane (added 2026-06-15):** Before assigning **Blocked** for a\n"
            "> missing governing document, attempt the free SEC EDGAR lane in\n"
            "> `REF_CP-4_EDGARCovenantSourceMap` (credit agreements = Ex-10.x; indentures /\n"
            '> supplements = Ex-4.x; covenant "Description of Notes" = S-4 / 424B). A\n'
            "> **pulled-and-vaulted** EDGAR exhibit is an executed primary source (Authority\n"
            "> Rank 1–4); an **unfetched** full-text hit is `external · unverified` and does\n"
            "> **not** satisfy the BLOCKING gate until the exhibit is ingested."
        ),
        NO_LOOKUP,
        archive_extra=1,
    ),
    Replacement(
        frozenset(("CP-4",)),
        (
            "> **Free acquisition lane:** before assigning **Blocked**, attempt the free SEC "
            "EDGAR lane — Ex-21 (subsidiaries list), Ex-10.x (credit agreements with guarantor +"
            " collateral schedules), Ex-4.x (indentures / supplemental indentures). A "
            "pulled-and-vaulted exhibit is an executed primary source; an unfetched full-text "
            "hit is `external · unverified` and does **not** satisfy the BLOCKING gate until "
            "ingested."
        ),
        NO_LOOKUP,
        phase_files=("REF_CP-4B_STEPS.md",),
    ),
    Replacement(
        frozenset(("CP-4",)),
        (
            "# Purpose: A free, primary-source acquisition lane for covenant/legal documents "
            "via SEC EDGAR"
        ),
        "# Purpose: Source authority for supplied SEC EDGAR covenant and legal documents",
        count=2,
    ),
    Replacement(
        frozenset(("CP-4",)),
        (
            "defines how to **locate and acquire**\n"
            "controlling legal documents (credit agreements, indentures, supplements,\n"
            "intercreditor agreements, covenant descriptions) from **SEC EDGAR** — a free,\n"
            "public, primary source requiring **no paid API or key**."
        ),
        "classifies supplied SEC EDGAR documents by document type and source authority.",
        count=2,
    ),
    Replacement(
        frozenset(("CP-4",)),
        (
            "It exists to give the **Legal File Gate (Step 1, `REF_CP-4_01`)** a sourcing path\n"
            "when an executed governing document is *missing*, so the gate can attempt free\n"
            "acquisition before declaring **Blocked**. It does **not** replace the Covenant\n"
            "Feature Register (Step 3) or the deep-dive steps (4–8) — it feeds them with\n"
            "better-provenanced source material."
        ),
        LEGAL_SOURCE_GAP,
        archive_extra=1,
    ),
    Replacement(
        frozenset(("CP-4",)),
        (
            "EDGAR may **inform, bootstrap, or locate** a document, but a covenant claim is\n"
            "only as good as the **executed exhibit it resolves to**:"
        ),
        "An EDGAR covenant claim requires a supplied **executed exhibit**:",
        count=2,
    ),
    Replacement(
        frozenset(("CP-4",)),
        "EDGAR full-text *snippet* — pull and vault the exhibit, then read the clause.",
        "EDGAR full-text *snippet*. Read the clause in the supplied executed exhibit.",
        archive_extra=1,
    ),
    Replacement(
        frozenset(("CP-4",)),
        "## 4. EDGAR Retrieval Methods (free, no key)",
        "## 4. Source availability",
        count=2,
    ),
    Replacement(
        frozenset(("CP-4",)),
        (
            "1. **Full-text search (EFTS)** — filings 2001–present. Query the public endpoint\n"
            '   `efts.sec.gov/LATEST/search-index?q="..."` (the same API the EDGAR FTS UI\n'
            "   calls); filter by `forms=8-K,S-4,10-K` and date. Useful queries: issuer name +\n"
            '   `"Credit Agreement"` / `"Indenture"` / `"Supplemental Indenture"` /\n'
            '   `"Description of Notes"` / a known tranche name.\n'
            "2. **Submissions API** — `data.sec.gov/submissions/CIK##########.json` (10-digit\n"
            "   zero-padded CIK): the issuer's full filing history; filter to the carrier forms\n"
            "   in §3.\n"
            "3. **Company browse** — "
            "`sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=…&type=8-K`\n"
            "   to list filings by type.\n"
            "4. **Exhibit pull** — each filing's index at\n"
            "   `sec.gov/Archives/edgar/data/{cik}/{accession}/` lists exhibits; fetch the\n"
            "   specific **Ex-4.x / Ex-10.x** document, not the cover 8-K.\n\n"
        ),
        "",
        archive_extra=1,
    ),
    Replacement(
        frozenset(("CP-4",)),
        (
            "**Fair-access (mandatory):** send a descriptive `User-Agent` (name + contact)\n"
            "and stay **≤ 10 requests/second**. No key, no cost."
        ),
        LEGAL_SOURCE_GAP,
        count=2,
    ),
    Replacement(
        frozenset(("CP-4",)),
        (
            "Before declaring **Blocked** for a missing governing doc, attempt the EDGAR lane "
            "(§3–§4). A vaulted exhibit can satisfy the gate; a search hit cannot."
        ),
        LEGAL_SOURCE_GAP + " A supplied executed exhibit can satisfy the gate.",
        archive_extra=1,
    ),
    Replacement(
        frozenset(("CP-4",)),
        (
            "**Implementation status:** this lane is wired, not just described. The CAOS server\n"
            "exposes it at `/api/edgar/*` "
            "(`caos/server/edgar.py` + `caos/server/routes/edgar.py`)\n"
            "— `search` / `filings` / `exhibits` return pointers; `vault-exhibit` fetches an\n"
            "exhibit and runs it through the standard ingest path (→ E-xx eligible). An MCP\n"
            "wrapper (`caos/mcp/edgar/`) surfaces the same four tools to an agent. Off until\n"
            "`EDGAR_USER_AGENT` is set (SEC fair-access; no key, no cost).\n\n"
        ),
        "",
        archive_extra=1,
    ),
    # Align producer names and downstream use with the registry.
    Replacement(
        frozenset(("CP-1A",)),
        "**Upstream:** CP-0, CP-X ->",
        "**Upstream:** CP-0 ->",
    ),
    Replacement(
        frozenset(("CP-1A",)),
        "**Upstream:** CP-1A, CP-2",
        "**Upstream:** This module's business and transaction facts.\n**Downstream:** CP-2",
    ),
    Replacement(
        frozenset(("CP-2G",)),
        "CP-1 is required; CP-1B and CP-2 are advisory.",
        "CP-1 and CP-2A are required.",
    ),
    Replacement(
        frozenset(("CP-2G",)),
        (
            "CP-1B may contribute earnings trajectory and guidance deltas; CP-2 may contribute "
            "business drivers and risks; CP-2E may contribute macro/FX sensitivities."
        ),
        "CP-1D may contribute earnings-quality findings when supplied.",
    ),
    Replacement(
        frozenset(("CP-2G",)),
        (
            "- CP-2 consumes the forecast profile for integrated credit synthesis.\n"
            "- CP-2A consumes driver breakpoints and stress transmission.\n"
            "- CP-2D consumes near-term sources/uses and minimum-liquidity periods."
        ),
        (
            "- CP-2A is a required producer and CP-2D is an optional producer. Take the "
            "EBITDA-to-cash bridge from CP-2D's handoff when it is supplied."
        ),
    ),
    Replacement(
        frozenset(("CP-4",)),
        "Optional upstream, used when present: CP-4C. ",
        "",
    ),
    Replacement(
        frozenset(("CP-4",)),
        "**Upstream:** CP-1, CP-1A, CP-3C",
        "**Upstream:** CP-1, CP-1A",
    ),
    Replacement(
        frozenset(("CP-4",)),
        ", financials, ICA, or CP-3C).",
        ", financials or ICA).",
    ),
    Replacement(
        frozenset(("CP-4",)),
        "UP: CP-1, CP-1A, CP-3C | DOWN (Analytical): CP-4A, CP-6",
        "UP: CP-1, CP-1A | DOWN (Analytical): CP-4A, CP-3C, CP-6",
    ),
    Replacement(
        frozenset(("CP-4",)),
        (
            "| CP-3C | Refinancing pressure, maturity wall, LME path assessment | LME "
            "legal-capacity overlay incomplete |\n"
        ),
        "",
    ),
    Replacement(
        frozenset(("CP-4",)),
        ("- **Restricted (LME):** CP-3C unavailable → LME legal-capacity overlay incomplete."),
        (
            "- **Restricted (LME):** Describe the legal limits supported by the governing "
            "documents for downstream LME analysis."
        ),
    ),
    Replacement(
        frozenset(("CP-4",)),
        ", CP-3C refinancing/LME output.",
        ".",
        count=2,
    ),
    Replacement(
        frozenset(("CP-4",)),
        ("10. If CP-3C missing: LME legal-capacity overlay incomplete — flag.\n"),
        "",
        archive_extra=1,
    ),
    Replacement(
        frozenset(("CP-4",)),
        ", CP-3C LME output,",
        ",",
    ),
    Replacement(
        frozenset(("CP-3C",)),
        (
            "## LITE profile compatibility\n"
            "In LITE_CREDIT_22 require CP-0 and the validated CP-L10 screening handoff "
            "containing the named liquidity, market/recovery and legal-capacity screen "
            "registers. These substitute only the explicitly supported screening inputs for "
            "CP-1/CP-2D. Preserve SCREENING_ONLY limitations; no full underwriting or "
            "legal-capacity assertion may be inferred. A full decision requires a new FULL run. "
            "In FULL_CREDIT_32 use the required handoffs above."
        ),
        (
            "## Source compatibility\n"
            "Use the required handoffs named above. If this run supplies only screening evidence"
            " for a question, state that limit and do not infer full underwriting or legal "
            "capacity from it."
        ),
    ),
    Replacement(
        frozenset(("CP-1A",)),
        "CP-0 registry; CP-1A, CP-2 outputs.</input>",
        "CP-0 registry; business and ownership facts established in this module.</input>",
    ),
    Replacement(
        frozenset(("CP-1A",)),
        "governance disclosures, CP-4/CP-4A legal-capacity data, financial policy evidence.",
        "governance disclosures, financial policy evidence. Use supplied legal documents for "
        "capacity; state any unsupported capacity as a limitation.",
    ),
    Replacement(
        frozenset(("CP-1A",)),
        "#### UP: CP-0, CP-X |",
        "#### UP: CP-0 |",
    ),
    Replacement(
        frozenset(("CP-1A",)),
        "CP-0 registry, CP-1A/CP-2 ownership, CP-3C sponsor-willingness, CP-4A capacity table, "
        "internal note with references",
        "CP-0 registry or an internal note with references",
    ),
    Replacement(
        frozenset(("CP-1A",)),
        "Legal-Capacity Link (CP-4 / CP-4A / document / Insufficient Information)",
        "Legal-Capacity Link (supplied document or Insufficient Information)",
    ),
    Replacement(
        frozenset(("CP-1A",)),
        "Do not silently harmonize source-defined operating/financial metrics with CP-1.",
        "Keep the supplied documents’ definitions of operating and financial metrics.",
    ),
    Replacement(
        frozenset(("CP-2A",)),
        "Step 1 outputs; CP-1A/CP-2 outputs; uploaded sources",
        "Step 1 outputs; CP-2 output when supplied; uploaded sources",
    ),
    Replacement(
        frozenset(("CP-2D",)),
        "CP-1/CP-1B/CP-2/CP-2A/CP-2C/CP-2E/CP-3C/CP-4A outputs where available.",
        "CP-1 and the CP-2 output when supplied.",
    ),
    Replacement(
        frozenset(("CP-2E",)),
        "CP-1/CP-1B/CP-2/CP-2A/CP-2D/CP-3C/CP-4A outputs where available.",
        "CP-1 and the CP-2 output when supplied.",
    ),
    Replacement(
        frozenset(("CP-2E",)),
        "CP-DR research dossier or user-supplied ESG research criteria (optional).",
        "user-supplied ESG research criteria (optional).",
    ),
    Replacement(
        frozenset(("CP-2E",)),
        "CP-3 market context where available.",
        "supplied market evidence.",
    ),
    Replacement(
        frozenset(("CP-2E",)),
        "Optional linkage to sourced CP-DR sector ESG findings when explicitly supplied; no "
        "auto-route or dependency",
        "Link sector ESG findings to the supplied evidence.",
    ),
    Replacement(
        frozenset(("CP-3",)),
        "CP-2A downside, CP-2D liquidity",
        "CP-2G downside when supplied, CP-2D liquidity",
        phase_files=("REF_CP-3B_STEPS.md",),
    ),
    Replacement(
        frozenset(("CP-3",)),
        "<input>T3C.3 (sizing posture), T3C.5 (concentration); CP-2A downside pathways, "
        "CP-2D liquidity bridge,",
        "<input>T3C.3 (sizing posture), T3C.5 (concentration); CP-2G downside when supplied, "
        "CP-2D liquidity bridge,",
        phase_files=("REF_CP-3B_STEPS.md",),
    ),
    Replacement(
        frozenset(("CP-3",)),
        "downside support (CP-2A/CP-2D)",
        "downside and liquidity support (CP-2G/CP-2D if supplied)",
        phase_files=("REF_CP-3B_STEPS.md",),
    ),
    Replacement(
        frozenset(("CP-3",)),
        "CP-3A, CP-3C, CP-2A, CP-2D, CP-4/CP-4A outputs",
        "this module’s recovery work and the supplied CP-3C, CP-2G, CP-2D and CP-4 handoffs",
        phase_files=("REF_CP-3B_STEPS.md",),
    ),
    Replacement(
        frozenset(("CP-3C",)),
        "CP-2C sponsor evidence",
        "sponsor evidence from CP-1A or supplied documents",
        count=2,
    ),
    Replacement(
        frozenset(("CP-3C",)),
        "sponsor/governance (CP-2C)",
        "sponsor/governance (CP-1A or supplied documents)",
    ),
    Replacement(
        frozenset(("CP-3C",)),
        "sponsor/governance evidence (CP-2C)",
        "sponsor/governance evidence (CP-1A or supplied documents)",
    ),
    Replacement(
        frozenset(("CP-3C",)),
        "(legal), and CP-2C (sponsor) outputs.",
        "(legal) outputs, with sponsor evidence from CP-1A or supplied documents.",
    ),
    Replacement(
        frozenset(("CP-3C",)),
        "CP-2C: sponsor evidence",
        "CP-1A or supplied documents: sponsor evidence",
    ),
    Replacement(
        frozenset(("CP-3D",)),
        "Compare market-implied stress with CP-2/2H/2R evidence and retain disagreement.",
        "Compare market-implied stress with CP-2H when supplied and retain disagreement.",
    ),
    Replacement(
        frozenset(("CP-3D",)),
        "Compare the market-implied map with CP-2 fundamental risk, CP-2G cases and CP-2H "
        "trigger headroom.",
        "Compare the market-implied map with CP-2H trigger headroom when supplied.",
        count=1,
    ),
    Replacement(
        frozenset(("CP-3D",)),
        "**columns**: market implication; CP-2/2H/2R evidence; aligned/divergent; possible "
        "basis; unresolved question",
        "**columns**: market implication; CP-2H trigger headroom when supplied; "
        "aligned/divergent; possible basis; unresolved question",
        count=1,
    ),
    Replacement(
        frozenset(("CP-4C",)),
        "Use CP-4/4D for legal priority and security/guarantee reach. Use CP-3A for ordinary "
        "recovery assumptions but rebuild the waterfall when the restructuring scenario changes "
        "claims or priority.",
        "Use CP-4 for legal priority and security/guarantee reach. Ordinary recovery assumptions "
        "from CP-3 are outside this route. State this limitation and build the scenario waterfall "
        "from supplied evidence, including changes to claims or priority.",
    ),
    Replacement(
        frozenset(("CP-4C",)),
        "Re-anchor debt, cash, liquidity and forecast cases to CP-1/2H/2E; recovery assumptions "
        "to CP-3A; legal/entity priority to CP-4/4D.",
        "Re-anchor debt and cash to CP-1, liquidity and forecast cases to CP-2G when supplied, "
        "and legal/entity priority to CP-4. State any recovery assumptions the evidence cannot "
        "support.",
    ),
    Replacement(
        frozenset(("CP-5",)),
        "All analytical modules the route runs before it (CP-1 through CP-4A), CP-5A QA output",
        "The analytical handoffs supplied by the route",
        count=2,
    ),
    Replacement(
        frozenset(("CP-5",)),
        "from those handoffs and from CP-5A QA output",
        "from those handoffs",
        archive_extra=1,
    ),
    Replacement(
        frozenset(("CP-5",)),
        "No substantive module outputs or CP-5A QA output available",
        "No substantive module output supplied",
        count=2,
    ),
    Replacement(
        frozenset(("CP-5",)),
        "CP-5A QA output, all substantive upstream module",
        "all supplied substantive module",
    ),
    Replacement(
        frozenset(("CP-5",)),
        "CP-5A QA output or at least one substantive module output must be available",
        "at least one substantive module output must be available",
    ),
    Replacement(
        frozenset(("CP-5",)),
        "CP-5A QA output, substantive upstream module",
        "supplied substantive module",
    ),
    # Check both supported source search modes before recording an unresolved item.
    Replacement(
        frozenset(("CP-DR",)),
        "# CP-DR C — Source and Search Policy\n\n",
        "# CP-DR C — Source and Search Policy\n\n" + UNRESOLVED + "\n\n",
    ),
    Replacement(
        frozenset(("CP-DR",)),
        "Use the six canonical H2 headings exactly once and in order: Audit Summary; Analysis; "
        "Evidence Trace; Source Registry; Gaps & Conflicts; QA Validation. The Analysis section",
        "Use the six H2 headings named above. The `## Findings` section",
    ),
    Replacement(
        frozenset(("CP-0", "CP-2G", "CP-2H", "CP-3D", "CP-4C")),
        "the six canonical H2 headings",
        "the six H2 headings named above",
    ),
    Replacement(
        frozenset(("CP-0",)),
        "the only analytical file. Its `## Analysis` must include",
        "the only analytical file. Its `## Findings` must include",
    ),
    Replacement(
        frozenset(("CP-1B",)),
        "the module summary closing the canonical `.md` `## Analysis`",
        "the module summary in `## Findings` of the canonical Markdown handoff",
    ),
    Replacement(
        frozenset(("CP-1C",)),
        "Peer-interpretation narrative in `## Analysis`",
        "Peer-interpretation narrative in `## Findings`",
    ),
    Replacement(
        frozenset(("CP-2E",)),
        "Narrative `### Credit implication` final view in `## Analysis`",
        "Narrative `### Credit implication` final view in `## Findings`",
    ),
    Replacement(
        frozenset(("CP-4",)),
        "EDGAR documents enter the existing Step-1/Step-2 authority hierarchy **after**\n"
        "they are fetched and vaulted (§2):",
        "Classify supplied EDGAR documents under the Step-1/Step-2 authority hierarchy:",
        count=2,
    ),
    Replacement(
        frozenset(("CP-4",)),
        "| EDGAR document (vaulted) |",
        "| Supplied EDGAR document |",
        archive_extra=1,
    ),
    Replacement(
        frozenset(("CP-NEWS",)),
        "## Required Handoff Structure",
        UNRESOLVED + "\n\n" + "## Required Handoff Structure",
    ),
)

_COMPANION = re.compile(r"^=== [^\n]*/([^/\n]+_STEPS\.md) sha256 ", re.MULTILINE)


def _replacement_counts(module: str, text: str) -> Iterator[tuple[Replacement, int]]:
    first_section = text.partition("\n")[0].partition(" sha256 ")[0]
    companions = frozenset(_COMPANION.findall(text))
    for entry in REPLACEMENTS:
        if module in entry.modules and first_section.endswith(entry.first_section_suffix):
            yield entry, entry.count - len(set(entry.phase_files) - companions)


def _check_count(module: str, text: str, old: str, expected: int) -> None:
    actual = text.count(old)
    if actual != expected:
        raise ValueError(
            f"cpos_replacement: {module}: expected {expected}, found {actual} for {old[:100]!r}"
        )


def validate_archive_replacements(module: str, archive: str) -> None:
    """Check replacement sources before trimming can hide a missing or extra copy."""
    for entry, expected in _replacement_counts(module, archive):
        _check_count(module, archive, entry.old, expected + entry.archive_extra)


def apply_replacements(module: str, text: str) -> str:
    """Apply the exact per-module edits, checking counts for the method sections sent."""
    for entry, expected in _replacement_counts(module, text):
        _check_count(module, text, entry.old, expected)
        text = text.replace(entry.old, entry.new)
    return text
