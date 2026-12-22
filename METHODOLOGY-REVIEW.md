# Methodology across the related projects

**QA root-cause programme (owner, 2026-12-12; ruling `docs/rulings/2026-12-12-qa-root-cause.md`).** No method text is newly selected and no method file changed: the selected revisions and hashes in
`docs/reuse/selected-methods/manifest.json` stay as they are. Instruction changes are made in the project-written
transport text where each block is sent, and each new acceptance check runs only on instructions carrying its
contract marker. The project-written `CPOS_REGISTER_SCOPE.md` restores 14 registers (D656) when slice S5 lands, and
CP-2G's `rate_increase` is restated over its own forward cash interest (D-C5, amending
`docs/rulings/2026-12-06-cp2a-downside-designation.md`). Selected source revision: the ruling above. Limit: a record
of decisions only; no code, run or model has exercised it.

**Cash conversion bridge and period columns (G-29, G-28; owner, 2026-12-01: the cash conversion ladder starts
from Adjusted EBITDA, and in a year with none from Reported EBITDA, labelled as such ("Start from Reported
EBITDA"); rulings G-28 and G-29 in `docs/superpowers/design-grill/01-ruling-design-grill.md`).** No method text is
newly selected and no method file changed: the selected revisions and hashes in
`docs/reuse/selected-methods/manifest.json` stay as they are, and CP-1's `REF_CP-1_STEPS.md` section 05
(cash flow statement coverage), item 2, already asks for
operating cash flow before and after working capital and the working-capital change. The project-written transport
rules gain `Cash conversion contract G29 v1` in CP-1's pinned instructions. CP-1's Coverage data gains
`working capital` in the issuer's money unit, and its `T4.5 Cash flow statement` is asked for the bridge rows
`Cash Interest Paid` and `Cash Taxes Paid` (amounts paid), `Change in Working Capital`, `Other Operating Items` and
`Capital Expenditures` (signed cash flows), `Net Cash from Operating Activities` and `Free Cash Flow`; a step the
sources do not state is written `Not supplied: <reason>` and nothing is computed to make the bridge add up. On a new
launch's CP-1 answer a reconciliation check reads Adjusted EBITDA less cash interest and cash taxes, plus the change in
working capital and other operating items, against operating cash flow, and operating cash flow plus capital
expenditures against free cash flow, within 0.5 of the unit (approved, ruling C-P1, 2026-12-02). A difference is recorded as
a flag naming both totals and never rejects the answer (flag-only for this redo, ruling C-P1, 2026-12-02). A statement written in thousands is
scaled exactly to the money unit; a row in another unit or currency leaves the period unchecked. The check never reads
Reported EBITDA, does not run for a period with a gap or without Adjusted EBITDA, and never runs on a retained,
resumed or CP-8 prior read. CP-1's period rule asks for quarterly statement columns where the
sources hold them, keeps LTM out of statement column headers, and writes every period stated, LTM included, in the
Period table and Coverage data with its period kind and end date; no column is padded.
The transport rules also gain `Capital structure contract O9 v1` in CP-1's pinned instructions (O-9 as
revised, rulings C-O9, C-R19, 2026-12-02): Coverage data gains `enterprise value`, `enterprise value basis` (`book
value` or `market value`), `enterprise value date`, `equity value`, `equity value basis` and one `share of EV
(<Facility>)` per Facility of `Chart data: debt stack`, written once under the period ending on the Period table's
latest End date; enterprise and equity value only as a source states them, else `Not supplied: <reason>`; a share
CP-1 works out has a Basis starting `Worked out from` that names the stated enterprise value and the facility's
stated amount, each as written. Nothing is computed downstream.
Earnings changes (CP-1B) gains the pin `Period columns contract G28 v1` in its pinned instructions (ruling C-P2):
its T4.4 check pairs each period kind at that kind's own latest year, the fiscal-year pair (a bare or calendar year
included) governs the YoY column, and quarter and LTM comparisons go in T4.6 and `Chart data: prior and current
results`; an answer under earlier instructions keeps the earlier pairing, in the launcher's check and in the
recorded method checks. Forward credit model (CP-2G) gains one sentence only (rulings C-S7-3, C-R17): a flow stays
under the fiscal-year column and a balance may sit at a quarter end; `_check_flow_period` is unchanged, and its
existing acceptance of an LTM flow base stays (C-S7-7) although no CP-1 statement column is headed LTM. A previously pinned run keeps its
original contract (`Coverage data contract R06 v1`). Selected source revision: the rulings above. Limit: offline
proof only; no model has read this text.

**Redo handoff contract, 2026-12-01.** The owner’s Redo ruling and specification select written
leads, gap severity and typed Coverage rows for Financial foundation, Business & governance,
Earnings changes and Earnings quality. CP-1C retains its selected peer-range method. The
archived Deploy V and later method bytes stay pinned to the existing revisions and hashes in
`docs/reuse/selected-methods/manifest.json`. The project-written transport rules
`Reader metadata contract R06 v1` and `Coverage data contract R06 v1` are versioned in each
module’s pinned instructions. A previously pinned run retains its original acceptance rules.
This changes the output contract. The analytical methods and their source selections remain
as recorded below.

**R07 forecast lines.** CP-2G keeps the selected method revision `0337a01d8379` and its
deterministic forecast checks. CP-OS's prompt adds the downside copy contract (`CP-2G downside copy contract v1`: `downside_shock` copies CP-2A's T2DS.1 `Downside` row, per docs/rulings/2026-12-06-cp2a-downside-designation.md D3); the selected method revision `0337a01d8379` stays unchanged. `Forecast lines contract R07 v1`, pinned in new CP-2G
instructions, adds a written line per forecast case and fiscal year with its basis or gap
reason. The exact calculation record carries those lines in the handoff's currency and scale.
The calculation's FCF proxy still has its existing definition and is stored in the computed
outputs. Publication supplies the written statement with case and fiscal-year coordinates for
the Forecast reader. CP-2G's `Coverage data contract R07 v1` carries base and downside
leverage and interest cover for the first two forecast years, including explicitly reasoned
gaps. Acceptance reconciles each stated ratio with the forecast calculation of the same inputs
block, rounded half up to the stated places and at least two. Downside is the stress case,
else CP-2G's own downside drivers. These transport changes follow Redo §3.2 items 3–4.

**R07 liquidity and refinancing.** CP-2D retains selected revisions `dfff264` and `592ee83a`
and hashes `4f5bb9fa7505` and `2e03ebd53839`. CP-3C retains revisions `c4d2e35` and `dfff264`
and hashes `eac3b117d9e1`, `29b5949a9acf` and `13a2525bee2a`. The Coverage contract
records the liquidity assessment's runway, FCF / debt and cash conversion, and CP-3C's
24-month maturities, maturities over liquidity and written LME likelihood. The split-cell
contract gives CP-3C a `Path | Feasibility | Likelihood` table. Direction, evidence and
qualifications stay in T3D.6. This implements Redo §3.2 items 3 and 5 for these two modules.

**R07 Fundamental credit and Downside.** CP-2 retains revisions `b57a344` and `99069f83` and
hashes `0b419cb292a5` and `9200f6b0ab97`. Coverage keeps the 17 T2.13 levels and explicit gaps.
CP-2A keeps the stress design revision `5c6e61b` (`d2e4d1c1e40e`) and its selected step references
recorded below. Coverage identifies each T2DS.1 case at its static assessment period and carries
the written net leverage, interest cover and signed FCF / debt. The handoff retains the written
fraction or percent unit. This implements Redo §3.2 item 3 for these modules.

CP-2A designation (prompt addition, CP-OS): T2DS.1 carries a `Designation` column (`Control`, one `Downside`, the rest `Sensitivity`), added to CP-OS's CP-2A prompt and checked by the launcher. Source: `docs/rulings/2026-12-06-cp2a-downside-designation.md`. Stress design revision `5c6e61b` stays the selected method; its files are unchanged.

**R07 Ratings & triggers.** CP-2H retains revisions `b57a344` and `115f664`, with the
selected skill and reference hashes `19c0a304a1dc` and `375615b8f373`. Coverage carries the
written rating, outlook and effective action date per current agency and rated scope. The
notch distance needs a separate explicit statement in the rating register. Financial metric
headroom and differences between agencies keep their existing definitions in the handoff.

**Historical recommendation methodology, 2026-11-25 (owner; `docs/rulings/2026-11-25-deliverables-and-recommendations.md`):**
an owner-supplied method, not selected from Deploy V or a later project, so it has no source
revision. The selected methods already hold related scorecards and views, which stay as they are:
CP-2's T2.7 financial profile scorecard (not written in this transport), CP-3's anchored 1–5 issuer scorecard (T3.3) and CP-6's
Overweight / Neutral / Underweight bias. How the new proposal relates to them is open.
`docs/methodology/portfolio-recommendation.md` holds it: the owner's Risk Rubric (17 factors, five
levels each, Probability of default dropped), an equal-weight Credit Score with a floor, valuation
bands against a reference bucket's median, a 5×5 table and per-portfolio limit caps. CP-2 will
write the factor scores; the roll-up, bands, table and caps are to be deterministic code. The
proposed recommendation is the one ruled exception to "Delivery adds no analysis" and is labelled
proposed until the analyst confirms; whether that exception's wording also covers the valuation
score and limit caps, which no module writes, is open in the ruling. The add-back split behind
Adj. EBITDA is read from CP-1D, not re-derived. Scope: documentation only; CP-2's instruction is
unchanged. The owner closed the two rubric gaps on 2026-11-25 ("fix"); the valuation band
edges stay open in that document.
Not verified: any of it in code or in a run; the rubric text against the owner's image.

### R-VAL — Credit score and cohort valuation

