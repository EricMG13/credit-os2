# Ruling: institutional voice, prose checks and calculation verification

by: user
date: 2026-11-28

Owner approval on 2026-11-28 of Decisions 1–4 (`"1. yes 2. yes step 13, but will cp-2 still produce teps 5A–5C if removed. 3. yes 4. yes - but no swarm pass for now"` + `"go"`). Implementation is offline only: no paid provider call and no swarm run are authorised. All prompt, voice and scope rules sit strictly before `METHOD_MARK` so `docs/reuse/selected-methods/` and historical `"Earlier methods"` markers remain untouched.

## Decisions (owner, 2026-11-28, all approved)

1. **Check 8 & Fidelity Check amendment (`src/deploy_workflow/prose_checks.py`):**
   - **Institutional scale-equivalent shorthand:** A reader passage may express an amount in a coarser or equivalent currency scale (`$29.5bn`, `USD 29.54bn`, `$30bn`) against a held figure in another scale (`USD 29,544 million`, or a bare table figure whose `Unit` cell or column header declares an explicit, unambiguous currency scale). Precision may never be fabricated (`USD 29,544 million` against held `USD 29.5 billion` fails).
   - **Coarser display rounding in reader passages only:** Percentages, multiples (`x`), basis points (`bp`/`bps`), percentage points (`pp`) and decimal durations (`years`, `months`, `quarters`, `weeks`, `days`) in reader passages may round monotonically coarser (`ROUND_HALF_UP` or `ROUND_HALF_EVEN`) against the held figure, provided: (a) sign is preserved, (b) a non-zero held figure never rounds to zero, (c) cross-unit and cross-duration matches (including a bare figure in a money-scaled table cell) are rejected, and (d) a non-empty row `Unit` cell overrides any scale or unit in the column header without falling back to the header. Tables, `## Calculations`, and `CP-L10`'s `### Key figures` (`allow_rounding=False`) keep strict exact copy.
   - **Eighth-point bond coupons:** Check 8 permits three decimal places in reader passages only when immediately followed by `%` and ending in an eighth-point fraction (`.000`, `.125`, `.250`, `.375`, `.500`, `.625`, `.750`, `.875`); all other three-decimal figures continue to fail Check 8 with `"decimals"`.
   - **Currency scale `mm`:** Check 8 accepts case-insensitive `mm` (`$250mm`, `$250MM`) when preceded by an ISO currency code or symbol; bare `250mm` / `250MM` fails Check 8 with `"scale"`.
   - **Operational / capacity units:** Check 8 permits enumerated operational and capacity units (`MW`, `GW`, `kW`, `MWh`, `GWh`, `tonnes`, `tons`, `bbls`, `bpd`, `boepd`, `stores`, `aircraft`, `theatres`/`theaters`, `screens`, `rooms`, `customers`, `countries`, `hotels`, `casinos`, `facilities`, `plants`, `locations`, `sites`, `employees`, `subscribers`, `dealerships`, `branches`, `vessels`, `clinics`, `hospitals`, `beds`). `shares` remains excluded so `"12 million shares"` still fails Check 8.

2. **`CP-2` legacy textbook heading ban (Check 11):**
   - Add Check 11 (`no legacy textbook heading`) scanning visible H3+ headings under `## Findings` (outside fences and HTML comments, markdown emphasis stripped) to refuse `Porter's Five Forces` / `Five Forces`, `PESTEL` / `PESTLE`, standalone all-caps `PEST` or `PEST analysis/framework/scan/factors` (allowing ordinary prose headings such as `### Pest control demand`), `SWOT`, and `Overall credit view` (including `Step 13:` / `13 —` prefixes).
   - `CP-2` folds the substance of Steps 5A–5B into `### Key findings`, `Business and operating leverage`, and `T2.10` instead of emitting standalone textbook sections, and overrides `REF_CP-2_STEPS.md` Step 13 (`Overall credit view` / `CP-2 Completed.`).

3. **Institutional `"We"` voice & passage structure (before `METHOD_MARK`):**
   - Adopt active `"We"` institutional desk voice, bold opening declarative first sentence in `### Bottom line` (≤45 words, no separate headline paragraph), bold bullet thesis leads, varied sentence rhythm, anti-litigator phrasing, a single `CP-0` cutoff disclosure, Upgrade/Downgrade triggers under `### Contrary evidence and what would change the view`, and `CP-3`/`CP-6` Conditional Desk View (all numbers source-grounded or qualitative).

4. **Deterministic `## Calculations` arithmetic verifier & Host-session provenance:**
   - Add deterministic Python verification of `## Calculations` tables (`src/deploy_workflow/calc_checks.py`, standard-library `ast` + `Decimal`, no `eval()`).
   - Expose `"Host session · no independent QA"` in the report header and printed purpose reports when `executionMode === "host-session"`, emitting `executionMode` only for host-session runs so historical live and synthetic fixtures remain unchanged.
