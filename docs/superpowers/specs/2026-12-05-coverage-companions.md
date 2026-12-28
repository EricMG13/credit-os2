# Linked Companion Spec Briefs (Library, Report, Signal, Shell, CP-8) & Work-PC Init Reminder

**Status:** Finalized (Revision 10) — verified **PASS (0 Critical, 0 Warning)** by Codex `gpt-6.2-astra` (`high`) `/adversarial-reviewer` against `1cfb2065b`; tracked companion contracts & PR 1A-2 Work-PC reminder  
**Date:** 2026-12-05  
**Target Repository Path:** `docs/superpowers/specs/2026-12-05-coverage-companions.md` (PR 0B)  
**Paired Specification:** `docs/superpowers/specs/2026-12-05-coverage-workbench.md` (PR 0A)  
**Paired Ruling Amendment:** `docs/rulings/2026-12-05-coverage-workbench-and-rv-book.md` (PR 0A)

### Scope Boundary Principle
Coverage V1 ships the **Shared Watchlists** store (`/connected/watchlists`, Wave 2D) and the embedded read-only **`<ScopedSignalStrip>`** (Wave 4B). The five cross-app upgrades below live in their rightful platform homes (**Library**, **Report**, **Signal**, **Global Shell**, **`CP-8` Run Changes**) as **independent, non-blocking follow-on specs** (Wave 6) sharing the same data and authorization contracts.

---

## 1. Companion Spec Brief — Library (`LibraryIndex.tsx`, `libraryTable/`)

1. **Shared Watchlist & Portfolio Scoping:**
   - Consumes `/connected/watchlists` (enforcing the Role × Action authorization matrix in `docs/superpowers/specs/2026-12-05-coverage-workbench.md` §4.2) and typed dated `PortfolioRef` reads (`reference_portfolios.Store`, using `reference_portfolios.py:1736` matching) so Library, Coverage, and Signal share identical Watchlists and Standing/Fund Portfolios (`CLO`, `LVLN`, `JNK`, Fund).
2. **Compact Coverage Completeness Chips (Zero `CP-*` Module Display Labels):**
   - One scannable 5-chip column supporting all pathways (*Lite*, *Full*, *Deep*, *Purpose*, *Credit Screening*, *Custom*):
     - **`R`** — Latest Credit Report pathway tier & publication state (`Delivered`, `Partial`, `Unverified` amber tag per `#368`)
     - **`F`** — Published Forward Credit Model available (reflecting `cpos_forecast.py:583` — including valid published CP-1-only models and explicitly marking withheld unscaled non-millions blocks per `#427`/`#428`)
     - **`C`** — Legal & Covenants analysis present
     - **`M`** — Matched RV Book Market pricing present
     - **`S`** — Active Signal news coverage present (degrades cleanly to greyed-out `Signal unavailable` on outage)
3. **Cross-Issuer Evidence Hub (Strict Evidence Surface):**
   - Dedicated **Library › Evidence Hub** sub-tab (classified strictly as an **Evidence** surface under `2026-11-11-reader-and-issuer-report.md`, never surfaced inside Coverage or Report Findings): filterable table of ingested issuer source documents (`Date`, `Document Name`, `Issuer`, `Document Type`, `Run As-Of`, `Source`), preserving exact stored filenames per the `2026-11-11` stored-filename exception and linking directly to each run's `Evidence` page.

---

## 2. Companion Spec Brief — Issuer Report (`ReportLibrary.tsx`, `report/overview/`)

*Governance Guard (`AGENTS.md`, `C-R10`, `2026-11-25`):* The Coverage ruling amendment does **NOT** authorize new calculations on Report pages. Every value below displays **module-written handoff figures as written** (`–` where absent; any future Report arithmetic would require a separate Report ruling).

1. **Multi-Basis Capital Structure View (`Financial foundation`, Cross-Linked from `Legal & covenants` per `C-R10`):**
   - Preserves `C-R10` ownership (the debt ladder lives on **`Financial foundation`**, and **`Legal & covenants`** links to it rather than duplicating it).
   - Displays each module-written debt tranche (`D216` clean display names, `Principal`, `Spread / Margin`, `Maturity`, `Ranking`), Cash, and module-written cumulative leverage columns across **module-stated EBITDA bases** (`Reported EBITDA | Issuer-Adjusted EBITDA | Covenant EBITDA` strictly where written, `–` where absent), plus module-written Interest Coverage and Liquidity lines.