The owner selected this replacement for the shared cohort output in the Master Completion
Specification, Revision 3 §2.3 (22 December 2026). The decision uses the existing CP-2
[17-factor scorecard](src/deploy_workflow/cp2_scorecard.py) and approved 5×5 recommendation table.
Its source is the owner's Revision 3 decision, with no predecessor method revision.
[Active policy](docs/rulings/ACTIVE-POLICY.md#r-val--credit-score-and-valuation) · [Historical methodology](docs/methodology/portfolio-recommendation.md)

- **Credit Score.** Take the equal-weight mean of scored factors and round exact halves toward
  the weaker level. A scored Liquidity or Maturity profile of 5 sets a floor of 4. `Full` requires
  at least 12 scored factors and both core factors. `Provisional` applies at any deal stage when
  at least 8 factors are scored and either the count is below 12 or a core factor is absent. Apply
  the floor to any scored core factor, name unscored core factors and badge any proposed call.
  Below 8, the Credit Score is `Not Scored` and the call is withheld.
- **Shared cohort.** Match currency, rating bucket (`IG`, `BB`, `B`, `CCC`), seniority bucket,
  `asset_class` (`loan` or `bond`), spread measure and tenor band. Keep OAS (`oas`), Z-spread
  (`z_spread`), loan margin (`loan_margin`) and discount margin (`discount_margin`) separate.
  Exclude every subject-issuer tranche. Take one tranche per peer issuer by largest outstanding
  face in USD, then nearest tenor to the subject, then ascending ISIN or FIGI. Use the median of
  those representatives. Withhold at `n < 3`. At `n = 3` or `4`, show `Indicative (n=3)` or
  `Indicative (n=4)` and permit a badged proposed call.
- **Market inputs.** Use directly supplied bond OAS or Z-spread. Withhold absent bond spreads
  pending an approved bond-price conversion method. For primary loan talk, require `tenor_years > 0`
  or return `Withheld (Invalid Tenor)`. Calculate exact Decimal effective discount margin in bps
  as `coupon_margin_bps + ((100 - price) / min(tenor_years, 3.0)) * 100`. Evaluate both the tight
  spread at the high price and the wide spread at the low price. When the endpoints straddle
  bands, evaluate the 5×5 table at both and show the resulting call range. Use `Indicative (Talk)`
  for talk, or a combined badge such as `Indicative (n=4, Talk)` for a sparse cohort with talk.

Apply the following inequalities to the unrounded difference `d = subject spread − cohort median`
in basis points. Round only for display.

| Difference | Valuation |
| --- | --- |
| `d > +100` | Very Cheap |
| `+40 < d <= +100` | Cheap |
| `-40 <= d <= +40` | Fair |
| `-100 <= d < -40` | Rich |
| `d < -100` | Very Rich |

Keep `instrument_proposal()` for the existing portfolio calculation. The new
`cohort_instrument_proposal()` returns the uncapped per-tranche valuation and proposed call.
An explicit `apply_mandate_cap(proposal, mandate)` step can return the adjusted call, shown
alongside the uncapped call. Delivery retains both the proposed label and the input provenance.
Scope is the policy decision. Implementation and proof belong to the later `R-VAL` slices.

**Presentation selection, 2026-11-11 (owner; `docs/rulings/2026-11-11-reader-and-issuer-report.md`):**
the reader layer of `docs/reuse/selected-methods/CANON_SHARED.md` (its reader-facing research
layer and credit-research reading order, in `CP_AB_EXPORT_SPEC.md`) is selected for every module
that writes prose, not only CP-2. Its rule that raw source locators belong in the appendix
applies: locators sit in each paragraph's Basis line, tables' Source columns and `## Sources`,
never in narrative sentences. Where its opening H3s differ from the ruling's fixed passage
headings, the ruling governs. Data modules (CP-0/CP-PARSE, CP-1, CP-1C) owe only the bottom
line. The CP-2-only reader scope of 2026-11-05 and the delivered report renderer are superseded:
the issuer library shows each run natively. Not yet in the code; the findings below are unchanged.

**Live execution adaptation, 2026-11-05:** reuse cp-os `b57a344`'s `SourceTools`,
bounded module loop and atomic handoff edits in the existing final-workflow
CP-OS exchange. Retain final-workflow `54a88165`'s selected analytical instructions,
registry planning, source/handoff checks, provider adapter, conservative durable
budget and report/HTML Model/chart/calculation-JSON delivery. Only observed live
failures justify the heading feedback, governance-row validation, current module
role context, seeded repair identity and row-ID delivery selector changes.
This transport choice does not import cp-os's old CP-8, memo or workbook duties.
The [campaign record](runs/cpos-sol-medium-20261105/verification.json) separates
module proof, fresh orchestration and retained broader-pathway regression scope.

**Observed source and instruction corrections, 2026-11-05:** compare contractual
dates with the issuer's fiscal calendar before declaring a maturity conflict.
Inspect the MD&A debt/liquidity tables as well as the financial notes; an
unsuccessful phrase search is not evidence that a date or facility attribute is
absent. TDG's annual PDF pages 43 and 46 explicitly place November 15, 2027 in
fiscal 2028, so the previously alleged conflict with the fiscal-2027 bucket is
withdrawn. Pages 45–46 also supply letters of credit and exact reported maturities.
CP-5 must assess presentation against the instructions actually sent to each
producer, including explicit numeric-cell conventions. These observed corrections
and the affected live repairs are tracked in the
[remaining-module campaign record](runs/cpos-sol-remaining-20261105/verification.json);
they supersede contrary historical review findings without altering source files.

Current user correction: CP-MEMO is replaced by the actual deliverables assembled
from analytical handoffs. The historical catalog/Word findings below describe
the imported projects; they do not require another memo module in this version.

Current source-choice ruling: use an alternative issuer or older real source to
prove function when the current case lacks access. Preserve issuer/date and
outdated-evidence labels; do not require every module to wait for TDG's missing
inputs. Isolated functional evidence is distinct from complete current underwriting.
The April 2024 Ford Otosan case applies this ruling to ratings, funding intake,
evidence assurance and a bounded committee debate. In that case the broader
CP-5/CP-6 questions are retained alongside later support/contradiction and
action/market guardrails. Same-numbered registers have different meanings in
later runtime contracts; no automatic binding or native acceptance is implied.
Exact selected revisions are in the case's verification data. The historical
whole-system findings below remain a baseline, not the current execution ledger;
current progress is recorded in VERIFICATION.md.

**Initial CP-OS integration (before the live campaign above):** the current user's active-orchestrator ruling is
now implemented for a bounded local handoff snapshot. CP-OS reuses the existing
registry planner, single-writer control and separate Markdown delivery adapter;
it retains/checks responses, supplies current handoffs, bounds repairs and verifies
the populated publication. Actual retained TDG replay and no-execution resume are
recorded in VERIFICATION.md. This is deterministic infrastructure proof, not a
new model/native run or general/full-pathway qualification. The navigation-only
finding in the historical whole-system review below describes the imported base.
The subsequent host case adds a fresh CP-2 answer from an actual CP-OS request,
checked against current supplied handoffs and consumed by separate report delivery.
Checked CP-0/CP-1/CP-1A answers are reused with explicit source/upstream bindings;
they are not rerun for internal contracts or relabelled fresh. No analytical-method
change was justified by that answer. The subsequent retained-handoff case connects
the existing Model builder to CP-OS and the separate delivery adapter: the report,
HTML Model, charts and calculation JSON are verified as one publication without
another analytical execution. Its explicit selectors support the checked annual
USD-million layout; quarter/conditional tables retain their original scope.
Broader/native publication remains separate. Excel is ingestion-only.

**Active CP-8 integration:** CP-OS now supplies complete pinned prior/current
delivery bundles to the actual host model through its existing exchange and
publishes the checked seven-dimension comparison separately. The selected TDG
case finds unchanged narrative analysis plus added Model delivery; it justifies
no issuer-analysis repair or confidence upgrade. This uses the user's current
deliverable-comparison definition, without the imported decision-ledger or
three-case calibration gate. That older native owner remains historical code,
not the active CP-8 route. Evidence and exact revisions are in
runs/cpos-tdg-comparison-001/verification.json.

**Observed CP-0/CP-PARSE source-quality case:** the historical Erste spreadsheet
pack now exercises the broader preparation, representation and checked-package
duties before actual CP-1 consumption and HTML delivery. Exact extraction exposed
numeric differences between original workbook cells and the issuer's PDF; the
parser preserved the original values. The method already requires source
conflicts, fidelity and consumer-specific restrictions, so no analytical-method
rewrite or blanket rescaling was justified. Selected matching workbook values
and separately sourced PDF values remain distinct. Exact method copies and
bounded evidence are recorded in runs/erste-parse-2024-001/verification.json.

The TDG executed-notes case retains CP-4's broader interpretation questions and
later strict threshold/definition safeguards. Actual source comparison justified
one special-consent qualifier repair in the answer and one narrow parser refusal
fix for fractional-percent formats. It did not justify another legal framework
or claim that CP-4A/4B/4D had run. Those aliases' additional capacity, structural
and intercreditor duties remain explicit proof obligations.

Those additional duties now have separate dated cases in VERIFICATION.md:
LMI's 2014 executed ICA supports an actual structural/control map and onward
recovery intake; ARCC's FY2024 report plus executed base/supplement support a
positive CP-4A published-coverage cushion consumed by a focused CP-6 challenge.
The broader CP-4B/4A questions are retained in combined functional views with
exact selected revisions archived. A BDC asset-value test exercises a different
legal definition from an industrial EBITDA basket; its success cannot qualify
all basket families. No method rewrite was justified by those answers. Recovery
intake does not qualify a numerical waterfall. Full/native/current scope remains
separate from these bounded source-backed functions.

The Frontier June 2020 disclosure case adds positive numerical CP-4C evidence:
source-defined net pledged allocations, HoldCo deficiency payouts, changing
pool-specific marginal rank and a separate plan EV/equity bridge, actually
consumed by CP-3's recovery phase. Preserve the broader restructuring questions
and claim/entity safeguards instead of forcing these facts into the later
single-EV/balance-sheet claim slice. This validates bounded documentary scenario
arithmetic/communication; independent valuation, every-entity legal reconciliation
and price-based preference are separate unproven functions. No production or
analytical-method rewrite was warranted by its first checked answer.

The FY2024 peer case now exercises actual CP-1C selection/alignment, reported
operating/cash ratios, a separate finance-lease bridge, strict-N statistics and
outlier sensitivities, with actual CP-2 consumption and report delivery. Keep
the broader questions and later definition/provenance safeguards: the observed
repairs were one over-specific extraction phrase, one missing retained evidence
passage and literal delivery-input boundaries/date labels. They do not justify
rewriting the analytical method or building another statistics/renderer layer.
Peer selection remains unverified judgment even where audited financial facts
are corroborated; no normalized industry ranking follows. Missing market/EV
inputs leave positive valuation function open, rather than passing it on a gap.
Exact selected revisions and bounded evidence are in the case verification data
linked from VERIFICATION.md; historical review classifications below remain dated.

The ARCC historical market case now exercises CP-3D's broader evaluated-price,
convention, benchmark, call, loss-model and sensitivity questions with actual
onward CP-3 intake. Keep that breadth rather than forcing fixed bonds into the
later floating-loan simple-discount slice. The actual source distinguishes fixed
noteholder coupon from issuer hedge-adjusted cost and leaves clean/dirty basis
unresolved; those are material analytical inputs, not formatting details. Reuse
the existing low-level PV/yield math for explicit conditional flows while retaining
the higher-level helper's dated/convention refusal. General dated production
input support and exact market qualification remain separate work. One erroneous
narrative price-difference phrase was repaired; no broader method/code rewrite
was justified. Full CP-3 fundamentals/selection/portfolio do not pass merely
because the new map has been consumed. Current evidence is in VERIFICATION.md.

## Whole-system review: instructions, outputs and delivery

Reviewed 2026-11-04 with six parallel reviewers, explicitly authorized by the user
for this review. Findings were consolidated here, including corrections where old
draft labels conflicted with current owner code and later execution records.
No product code or historical run was changed; no new provider call was made.

**Result:** substantial reusable analytical and rendering code exists. The requested
system is not yet connected: CP-OS remains navigation, delivery consumes internal
records rather than module Markdown, and the retained real-issuer chain stops when
CP-1A's model answer is submitted. Most later modules have synthetic execution or
fixture evidence, not retained model answers on issuer sources.

### What the system does versus the requested workflow

| Requested behavior | Observed behavior | Smallest justified change |
|---|---|---|
| CP-OS orchestrates the analysis and delivery. | `owners/cpos.py` explicitly implements navigation, without an owner step. `run_pathway` and `OwnerWorkflow` already do execution and ordering. | Adapt the existing runner into the requested CP-OS role; reuse its execution work. |
| Modules pass readable Markdown handoffs; delivery reads them. | Module outputs are stored as typed facts/claims, and downstream/report adapters consume fixed internal views. The reconstructed CP-1 Markdown has not been consumed. | Connect the actual handoff content to the existing selected report components. Preserve values, definitions, evidence and limitations. |
| A useful model answer reaches the next module. | The historical CP-1A submission was rejected as a CP-1 `FinancialBinding`. The selected code already has a financial-only expansion guard. | Reuse and verify that correction against the retained response, then demonstrate settlement and downstream use. Do not build the same fix again. |
| Populated deliverables establish completion. | Bounded synthetic Model/chart/report output exists. The real TDG run has no completed report. Full presets and renderer scopes do not all match. | Use the existing scope that matches the first requested deliverable, and connect the necessary handoff adapter. Extend scope only for sections actually requested. |
| Declared outputs describe capabilities honestly. | CP-MODEL means HTML/calculation JSON here; CP-MEMO describes Word but lacks its own located runtime owner. Some aliases denote broader work than the implemented slice. | Identify the existing exporter for each requested format and expose actual scope; a catalog entry alone is not an implemented deliverable. |

### Evidence coverage, module by module

**R** = retained real-model answer on issuer sources. **S** = synthetic authored
submissions, fixtures and/or deterministic integration evidence; no module answer
was found in the inspected live-call corpus. **D** = deterministic infrastructure,
which is assessed by its input/output behavior rather than model authorship.
An S classification does not mean the code is absent or that the model failed.

| Module, including aliases | Best evidence and observed result | What to retain or change |
|---|---|---|
| CP-0 / CP-PARSE | R. TDG sources classified; CP-1 allowed with limitations and consumed the result. | Keep readiness analysis; identify examined coverage and targeted next actions. |
| CP-1 | R. Correct selected financial/quantity outputs, restricted settlement; readable reconstruction now contains 280 retained cells. | Verify the existing unfinished OPEX helper, handle instants correctly and assess warnings for the requested use; see the detailed review below. |
| CP-1A / CP-2C | R. Complete requested register categories in the response; five credit translations; no settled head in that historical run. | Verify the selected code's existing binding correction. Sampled quotes are source-grounded; a full analytical pass is not claimed. |
| CP-1B | S. Earnings delta owner/components and synthetic Q3-to-Q4 examples. | Keep unit and missingness rules; test real period comparability before treating the equal-duration slice as general earnings analysis. |
| CP-1C | S. Peer normalization/comparison and connections exist over invented peers. | Retain calculations; peer selection/comparability quality is unmeasured. Treat limited metrics and policy thresholds explicitly. |
| CP-1D / CP-1E | S. Earnings-quality owner and connection tests over a synthetic management bridge. | Retain reported/adjusted distinctions; actual add-back judgments remain unverified. |
| CP-DR | S. Supplied research evidence, stored briefs and literal dossier submissions exercise the owner. | Describe this as research over supplied evidence/URLs. Open-ended source discovery is not demonstrated. |
| CP-2 | S. Credit-synthesis implementation and authored examples; real TDG run stopped before this module. | Retain evidence-to-credit reasoning. No actual CP-2 answer supports a method rewrite. |
| CP-2A / CP-2B | S. Static-period stress calculations; downstream CP-2G can consume the scenario. | Label static stress scope; liquidity/refinancing analysis requires the relevant other modules. |
| CP-2D | S. Liquidity owner, settlement/readers and synthetic cash/runway examples. | Reuse the bridge; preserve foreign-currency and unavailable-facility limitations. |
| CP-2E / CP-2F | S. Rate/hedging sensitivity owner and restricted quote-based inputs. | Keep assumptions explicit, including rate-floor/data limits. Substantive downstream use needs proof; status-only inheritance is insufficient. |
| CP-2G | S. Three-year annual base/downside calculations and upstream bindings. | Explicitly disclose no new borrowing/refinancing and combined tax/working-capital assumptions; do not describe the slice as a full financing model. |
| CP-2H | S. Current owner-core route exists and is imported; synthetic agency/forecast cases. | Retain implemented trigger checks. The old generic-registry failure is not a current missing-owner defect. |
| CP-3 / CP-3A / CP-3B | S. Relative-value owner and report prose exist; synthetic one-instrument example. | Do not equate a trivial single-instrument fixture with validated security selection. Wider comparison remains unproved. |
| CP-3C | S. Refinancing owner consumes CP-2D in scripted tests. CP-OS sends it the Deploy V skill in `relative_value`, `covenant_refinancing` and, from 2026-11-15, the full credit assessment (`credit_snapshot`, with its required CP-2D); offline proof only for that pathway. | Preserve resource/funding calculations; optional stress/legal/market analysis is only partially consumed. |
| CP-3D | S. Market-risk owner and report mapping exist over invented dealer quotes. | Retain observed-versus-indicative distinctions; unsigned numeric inputs limit negative-rate/spread cases. |
| CP-4 / CP-4A / CP-4B / CP-4D | S. Current legal owner has executed synthetic positive/gap/definition cases. | Keep clause/definition evidence checks; actual legal interpretation quality and onward use remain unverified. |
| CP-4C | S. Scripted waterfall runs bind CP-2A, CP-2G and CP-4. | Preserve scenario and priority assumptions. Synthetic recoveries are not issuer recovery conclusions. |
| CP-5 / CP-5A | S. Synthetic support judgments exercise settlement; targeted tests passed in this review. | Separate mechanical checks from model assessment of support/contradiction. That judgment quality is unmeasured. |
| CP-6 / CP-6A | S. Committee owner, renderer and promotion-test path exist; authored Neutral/Medium and no-market-evidence examples. From 2026-11-15 CP-OS asks CP-6 for CP-6A's registers (T6E.4, T6E.6, T6E.7, T6E.11) and its posture section and checks both; offline proof only. | Keep action bias separate from confidence. Do not claim full historical bull/bear/committee breadth from the shorter slice. CP-6A's sizing rests on mandate and exposure data; from 2026-11-15 the full assessment asks for the portfolio workbook as `portfolio_decision` does, and the launcher checks its sums and values first. |
| CP-8 | S. Current code and targeted tests confirm the single-decision pathway. | Calibration needs three decisions, but this step accepts one; outcomes are always Interim. Narrow the capability description or extend inputs if full calibration is requested. |
| CP-L10 / CP-L20 / CP-L23 / CP-L30 / CP-L40 | S. Executed synthetic change-screen owner; only TL10.1–TL10.5 produced. | Expose the bounded screen. The other aliases do not establish their full historical analytical coverage. |
| CP-MODEL | D. HTML/calculation JSON and bounded synthetic Model/chart delivery evidence. | Reuse HTML Model, charts and calculation JSON. Workbook output is excluded; Excel is an analytical input format only. |
| CP-MEMO — replaced | Historical catalog describes editorial Word consolidation. | Current user instruction replaces this module with the actual deliverables assembled from handoffs; no separate memo analytical execution. |
| CP-OS | D. Navigation implementation, with execution handled elsewhere. | Connect the existing runner to the requested active orchestration role. |

This covers all **25 catalog entries and 16 aliases**. For the exact primary corpus
`Deploy Workflow/artifacts/model-testing`, the inventory found 21 call logs and
21 run records. The 527 call records name CP-0 (168), CP-1 (353) and CP-1A (6),
including tool turns, repairs and failed attempts. They are not 527 successful
module executions. None names any of the other 19 analytical modules. Searches
of DEPLOY VII probes and owner execution/test records supplemented that inventory;
this is not an assertion that no response exists anywhere in every old worktree.

### Concrete checks behind the findings

- **CP-1A output:** the retained raw response `8ff77228…-5.json` contains the
  requested sources, company, business lines, owners, drivers, transactions,
  events, governance, capital allocation, acquisitions, disclosures, translations,
  conflicts, gaps and consumers. Sampled statements about aftermarket contracts,
  cost recovery and dividend financing match the frozen source spans on pages 13
  and 42. The binding crash follows the response, before settlement. Evidence:
  [raw answer and instructions](</Users/USER/Documents/Deploy Workflow/artifacts/model-testing/issuer-pdf-20261103/issuer-pdf-sol-medium-tdg-fy2024-20261103-80aeb7a0e7/raw/8ff77228a09b5832ab0cd4e1d24e1784d08830f55e7460775c328aa1a63d2aa2-5.json>)
  and [run outcome](</Users/USER/Documents/Deploy Workflow/artifacts/model-testing/issuer-pdf-20261103/issuer-pdf-sol-medium-tdg-fy2024-20261103-80aeb7a0e7/run.json>).
- **Synthetic examples, not model conclusions:** the CP-2D case ends with 20m cash,
  10m headroom and no funding gap; CP-3C applies 10m resources to 50m debt and has a
  40m refinancing need; CP-3 prefers its only available instrument. These are useful
  deterministic cases, but their analyst inputs were authored in advance. See
  [CP-2D expectations](</Users/USER/Documents/Deploy Workflow/cases/cp2d-owner/expected.json>),
  [CP-3C expectations](</Users/USER/Documents/Deploy Workflow/cases/cp3c-owner/expected.json>)
  and [CP-3/6 literal submissions](</Users/USER/Documents/Deploy Workflow/cases/cp3-cp6-owner/submissions.json>).
- **Current code outranks stale prep notes:** CP-2H is registered through
  `OwnerSpec`/`owner_core` even though an old case note reports no generic live step.
  CP-3 report prose exists despite older omissions. Later owner ledgers demonstrate
  synthetic executions for legal/research/Lite modules whose preparation manifests
  still say draft or not executed. See
  [owner dispatch](</Users/USER/Documents/Deploy Workflow/src/deploy_workflow/owner_workflow.py>),
  [report mapping](</Users/USER/Documents/Deploy Workflow/src/deploy_vii/report_view.py>)
  and [execution ledger](</Users/USER/Documents/Deploy Workflow/work/build/ledger.md>).
- **Reuse existing corrections:** selected commit `2c809379` and the local import
  already guard `expand_unit_maps(... _fin(binding) ...)` with membership of CP-0/CP-1;
  other modules pass through without financial binding conversion. This addresses
  the route implicated by the historical CP-1A error, but the retained answer has
  not been shown settled under that correction. The local
  [OPEX composition helper](src/deploy_vii/expense_composition.py) and calls from
  `financial_adapter.py` / `statement_validation.py` also already exist as unfinished
  earlier work. Their presence is not qualification; verify these candidates instead
  of commissioning duplicate implementations.
- **CP-8 limit is in current code:** one `decision`, three required for calibration,
  and unconditional Interim output. This is a contract/capability mismatch that
  can be established without alleging model failure. See
  [CP-8 owner](</Users/USER/Documents/Deploy Workflow/src/deploy_workflow/owners/cp8.py:345>).
- **Delivery proof is bounded:** the
  [CP-1 chart acceptance](</Users/USER/Documents/Deploy Workflow/docs/CP1-CHART-ACCEPTANCE.md>)
  demonstrates a populated synthetic slice. It does not prove real-issuer delivery
  or Markdown-input assembly. The actual
  [CP-OS code](</Users/USER/Documents/Deploy Workflow/src/deploy_workflow/owners/cpos.py:1>)
  and [scope selector](</Users/USER/Documents/Deploy Workflow/src/deploy_workflow/owner_rendering.py:579>)
  establish the remaining boundary differences.

One reviewer ran four focused synthetic checks successfully (1.51s): CP-8's two
settled-table cases, its pinned-head reader check, and CP-5 entry settlement.
Exact command in the Deploy Workflow checkout:
`.venv/bin/pytest -q tests/test_owner_cp8.py::test_closed_run_settles_restricted_with_the_expected_tables tests/test_owner_cp8.py::test_d3_the_reader_exposes_the_pinned_head_and_claims_no_consumption tests/test_connect_cp5.py::test_g1_entry_settles_cp5`.
The longer CP-6 promotion test was not run. These results verify selected execution
mechanics, not model judgment or the unfinished final-workflow build.

### Decisions supported by this review

1. Preserve the reusable modules, calculations, source checks and renderers. The
   evidence does not support another system-wide methodology rewrite.
2. Verify the existing CP-1 OPEX candidate and selected CP-1A binding correction;
   resolve the remaining date/readiness issues, then prove actual output is retained
   and consumed. Do not discard the source-grounded answer because the historical
   transport failed, or rebuild a correction already present in the selected code.
3. Connect CP-OS and the separate handoff-reading delivery process using existing
   execution/export code. The first proof is one populated requested deliverable
   assembled from those handoffs, with its figures and limitations checked.
4. For each later module, obtain one retained model answer on the intended issuer
   evidence and compare it with that module's instructions before making
   performance-based methodology changes. Multiple reviewers can work in parallel;
   each proposed change still needs module-specific output evidence.
5. Correct capability descriptions now: supplied-evidence research, bounded Lite,
   annual forecast assumptions, shorter committee challenge, and one-decision
   interim post-mortem. Broader scope is a separate product decision, not an
   inference from test counts or module names.

Source anchors: Deploy Workflow checkpoint `9f925b2bfe7aaf82d29be610c85318e9c8b8880d`;
selected imported chain `2c809379cbba508888b7fbe28ee14eac5a294bbf`. Earlier method
versions and per-module source differences remain documented below. This review
does not qualify all calculations, all historical branches or a complete issuer run.

## Detailed CP-1 output review

Reviewed the same retained TDG live run `80aeb7a0e7`: the exact source-context and
financial instructions, both financial submissions, expanded statement cells,
stored narrative/readiness, filing text and downstream assessment code. No new
model or provider run was made. The earlier independent 280-cell review was reused
as bounded evidence; this session checked selected rows and three expense bridges
directly, rather than claiming a second independent audit of every cell.

**Readable output:** [CP-1 Markdown handoff](handoffs/tdg/CP-1.md). It reconstructs
all 280 retained primary-statement cells across 103 rows and all nine stored
narrative claims, with 31 internal fact references resolved. It is labelled as a
reconstruction, not a fresh model response or complete CP-1 qualification. No
downstream module has consumed this Markdown yet.

| Instructions / source requirement | Actual result | Finding and smallest change |
|---|---|---|
| Retain source values and distinguish quantity types. | FY2024 revenue 7,940, cash 6,261, selling/admin 980 and intangible amortisation 161 USD millions; EPS 25.62 USD/share; weighted shares 57.8 million. The selected values and quantity types agree with pages 105–109. | Preserve this extraction behavior. The model supplied row mappings; Python expanded the source values. |
| Use source-supported fiscal periods. | Annual FY2024 scope is 2023-10-01 to 2024-09-30, as explicitly stated on page 3. | No annual-date correction is justified here. Separate quarterly-period issues from other runs are not evidence against this response. |
| Balance-sheet observations are instants. | The first submission was refused for two missing start-date limitations. The second changed only those two explanation strings: no numbers, mappings or dates changed. | Treat an instant's absent start as not applicable in the adapter. Do not spend a model repair explaining a structurally correct instant. |
| Produce the financial inputs required by the selected method and reconcile them. | Selling/admin and intangible amortisation are retained separately, but all five canonical `opex_including_da` account rows are missing. | Preserve extraction. Add an explicitly calculated expense bridge using the complete source expense block, with source lineage; this is also an adapter capability, not something prompt wording alone repairs. |
| Assess downstream use with relevant limitations. | The model says reported revenue/cash support a narrow summary, but the code marks CP-1A and CP-2 not_ready with 1,345 and 1,339 unassessed warning IDs. | Judge the requested use and group repeated consequences by cause. Keep substantive restrictions; do not equate completion of every warning-ID classification with financial accuracy. |

The three expense checks are independently reproducible from page 106:

- FY2024: 980 + 161 = **1,141**; gross profit 4,672 − 1,141 = operating profit **3,531**.
- FY2023: 780 + 139 = **919**; 3,842 − 919 = **2,923**.
- FY2022: 748 + 136 = **884**; 3,099 − 884 = **2,215**.

These are calculated operating expenses below gross profit, excluding cost of
sales, not printed subtotals or total company costs. They appear separately in
the reconstructed handoff as this review's calculations; the original model
submission and historical records remain unchanged.

The readiness input contains **1,352 warnings, all WARN**, including 579 source-audit
entries, 200 KPI-evidence entries and multiple propagated forms of missing inputs.
These are not 1,352 independently missing source documents. Both consumers have
zero BLOCK gaps and no unassessed requirement keys. CP-1A is not_ready because of
unassessed warnings; CP-2 also has a genuinely missing adjusted-FCF requirement.
Removing warning bookkeeping alone would therefore not establish complete CP-2
readiness. The model's narrow-summary permission must not be enlarged into a full
credit conclusion.

The original financial prompt expressly forbids arithmetic, and the submitted
schema has no aggregate-definition field. Asking the model to invent an OPEX source
observation would violate that contract. The next simple execution should allow
tool-calculated values as a separate part of the Markdown handoff. A future adapter
must preserve that distinction instead of trying to accept the calculation as a
direct source observation.

Prepared [targeted CP-1 instructions](prompts/CP-1.md). They cover reported versus
calculated values, expense reconciliation, instant dates, relevant downstream
restrictions and readable handoffs. They are not wired into the imported runtime
or proved by a new model response. Runtime fixes and a same-input rerun remain
unperformed; there is no claim of full-pathway delivery.

Evidence: the handoff links the raw financial submission, expanded payload and
stored result. Additional findings come from the retained `source_context` response
`9ffffea9…-4.json`, financial submissions `c9e239dc…-3.json` / `-5.json`, the snapshot's
financial repair issues, and readiness stage blob `5c2c6e79…` under that same run.
The operative readiness rule is in
[downstream_readiness.py](</Users/USER/Documents/Deploy Workflow/src/deploy_vii/downstream_readiness.py:313>).

## CP-0, reviewed from actual model output

The working loop is **instructions + issuer files → model output → compare with
instructions and sources → make only the evidenced correction → rerun that module**.
The version comparison below is reference material, not another prerequisite.

**Observed example:** retained Deploy Workflow TDG run `80aeb7a0e7`, November 3,
Sol medium. This is inspection of an existing real response, not a new execution
of the unfinished final-workflow project.

What happened: the model received a source-readiness brief and access to the filing
and run context, searched/read them, and submitted one readiness answer after four
model turns. Python stored its judgments as facts and claims, marked CP-0 restricted,
and wrote `Run CP-1`, `Run CP-1A`, and `Run CP-2`. CP-1's recorded input names that
CP-0 result. The stored handoff in this run is JSON; the requested Markdown-based
CP-OS implementation has not been demonstrated by this record.

Actual model output, selected verbatim excerpts:

> The core statements and audit opinion are present and readable. They support
> reported financial mapping and comparative revenue and cash facts without external estimates.

> Reported closing cash is not automatically unrestricted or available cash; no
> current covenant, pricing or transaction-specific conclusion should be inferred
> from these reported metrics.

| Instruction / intended result | Observed model output | Assessment |
|---|---|---|
| Identify the source, issuer, authority and reporting period from evidence. | Filed TDG annual report; consolidated group; FY2024 with comparative periods; located quotes. | Useful source identification. Exact period normalization remains CP-1 work. |
| Decide which requested work the evidence supports. | CP-1, CP-1A and CP-2 all READY_WITH_LIMITATIONS, with reasons and citations. | The workflow proceeded into CP-1. Missing deal documents did not prevent historical financial work. |
| Explain material restrictions without inventing evidence. | Degraded PDF extraction, unverified visual fidelity, share/EPS unit exceptions, and no supplied current transaction package. | Appropriate limitations. The answer does not claim current covenant capacity or unrestricted liquidity. |
| Make the inspection scope and next action useful downstream. | Read pages 1–5, 103–109 and 157–160, plus search results. Suggested checking original images for ambiguous labels and alignment. | The next action is broad. The answer should name the affected page/topic and recipient; selected-page inspection does not establish a complete filing review. |

The run itself requested typed financial mapping and a revenue/cash comparative
summary. Its narrow CP-2 readiness assessment should therefore not be presented
as proof of a complete fundamental-credit assessment, or blamed on the model for
following that narrower request.

**Recommended CP-0 changes, based on this output:**

1. Keep the substantive readiness method. This example does not justify rewriting it.
2. Make the existing coverage rule explicit in the handoff: distinguish what was
   extracted, what the model examined, and what remains unverified. Each relevant
   unresolved issue should name its page/topic, affected module and next action.
3. Keep accounting cautions such as money versus shares/EPS. Put transport details
   such as `typed-source/1` and `IS` aliases in the adapter instructions, not in the
   analytical handoff. They were requested by this run's context, not invented by
   the model.
4. Pass this readable readiness content to CP-1 as Markdown in the requested
   CP-OS design. That is a handoff implementation change, not a new credit method.

No new methodology rule has been tested yet. The next comparison should show the
same CP-0 output after only these targeted changes; then examine CP-1's actual
financial output. Do not change later modules based on their documentation alone.

Evidence: [exact sent instructions and raw submission](</Users/USER/Documents/Deploy Workflow/artifacts/model-testing/issuer-pdf-20261103/issuer-pdf-sol-medium-tdg-fy2024-20261103-80aeb7a0e7/raw/e074f686e78629948ff718b6d5df48a77e7a346da762654800ee8f701f255c45-3.json>),
[call log](</Users/USER/Documents/Deploy Workflow/artifacts/model-testing/issuer-pdf-20261103/issuer-pdf-sol-medium-tdg-fy2024-20261103-80aeb7a0e7/calls.jsonl>),
[stored CP-0 result](</Users/USER/Documents/Deploy Workflow/artifacts/model-testing/issuer-pdf-20261103/issuer-pdf-sol-medium-tdg-fy2024-20261103-80aeb7a0e7/execution/blobs/ce9afba860666af7f09852c6ffe34e31f5ff1321c63f41c8774eee691b6247f1>),
and [written CP-0 method](</Users/USER/Documents/Deploy Workflow/src/deploy_vii/methods/cp0.md>).

## Earlier version comparison

Reviewed 2026-11-04, in this session, without subagents. Source, history, method
documents and selected implementations were inspected; no provider was run.

**Finding:** Deploy V is the analytical ancestry and the M365 experience reference,
not the version to copy unchanged. The later projects contain important corrections
and additions, but also deliberate reductions of analytical scope. A newer project
name or the shared `deploy-v-r14` label does not establish methodological equivalence.

The recommendation is to reuse the current methods and calculations where they
preserve or improve the analysis, retain the earlier analytical responsibilities
where a later implementation is narrower, and simplify the execution machinery.
This is a reuse decision, not a proposal to rewrite all the methods.

## Versions actually compared

| Source | Inspected revision | What it represents |
|---|---|---|
| Deploy V | `c4d2e356`; retrieval build `a43cb903…` | Distributed M365 skill package; broad analytical instructions and Markdown handoffs. Exact equivalence to the saved screenshots is not established. |
| Deploy V Development/src | Unversioned directory | Alternate, split source layout. Its folder name does not establish that it supersedes the distributed package. |
| caos-databricks | HEAD `dfff264c`; r14 `a14f9051`; corrected r17 `84d83648` | Successive amendments to the vendored Deploy V method and checkers. r14 and r17 are ancestors of this HEAD. |
| caos-databricks r18 | `98aeb796`, including branch `claude/oi-vendor-r18` | Further CP-0 source-page routing correction. Present on separate branches, **not** an ancestor of the inspected HEAD. |
| Deploy VI | `5c491b71` | Ports the r14 fork and introduces explicit house scales; its ADR was amended from a full rewrite to a partial adaptation. |
| DEPLOY VII | `be92508b` | Separates host adaptation from analytical changes, with recorded exceptions and narrower implementations. |
| Deploy Workflow | `9f925b2b`; CP-1 chain `2c809379`; keys branch `d0909abe`; daily slice `bc97854d` | Most recent inspected working method set, plus differing runtime and validation work. These four revisions have identical method-directory and methodology-catalog objects. |
| deploy workflow Codex | `2e3966d9` | Parallel implementation with its own financial and credit methods; not a universal successor to Deploy Workflow. |
| deploy-vii, lowercase directory | `f49845d`, metadata only | Separate October 20 initialization; not evidence of a newer analytical baseline. |

Deploy Workflow's shared method tree is `6f4a3997e7356352898c410cb7a045722aa5bf03`;
its shared catalog blob is `e3f179cd25b1046ef921da1a306e68e150f440be`.
This establishes identity of those documents, **not** identical code or behavior.
Its [contracts still declare `deploy-v-r14`](</Users/USER/Documents/Deploy Workflow/src/deploy_vii/contracts.py:89>),
while individual methods contain later adaptations and CP-DR is dated 2026-10-31.

## Changes that should survive simplification

1. **Financial definitions and source discipline.** The r14 CP-1 reference retires
   the duplicate T4.7 consolidated financial table, keeps all reported periods in
   the normalized statements, distinguishes missing values from inapplicable
   references, separates leases from financial debt, expands facility rate and
   amortisation terms, and adds sourced pro forma adjustments. It also records
   lease/interest cash-flow classification for accounting-basis comparability.
   These are substantive protections, not orchestration overhead.
   See [CP-1 steps and registers](</Users/USER/Documents/Deploy VI/reference/deploy-v-r14/skills/cp-1-canonical-data-foundation/references/REF_CP-1_STEPS.md>).

2. **Clearer handoffs and evidence routing.** r15/r16 repair missing-evidence wording;
   r17 separates ambiguous leverage, market-price and case/period columns and repairs
   checker agreement. r18 requires explicit page ranges for every recipient of a
   page-mapped source. Retain their intent: a filename or a page map is not evidence
   that the model read the entire document. The r18 evidence is the commit's change
   to `vendor/deploy-v/skills/cp-0-source-readiness/references/REF_CP-0_STEPS.md`.

3. **Useful host corrections.** VII distinguishes optional missing inputs from
   required evidence, own findings from inherited limitations, and source readiness
   from missing analytical handoffs. It tolerates PDF quote extraction artifacts
   without permitting arbitrary paraphrase as a quotation. Preserve those behaviors;
   the old leases, status machinery and repeated identity fields are not themselves
   analytical requirements. See [methodology adaptation](</Users/USER/Documents/DEPLOY VII/docs/methodology-adaptation.md>).

4. **New research and valuation content.** Workflow's CP-DR adds a question-led
   evidence dossier and located peer facts; CP-1C adds valuation-basis tables and
   supplies selected multiples to CP-4C. Keep the distinctions between sourced
   facts, user-supplied figures and assumptions. The implemented research mode is
   LOCAL/supplied evidence and user URL intake; its name does not prove autonomous
   research or complete peer discovery. See [CP-DR](</Users/USER/Documents/Deploy Workflow/src/deploy_vii/methods/cpdr.md>)
   and [CP-1C](</Users/USER/Documents/Deploy Workflow/src/deploy_vii/methods/cp1c.md>).

5. **Later financial-input fixes.** The selected Workflow CP-1 chain contains
   quantity-family, source-binding and coverage work absent from older versions.
   Preserve the requirements behind it: money, shares and EPS differ; fiscal
   periods and source identities must remain exact. Importing that code does not
   prove the remaining TDG OPEX and period issues are resolved. Independent TDG
   expected values are reusable evidence, not a substitute for an executed pathway.

## Where “newer” also means narrower or different

These are recorded adaptations, not proof that the older implementations worked.
They prevent us from describing a partial implementation as the complete method.

| Module or concern | Material difference | Consequence for reuse |
|---|---|---|
| CP-1A governance | VII replaces analyst scoring with a fixed most-adverse-dimension rule; one evidence grade becomes translation confidence. Its adaptation log expressly calls these semantic changes. | Do not import these as mere formatting fixes or silently equate confidence with evidence quality. |
| CP-1B earnings | Workflow's three-table contract is much narrower than the earlier earnings pack, and admits a constrained same-kind, equal-duration comparison. | Reuse unit and arithmetic protections; preserve actual fiscal dates and broader comparative reasoning when the requested analysis needs it. |
| CP-1C peers | No calendarisation, no explicit size/rating/sector universe criteria, limited base metrics and no dispersion statistics. Three-peer minimum and 50% median-distance outlier rule are policy constants. | Keep the newer research/valuation additions, but retain explicit peer selection and comparability analysis. Do not present policy thresholds as findings. |
| CP-2A / CP-2E | Static stress screens; the rates implementation has a restricted treatment of floors and assumptions. | Useful screens, not substitutes for forward liquidity, repricing, hedging or refinancing analysis. |
| CP-2G forecast | Three annual years, base/downside, combined cash-tax and working-capital share; no new borrowing/refinancing, quarterly troughs, driver-level downside or mitigation. | Reuse the calculations within their scope. Carry the broader forecasting questions forward; a source or fixture limitation must not become a universal modelling assumption. |
| CP-2H triggers | Narrower rating/trigger coverage; sustained breach duration and agency-adjusted definitions are omitted. | Preserve the distinction between a numerical breach and an evidenced rating conclusion. |
| CP-6 committee | Omits the nine-dimension chair scoring and full bull/bear/resolution columns. Some old table names now hold narrower content. | Reuse `T6-FINAL` for the actual final bias; do not label a risk list as a complete debate-resolution matrix. Preserve substantive challenge and resolution. |
| CP-8 / CP-L10 | CP-8's one-prior-case input cannot meet its three-decision calibration condition. Lite produces only part of the registered Lite table family. | Label these bounded capabilities accurately; catalog entries are not evidence that their full methods execute. |
| House scales | VI has five recommendation levels plus Avoid/N/A. Workflow CP-6 has Overweight/Neutral/Underweight/Insufficient Information, with separate confidence. | Keep the chosen scale explicit. There is no lossless automatic conversion between them. |
| Arithmetic conventions | Workflow's Model cell context uses precision 38 / HALF_EVEN; several Codex financial contexts use precision 50 / HALF_UP, with other contexts for exact operations. | Reuse calculations deliberately and define output rounding; do not assume all forks produce equivalent boundary results. |

Direct references: [CP-1B contract](</Users/USER/Documents/Deploy Workflow/docs/reviews/cp1b-core-contract.md>),
[CP-2G omissions](</Users/USER/Documents/Deploy Workflow/src/deploy_vii/methods/cp2g.md:17>),
[CP-6 mapping](</Users/USER/Documents/Deploy Workflow/src/deploy_vii/methods/cp6.md:9>),
[VI house scales](</Users/USER/Documents/Deploy VI/rbot/rules.json:23>),
[Workflow arithmetic](</Users/USER/Documents/Deploy Workflow/src/deploy_vii/model/_cells.py:24>),
[Codex financial methods](</Users/USER/Documents/deploy workflow Codex/docs/methods/FINANCIAL-METHOD.md>).

There are also plain execution restrictions in later methods: one-decimal ASCII
peer tables, bans on digits in certain prose, fixed synthetic source layouts and
exact internal status formats. These are not credit methodology. Keep evidence,
calculation and missingness checks; replace a restriction when it prevents valid
issuer information from being read or communicated.

## Recommended selection for this project

**Actual Model publication selection:** reuse Workflow's renderer/charts and
Decimal helpers directly on checked handoff inputs, without forging accepted
journal heads or executing another analytical pass for internal contracts. Raw
source tables remain literal; selected numeric calculations carry explicit
quantity/period/scale metadata. Preserve operating EBIT+D&A separately from the
issuer ordinary/As Defined bridge. The TDG case publishes actual HTML/JSON/charts
with source-copy and independent arithmetic proof; generic/native CP-OS input
adaptation remains separate work.

**Excel output ruling (2026-11-04):** Excel files may be ingested for analysis;
Excel/workbook output is excluded. The CP-OS/Deploy V workbook-export method is
not selected for this project. CP-MODEL publication uses the existing Workflow
HTML Model, charts and calculation JSON. Older references below to workbook
requirements describe historical methods, not current completion obligations.

**CP-8 current-user correction (2026-11-04):** compare actual prior-run deliverables
with the latest selected current-run deliverables. Compare values, definitions,
periods, assumptions, conclusions, confidence, evidence, limitations and output
scope, explaining material changes and targeted repairs. Do not require external
investment decisions/outcomes or the older three-decision calibration gate.
Earlier CP-8 post-mortem comparisons in this document are historical evidence,
not the selected methodology. The active source is
[src/deploy_vii/methods/cp8.md](src/deploy_vii/methods/cp8.md); the original was
preserved under docs/reuse. Actual TDG snapshot2→6 review, CP-2 consumption and
snapshot7 restoration prove the bounded function. The older native Python owner
still requires adaptation within CP-OS integration; it is not qualified by this
same-session model loop.

Actual CP-1D/CP-1E loop amendment: the later earnings-quality core models
**additional financing-case add-backs** on top of already-adjusted EBITDA.
It is not the issuer's signed ordinary-to-adjusted reconciliation. For this
version, the selected earnings-quality instructions assess the actual inherited
signed bridge, separate reported support from normalisation support, and carry
unresolved treatments without a fabricated point value. Reuse applicable pure
arithmetic; do not re-add the same adjustments or relabel negative items as
positive Saving/Cost proposals. CP-1E's obligation inventory remains part of the
module, with explicit conventions and no second addition of debt already counted.
The actual response, evidence, alias check and downstream consumption are in
[VERIFICATION.md](VERIFICATION.md). This amendment establishes the analytical
selection; it does not qualify the later owner implementation for this workflow.

Actual Lite-loop amendment: select the broader archived CP-OS combined
five-screen method (CP-L10/20/23/30/40), with exact table/topic/owner fields and
issuer-specific mechanisms, monitoring and follow-up requests. Do not force a
BDC annual source into the later industrial seven-KPI/two-quarter slice, or
count alias routing alone as analytical coverage. ARCC's actual checked response,
CP-5 consumption and populated report exercise this selection. Missing shared
native payload schema and runtime breadth remain explicit integration gaps;
no native/full-owner clearance follows from this analytical loop.

- **Analytical breadth:** use the Deploy V-derived instructions with the reviewed
  r14–r18 corrections as references. Do not restore the original package unchanged
  or automatically inherit its M365-only host rules. VI's own
  [amended ADR](</Users/USER/Documents/Deploy VI/docs/adr/0003-base-on-caos-fork-r14.md>)
  and VII's adaptation policy both support retaining useful analytical wording.
- **Current capabilities:** reuse Workflow's later research, valuation, financial
  input and calculation work where applicable. For a narrowed module, keep its
  existing implementation available as a bounded capability; do not silently
  delete the broader analytical responsibilities or claim they have been built.
- **CP-OS:** orchestrate the chosen modules, source access, Markdown handoffs,
  bounded repairs/resume and delivery. Its M365 navigation-only rule is superseded
  by the user's direction for this project.
- **Delivery:** a separate process reads those actual handoffs and constructs the
  existing Deploy Workflow reports, HTML Model, calculation JSON and charts. Adapt sections by module
  and meaning, not a global table-ID substitution: IDs and contents changed across
  versions. Preserve evidence, assumptions, scales, periods and limitations.
- **Minimal version record:** for each module actually used, record the source
  revision and any selected amendment beside its prompt/calculation. Use ordinary
  files; no new methodology registry, contract engine or review programme is needed.

The unchanged execution shape is:

**Issuer files → CP-OS → analytical modules → Markdown handoffs → separate delivery
process → populated Deploy Workflow deliverables.**

The next implementation proof should exercise that path with the modules needed
for one requested deliverable. It should not wait for all historical methods to be
ported. Reduce the scope of the first deliverable, not the honesty or depth of the
analysis it claims to contain.

## Limits of this review

The comparison establishes documented method differences, selected implementation
differences and revision relationships. It does not qualify every branch, every
calculation or any complete real-issuer run. Some method documents retain historical
“open” and “deferred” notes; those alone were not treated as proof that corresponding
runtime code is absent. Predecessor repositories were not edited. This review changes
documentation only; the previously imported implementation remains unfinished.

**CP-3 actual-output correction (2026-11-04):** an instrument comparison can
produce useful normalized compensation/structure findings without supporting a
ranking. The historical ARCC pair demonstrates price-basis/display-precision
sensitivity; requiring a full permutation would invent a preference. The existing
CP-3 runtime now accepts empty ordering only with Insufficient Information and an
explicit nonblank limitation, retaining all instrument/evidence/cap checks and
existing No ordering composition. Prompt, context and active method match. This
is a transport correction justified by actual output, not lowered analytical
evidence or a current/executable preference claim. Display-precision scenarios
are analyst assumptions, not guaranteed source error/confidence intervals. See
VERIFICATION.md and runs/arcc-selection-2024-001/verification.json.

**CP-6 / CP-6A actual-output correction (2026-11-04):** check the exact proposition
attacked before awarding any rebuttal or partial mitigation. A true identity/mark
does not answer missing protection/mispricing, and small measured exposure does
not answer missing policy/budget/execution. The actual LQD debate required two
reasoning repairs while preserving all quantities and the final posture. Active
cp6.md records this rule and corrects its historical future-owner reservation:
CP6A is absorbed analytical work, even though the imported typed composer remains
narrower. Separate delivery retains the full narrative as well as tables, and
copies the actual cited posture without another analytical run. Exact unknown
constraints/scores remain missing; no fund limit is manufactured. See VERIFICATION.md.

**CP-1B delivery boundary (2026-11-04):** the actual checked TDG fiscal-quarter
answer now reaches five selected sections of the existing earnings report via
literal Markdown selectors. This changes presentation, not the selected analysis:
Deploy V-derived breadth, exact U.S. GAAP/fiscal dates, ordinary versus As Defined
EBITDA and unavailable guidance/LTM bases remain. The native three-table,
IFRS/equal-duration slice is unchanged and is not claimed accepted. CP-OS reuses
the checked handoffs; delivery performs no second analysis and creates no Excel
output. Original instructions, response and calculation hashes, replay scope and
source revisions are in runs/cpos-tdg-earnings-001/verification.json. Other layouts
and the full earnings preset still require their own output/consumer proof.

**CP-1D/CP-1E delivery boundary (2026-11-04):** an actual CP-1E alias request now
routes once through CP-OS to the checked CP-1D answer and existing report design.
All seven quality and six debt registers are preserved in three added earnings
sections; this requires configuration only. It does not change analytical
treatment: the signed issuer bridge, recurring-cost challenge, annual conversion,
known-item debt subtotal, unresolved quality denominator and complete-debt gaps
remain distinct. The exact selected CP-OS method and both schema references have
been restored from the clean e67bf0c revision into the existing source archive.
Historical invocation/export/approval machinery is not inherited. See
runs/cpos-tdg-quality-001/verification.json for source, arithmetic, cell/line,
alias, browser and resume evidence; full module/preset acceptance is not claimed.

**CP-5/CP-5A actual-output correction (2026-11-04):** assign lineage to the
assertion being reviewed. Reported operands do not make a computed sum, net
amount or ratio Directly Sourced. The actual TDG review initially made that
mistake for carrying/net debt; a targeted instruction revision and retained
second answer correct it to Calculated. The helper's E changes 74.5→74.0 and
raw score 29.29→29.08; rounded score29, Restricted use, underlying values and
two inherited Material findings remain unchanged. Classify claims before
scoring, retain the calculation lineage and never tune severity for a desired
band. Mechanical citation/table parity is separate from semantic support and
does not certify full source coverage or reviewer independence. CP-OS now
delivers the actual repaired review with the unchanged eight earnings sections;
see runs/cpos-tdg-assurance-001/verification.json. No production code changed.

**CP-2H retained-input planning (2026-11-04):** Ford's checked published-agency
forecast admission consumed CP-0/selected CP-1, and the actual CP-2H answer
consumed that case. It did not build an independent CP-2A stress or three-year
forecast engine. CP-OS now plans reuse from the handoff's declared consumed inputs
through the existing registry planner, while continuing to verify exact bytes,
source/upstream hashes and scope. Fresh/default catalog dependencies are unchanged;
this is not permission to omit fresh prerequisites or claim native acceptance.
The selected ratings chapter retains its ten-register breadth and both agencies'
definitions and conditions. Standalone heading/question and explicitly supported
legal/brand names are presentation metadata; original handoffs stay unchanged.
See runs/cpos-ford-ratings-2024-001/verification.json. No new orchestration layer,
model run, Excel output or inferred exact headroom was introduced.

**Method selections of 2026-11-10 (owner: "Fix all … Keep a copy of the methodology in the
repo").** Source revision for everything added: `~/Documents/cp-os` at commit `b57a344`, copied
read-only into `docs/reuse/selected-methods/` and listed with hashes in its `manifest.json`.

- CP-1B runs Deploy V's `cp-1b-earnings-delta` skill (SKILL and `REF_CP-1B_STEPS.md`). The
  structured-runtime step `earnings_delta.md` needs a `read_inputs` view CP-OS does not give; it
  blocked on both CP-OS runs that included it. This follows the note above that the three-table
  contract is narrower than the earlier earnings pack.
- Each skill is sent the companions its SKILL calls mandatory or binding: CP-2A its own
  `REF_CP-2A_STEPS.md`; CP-3 the CP-3A and CP-3B runbooks, `REF_CP-3B_STEPS.md` and the schema
  reference that maps the Sector RV workbook; CP-4 its runbook and the CP-4A and CP-4B runbooks and
  step bundles; CP-5 its runbook; CP-6 `REF_CP-6A_STEPS.md`; CP-DR the research brief. Every skill
  module also gets `CANON_SHARED.md § CP_CONFIDENCE_SCORE.md`, the rules its score script applies.
- Archived but not sent: the rest of `CANON_SHARED.md` (its reader layer is selected for
  sending from 2026-11-11; see the top of this file) and the schema and system references, which
  the SKILLs open only to resolve a named ambiguity. Not archived: the skills' scripts (not run in
  this transport) and the three `.xlsx` workbooks (CP-3 Sector RV, CP-3B portfolio constraints,
  CP-6A debate inputs): two hold sample portfolio data and the third is a deployment placeholder;
  all three stay unused input, none is sent or read here.
- CP-2A stress sizes: CP-OS sends the copy `CP-2A_STRESS_DESIGN_CPOS.md` of `src/deploy_vii/methods/cp2a.md`
  (analyst-chosen, labelled, anchored assumptions); it governs where it and the SKILL ("no
  unsupported stress magnitude") differ. `cp2a.md` stays on disk for the other runtime.
- Dependency edges added as optional (order and supply, never a block): CP-2A after CP-1B and CP-2;
  CP-2E after CP-1, CP-1A and CP-2; CP-1C and CP-2 after CP-DR. CP-DR joins a pathway that has
  CP-1C when the context's peer source is `cp_dr_public`.

**Method selection of 2026-11-13 (owner: "Build rec. 1, then run").** CP-2 and CP-1A now run
Deploy V's skills, copied from `~/Documents/cp-os` at `b57a344` (hashes in `manifest.json`):
`cp-2-fundamental-credit-synthesizer/SKILL.md` and `references/REF_CP-2_STEPS.md`;
`cp-1a-business-transaction-fact-pack/SKILL.md` with `references/REF_CP-1A_STEPS.md` and
`references/REF_CP-2C_STEPS.md`. The DEPLOY VII stand-ins (`cp2.md`, `cp1a.md`) are no longer sent.

- DEPLOY VII's CP-2 narrowing (no source text, no sector comparison, five tables instead of the
  18-step workflow) was never recorded as a scope reduction in "Where newer also means narrower".
- CP-2 may read sources and compare the business with typical leveraged issuers in its sector as
  Analyst Interpretation. The skill still forbids a "standalone relative-value recommendation" and
  a "formal recovery waterfall" (Prohibited Behaviors 3) and a "security recommendation"
  (`prohibited_conclusions`).
- CP-1B and CP-1C reach CP-2 as optional producers when they are in the run (registry, unchanged).
  Liquidity (CP-2D) cannot be supplied to CP-2, because CP-2D requires CP-2.
- cp-os `amendments/CP-2.md` and `amendments/CP-1A.md` exist and cp-os sent them as "binding"; they
  are not applied here (reported to the owner).
- Proven offline only.

**Method selections of 2026-11-13 (owner: the Deploy V methods change; plan `deploy-v-methods`).**
Each line names the source revision CP-OS now sends. Sources: Deploy V `c4d2e35`; caos-databricks
`vendor/deploy-v` at repo HEAD `dfff264` (file last-change commit given); cp-os `b57a344` (file
last-change commit given). Hashes and the named edits are in `manifest.json`.

- CP-0: Deploy V `cp-0-source-readiness` skill and `REF_CP-0_STEPS.md` (`c4d2e35`), unedited, plus a
  CP-OS block that retires P1, P2, P4, P6, P7, P8, bars CONDITIONAL for a missing handoff and records no
  package/parse/hash result (wording from caos `dfff264`). `cp0.md` is no longer sent.
- CP-3C: Deploy V skill, runbook and step bundle (`c4d2e35`) with one named edit, the r17 `Scale` column in
  T3D.2 (wording from caos `dfff264`). `cp3c.md` is no longer sent.
- CP-DR: cp-os `b57a344` version 2.0 skill (file last changed `5a78f93`) with named edits 2a (open-web
  limits conditional on the web-search rules) and 2b (gap row `gap`; Complete with Gaps, never Blocked;
  caos `c746ad67`), and the v1 step bundle with edit 2b. Named edit 2c to both files followed the
  same day (lookup tools; `docs/rulings/2026-11-13-cpdr-web-lookup.md`). `cpdr.md` is no longer sent.
- CP-2D, CP-4, CP-4C: caos `dfff264` texts (commit that last changed each file in caos: `592ee83a` for the CP-2D SKILL and steps, the CP-4C SKILL, the CP-4 and CP-4B runbooks and REF_CP-4B_STEPS; `2975872f` for the CP-4 SKILL; `1aeaa27f` for REF_CP-4_STEPS, CP-4A_RUNBOOK and REF_CP-4A_STEPS; REF_CP-4C_STEPS is unchanged by this branch), byte-for-byte,
  with named edits: the `qa_status` map removed from rule 10 (all three), the LITE route removed from
  CP-4C, CP-4C Dependencies wording (E4).
- CP-5: caos `dfff264` ordering text (`c746ad67`) in `CP-5_RUNBOOK.md` and `REF_CP-5A_STEPS.md`: CP-6 and
  CP-6A run after CP-5 and are not its input; SKILL.md unchanged.
- CP-6: the archived cp-os initial-commit skill (`a31f3f5`) plus caos (`99069f83`) ordering edits: CP-5 is its
  upstream QA gate, never its consumer. It is not the live cp-os file.
- CP-2: PR #83 Deploy V skill (cp-os `b57a344`) plus the T2.10 correction (caos `99069f83`): Direction is
  Positive or Negative, a two-way driver is split, `None supported` takes a row.
- CP-1: caos `dfff264` skill, runbook and step file (files last changed `a14f9051`, `b283233c`, `a14f9051`;
  Deploy V `c4d2e35` is the ancestor, its documents identical to cp-os `a31f3f5`) with named edits: the
  workbook step (REF_CP-1_13, T4.14-T4.19) removed with its debt rules kept in step 10; routing, scripts,
  front matter and score removed (the source has no Microsoft 365 text); step 13's analytical rules restated without its tagged tables, in the steps they belong to (T4.18 debt instruments, the adjusted EBITDA bridge, period derivation, reconciliations); the runbook cut to what the step file does not hold;
  missing values are `Not supplied:` or `Not calculable:`, gaps plain sentences under `## Gaps`, the host's
  six H2s; statement tables T4.4-T4.6 and T4.9 in the shapes the CP-1 check reads; debt at carrying value
  and reported EBITDA the primary denominator (owner, 2026-11-13); T4.18 gains `Asset type` (`loan`, `bond`,
  `other`, by the governing document a source states; owner, 2026-11-26). `prompts/CP-1.md` is still sent. The
  STEP_CONTRACTS sections written for the JSON runtime are no longer sent. CP-1 becomes a scored module
  (Confidence inputs). The schema and system references are archived, not sent.
- CP-1A: PR #83 Deploy V skill and step bundles (cp-os `b57a344`), no later edit.
- CP-1D: archived cp-os skill, edited in this repository: rule 7 copies supplied Add-Back IDs to T1D.1/T1D.2, requires distinct markers for unkeyed adjustments and boundary-only gap bridges, and reserves `NONE` for known zero add-backs; rule 8 retains the empty-bridge `NONE` row from caos (`99069f83`). The CP-1D delivery check enforces the join key.
- CP-2G: step bundle plus caos (`592ee83a`) assumption-register rule: `base` and `downside` rows.
- CP-2H, CP-3: now the live cp-os `b57a344` files (last changed `115f664`) after one named edit each: `unknown`
  (CP-2H) and `not assessable` (CP-3) dropped from the critical-cell blocklist.
- CP-2A: a CP-OS-only copy of the short stress text, `CP-2A_STRESS_DESIGN_CPOS.md`, from this repo's
  `cp2a.md` (`5c6e61b`) with its tables named `T2DS.n`; `cp2a.md` stays on disk for the other runtime.
- Canon Analytical appendix section (`CANON_SHARED.md`): now sent to every prose module, with a CP-OS
  sentence that the canon's `## Analysis` is this transport's `## Findings`.
- The "copied from cp-os at `b57a344`" statement above is not true of every companion: each archived
  file's source is the one its own `manifest.json` entry names (`exact_copy_found_at` for a byte-equal
  copy, `edited_copy_of` for a copy edited as its `edit` says; caos copies for CP-4's six references,
  the CP-2D steps, the CP-5 runbook and the CP-5A steps; a Deploy V copy for CP-3C; this repo for the
  CP-2A stress copy). The four earlier SKILL.md files are stated one by one there too.
