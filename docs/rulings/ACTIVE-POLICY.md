# Active policy

The owner-approved Credit OS2 and Credit OS IQ Master Completion Specification, Revision 3
(22 December 2026), governs the amendments below. This index gives the operative reading where
an earlier record differs. Linked rulings retain their authority for provisions outside these
amendments. Implementation and verification follow the approved plan's slice boundaries.

| Owner-approved Revision 3 artifact | SHA-256 |
| --- | --- |
| `master-spec-v3.md` | `5fa60ccaf890599a631e534dbf72b3a0c0f48620a97c577e18bbe8955cc57ff9` |
| `master-plan-v3.md` | `ac4881daabad51a2be3cf88ee7d51d94e967e0a4b0102cf48a0574e0ac0f1fdd` |
| `dispatch-policy-v3.json` | `8889e1661f195b3403525e196102bf33f8e1b40a3cfd485171e633b013992c4b` |

This index lifts no paid-run pause; paid issuer execution remains governed by explicit analyst approval under the standing pause.

## R-DELIV — Delivery and deterministic operations

Delivery selects and orders module-written passages. Preserve exact values, periods, units,
sources, qualifications, limitations and conclusions. Missing handoff content is a visible gap
or a targeted repair request. Keep missing distinct from zero. Delivery adds zero new LLM
judgement. Only the operations below are authorized for their stated surfaces and inputs.
Record the calculation, exact operands and `computed` provenance in the Trace drawer and
Evidence only. Paginate operands where needed. [Coverage and Start run design ruling](2026-12-16-coverage-and-start-run-design-grill.md)

### Registered Deterministic Operations Catalog