2. **Issuer Overview 3-Column Cockpit (`Overview` tab only; `Deliverables` remains tiles + Thesis composer only):**
   - Embeds the read-only **`<ScopedSignalStrip issuer={...} />`** (atomic published projection, `<= 250 ms` caller deadline, fail-open isolated) and a **`Resources & Downloads` navigation rail** linking directly to the `Deliverables` tab tiles without displaying workbook contents inline.
3. **Risk Score Gauges (`Fundamental credit` / `Overview`):**
   - Horizontal `1–5` score bars for Credit Score and key subfactors alongside published `Run changes` directional markers, honoring `G-3` dots and `DESIGN.md` semantic tokens across Light, Dim, and Dark themes.

---

## 3. Companion Spec Brief — Signal (`web/src/pages/signal/`)

1. **Master-Detail `Latest Updates` Split Reading Pane:**
   - Desktop (`>= 1280 px`) toggleable **Master-Detail split** inside `FeedPage.tsx`: scannable single-line event list on the left (`Date | Issuer | Type Badge | Headline`, `Show article previews` toggle, literal keyword/entity/type filters) paired with a live **Right Reading Pane** showing summary, structured metadata, issuer jump link, and `"More updates on this issuer"` without losing scroll position.
2. **Shared Watchlist & Portfolio Scoping:**
   - Connects Signal's feed filter directly to `/connected/watchlists` (enforcing caller authorization) and `reference_portfolios.Store` (`CLO`, `LVLN`, `JNK`, Fund).
3. **`Recent Run Changes` Right Rail:**
   - Displays published `Run changes` (`CP-8`, preserving `2026-11-30-cp8-history.md` qualifiers — no derived cross-run proposal shifts outside `CP-8` without a separate ruling) alongside Covenant Quick Filters.
4. **Embeddable Read-Only Strip Contract (`<ScopedSignalStrip>`):**
   - Built in **Coverage Wave 4B** over the Wave 2C serialized monotonic-generation Signal projection (`signal_host.py` single-writer publisher + long-lived server-scoped executor enforcing a `<= 250 ms` monotonic caller deadline, zero Coverage DB writes or WAL sidecars, explicit `ok | empty | stale | locked | disconnected | disabled` states) and reused by Report `Overview` in Wave 6.

---

## 4. Companion Spec Brief — Global Shell (`CleanShell.tsx`, `CommandPalette.tsx`)

1. **Persistent Top Search Trigger (`Search issuers, watchlists, or metrics... ⌘K`):**
   - Surfaces `CommandPalette` as a slim top-bar search trigger searching **strictly across authorized reader-projected entities** (issuers, authorized Watchlists, Coverage presets/metrics, Signal headlines). Source/filing search routes strictly to Library's **Evidence Hub** (`2026-11-11`).
2. **No Disabled Future AI Chrome:**
   - Do NOT render any disabled `Ask Coverage` / `Ask AI` control in Global Shell chrome. Any future on-demand AI feature enters the UI only after its own owner ruling and approval.

---

## 5. Companion Spec Brief — Hash-Pinned RV Snapshots for Future `CP-8` (`Run changes`) Runs