- Proven offline only; no model run and no reader check against the September VMO2 reference.

**Presets of 2026-11-11 (owner: decisions M1, M2, M5 in
`docs/rulings/2026-11-11-module-presets-and-changes.md`).** CP-DR and CP-2E are now selected for every
pathway; CP-1C needs CP-DR's peers and CP-2E follows CP-2. CP-8 leaves the portfolio_decision preset
pending its redesign as a same-pathway comparison.

**CP-8 method revision, 2026-11-12 (owner: "what has changed since the last time I looked at this";
decisions M5, M7, M8).** `src/deploy_vii/methods/cp8.md` is rewritten: CP-8 is now an in-run module that
runs last when an earlier run of the same issuer and pathway is listed, and explains what changed in the
issuer's business and credit profile and in the modules' findings, from a comparison pack Python computes
(`changes.json`). It never calculates; two kinds of change (the issuer's, the analysis') are never mixed;
presentation differences are not findings; a removed limitation is Closed only with current-run evidence.
This supersedes the 2026-11-04 deliverable-comparison definition for runs; the bundle comparison route
(`run_comparison`) and its "Active CP-8 integration" evidence above stay as they were. Selected source
revision: this project's cp8.md at the commit that records this note; the Deploy V ledger stays superseded.
Detail: `docs/rulings/2026-11-11-module-presets-and-changes.md`, amendment 2026-11-12. Fix round 1 of the
same day (schema `cpos-changes/2`): Python always computes a difference when the units are equal and
marks each measure `yes`, `no` or `judge`, and for `judge` CP-8 states `Same definition` or `Not
comparable`; limitations carry refs (`E1`..., `C1`...) that CP-8 pairs by meaning in a ledger with `Earlier
ref` and `Current ref` columns; the net debt figures are an identity of two balances, not a bridge by
drivers (not built: valid only when the reporting period equals the gap between the runs); a prior run
must be the same issuer ID, name, pathway and case kind, a preset (not subset) run, and readable; the
earlier run is named at approval and bound into the digest; and CP-8 is optional to completion: if it is
not accepted within its bounds, or the pack cannot be built or its call does not fit the cap, the run
delivers without it and records why.