| Surface and operation | Inputs and guardrails | Ruling |
| --- | --- | --- |
| Proposed recommendations and per-tranche valuation | Use module-written factor scores, supplied market figures and the approved recommendation table. Apply the revised score and cohort rules under [R-VAL](#r-val--credit-score-and-valuation). Keep portfolio mandate adjustments explicit and label the recommendation `proposed` until an analyst confirms it. | [Deliverables and recommendations](2026-11-25-deliverables-and-recommendations.md) |
| Coverage differences, cohort statistics, distance from median, sums and selections | Use module-written figures and the run's RV book. Differences compare like periods or a stated level and limit. Group observations by field, written heading, period kind, calendar quarter of period end, consolidation basis, unit kind and currency. Compute count, minimum, maximum, median and quartiles on exact values with one observation per issuer and `n >= 3`. Record the count and exclusion reasons. Keep written peer benchmarks apart. The Relative value ranking median counts eligible instruments with the same ranking, currency and measure (`n >= 3`). Sum within currency with exact rescaling and select extrema within one issuer. Apply means and benchmark spread/yield comparisons only where expressly authorized below. | [Coverage analytics](2026-11-26-coverage-analytics.md), [redo review](2026-11-30-redo-review.md) |
| Presentation and selected overlays | Outside Evidence and Trace, show currencies in approved notation, compact periods and display-rounded figures. Keep exact written values in Trace. Module layouts are fixed across handoff shapes. In handoff tables outside Evidence and Trace, drop a trailing Bloomberg code and number repeated base names after the name (D216). Coverage may map the saved RV book's sector tabs using the Admin-edited BICS table and record OpenFIGI flags without changing identifiers. It may draw the index-rule composite rating and one default-off fitted line (`n >= 5` distinct issuers, show `R²` and `n`, report `N/A (constant Y)` when appropriate). Legal & covenants may mark Financial foundation's reported leverage against its tests with the label `not the tested ratio`. | [Money units](2026-11-26-money-unit-symbols.md), [redo review](2026-11-30-redo-review.md), [reader and issuer report](2026-11-11-reader-and-issuer-report.md) |
| Recorded forecast assumptions | Search CP-2G's forecast inputs on Evidence. Draw the raw section there when addressed and make its lines traceable. Forecast views draw the recorded assumptions parsed from that section (D203, D230). | [Reader and issuer report](2026-11-11-reader-and-issuer-report.md) |
| Coverage workbench calculations and inputs | Coverage alone may use physical Financial foundation rows `T4.4`, `T4.5`, `T4.6`, `T4.9`, qualified multi-row collections, non-withheld published forecasts, `recommendation.py` proposals labelled `proposed`, written Portfolio decision and Validation & review posture and clearance, published Run changes summaries, `reference_portfolios.Store` holdings and 4-state mandate limits, Bloomberg Industry and Sector, and eligible RV book inputs below. Compute the listed statement ratios, indexed and percentage-change overlays, weighted averages and weighted rating, scorecard subfactor means, dated 24-month liquidity coverage, Bid–Ask spread, D-13 matched peer-issuer spread/yield differentials, and stored-history market deltas and rating transitions. Use the workbench ruling's exact grains, denominators, exclusions, date rules and formulas. Apply `n >= 3` to cohorts, weighted and subfactor averages, peer benchmarks and median rating trend. Keep distinct spread measures separate and published CP-8 comparisons on Changes. | [Coverage workbench §§1–3](2026-12-05-coverage-workbench-and-rv-book.md), [coverage analytics](2026-11-26-coverage-analytics.md) |
| Coverage RV book and Screener heatmap | Use `Loans` and `Index & Sector RV` (`loans_v3`), eligible legacy peer layouts and Admin-controlled daily deduplicated history in `_engine/market.sqlite`. Show `Peer 3Y DM`, `Peer Basis`, `DM vs Peer` and `RV Signal` as written and label them as the desk's figures. All four are excluded from operands and from all model-readable text, including run inputs, comparisons and attached-file reads. Relative and Collective cohort-rank heatmap shading is opt-in and off by default, requires `n >= 3`, and excludes those four columns, non-numeric columns, mixed-currency Size and negative multiples. | [RV sheet update](2026-12-14-rv-sheet-update.md), [Coverage Screener](2026-12-21-coverage-screener-design-grill.md) |
| Credit Snapshot Model and Analyst Sandbox | Use the ruled Model arithmetic (CS-R6) and exact peer Mid `(Bid + Ask) / 2` (D409). Permit client-side Base/Downside recalculation, the sensitivity lens, checkpoints, CSV export and Edit-mode overlays with Reader/print parity. Label recalculations `Analyst Sandbox`. Forecast's published baseline is locked and unchanged inputs are exact no-ops. Sandbox overrides are editable, identified and resettable to the baseline. Preserve exact Decimal/BigInt parity and the applicable display rounding rules. See [R-ICS3](#r-ics3--cash-tax-and-working-capital) and [R-ICS10](#r-ics10--credit-snapshot-authoring-and-save-html). | [Snapshot redesign](2026-12-03-credit-snapshot-redesign.md), [D409](2026-12-07-last-items.md), [interactive HTML Snapshot](2026-12-14-interactive-html-credit-snapshot.md) |
| CP-NEWS evidence links | Only in the issuer library's Trace drawer and Evidence, resolve `news_pack:<id>` against the immutable run's `inputs/news_pack_sealed.json`. Link the sanitized approved-portal HTTPS `display_only_url` with `Vendor login` and `fetch_eligible = 0`. Keep raw URLs out of News, Overview, Calendar, Purpose Reports, all LLM prompts and every model-readable `run_comparison()` source. | [CP-NEWS issuer news](2026-12-05-cpnews-issuer-news-module.md) |
| Validation comparison and marker | Where the D666 comparison finds a contradiction, label the proposed recommendation `proposed · to review` and show both figures. Module pages may show a count of downstream audit findings and a link to them. Keep other modules' text on their own pages. | [QA root cause, D666/D667](2026-12-12-qa-root-cause.md) |
| Published analyst inputs and action-bias comparison | Overview may draw published Reviewed marks, notes, research and recommendations. The Library allows one analyst mark per row and one filter. Attribute each input to its author, date and original run, apart from module text. Label note figures as unchecked. Compare the leading recommendation and the published Committee action bias using the ruled table, with `computed` provenance in Trace and Evidence. Store inputs outside run folders and keep them out of all runs. Apply [R-D1061](#other-revision-3-amendments), [R-D1066](#other-revision-3-amendments) and [R-D1190](#other-revision-3-amendments) to pinning, publication and provenance. | [IQ analyst inputs](2026-12-14-iq-analyst-inputs.md) |

## R-F5 — Working routes and Admin spend

Keep provider prices, estimates, spending caps, holds, charges, settled spend and progress bars off
every route except the `/admin` spend views. The omission applies to all exported Snapshots and
every role, including Admin and sign-in-off sessions. Strip unambiguous provider-spend keys
recursively on every HTTP route except `/admin/api/spend`. These keys include `submission_caps_usd`,
`settled_spent`, `estimated_remaining`, `previous_spent`, `previous_unsettled`, `nano_aiu`,
`cap_ceiling`, `cap_usd`, `provider_cost_usd`, `hold_usd` and `step_holds`. Preserve issuer and
market amounts such as `USD 1,250m` and domain fields such as `cap`, `hold`, `held` and `estimate`
(D1474).

`/admin/api/spend` is the dedicated USD projection. Spend reads and live cap edits require an
authenticated Admin session. Refuse non-Admins with `403` and return `403 auth_required` for
sign-in-off sessions. `/admin` starts with `Hide USD` enabled across KPIs, charts, tooltips, ARIA
labels and editors. An explicit reveal applies only to that tab's session. Audit live edits and
enforce the immutable `RULED_CAPS_USD` ceilings.

Resolve new caps at intake preview, submission creation and Admin display. Refuse new runs when
settings are unreadable and pass the resolved cap to the subprocess explicitly. For admitted or
resumed runs, apply `min(pinned_cap, RULED_CAPS_USD[pathway])`. A lower operational cap affects
new runs. Signal AI continues to count unknown expenditure toward admission and splits settled
and unknown USD only in the Admin projection.

[Start run F-5](2026-12-16-coverage-and-start-run-design-grill.md) · [IQ spending D1218 and D1474](2026-12-16-iq-slice-1b.md)

## R-VAL — Credit score and valuation

Revision 3 authorizes the 17-factor credit score and shared per-tranche valuation method in the
[methodology decision record](../../METHODOLOGY-REVIEW.md#r-val--credit-score-and-cohort-valuation).
It replaces the historical valuation and score eligibility rules for the new cohort output.
Preserve the existing portfolio `instrument_proposal()` and introduce `cohort_instrument_proposal()`
with an explicit optional mandate cap. [Historical recommendation ruling](2026-11-25-deliverables-and-recommendations.md)

## R-ICS3 — Cash Tax and Working Capital

Carry Cash Tax and Working Capital as distinct items in forecast analysis and the Snapshot.
Preserve `tax_wc = tax + wc` for legacy three-year runs. Keep the rest of ICS-3's analytical and
label guardrails. [Interactive HTML Snapshot, ICS-3](2026-12-14-interactive-html-credit-snapshot.md)

## R-ICS10 — Credit Snapshot authoring and Save HTML

- **Connected Authoring Shell.** Use a per-request nonce CSP with `connect-src 'self'` and no
  `'unsafe-inline'` in the HTTP header and HTML meta tag. Enforce CSRF, `Origin` and same-origin
  `Sec-Fetch-Site` on writes. `deliv_revisions` is authoritative. Keep per-user state out of shared
  caches and preserve version conflicts, stale-run notices and dirty-edit protection.
- **Portable Save HTML.** Serve `?download=1` with `connect-src 'none'` and no nonce, session state
  or connected configuration. Preserve the edition, author and date and the offline editing state.
  `Modified copy` is an informational client-side indicator.
- Both modes keep Reader `<main>` non-interactive and preserve Reader/print parity. Read-only
  `Verify` sits in top shell chrome outside `<main>` and is hidden in `@media print`.

[Interactive HTML Snapshot, ICS-1–ICS-10](2026-12-14-interactive-html-credit-snapshot.md)

## R-HOST-PDF — Private subscription-CLI validation

AE-9 is the paired live subscription-CLI proof over identical owner-supplied real issuer source
PDFs. Run CP-OS `--config host` at width `2` with Codex `gpt-6.2-sol` at medium effort and tier
`ultrafast` via `tools/host_codex_driver.py`, and Claude `claude-opus-5-6` at medium effort via
`tools/host_claude_driver.py` (planned in P2-20). Use #1239 PDF staging and bundle confinement, a
fresh private output directory outside the repository, and zero API billing. Keep raw inputs and
outputs private, leave historical runs intact, and record only anonymized pass/fail and parity
receipts. Check confinement, delivery seals, rubric discrimination, `readiness_blockers[]`,
Provisional Terms, separate Cash Tax and Working Capital, browser calculation parity and downstream
Issuer Library and Snapshot delivery.

Keep real issuer content and retained-run data out of the public repository and GitHub Actions under
D1254. Historical 282-handoff replay still awaits D1215 or an owner-authorized private runner.
`REM-D4` / `D1046` keeps paid Copilot SDK module
width at `1`. Paid streaming stays default-off and awaits an authorized trial. Unit, integration,
build, gate and browser verification stays in GitHub Actions for the programme. The private CLI
proof is the specific `R-HOST-PDF` exception for real PDF validation.

[Parallel host mode](2026-12-16-host-mode-parallel.md) · [D1254](2026-12-17-iq-slice-3.md) · [No heavy local runs](2026-12-15-nothing-heavy-runs-locally.md)

## Other Revision 3 amendments

| Ruling | Active policy | Earlier record |
| --- | --- | --- |
| `R-D1004` | Grant Research Notes (IQ) access per user or role in `/admin/users` via `host_private.db::user_feature_grants`. An authorized Analyst may open `/iq` without being an Admin. `/admin` stays Admin-only. | [IQ chat, D1004](2026-12-14-iq-chat.md) |
| `R-D1011` | Reserve an additive `iq2stepholds` child hold for each billable request atomically with its parent. `holds.usd` is the sum of active child reservations. Release unsent zero-dispatch holds and settle attributable requests in exact USD. Retain ambiguous exposure as unknown with reserved max and observed partial USD, the exact D1558 settlement floor, and the hard monthly admission stop. | [IQ spec, D1011](../superpowers/specs/2026-12-14-iq.md#11-spending-d513-d1009-d1011-h5-a3), [IQ chat, D1558](2026-12-14-iq-chat.md) |
| `R-D1061` | Restore a Designated Coverage Owner and House View pin on Overview via `host_private.db::coverage_owners`. Show other analysts' published views and dissent below it. | [IQ analyst inputs, D1061](2026-12-14-iq-analyst-inputs.md) |
| `R-D1066` | Publish human recommendations from Overview, Snapshot or Research Notes through one authenticated API. Gate private Notes and Snapshot editions by ownership or the relevant issuer's explicit `deal_entitlements`, with `private_write` or `owner` for entitled writers. Published editions are immutable. | [IQ analyst inputs, D1066](2026-12-14-iq-analyst-inputs.md) |
| `R-D1190` | Approve versioned claims policy v2 with `approved=True` through a signed policy digest. Replace prose quantity bans with `Cited`, `Derived` and `Analyst` pills. Block publication on an MNPI breach or a contradicted `Cited` or `Derived` claim. Label unpilled prose figures `Analyst prose — unchecked` and flag analyst overrides for advisory reconciliation. | [IQ spec, D1190](../superpowers/specs/2026-12-14-iq.md) |
| `R-D1204` | Keep human review for ambiguous issuer names. Limit one-click batch approval to exact verified FIGI matches. Fuzzy normalized names cannot bind legal entities. | [IQ analyst inputs, D1204](2026-12-14-iq-analyst-inputs.md) |
| `R-G2` | Use the named MIT G-2 pages and approved galleries for Research Notes. Up to four additional MIT-licensed 21st.dev AI Prompt Input or Chat Bubble references may be recorded with exact URLs, verified licences and commit dates. Use them as visual references, re-style to project tokens, copy zero source code and add zero npm dependencies. | [Design register](../../DESIGN.md#21stdev-pages-g-2), [G-2 owner ruling](../superpowers/design-grill/01-ruling-design-grill.md) |
| `R-F10` | Use plain `Cited`, `Derived` and `Analyst` provenance pills with at least 32 px hit targets. Keep `computed` badges, text, formulas and exact operands in Trace and Evidence only. Check 1024, 1280, 1360 and 1440 px desktop widths. | [Coverage design F-10](2026-12-16-coverage-and-start-run-design-grill.md), [Design taste rules](../../DESIGN.md#taste-rules) |
| `R-GATES` | Keep witness eligibility in reviewed code constants. `adm_settings` stores operational on/off toggles only. Both eligibility and the toggle must pass, with fail-closed settings reads. `SG3_WITNESSED`, `fork`, `web_search` and `outside_mcp` stay code-pinned off pending witnesses. Signal-backed comparisons and passage searches retain the Signal carry checks. Production refuses the test-only browser proof profile. | [IQ workbench, D-IQ-20c](2026-12-22-iq-workbench.md) |
| `R-GATES-CALC` | Make sandbox `calculate_table` eligible only after offline contract and security proof. Run registered `Decimal` operations (`sum`, `diff`, `ratio`, `cagr`, `pct_change`, `median`, `weighted_avg`, `spread_per_turn`, `ltm`, `ebitda_bridge`) synchronously, with zero `exec`, network or threads and caps of 500 rows, 50 columns, 38 digits, 10,000 operations and an absolute CAGR exponent of at most 100. | [IQ workbench capability boundary](2026-12-22-iq-workbench.md) |
| `R-ROUTES` | Applies only to the Credit OS2 Completion programme P0–P5 and supersedes D-IQ-24 for that programme. D-IQ-24 remains the historical W0–W6 record. The [Model routes](../superpowers/specs/2026-11-27-dev-coordinator.md#model-routes) section governs all other work. Builders and fixers use Codex `gpt-6.2-sol` xhigh with `--service-tier ultrafast` across two Codex accounts. The independent native Claude `claude-opus-5-6` xhigh role authors K1–K8 and does not review them. Per-PR review uses `/code-review` on every PR and `/security-review` for sensitive changes. Seat A uses native `claude-opus-5-6` xhigh (fast mode when available) and Seat B uses `gemini-4-neon-xhigh`. Wave and branch sign-off uses `gpt-6.3-astra` high on the default tier, native `claude-fable-5-2` high (`mx-architect`), and `gemini-4-neon-xhigh`. Limit substantive fix rounds to two (D610/D627). Apply the approved independent key-review seats and the medium-effort AE-9 routes in their own slices. | [Development routing](2026-12-12-dev-routing-v2.md), [IQ workbench, D-IQ-24](2026-12-22-iq-workbench.md) |
| `R-DIQ28` | Pending the owner's disposition of the P0-2 discrepancy register for all 15 deferred D-IQ-13 files. Keep all 15 untouched through W6. P0-3 alone may apply the owner-authorized expectation changes and lift the CI skip after authorization. | [IQ workbench, D-IQ-28](2026-12-22-iq-workbench.md) |

The no-generated-Excel rule continues under ICS-1. D-IQ-23 reserves every merge for the owner's
authorization by PR number, candidate SHA and base SHA, including merges into `iq/all`.
Draft #978 remains held under D-IQ-12 and D-IQ-17. [IQ workbench merge rules](2026-12-22-iq-workbench.md)