*Scope (`Q-H2`, Non-Blocking Follow-On):* Coverage V1 displays *"Today vs Run `as_of` Date"* market deltas purely from stored RV Book history (`2026-12-05-coverage-workbench.md §3.3`) without altering `CP-8` prompts or past runs. As an independent follow-on wave in `CP-OS`:
1. **Optional Launch-Time Pinning (Symmetric Current & Prior Cutoff Windows, `R6-G`):** When launching a new run that includes `CP-8` (`Run changes`), `cpos_launch.py` may optionally export and SHA-256-pin eligible stored RV Book snapshots from `_engine/market.sqlite` for the issuer's durable tranches for **BOTH** the current run (`inputs/rv_snapshot_<as_of>.json`) AND any admitted prior runs (`<= 25` chronological priors per `2026-11-30-cp8-history.md`). Both the current pin and every prior pin enforce the exact same point-in-time eligibility rule: latest snapshot where **BOTH `workbook_as_of_date` AND `quote_date` lie inside inclusive `[target_as_of - 7d, target_as_of]`**, and `dateSource != "read_time"`. Each pinned artifact records `{requestedAsOf, selectedSnapshotDate, maxQuoteDate, contentSha256}`.
2. **Strict Immutability, Boundary Case & Provenance:** Never mutates historical run directories; if either the current run's `as_of` date or a prior run's `as_of` date lacks an eligible retained RV snapshot whose `workbook_as_of_date` AND `quote_date` both fall inside `[target_as_of - 7d, target_as_of]` (e.g., at a `2026-12-05` cutoff `[2026-11-28, 2026-12-05]`, a workbook labelled `workbook_as_of_date = 2026-11-27` containing a `quote_date = 2026-11-28` row MUST produce a gap for both current and prior pins), records an explicit `"No stored RV snapshot in window for <date>"` gap rather than substituting an older or later snapshot; preserves existing pathway cost caps and explicit paid-run Submit rules; requires its own `CP-8` prompt/validation test suite before activation.

---

## 6. Exact Work-PC Init Reminder Deliverable (Staged in PR 1A-2)

Land this documentation update in **PR 1A-2** once `rv_book.py` (`PR 1A-1`), `sector_rv_refresh.py`, and `credit_snapshot.py` all recognize dated `two_tab_v2` and legacy peer-only workbooks, updating **`docs/work-pc/WORK-PC-GO-LIVE-PROMPT.md`** and **`docs/work-pc/checklists/`** (were `docs/work-pc/WORK-PC-INIT-PROMPT.md` and `docs/work-pc/WORK-PC-INIT-AND-VALIDATION-PROMPT.md`, replaced 2026-12-08):