**CP-L10 method revision, 2026-11-12 (owner, decision M6: "cp-10 - re-write to be short version of credit
shot"; "3. approved").** `src/deploy_vii/methods/cpl10.md` is rewritten: CP-L10 is now the one page of the
Short Credit Snapshot pathway (`short_snapshot`: CP-0, CP-1, CP-L10; no CP-DR, CP-2E, CP-MODEL or CP-2G),
a prose module whose Key figures table copies CP-1's figures and calculates nothing. This supersedes the
two-quarter change-screen (TL10.1 to TL10.5) description in the CP-L10 rows above for CP-OS runs; those
rows describe the Python screen owner, which CP-OS does not run and which is unchanged. The L20 to L40
aliases are not produced. Selected source revision: this project's cpl10.md at the commit that records this
note. Detail: `docs/rulings/2026-11-11-module-presets-and-changes.md`, amendment 2026-11-12 (M6).

**CP-L10 in the Credit screening pathway, 2026-11-25 (owner, ruling R12).** A new pathway `credit_screening`,
"Credit screening", has the preset CP-0, CP-1, CP-DR, CP-L10 and a cap of USD 10 per run. In this pathway only,
CP-OS sends CP-L10 the archived combined five-screen method, the "Actual Lite-loop amendment" selection
(financial change, credit, liquidity and forward risk, security opportunity, creditor documents), not rewritten or
summarised. Like every module's method, the block is sent trimmed (see "Trimmed as sent" below). `short_snapshot` is unchanged: it stays deactivated and keeps `cpl10.md`, which
remains the CP-L10 method for the short snapshot and for past runs, so no other pathway's request, check or
"Earlier methods" marker changes. See the CP-L10 rows above for the Python screen owner, which CP-OS still does
not run.

- Files sent, all under `docs/reuse/selected-methods/skills/cp-l10-financial-change-screen/`: `SKILL.md`; the five
  `references/REF_CP-L10_`, `L20_`, `L23_`, `L30_` and `L40_ADAPTIVE_METHOD.md`; `references/CP-L10_CP_LITE_ANALYSIS_POLICY_v1.md`;
  the five `references/CP-L10_`, `L20_`, `L23_`, `L30_` and `L40_SCHEMA_REFERENCE.md`. The launcher adds the
  confidence score section, the three reader-layer sections and the register-scope section: 17 sections.
- Not sent: the five `*payload.schema.txt` files and the base schema they refer to
  (`CP_DEPLOY_V_LITE_MODULE_PAYLOAD_BASE_v1.schema.txt`, which is not in this repository). The reason is transport:
  they describe the JSON payload that the Markdown transport overrides, what they constrain is restated in `SKILL.md`
  and the schema references, and no selected module is sent a payload schema. Size is not the reason.
- Registers: the 20 registers TL10.1-4, TL20.1-4, TL23.1-4, TL30.1-4 and TL40.1-4 are required and checked for this
  pathway only, with none cut (`CPOS_REGISTER_SCOPE.md § CP-L10` cuts nothing). Too few rows in a register is
  recorded as `noted`, not refused.
- Reader output: five tables, one per screen, each with the header `Topic | Finding | Materiality | Evidence | Next
  step` and six topic rows in reader words; the launcher refuses a table with another header. CP-DR's handoff is an
  optional input of CP-L10. In this pathway CP-L10 reads "Credit screening" to the reader.
- Source revision: cp-os `b57a344` (HEAD; the twelve files last changed in `a31f3f5`). Each archived file's sha256 equals
  the cp-os file, checked read-only on 2026-11-25.
- Trimmed as sent (owner, 2026-11-25: "apply recommendations", then "add now apply to all modules"; the instruction-length
  sweep). CP-L10's block here is trimmed by `trim_method` as every module's is; the pathway is not exempt. The 17
  sections total 104,782 characters untrimmed and 101,334 are sent (3,448 cut). Eleven pieces are cut and nothing is
  reworded. Three paragraphs cannot apply in this transport: `SKILL.md` "## Invocation fields" and "## Automated QA
  validation", and "#### Worked example" in the Confidence Score section of `CANON_SHARED.md`. Eight are exact repeats of
  a paragraph already sent: "Shared presentation rules:" four times in `SKILL.md`, and "Required common fields" in
  four of the five schema references. The archived files are unchanged, and no register or table id is lost: all
  20 registers TL10.1 to TL40.4 are still required and each screen's `topic_ids` line is still sent.
  `tests/test_credit_screening_method.py` pins this.
- Measured offline (built requests, no provider call, 2026-11-26, after main's trim was merged): CP-L10's method text is
  17 sections, 104,782 characters untrimmed and 101,334 sent (`SKILL.md` 66,108 bytes). Built instructions: CP-0 73,546;
  CP-1 58,663; CP-DR 71,386; CP-L10 117,092; total 320,687 characters (before the merge: CP-0 75,257; CP-1 59,045;
  CP-DR 72,504; CP-L10 120,540; total 327,346).
- Cost holds at the USD 10 cap, from the price table: `copilot-sol-*` USD 7.17, so a new call can start only while
  spend is at most USD 2.83; `copilot-luna-xhigh` USD 0.3585; `copilot-opus-*` (request bytes + 4,096) x USD 8 per million
  + 2.56, which reaches USD 10 at 925,904 request bytes; `sol-*` (offline configurations only) USD 5.73. Every
  configuration admits the preset, since one call fits. Nothing is cut to fit the cap; the only cut is the trim above.
- Not established: no paid run was made. A real model's five-screen handoff is not shown (the proof is a synthetic
  fixture). Whether a four-module run completes within USD 10 is not known. The payload schemas' constraints
  beyond what `SKILL.md` and the schema references restate are not checked.

**Full and lite credit assessments, 2026-11-13 (owner: "create full credit snapshot (full credit
assessment) and a shorter version (lite credit assessment) to replace L10"; "L10 - keep it wired but
deactivated"; "add cp-2a to lite").** `credit_snapshot` is retitled "Full credit assessment" (id, modules
and blocks unchanged). A new pathway `lite_credit_assessment`, "Lite credit assessment", has the preset
CP-0, CP-1, CP-1A, CP-2, CP-2A (no CP-MODEL, so no forecast is published; the Model chart strip and
credit metrics blocks are routed to CP-1 and still delivered, and the Forecast page states the gap, as for
past short-snapshot runs). It has no CP-DR or CP-2E. The Short Credit Snapshot (`short_snapshot`,
CP-L10) above stays wired but is deactivated: not offered on the run-start page, and a new run is refused
with a message naming the lite assessment. `cpl10.md` is unchanged and still the selected CP-L10 method for
past runs. No method text changed, so no run is marked "Earlier methods" by this change. Proven offline
only; no model run and no reader check against the September VMO2 reference. Detail:
`docs/rulings/2026-11-13-full-and-lite-credit-assessments.md`.

**CP-DR source guidance, 2026-11-12 (owner: "focus primarily using reputable and relevant
sources").** CP-DR's web-search instruction (`WEB_SEARCH_RULES` in `src/deploy_workflow/model/handoff.py`)
now tells the module to rely primarily on the issuer's and peers' own filings and releases,
regulators, exchanges and courts, rating agencies, central banks and official statistics, recognised
industry bodies and established financial and trade press; not to rest a finding on forums, social
media, anonymous blogs, content farms or aggregators (it goes to the original); and to state a
weaker source as a limitation under `## Gaps`. Each web row of `## Sources` carries a `Source type`
cell from a fixed list, and a web row without one is refused (no domain list). This is a project
addition to the Deploy V research method, which supplied no web search; no paid run has used it.

**Reader vocabulary, script-free handoffs and Python-computed confidence, 2026-11-12 (owner: review of the
module output; ruling `docs/rulings/2026-11-12-module-output-review-changes.md`, decisions 7 to 11).** The
method texts (`METHODS`, everything after "Selected method, verbatim:") are unchanged, so this change
marks no run "Earlier methods". The launcher's shared text, which sits before the method block, now
overrides these steps in the selected methods: helper-script steps; the module-stated confidence score,
band and `qa_status`; registers written as text (they are tables); the bracket tag outside tables. It
adds: reader vocabulary in every section the Modules page shows; Sources columns (file, description,
document date); plain module names; one qualification sentence after a chart table; map node and edge
text of at most 60 characters; a bottom line of at most 45 words in the first sentence and 180 in all;
a `### Confidence inputs` table, from which Python computes the score by the method's own formula in
`CANON_SHARED.md § CP_CONFIDENCE_SCORE.md`; and Financial foundation's `### Post-balance-sheet
adjustments`. Selected source revision: the ruling above. Limit: offline proof only until a paid run.

**Scope reduction of 2026-11-13 (owner: "cut the part of the appendix the modules write"; "inter
module communication should [be] handled by orchestrator"; ruling
`docs/rulings/2026-11-13-appendix-and-routing-scope.md`).** The Deploy V methods are unchanged
on disk and in the method block, so this marks no run "Earlier methods" by a change to their text;
the project-written `CPOS_REGISTER_SCOPE.md` is a new last section of the method block of CP-0, CP-1A,
CP-DR, CP-2, CP-2A, CP-2E, CP-2G, CP-3, CP-5 and CP-6, so the library's method pin for those ten
changes. It lists the registers each of those modules does not write: the ones with a method id that
no later module, check, chart, the Forecast page or the library read in either retained Sol run (CP-5's T5B.3 and CP-6's T6A.7 were taken off the lists after review:
the library's catalogue opens those modules' pages at them, `catalog.json` `firstHeading`).
`ROUTING_RULES`, sent to every module, drops the methods' routing text (next-command recommendations,
Master Index, run command sheet, dependency maps, research requests, registers addressed to receiving
modules, and the tables `cp2g.cp_model_forecast_drivers` and `cp2b.cp_model_catalysts`); CP-0's block
no longer asks for T7 and T8. This is a documented scope reduction of Deploy V's appendix contract
(`required_register_ids`, lossless profile) for those registers only; every other register,
reader passage and check is as before. Selected source revision: the ruling above. Limit: offline
proof only until a paid before and after run and the reader check.

**Full credit assessment gains CP-3C and CP-6A (2026-11-15; owner: "module cp-6A within cp-6 should
be fully functional and cp-3c. they are part of full credit assessment"; ruling
`docs/rulings/2026-11-15-full-assessment-cp3c-cp6a.md`).** No method text is newly selected and no
archived method file changed. CP-3C runs the selection of 2026-11-13 (Deploy V `c4d2e35` skill,
runbook and step bundle, with the r17 `Scale` edit from caos `dfff264`) and its required CP-2D the
caos `dfff264` texts, now in `credit_snapshot` too. CP-6A runs the method CP-6 was already sent: the
SKILL (cp-os `a31f3f5` plus the caos `99069f83` ordering edits) and `REF_CP-6A_STEPS.md` (cp-os,
revision not recorded, sha256 `9e36ee1bc5ed`). What changes is the 2026-11-13 scope reduction, partly
reversed: the project-written `CPOS_REGISTER_SCOPE.md § CP-6` no longer names T6E.4, T6E.6, T6E.7
and T6E.11, so CP-6 writes them and the presence check requires them; T6A.6 and T6A.11 stay cut. A
CP-OS block tells CP-6 where its Final Sizing Posture, Exact Portfolio Constraint and CIO memo go
(`### Portfolio posture`, the method's formulation first), and acceptance refuses a handoff without
them. Not selected and still unavailable: `REF_CP-6A_Portfolio_Debate_Inputs.xlsx` (a deployment
placeholder, never archived); the full assessment collects no portfolio workbook, so CP-6A runs with
mandate and exposure data missing and its own rules then withhold a sized posture. CP-3's portfolio
fit registers (CP-3B, T3C.1 to T3C.3 and T3C.5 to T3C.9), which CP-6A's gate names, stay cut.
Selected source revision: the ruling above. Limit: offline proof only until a paid run.

**Method scripts as acceptance checks, 2026-11-15 (owner: "scope it now, wire the scripts in as
checks. every module has a scripts folder tied to it"; "missing scripts will be in deploy V or
Vx").** The methods' scripts are selected as Python-run checks, never sent to a model; this
supersedes "Not archived: the skills' scripts" above. Selected source revision: cp-os `b57a344`
for every script; each is byte-identical to Deploy V `c4d2e35` except `completeness_check.py`
(cp-os adds template columns and a bracket-aware `;` split), checked against a Deploy V clone
on 2026-11-15. Newly archived, one copy each (`manifest.json` `scripts_note`): the shared
`scripts/cp_tables.py`, `validate_handoff.py` and `completeness_check.py`, and the calculators
`liquidity_bridge.py` (CP-2D, also CP-2G's), `funding_gap.py` (CP-3C, also CP-4C's),
`credit_metrics.py` (CP-1, also CP-1B's and CP-2G's) and `rate_fx_sensitivity.py` (CP-2E); the
four calculators archived earlier (`peer_statistics.py`, `covenant_headroom.py`,
`bond_analytics.py`, `recovery_waterfall.py`) are unchanged. `deploy_workflow.method_scripts`
runs a script only from its registered bytes. Wired: CP-2D (`liquidity_bridge.py` on T2E.5 and
T2E.6: Ending accessible liquidity and Months to Empty) and CP-3C (`funding_gap.py` on T3D.2 and
a `### Funding gap` table CP-OS now asks of CP-3C, because no CP-3C register holds the horizon,
cash, facility terms or the gap the script owns); a disagreement is sent back for repair, a
figure that cannot be checked is recorded with its reason. The method texts are unchanged; the
two modules' instructions gain a note before the method block. Limit: synthetic proof only; no
model output has been checked by a script until a paid run. The order for the other modules is
in `docs/sweeps/2026-11-15-method-scripts/scope.md`.

**Method script checks, next modules, 2026-11-15 (owner, shown CP-2D and CP-3C: the new table
"confirmed", the archive outside the gate's scope "ok", and on the modules whose inputs the
2026-11-13 scope rule cut: "restore the cut tables"; ruling
`docs/rulings/2026-11-15-method-script-checks.md`).** No method text is newly selected and no
archived file changed; the scripts are the selection above (cp-os `b57a344`). Each module's mapping
is its own module beside the harness (`deploy_workflow.method_scripts_<module>`). CP-2E:
`rate_fx_sensitivity.py` on T2F.4 (Total debt, Gross, Hedged and Unhedged floating-rate debt,
Unhedged debt percentage) and T2F.5 (the +100 bps cash-interest impact); the project-written
`CPOS_REGISTER_SCOPE.md § CP-2E` no longer names T2F.4 and T2F.5, so CP-2E writes them and the
presence check requires them; T2F.2, T2F.8 and T2F.9 stay cut. CP-3: `recovery_waterfall.py`
reads a `### Recovery waterfall` table only when a handoff has one; no CP-3 register holds an
enterprise value or a stated recovery (T3B.2's Amount is carrying value, T3B.6 a label), so nothing
is restored and CP-3 is not asked for the table until the owner decides. CP-2G:
`credit_metrics.py` on T2H.4 to T2H.6 (never cut): leverage, coverage and FCF/debt per period and
case, and the opening-to-prior-closing and debt roll-forward of T2H.5. CP-4:
`covenant_headroom.py` on T4C.4, signed headroom and status by the stated test type (never
inferred). CP-1: `credit_metrics.py` on T4.8's LTM rows and T4.9's free-name quotients; the six
fixed T4.9 rows stay with `owners/cpos_cp1_check.py`, which binds their operands; CP-1 is sent a
note, its `earnings_update` size ceiling raised by the note's length (owner: "approved"). CP-3
(owner: "1. yes 2. yes 3. yes"): asked for `### Recovery waterfall`, its enterprise-value cases
CP-1C's T4.10 range where it receives CP-1C (overriding CP-1C's step 06C and Valuation Discipline 8
for CP-3's use only; CP-1C's text unchanged) or its own cases with their basis, or `Not supplied`
where none can be supported; checked with `recovery_waterfall.py` and CP-1C's `peer_statistics.py`. Limit: synthetic proof only, and the retained TDG excerpts
of 2026-11-13 hold none of these registers.

**R07 Legal & covenants (2026-12-01).** CP-4 retains the selected caos-databricks `dfff264`
method (skill edited at `2975872f`, steps at `1aeaa27f`), including the executed-document gate
and CP-4A's T4C.4 and T4C.5 registers. The pinned output contract copies the legal test's written
level, unit and signed headroom. It uses T4C.5's separately supported remaining capacity when
stated. The basket floor, EBITDA share and ratio test are separate cells. The retained
2024-09-30 TransDigm replay illustrates a debt grower whose floor and share are known while
legal EBITDA and current allocations needed to quantify room are missing. The structural-only
phase gives explicit out-of-scope gaps. The previous selected-method files are unchanged.

**R07 Recovery & fulcrum (2026-12-01).** CP-4C retains the selected `dfff264` skill last
changed at `592ee83a` and the archived steps (hash prefix `1483f4fe9e37`). Coverage copies
each class and scenario's written chart percentage and the complete scenario or valuation-range
fulcrum from T4E.6. The retained 2024-09-30 TransDigm handoff documents an inactive distress gate
and supplies gaps for both values. A separate synthetic notice tests two positive cases with
different fulcrums and a genuine zero recovery. Neither case changes CP-4C's valuation method,
priority tests or scenario judgement.

**R07 Security selection (2026-12-01).** CP-3 retains the cp-os `b57a344` and
`115f664` selection, including T3.6's fundamental, relative-value, structural,
bucket and rationale columns. The typed output binds the visible instrument
decisions to that matrix and separates terms, quotes and agency ratings. It preserves
native size, dated quote bases and the method's written comparable deltas. The
retained 2024-09-30 TransDigm case's provisional quote linkage and disputed K and L
rows illustrate why a quote cannot populate a resolved instrument by name or price
proximity. A separately labelled synthetic case proves typed publication. The
selected method and its evidence gates are unchanged.

**R07 Market-implied risk (2026-12-01).** CP-3D retains the selected skill and steps
(`7b1dcf5967f5` and `e1a3dc958461`). The existing yield chart now binds numeric points
to the original observation date in T3E.1 and exact labelled yield in T3E.2. It uses
one convention in percent and gives a gap for an unplaced quote. The retained TransDigm
2024-09-30 case has test-assigned dates and remains unplotted. The separate synthetic
USD last-trade test preserves 7.0100% and 8.9000% and does not plot the EUR bid.
The §3.2 Coverage instrument fields remain with Security selection. The selected
method registers and their analytical ownership are unchanged.

**R07 Rates, FX & hedging (2026-12-01).** CP-2E keeps the selected rate and FX skill
and steps (`b931f41bb1ac` and `23ddaf2269f8`) and ESG method (`312301c62099`).
The 2024-09-30 TransDigm replay records a USD 57.89m calculated impact for a 100 bp
increase and an approximately USD 30m issuer estimate whose basis remains unreconciled. The
optional rate grid copies the written T2F.5 magnitude, currency and scale or gives
a reasoned gap. The separate synthetic case checks gross and after-hedge rate
scenarios, plus a currency scenario with explicit zero debt effects. CP-2E adds
no §3.2 Coverage fields.

**CP-3's portfolio-fit registers restored (2026-11-15; owner: "restore the CP-3 portfolio-fit
tables"; ruling `docs/rulings/2026-11-15-method-script-checks.md`).** No method text is newly
selected and no archived method file changed. The project-written `CPOS_REGISTER_SCOPE.md § CP-3`
no longer names CP-3B's T3C.1 to T3C.3 and T3C.5 to T3C.9, so CP-3 writes them in every pathway
that runs it and the presence check requires them; CP-3B's own gate (`REF_CP-3B_01`: it "always
executes", and with portfolio inputs missing gives generic portfolio-fit logic and withholds a
numeric size) governs what they hold when no workbook is supplied. This answers the open CP-3B
item of `2026-11-15-full-assessment-portfolio-workbook.md`. No script checks them. T3.1, T3.4,
T3.5, T3.7, T3.9, T3.10 and the T3B registers other than T3B.1 stay cut. Limit: offline proof only.

**Full credit assessment collects the portfolio workbook (owner, 2026-11-15: "yes, wire in the
portfolio workbook." and "check data first likely incorrect sums and values"; ruling
`docs/rulings/2026-11-15-full-assessment-portfolio-workbook.md`).** No method text is newly
selected and no method file changed. `credit_snapshot` now asks for the workbook the
`portfolio_decision` pathway asks for (`deploy_vii/inputs/portfolio.py`, template
`docs/templates/portfolio.template.xlsx`); it is not required. CP-6A's own source gate
(`REF_CP-6A_01`: "If using the consolidated workbook, validate its Mandate, Exposure Report and
Compliance Monitor sheets against portfolio/legal vehicle, measurement basis and as-of") and its
SKILL ("mismatched or stale rows create a gap and cannot become a live constraint or exposure")
are what the launcher's check serves: it runs the template's checks, now with sums, shares, units,
signs and dates, and tells CP-0, CP-3 and CP-6 each finding. Without a workbook CP-6 is told so and
states it in its Portfolio posture section, as the gate's "Mandate/portfolio constraints missing →
exact constraint = [Insufficient Information]" asks. Unchanged: CP-3's portfolio-fit registers
(T3C.1 to T3C.3, T3C.5 to T3C.9) stay cut in every pathway, the portfolio decision's included, so
CP-6A's gate still finds CP-3B's registers absent and runs Ready with Limitations; restoring them is
an owner decision (cost and instruction size; the 2026-11-13 cut found no consumer).
`REF_CP-6A_Portfolio_Debate_Inputs.xlsx` stays unarchived; the analyst's own workbook takes its
place. The fund's own export (mandate, constraints and exposure report CSVs and a holdings
workbook) is accepted beside the template and checked with the holdings as the authority, twelve
classes of defect, and never converted into the template (the method surfaces conflicts instead
of choosing). Selected source revision: the ruling above. Limit: offline proof only; no model has
read a workbook or export under these instructions and the owner's own files have not been read.

**Lite, Full and Deep credit assessments; a cap per pathway (owner, 2026-11-15: "restructure the
pathways: Deep max $40, Full $25 and Lite $15"; ruling
`docs/rulings/2026-11-15-pathway-tiers-and-caps.md`).** No method text is newly selected and no
method file changed. Lite (`lite_credit_assessment`) and Full (`credit_snapshot`) keep their ids,
modules and sections. A new pathway, `deep_credit_assessment` ("Deep credit assessment"), runs Full's
modules plus every specialist (CP-1B, CP-1C, CP-1D, CP-2H, CP-3D, CP-4C) in the registry's planned
order, so CP-DR and CP-1C precede CP-2 and CP-3 and CP-3 reads CP-1C's T4.10 (the enterprise-value
route the owner asked for in `2026-11-15-method-script-checks.md`). Each added module runs its own
selected method as in its purpose pathway, with its own source gate: without ratings, quotes, the
management bridge or executed documents CP-2H, CP-3D, CP-1D and CP-4 (and CP-4C behind it) state the
gap or stop at that gate; nothing is skipped. The five purpose pathways stay offered. Caps per run:
Lite USD 15, Full 25, Deep 40, the purpose pathways 20 (`PATHWAY_CAP_USD`). Limit: offline proof
only; no model has run Deep.