```markdown
## Reminder: Supply the New Standardized 2-Tab RV Book Sheet Design & Confirm Bloomberg Quota/Retention Policy

Before running live Coverage verification on the work PC, prepare and supply the
updated desk RV Book Excel workbook (`.xlsx`) using the standardized 2-tab (`two_tab_v2`)
layout (legacy multi-tab and peer-layout workbooks remain supported during transition;
cutting over to a valid `Universe` tab replaces stored legacy tabs atomically without
duplicating rows, while a malformed `Universe` tab refuses the refresh cleanly):

1. **Tab 1 — `Universe` (single flat master table for all loans and bonds):**
   - **Header Date Cell:** Include an explicit `Date` cell using an Excel native Date value
     or unambiguous ISO text (`2026-12-05`, never locale-ambiguous `05/12/2026`) above the
     table so daily deduplicated RV history keys accurately (workbooks missing a stated date
     fall back to read time and are withheld from point-in-time `Run as_of` cutoffs).
   - **Required Signature:** `Company`, `Borrower Name`, `Ranking`, `Rating` (`Moody's / S&P`),
     `Maturity`, plus at least one pricing/spread column (`Bid`, `Ask`, `Mid YTM`, `Mid 3Y DM`,
     `YTW`, `OAS`, or `Z-Spread`).
   - **Static / Slow-Moving Columns (Paste as Values in Excel — refresh monthly or when
     adding tranches to preserve Bloomberg API quota):** `Company`, `Borrower Name`,
     `Core Business Description`, `Industry` (Bloomberg L1 `INDUSTRY_SECTOR`), `Sector`
     (Bloomberg L2 `INDUSTRY_GROUP`), `Sub-Sector` (desk L3), `Sub-Group` (desk L4),
     `Desk Group` (optional desk peer group, e.g., `Software`), `Public/Private`,
     `Bloomberg` / `FIGI`, `Asset Class` (`Loan` / `Bond`), `Loan Type`, `Ranking`,
     `Currency` (`USD`/`EUR`/`GBP`), `Size ($Mn)`, `Margin` (loan spread, bps), `Coupon`
     (optional, bonds), `Maturity`, `Next Call Date` (optional).
   - **Live Daily Market Columns (`BDP` Only — Avoid `BDH` Historical Arrays):** Keep live
     `BDP` formulas ONLY on the 5 core fields (`Bid`, `Ask`, `Mid YTM`, `Mid 3Y DM`, `Rating`)
     plus up to 3 optional fields (`YTW`, and separate **`OAS`** and **`Z-Spread`** columns —
     never combine OAS and Z-Spread; **8 live fields total** when all 3 optional fields are
     enabled). **Avoid `BDH` formulas** in the routine RV Book: pulling 60 trading dates across
     500 instruments returns **30,000 instrument-dates per requested field** (60,000 field
     observations for 2 fields) in a single refresh — confirm exact Bloomberg chargeable-hit
     counting with the desk; if a one-off historical backfill is ever pulled with `BDH`, paste
     it as values immediately.
   - **Routine Coverage Refresh Cadence & Illustrative Volume Math (Confirm Firm Terminal
     Allowance & Hit Billing with Bloomberg Desk):** Reading saved `.xlsx` bytes inside Credit
     OS2 Coverage consumes **zero Bloomberg API calls**. In Excel, schedule routine Coverage
     workbook refreshes once daily at EOD or twice weekly (NEVER hourly). *Illustrative
     arithmetic assuming 500 `Universe` instruments × 22 trading days/month (EOD):* 5 core
     fields = **55,000** field observations/mo, 6 fields = **66,000**/mo, **8 live fields
     total** (5 core + 3 optional) = **88,000**/mo — **before** `Index Statistics` (~10 indices
     × 5 fields × 22d ≈ 1,100/mo), ad-hoc pre-IC refreshes, or live-run refreshes. Twice-weekly
     Coverage refreshes (~8–9×/mo) reduce routine volume by ~60% (~22k–35k observations/mo).
   - **Distinction from Live-Run Refreshes (`docs/work-pc/checklists/REPORT.md`, "Sector RV on the Work PC" (was `WORK-PC-INIT-PROMPT.md`, replaced 2026-12-08)):**
     Routine scheduled EOD / twice-weekly refreshes serve the Coverage workbench only; they do
     **not** replace the existing requirement to reset and refresh the formula-bearing workbook
     in an authenticated Excel session and retain verified results for each authorized live run
     that uses the book.
   - **Optional Delta Columns (`Δ1D`..`ΔYTD`, price changes in points per O-30):** Supported
     when supplied, and optional once Credit OS2 daily RV history accumulates enough stored
     dates to compute exact `Δ Price` and `Δ DM` locally (cutting Bloomberg hits further).
   - Keep audited financial fundamentals (`Revenue`, `EBITDA`, `Leverage`, `FCF`) out of the
     RV Book; those come exclusively from Credit OS2 handoffs.
   - Ensure no required or aliased column header is repeated on the same worksheet
     (duplicate headers are refused by `rv_book.py` per D-DLV1-005).

2. **Tab 2 — `Index Statistics` (external benchmark indices):**
   - `Index`, `Index ID`, `Currency` (recommended — required for Spread vs Index comparisons),
     `Market Value ($Bn)`, `Avg Price`, `Δ1D`, `Δ1W`, `Δ1M`, `Δ3M`, `Δ6M`, `Δ1YR`, `ΔYTD`
     *(price changes in points)*, `YTM`, `3Y DM` (or separate `OAS` / `Z-Spread`).
   - Static per-tab `Sector Averages` blocks are no longer required (Coverage computes
     dynamic Rating/Sector Averages in-app per D-13 for any active slice).

3. **Admin Setup & Data-Retention Check:**
   - Configure the workbook path in Admin → Market File Settings (local read-only path on
     the work PC; never commit live desk workbooks or Bloomberg data to Git; Work-PC
     browsing performs zero network refreshes or provider calls).
   - Confirm internal firm/Bloomberg policy for local historical snapshot retention before
     enabling **Admin → Retain RV history** (which can be toggled off or purged at any time).
```