**The run's currency is the currency the source files report in (owner, 2026-11-16: "modules
should be currency agnostic, the source files dictate reporting currency"; "the sources materials
will contain a selected FX rate for the reporting. and that can be used to calculate it"; ruling
`docs/rulings/2026-11-16-reporting-currency-from-sources.md`).** No method text is newly selected;
four sent files take a named edit, each new under that ruling and not copied from an earlier
package. CP-1's step file: step 3 makes the currency the presentation currency the consolidated
statements are printed in, records a functional or other currency in T4.2 and converts only at a
rate the sources state; T4.18 gains `Reporting Currency Amount` and `FX Rate` after `Currency`, an
ISO 4217 code (the issuer's stated reporting-currency amount, else a conversion at the FX rate the source
materials state for the reporting, the rate in `FX Rate` and its locator in `Source`, else
`Not supplied: <reason>`; no rate looked up, derived or invented), and those cells plus the financing-cost row
reconcile to `Total Debt`. CP-2D's SKILL: Canon Core rule 11 keeps T2E.2, T2E.3 and T2E.5 in CP-1's
statements' currency, a facility in another currency with its debt balance at CP-1's `Reporting
Currency Amount` and its undrawn, commitment, amortisation or maturity amount only where CP-1
states it in the statements' currency (else `Not supplied`, never a partial total), and no rate
of its own. The forecast leaves a facility in another currency out of its facility schedule;
where T4.18 holds any such row, a facility must be named exactly as a block-currency row. CP-2A's stress copy and CP-8's method drop their USD-only examples and default.
Selected source revision: the ruling above. Limit: offline proof only; no model has read this text.

**Layer 1 in the Lite, Full and Deep credit assessments (owner, 2026-11-25: "all credit assessment
pathways (lite, full and deep) should include all layer 1 modules"; "lite runs cp-dr too, user only
provides comps if they want to at launcher."; "raise cap to 20/30/50"; ruling
`docs/rulings/2026-11-25-layer-1-in-all-assessment-pathways.md`).** No method text is newly selected
and no method file changed. Layer 1 is CP-1, CP-1A, CP-1B, CP-1C and CP-1D, by the layer marks in
`docs/reuse/selected-methods/skills/` (`Layer L1` in the CP-1A, CP-1B, CP-1C and CP-1D skill files;
`layer`, `L1` in CP-1's system reference). CP-L10 carries the mark; the `short_snapshot` pathway stays deactivated, and CP-L10 runs in
`credit_screening` (see "CP-L10 in the Credit screening pathway, 2026-11-25" above); CP-MODEL
is not a module. Lite (`lite_credit_assessment`) and Full (`credit_snapshot`) gain CP-1B, CP-1C and
CP-1D, each on its own selected method as in Deep and the purpose pathways, and Lite gains CP-DR;
Deep is unchanged and now differs from Full by CP-2H, CP-3D and CP-4C. Order is the registry's
plan. CP-DR runs in all three pathways; CP-1C receives its peer pack only when the peer source is
CP-DR's public peers (the launcher's default), and with the analyst's own list or comparables, or
no peers, CP-DR still runs but no pack is requested. The analyst's comparables are
optional everywhere and never required. An earlier coordinator's ruling of the same day (Lite
without CP-DR, CP-1C on the analyst's comparables only) was replaced by the owner's second quote
and is not a scope reduction in force. Caps per run: Lite USD 20, Full 30, Deep 50; the purpose
pathways stay at 20. Selected source revision: those layer marks and the ruling above. Limit:
offline proof only; no model has run Lite at all, or Full with the three modules.

## Appendix: selected method files

One row per file CP-OS sends as a module's method (`METHODS` in
`src/deploy_workflow/owners/cpos_launch.py`), with the selection the sections above state for it.
`tests/test_methodology_selection.py` reads this table and fails when it disagrees with `METHODS`,
with `docs/reuse/selected-methods/manifest.json` or with the files on disk. The provenance gaps found
on 2026-11-15 were fixed that day (owner: "fix"); a difference accepted later goes in that test's
`KNOWN` list with its reason. Change this table in the same commit as the selection. The prose above is unchanged and remains the account of why each method was selected.

- Source: where the archived bytes come from, per the file's manifest entry (`cp-os`,
  `caos-databricks` for its `vendor/deploy-v`, `Deploy V`, or `this repo` for a project-written
  file); `cp-os (byte-identical to Deploy V)` where the entry's `deploy_v_check` records the cp-os
  copy equal to Deploy V's file. Edited: whether the manifest entry records a named edit.
  Revision: the commits the file's source revision rests on, as the sections above and its manifest
  entry record them; `not recorded` where no commit was recorded when the file entered the archive
  and none could be established, which the entry's `source_revision` states (19 files, all first
  archived on 2026-11-04 from cp-os; `source_revision_note` in the manifest gives the evidence);
  `this repo` for a project file, whose revision is this repository's history. sha256: the first
  12 hex digits of the file as sent.
- `shared` rows are sent by section: `CANON_SHARED.md § CP_CONFIDENCE_SCORE.md` to every module
  sent a skill, its reader-layer sections to every prose module, and `CPOS_REGISTER_SCOPE.md
  § <module>` to the ten modules it names, and `§ CP-L10` to CP-L10 in `credit_screening`.
- CP-L10 is sent the one page `cpl10.md` in `short_snapshot` (deactivated) and, in `credit_screening` only (owner, 2026-11-25, ruling R12), twelve archived
  files of the cp-os `cp-l10-financial-change-screen` skill: `SKILL.md`, the five adaptive methods,
  the lite analysis policy and the five schema references; the files are unedited and the block is trimmed as
  it is sent, like every module's (see "Trimmed as sent" in the CP-L10 entry). The five `*payload.schema.txt`
  files are not sent: they are JSON Schema for the JSON payload the Markdown transport overrides, each
  refers to a base schema that is not in this repository, and what they constrain is restated in the sent
  `SKILL.md` and schema references. Revision `b57a344` is cp-os HEAD; the files last changed in `a31f3f5`,
  and each sha256 equals the cp-os file (checked 2026-11-25).
- Registered, not sent: `manifest.json` registers 87 further files that CP-OS does not send (schema
  and system references, unsent companions, the five CP-L10 payload schemas and others), kept on purpose (owner,
  2026-11-10: keep a copy of the methodology in the repo). Its `project_files` list registers the three
  sent method files that live outside the archive (`prompts/CP-1.md`, `cpl10.md`, `cp8.md`).
- Not registered: none. The three unregistered top-level duplicates (`CP-3B_RUNBOOK.md`,
  `CP-3B_SCHEMA_REFERENCE.md`, `REF_CP-3B_STEPS.md`) were removed on 2026-11-15; the registered copies
  under `skills/cp-3-relative-value-security-selection/references/` are byte-identical and keep them.

| Module | Method file | Source | Edited | Revision | sha256 |
|---|---|---|---|---|---|
| CP-0 | `docs/reuse/selected-methods/skills/cp-0-source-readiness/SKILL.md` | cp-os (byte-identical to Deploy V) | no | c4d2e35 | `20a363452664` |
| CP-0 | `docs/reuse/selected-methods/skills/cp-0-source-readiness/references/REF_CP-0_STEPS.md` | cp-os (byte-identical to Deploy V) | no | c4d2e35 | `d367c334f529` |
| CP-1 | `docs/reuse/selected-methods/skills/cp-1-canonical-data-foundation/SKILL.md` | caos-databricks | yes | dfff264, a14f9051 | `59ce07e40ef4` |
| CP-1 | `docs/reuse/selected-methods/skills/cp-1-canonical-data-foundation/references/CP-1_RUNBOOK.md` | caos-databricks | yes | dfff264, b283233c | `c8f0279d5ba0` |
| CP-1 | `docs/reuse/selected-methods/skills/cp-1-canonical-data-foundation/references/REF_CP-1_STEPS.md` | caos-databricks | yes | dfff264, a14f9051 | `039b2e7774ac` |
| CP-1 | `prompts/CP-1.md` | this repo | no | this repo | `f34798b2be15` |
| CP-1A | `docs/reuse/selected-methods/skills/cp-1a-business-transaction-fact-pack/SKILL.md` | cp-os | no | b57a344 | `3885bc51b9fa` |
| CP-1A | `docs/reuse/selected-methods/skills/cp-1a-business-transaction-fact-pack/references/REF_CP-1A_STEPS.md` | cp-os | no | b57a344 | `57a22436167d` |
| CP-1A | `docs/reuse/selected-methods/skills/cp-1a-business-transaction-fact-pack/references/REF_CP-2C_STEPS.md` | cp-os | no | b57a344 | `8e738d434472` |
| CP-1B | `docs/reuse/selected-methods/skills/cp-1b-earnings-delta/SKILL.md` | cp-os | no | b57a344 | `b3a9bd8091c1` |
| CP-1B | `docs/reuse/selected-methods/skills/cp-1b-earnings-delta/references/REF_CP-1B_STEPS.md` | cp-os | no | b57a344 | `5a5baa859471` |
| CP-1C | `docs/reuse/selected-methods/skills/cp-1c-peer-benchmark/SKILL.md` | cp-os | no | not recorded | `4bd3b130ce0b` |
| CP-1C | `docs/reuse/selected-methods/skills/cp-1c-peer-benchmark/references/REF_CP-1C_STEPS.md` | cp-os | no | not recorded | `fbbed9bac006` |
| CP-1D | `docs/reuse/selected-methods/skills/cp-1d-earnings-quality/SKILL.md` | cp-os | yes | e67bf0c, 99069f83 | `e896bd58ed7f` |
| CP-L10 | `src/deploy_vii/methods/cpl10.md` | this repo | no | this repo | `8c1eac8940dd` |
| CP-L10 | `docs/reuse/selected-methods/skills/cp-l10-financial-change-screen/SKILL.md` | cp-os | no | b57a344 | `8ebb7d70cd46` |
| CP-L10 | `docs/reuse/selected-methods/skills/cp-l10-financial-change-screen/references/REF_CP-L10_ADAPTIVE_METHOD.md` | cp-os | no | b57a344 | `0481a8aa4d7a` |
| CP-L10 | `docs/reuse/selected-methods/skills/cp-l10-financial-change-screen/references/REF_CP-L20_ADAPTIVE_METHOD.md` | cp-os | no | b57a344 | `0d9a308aaa6e` |
| CP-L10 | `docs/reuse/selected-methods/skills/cp-l10-financial-change-screen/references/REF_CP-L23_ADAPTIVE_METHOD.md` | cp-os | no | b57a344 | `51e2d1bfc4f6` |
| CP-L10 | `docs/reuse/selected-methods/skills/cp-l10-financial-change-screen/references/REF_CP-L30_ADAPTIVE_METHOD.md` | cp-os | no | b57a344 | `852059fa62c4` |
| CP-L10 | `docs/reuse/selected-methods/skills/cp-l10-financial-change-screen/references/REF_CP-L40_ADAPTIVE_METHOD.md` | cp-os | no | b57a344 | `f80e3cb4f91c` |
| CP-L10 | `docs/reuse/selected-methods/skills/cp-l10-financial-change-screen/references/CP-L10_CP_LITE_ANALYSIS_POLICY_v1.md` | cp-os | no | b57a344 | `d0db9ea2476d` |
| CP-L10 | `docs/reuse/selected-methods/skills/cp-l10-financial-change-screen/references/CP-L10_SCHEMA_REFERENCE.md` | cp-os | no | b57a344 | `046bf01ddf46` |
| CP-L10 | `docs/reuse/selected-methods/skills/cp-l10-financial-change-screen/references/CP-L20_SCHEMA_REFERENCE.md` | cp-os | no | b57a344 | `1252e3a06b18` |
| CP-L10 | `docs/reuse/selected-methods/skills/cp-l10-financial-change-screen/references/CP-L23_SCHEMA_REFERENCE.md` | cp-os | no | b57a344 | `9a25fee9bd06` |
| CP-L10 | `docs/reuse/selected-methods/skills/cp-l10-financial-change-screen/references/CP-L30_SCHEMA_REFERENCE.md` | cp-os | no | b57a344 | `5a63b25907de` |
| CP-L10 | `docs/reuse/selected-methods/skills/cp-l10-financial-change-screen/references/CP-L40_SCHEMA_REFERENCE.md` | cp-os | no | b57a344 | `8f36b959e62c` |
| CP-2 | `docs/reuse/selected-methods/skills/cp-2-fundamental-credit-synthesizer/SKILL.md` | cp-os | yes | b57a344, 99069f83 | `0b419cb292a5` |
| CP-2 | `docs/reuse/selected-methods/skills/cp-2-fundamental-credit-synthesizer/references/REF_CP-2_STEPS.md` | cp-os | yes | b57a344, 99069f83 | `9200f6b0ab97` |
| CP-2A | `docs/reuse/selected-methods/skills/cp-2a-downside-pathway/SKILL.md` | cp-os | no | not recorded | `4c23c05eb697` |
| CP-2A | `docs/reuse/selected-methods/skills/cp-2a-downside-pathway/references/REF_CP-2A_STEPS.md` | cp-os | no | b57a344 | `3253d74a8884` |
| CP-2A | `docs/reuse/selected-methods/skills/cp-2a-downside-pathway/references/REF_CP-2B_STEPS.md` | cp-os | no | not recorded | `75434b4a5602` |
| CP-2A | `docs/reuse/selected-methods/skills/cp-2a-downside-pathway/references/CP-2A_STRESS_DESIGN_CPOS.md` | this repo | yes | 5c6e61b | `d2e4d1c1e40e` |
| CP-2D | `docs/reuse/selected-methods/skills/cp-2d-liquidity-cash-flow-bridge/SKILL.md` | caos-databricks | yes | dfff264, 592ee83a | `4f5bb9fa7505` |
| CP-2D | `docs/reuse/selected-methods/skills/cp-2d-liquidity-cash-flow-bridge/references/REF_CP-2D_STEPS.md` | caos-databricks | no | dfff264, 592ee83a | `2e03ebd53839` |
| CP-2E | `docs/reuse/selected-methods/skills/cp-2e-macro-fx-hedging-sensitivity/SKILL.md` | cp-os | no | not recorded | `b931f41bb1ac` |
| CP-2E | `docs/reuse/selected-methods/skills/cp-2e-macro-fx-hedging-sensitivity/references/REF_CP-2E_STEPS.md` | cp-os | no | not recorded | `23ddaf2269f8` |
| CP-2E | `docs/reuse/selected-methods/skills/cp-2e-macro-fx-hedging-sensitivity/references/REF_CP-2F_STEPS.md` | cp-os | no | not recorded | `312301c62099` |
| CP-2G | `docs/reuse/selected-methods/skills/cp-2g-forward-credit-model/SKILL.md` | cp-os | no | not recorded | `0337a01d8379` |
| CP-2G | `docs/reuse/selected-methods/skills/cp-2g-forward-credit-model/references/REF_CP-2G_STEPS.md` | cp-os | yes | 592ee83a | `7db9c915f31c` |
| CP-2H | `docs/reuse/selected-methods/skills/cp-2h-ratings-migration-trigger/SKILL.md` | cp-os | yes | b57a344, 115f664 | `19c0a304a1dc` |
| CP-2H | `docs/reuse/selected-methods/skills/cp-2h-ratings-migration-trigger/references/REF_CP-2H_STEPS.md` | cp-os | no | not recorded | `375615b8f373` |
| CP-3 | `docs/reuse/selected-methods/skills/cp-3-relative-value-security-selection/SKILL.md` | cp-os | yes | b57a344, 115f664 | `9e4ad1c1f383` |
| CP-3 | `docs/reuse/selected-methods/skills/cp-3-relative-value-security-selection/references/REF_CP-3_STEPS.md` | cp-os | no | not recorded | `a142dd66006e` |
| CP-3 | `docs/reuse/selected-methods/skills/cp-3-relative-value-security-selection/references/REF_CP-3A_STEPS.md` | cp-os | no | not recorded | `40ab91d6bd3b` |
| CP-3 | `docs/reuse/selected-methods/skills/cp-3-relative-value-security-selection/references/CP-3A_RUNBOOK.md` | cp-os | no | not recorded | `cbb19deed431` |
| CP-3 | `docs/reuse/selected-methods/skills/cp-3-relative-value-security-selection/references/REF_CP-3B_STEPS.md` | cp-os | no | b57a344 | `9e134207ab85` |
| CP-3 | `docs/reuse/selected-methods/skills/cp-3-relative-value-security-selection/references/CP-3B_RUNBOOK.md` | cp-os | no | b57a344 | `b506932e7abb` |
| CP-3 | `docs/reuse/selected-methods/skills/cp-3-relative-value-security-selection/references/CP-3_SCHEMA_REFERENCE.md` | cp-os | no | b57a344 | `31e5ff3c2734` |
| CP-3C | `docs/reuse/selected-methods/skills/cp-3c-refinancing-lme-risk/SKILL.md` | Deploy V | yes | c4d2e35, dfff264 | `eac3b117d9e1` |
| CP-3C | `docs/reuse/selected-methods/skills/cp-3c-refinancing-lme-risk/references/REF_CP-3C_STEPS.md` | Deploy V | yes | c4d2e35, dfff264 | `29b5949a9acf` |
| CP-3C | `docs/reuse/selected-methods/skills/cp-3c-refinancing-lme-risk/references/CP-3C_RUNBOOK.md` | Deploy V | no | c4d2e35 | `13a2525bee2a` |
| CP-3D | `docs/reuse/selected-methods/skills/cp-3d-market-implied-risk/SKILL.md` | cp-os | no | not recorded | `7b1dcf5967f5` |
| CP-3D | `docs/reuse/selected-methods/skills/cp-3d-market-implied-risk/references/REF_CP-3D_STEPS.md` | cp-os | no | not recorded | `e1a3dc958461` |
| CP-4 | `docs/reuse/selected-methods/skills/cp-4-legal-covenant-interpreter/SKILL.md` | caos-databricks | yes | dfff264, 2975872f | `f9387cf2e5af` |
| CP-4 | `docs/reuse/selected-methods/skills/cp-4-legal-covenant-interpreter/references/CP-4_RUNBOOK.md` | caos-databricks | no | dfff264, 592ee83a | `48b376e14579` |
| CP-4 | `docs/reuse/selected-methods/skills/cp-4-legal-covenant-interpreter/references/REF_CP-4_STEPS.md` | caos-databricks | no | dfff264, 1aeaa27f | `536165daad72` |
| CP-4 | `docs/reuse/selected-methods/skills/cp-4-legal-covenant-interpreter/references/CP-4A_RUNBOOK.md` | caos-databricks | no | dfff264, 1aeaa27f | `478017a8aeaa` |
| CP-4 | `docs/reuse/selected-methods/skills/cp-4-legal-covenant-interpreter/references/REF_CP-4A_STEPS.md` | caos-databricks | no | dfff264, 1aeaa27f | `00763966ffa0` |
| CP-4 | `docs/reuse/selected-methods/skills/cp-4-legal-covenant-interpreter/references/CP-4B_RUNBOOK.md` | caos-databricks | no | dfff264, 592ee83a | `3569763fb850` |
| CP-4 | `docs/reuse/selected-methods/skills/cp-4-legal-covenant-interpreter/references/REF_CP-4B_STEPS.md` | caos-databricks | no | dfff264, 592ee83a | `8a0cf2ed1669` |
| CP-4C | `docs/reuse/selected-methods/skills/cp-4c-restructuring-fulcrum/SKILL.md` | caos-databricks | yes | dfff264, 592ee83a | `94d286cfa64e` |
| CP-4C | `docs/reuse/selected-methods/skills/cp-4c-restructuring-fulcrum/references/REF_CP-4C_STEPS.md` | cp-os | no | not recorded | `1483f4fe9e37` |
| CP-5 | `docs/reuse/selected-methods/skills/cp-5-evidence-trace-validator/SKILL.md` | cp-os | no | not recorded | `7f21c8712cb4` |
| CP-5 | `docs/reuse/selected-methods/skills/cp-5-evidence-trace-validator/references/CP-5_RUNBOOK.md` | caos-databricks | no | dfff264, c746ad67 | `b313093b43fc` |
| CP-5 | `docs/reuse/selected-methods/skills/cp-5-evidence-trace-validator/references/REF_CP-5_STEPS.md` | cp-os | no | not recorded | `0b5beddbc0a5` |
| CP-5 | `docs/reuse/selected-methods/skills/cp-5-evidence-trace-validator/references/REF_CP-5A_STEPS.md` | caos-databricks | no | dfff264, c746ad67 | `4940a15162bb` |
| CP-6 | `docs/reuse/selected-methods/skills/cp-6-ic-debate-challenge/SKILL.md` | cp-os | yes | a31f3f5, 99069f83 | `31a9286b6fc2` |
| CP-6 | `docs/reuse/selected-methods/skills/cp-6-ic-debate-challenge/references/REF_CP-6_STEPS.md` | cp-os | no | not recorded | `6141d27e800d` |
| CP-6 | `docs/reuse/selected-methods/skills/cp-6-ic-debate-challenge/references/REF_CP-6A_STEPS.md` | cp-os | no | not recorded | `9e36ee1bc5ed` |
| CP-8 | `src/deploy_vii/methods/cp8.md` | this repo | yes | this repo | `be8060844f50` |
| CP-DR | `docs/reuse/selected-methods/skills/cp-dr-deep-research/SKILL.md` | cp-os | yes | b57a344, 5a78f93, c746ad67 | `23ceacf44aa2` |
| CP-DR | `docs/reuse/selected-methods/skills/cp-dr-deep-research/references/REF_CP-DR_STEPS.md` | cp-os | yes | b57a344, c746ad67 | `cab435618c7f` |
| CP-DR | `docs/reuse/selected-methods/skills/cp-os-credit-os/references/CP_DR_RESEARCH_BRIEF_V1.md` | cp-os | no | b57a344 | `5028a6476cdf` |
| CP-NEWS | `docs/reuse/selected-methods/skills/cp-news-issuer-news/SKILL.md` | this repo | no | this repo | `4602c55acaf3` |
| shared | `docs/reuse/selected-methods/CANON_SHARED.md` | cp-os | no | b57a344 | `1ab484c5072a` |
| shared | `docs/reuse/selected-methods/CPOS_REGISTER_SCOPE.md` | this repo | no | this repo | `9fcf38b06e46` |

<!-- # S5 (QA root cause, D861): Repin the project-written register scope after restoring registers. -->
