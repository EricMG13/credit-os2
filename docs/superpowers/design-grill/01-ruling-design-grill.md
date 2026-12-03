Written by mx-architect (Fable 5.2, high), 2026-12-01, revising the Opus 5.5 fallback draft.
Revised on 2026-12-02 by mx-architect (Fable 5.2): O-4 and O-8 ruled, the S3 M1 ruling under
G-16, and "Rulings after S0".
Revised again on 2026-12-02 by mx-architect (Fable 5.2): the coordinator rulings of
2026-12-02 (C-O*, C-P*, C-S4-*, C-S2-*), made under the owner's `/goal`, and the same day
their revision after a contradiction check (C-O9, C-O18, C-O25, C-S2-13, C-S2-18, C-P2 and
C-S4-6 revised; C-O21 and C-P4 withdrawn), the owner's ruling of that day on O-21 and the
final PR's 800-line cap, and the coordinator's rulings C-R1 to C-R16 on what the check left
and C-S7-1 to C-S7-5 on S7's Phase B.
Revised again on 2026-12-02 by mx-architect (Opus 5.5, xhigh: Fable's fallback while its
capacity is limited until 2026-12-02 07:00): the coordinator's later rulings of that day
(C-R17 to C-R19, C-S7-6 to C-S7-9, C-S3-1, and the S1, S3, S4, S5 and S6 session rulings
and landing rules) and the owner's approval of S4 T8's fourth round; then C-D3-1 to
C-D3-8, the coordinator's rulings on that revision's contradictions, and C-D3b-1 to
C-D3b-4 on what that pass found.
Revised again on 2026-12-02 by mx-architect (Opus 5.5, xhigh), docs pass D-5: S6-Q11, S6-Q12,
S6-Q21 as clarified, and C-D5-1, which revises S6-Q14 to comply with §1.9.2.
Revised again on 2026-12-02 by mx-architect (Fable 5.2, high), docs pass D-6: C-D5-2 and the
owner's approval of its option (c), which amends §1.9.2; then C-D6, the coordinator's
rulings on that pass's five decisions.

# Design grill: tiles, changes, caveats, bento layouts, RV book market data, Library, Coverage and the Thesis composer

by: user
date: 2026-12-01

This is a decision record. It does not lift the paid-run pause and carries no `lifts:` or
`configs:` line. No provider was called in writing it. The owner reviewed screenshots of the
latest redo build (folder `~/Desktop/bad design/`: `fix`, `replace`, `boring`, `bad design redo`;
file names are the owner's complaint) and the notes in
`~/Desktop/bad design/user notes/design notes.rtf`, and answered a grilling session. The rulings
below (G-1 to G-31) are taken from the session's relay. The relay file is not committed (it is
`00-rulings-input.md` in the lead coordinator's `.superpowers/sdd/design-grill/` folder), and
nothing here needs it to be read. It does not carry the owner's exact words, so none is quoted
here; the wording is the recording session's. It approves rules, not a build. The spec
text changes are in `02-spec-amendments.md`; the plan is `03-plan.md`.

Once committed this record lives on `design/base` at
`docs/superpowers/design-grill/01-ruling-design-grill.md`, beside `02-spec-amendments.md`,
`03-plan.md` and `briefs/`. O-23 is ruled (owner, 2026-12-01): this record, `02` and `03` stay
on `main` as the decision record, and `briefs/`, `reports/` and `landings.md` are removed from
`design/base` before the final PR. The ruling names no entry under `docs/rulings/`.

It amends `docs/rulings/2026-11-30-redo-review.md` (decisions `D-n`) and
`docs/superpowers/specs/2026-11-30-redo-redesign.md` (sections `§n`), both read at
`origin/design/base` `cb32b513d`. That copy of the spec already carries two amendments of
2026-12-01: `docs/rulings/2026-12-01-lead-less-prose.md` (§3.1 Prose) and
`docs/rulings/2026-12-01-unsettled-rating-status.md` (§4 Ratings & triggers). G-4 meets the first
of them; see O-20.

## Where the evidence came from (read before testing)

- The screenshots were taken from a local preview workspace,
  `/private/tmp/claude-501/cos-review-r16/`, run `20261201-123926-01` ("Northbridge Synthetic
  Group", as of 2024-12-31, pathway `credit_snapshot`). Its delivered handoffs are in
  `_engine/library/downloads/20261201-123926-01/`. They are richer than the tracked synthetic
  handoffs in `proof/handoffs/` on `design/base` (for example CP-5 there carries a
  `Clearance verdict` and a `Gaps register`; the tracked CP-5 does not). They are in no tracked
  commit. They were still on disk when this record was revised (2026-12-01). `/private/tmp` is
  cleared on reboot. See Open item O-5.
- The reproducible "Northbridge synthetic run" of the repo is `proof.serve` plus
  `docs/design/preview/drive-synthetic-run.cjs`, which publishes `proof/handoffs/*.md`. Expected
  values in the briefs are written from those tracked handoffs; where the evidence run differs,
  the brief says so.
- The workspace name suggests the build behind the screenshots was the local R16 review build,
  not `claude/redo-batch-1`. This is not recorded anywhere; it is not verified.

## What it amends

| Earlier rule | Where | Amended by |
|---|---|---|
| A warm or hot credit metric gets an amber or red tint, and a word or mark always accompanies the colour | spec §1.5, D-43 | G-3: neutral tile; a small pastel dot beside the figure, the band in a tooltip; the word "Warm" and the tint are removed |
| Each prose paragraph is drawn as its lead, opening to the paragraph | spec §3.1, D-34 | G-4: Bottom line and Key findings are always open, 1–3 numbered leads each with a source icon |
| A slot nothing fills is drawn as `–` with the gap icon | spec §3.1, D-49, D-22 | G-5: nothing collected, nothing drawn; the gap is in the icon count and Evidence › What's missing |
| A module page is an ordered list of slots | spec §3.1 | G-6: the same slots, arranged as a bento grid sized by content type |
| A change is text, a small bar, and words such as "up, better" | spec §1.2, §1.5, D-23 | G-7: one delta badge everywhere |
| Limitation rows and "What this run could not do" are drawn on the page | spec §1.3, §4 Overview; `DESIGN.md` Information architecture item 1 | G-8: off the page; carried by the source icon; the grid moves to Evidence › What's missing |
| Toggles share one style | spec §2, §4; `DESIGN.md` "Figures" | G-10: three styles (page tabs, card Figure/Table, period/case chips) |
| Market data is a flat file of one row per instrument | spec §6.2, D-5, D-6, D-8 | G-21: the RV book workbook read as it is |
| Issuers match by CIK, then ticker, then exact name or alias | spec §6.2 | G-22: Borrower Name exact, then Company, then admin alias; stored Bloomberg ID and FIGI |
| Coverage is a filter rail with Grid, Scatter and Trend views | spec §6.3, D-7 | G-24: a 12-column bento terminal |
| Library is a shelf | spec §7, D-48 | G-19: a sortable, filterable, virtualised table |
| Deliverables and any workbook are out of scope | spec "Scope" | G-25, G-26: Thesis composer and distribution, built last on the work PC |
| Light theme only; cards carry no shadow | `DESIGN.md` "Tokens", "Shape" | G-27: Light, Dark, Dim; soft depth |
| Components come from the sources `DESIGN.md` lists | spec §1.6, D-27; `DESIGN.md` "Component sources" | G-2: 21st.dev added, limited to the components in the owner's notes |

## Decisions

### Sequencing and sources

**G-1 Sequencing.** Work builds on the redo stack, not on `main`. The integration branch is
`design/base` (`cb32b513d` when this record was revised). It holds the redo stack and redo batch
tip `9e5ee278e`, the head of open PR 298. Before each brief is dispatched, the coordinator
re-reads the latest build and does not override work in flight. The batch may move again before
PR 298 merges. The PR manager owns `claude/redo-batch-1` and announces each new tip; the lead
coordinator merges it into `design/base` with a merge commit, never a rebase. A session that
designs on Forecast, Fundamental credit, Downside or any module's Bottom line first confirms that
`design/base` contains the announced tip. Evidence: delivery model in the relay. Amends: the spec
header's base (`origin/main` `98050ac`) and D-51's delivery. Acceptance: each brief names the
SHA it was written against; `git merge-base --is-ancestor <announced batch tip>
origin/design/base` exits 0 before a session starts; and the coordinator's pre-dispatch check
finds no open PR or local branch touching the brief's owned files that the brief does not name.

**G-2 Sources.** 21st.dev joins the approved component sources, limited to the components named
in the owner's design notes. Each is re-styled to `DESIGN.md` tokens, its licence is read before
use, and any new dependency gets a decision record. Evidence: `user notes/design notes.rtf`.
Amends: spec §1.6, D-27, `DESIGN.md` "Component sources". Acceptance: `DESIGN.md` lists 21st.dev
with the allowed component URLs; every adopted component names its URL and licence in the PR
body; `web/package.json` gains no dependency without a decision record.

### Display rules

**G-3 Tiles.** Tiles are neutral. Colour sits only on the year-on-year change. A warm or hot
figure gets a small pastel dot beside it, with the band in a tooltip ("5.5x–7.0x warm band"). The
word "Warm" and whole-tile tints are removed. The bands themselves stay. Evidence:
`fix/remove warm.png`. Amends: spec §1.5 "Credit temperature" row, D-43's word requirement.
Acceptance: a tile with gross leverage 6.57x shows no tint and no word, a warm dot, and the
tooltip "5.5x–7.0x warm band"; 2.80x shows no dot.

**G-4 Findings.** Bottom line and Key findings are always open. They show 1–3 lead sentences,
numbered, each with its source icon in the 21st.dev ai-tool-call style. The full paragraph is
behind "Read more". A run with no lead shows the paragraph's first sentence (this meets the
lead-less prose ruling of the same day, which draws a lead-less call open in full; O-20). Evidence:
`fix/key sentence or 1-3 max but should never be collapsed .png`,
`fix/should not be collapsed.png`, `fix/should not be collapsed copy.png`. Amends: spec §3.1
"Prose", D-34. Acceptance: on Northbridge Financial foundation, Key findings shows "1. Total
leverage fell from 3.75x to 2.80x." and "2. Interest cover rose from 3.20x to 4.00x." without a
click, each with a source icon (evidence run text; the tracked run writes other leads).

**G-5 Empty rule.** If nothing was collected, the card or section is not drawn. The gap shows in
the source-icon count and in Evidence › What's missing. Evidence:
`fix/no yoy comparator.png` ("Funding gap: No figure read…"). Amends: spec §3.1 "a slot nothing
fills is drawn in place as `–`", D-49 and D-22's empty slot. Acceptance: a slot whose every value
is "Not supplied" draws no card; its gap is listed in What's missing and counted on the module's
source icon.

**G-6 Bento.** Module pages are a bento grid that fills the width. A card's size follows its
content type: a metric 1 cell; a short list or small chart 2 cells wide; a table or wide chart a
full row; prose 2×2. Layout is CSS grid with dense packing, no library. Chart and table cards
have an expand button that widens them to a full row; the state is not kept. Evidence:
`fix/use the space card is big but empty.png`,
`boring/white card within cards and weak design.png`; notes ("Cards - too flat", "bento").
Amends: spec §3.1 Layout, `DESIGN.md` "Shape". Acceptance: at 1440, 1280 and 1024 px no module
page has an empty column gap wider than one cell beside a card, and no sideways scroll; expand
widens a chart card to the full row and a reload returns it to its size.

**G-7 Changes.** One delta badge everywhere (21st.dev serafimcloud badge-delta). Money is %
growth (`+7.1% YoY`), margins and rates in bps, multiples in x. Pastel green for better, red for
worse, with an up or down arrow. Inline delta bars and the words "up, better" are removed. The
dumbbell in Earnings and debt stays; its right column becomes the badge. Evidence:
`fix/YoY % and colour as a signal.png`, `fix/use % not absolute number.png`,
`fix/remove the bars and colour as signal.png`, `replace/Screenshot 2026-12-01 at 10.34.01.png`.
Amends: spec §1.2 "Changes", §1.5 "A number that moved", §4 Financial foundation Margins table,
D-23. Acceptance: Northbridge revenue $2,100m → $2,250m reads `+7.1% YoY`, green, up arrow, in
both the Earnings and debt dumbbell and the results table; no "+150" and no "up, better".

**G-8 Caveats.** Caveat sentences, "Synthetic data: …" limitation rows and the "What this run
could not do" grid come off the page. The source icon carries them by colour: red triangle for a
missing figure, amber diamond (21st.dev diamond icon) for a limitation or adjustment, blue "i"
for a basis, grey for sources; the chip shows the count. The pane groups caveats by figure, one
line per figure, not per period. The limitation grid moves to Evidence › What's missing;
Overview keeps one "N limitations" link. Evidence:
`fix/should be reachable but through source icon.png`, `replace/should be inside source chip.png`,
`fix/put bullet point or something not just grey empty box.png`,
`boring/Screenshot 2026-12-01 at 12.02.25.png`,
`bad design redo/Screenshot 2026-12-01 at 10.28.52.png`. Amends: spec §1.3, §4 Overview, §5,
D-19, D-20, D-22; `DESIGN.md` Information architecture item 1. Acceptance: Overview has no
"What this run could not do" block and one link "N limitations" that opens What's missing; the
forecast pane lists "Distributions" once with its periods, not seven lines.

**G-9 Confidence.** A ring gauge of about 64 px (21st.dev designali-in Gauge, MIT) with the
number inside and the module's status word beside it. Ring colour by status: High green, Medium
amber, Low or "Needs work" red. Placeholder bands ≥75 / 50–74 / <50 apply only when the module
writes no word. It sits in the module header and as one bento cell on Overview. A second marker
moves to the tooltip. Evidence:
`replace/use less space use circle with number and test in the middle.png`. Amends: spec §3.1
header "confidence". Acceptance: a module publishing 89 with band "High" shows "89" inside a
green ring and "High" beside it; no horizontal bar and no "/ 100".

**G-10 Toggles.** Three styles. Main page tabs: 21st.dev anubra266 tabs (underline; no counts,
no navy shadow, no dot). Card Figure/Table: balick segmented control, small, in the card's
corner. Period and case: sean0205 toggle-group chips, one row per card; Forward model's four
controls merge into one bar. Evidence: `replace/remove navy shadow on the botton, every other
button does not use this .png`, `replace/Screenshot 2026-12-01 at 12.03.50.png`,
`replace/provides nothing .png`; notes ("Sub toggle main app toggle and card toggle should
differ"). Amends: spec §2 report header, §4 Forward credit model, `DESIGN.md` "Figures".
Acceptance: the report tabs read "Overview Changes Modules Forecast Evidence Calendar" with no
number and an underline on the current tab; Forward model shows one control row.

**G-12 Recommendation and RV colours.** Pastel chips that keep the word. Recommendation: OW
green, modest OW light green, MW grey, modest UW light red, UW red; "Requires more work" amber as
a separate state. RV: Attractive green, Fair grey, Unclear amber, Expensive red. Evidence:
`bad design redo/too cultered, cramped and repetitive use one yield with seperate column for
yield and price.png`, `boring/Screenshot 2026-12-01 at 10.29.58.png`. Amends: spec §1.5 (new
rows), §4 Security selection chips, D-33 for these chips. Acceptance: Northbridge's "Requires
More Work" chips are amber with the words; "Fair" is grey. "Neutral" is O-8.

**G-15 Metric tile.** One layout everywhere, adapted from 21st.dev stats-cards-with-links: label
and source icon; a large value; `period · basis tag` and the delta badge. Comparator: actuals
YoY (QoQ for quarters); forecast years against the last actual (`0.29x · –1.96x vs LTM`). No
figure, no tile. Soft shadow. The "Better" pill and the "from X in FY23" line are removed.
Evidence: `replace/Screenshot 2026-12-01 at 10.34.01.png`, `fix/no yoy comparator.png`,
`fix/remove warm.png`. Amends: spec §4 Overview gauges strip, §1.3 caption, D-32. Acceptance:
Northbridge total leverage tile reads "2.80x", "FY24", badge `–0.95x YoY` green with a down
arrow; no "Better", no "Synthetic.", no "from 3.75x in FY2023".

**G-27 Themes.** Light, Dark and Dim (warm mid-grey ground, off-white text, muted pastels, AA).
System default; a switch in the account menu; kept per browser. One pastel token set across
themes; signature blue, saturated, for primary actions only. Depth: light = soft two-layer shadow,
hairline, hover lift on clickable cards; dark and dim = lighter surfaces. Every text-on-pastel
pair meets AA in all themes, checked by the contrast test. Evidence: notes ("Need dark mode",
"pastel colours", "Cards - too flat"). Amends: `DESIGN.md` "Tokens" (light only), "Shape" (no
shadow), spec §2 account menu. Acceptance: the contrast test passes every token pair in three
themes; switching theme in the account menu survives a reload in the same browser.

**G-28 Periods.** A chip group FY · LTM · Quarter on Financial foundation, Earnings changes and
Forward model. It offers only the periods the run holds. YoY or QoQ follows the chip; there is
no separate toggle and no module count beside it. Quarterly and LTM columns in module output are
a separate data task (G-29). Evidence: notes ("Allow for toggling between FY and quarters", "No
need to show number of modules completed next to modules"). Amends: spec §4 Financial
foundation, §1.2. Acceptance: Northbridge (FY2023, FY2024 only) offers FY and no LTM or Quarter
chip; badges read YoY.

**G-31 Miscellany from the notes.** "Chart tables for this run" moves from Forecast to Evidence.
Search uses 21st.dev aadixc0de keyboard-shortcuts. Selects use jolbol1 select. Evidence and
source icons take the apple-dock look. Tables take the HeroUI shape. Collapsed long-text
sections may use the nyxbui timeline. The issuer report gets a jump menu (sean0205
navigation-menu). Evidence: notes; `fix/Screenshot 2026-12-01 at 10.24.00.png` (select).
Amends: spec §4 Forecast, §5, §2. Acceptance: Forecast has no "Chart tables from this run"
section; Evidence › Audit holds it.

### Module layouts

**G-11 Instrument table.** Security selection "Recommendation by instrument" is a HeroUI-style
table: `Instrument | Rank | Price | Yield | RV | Recommendation | ⓘ`. Single values, tabular
figures, yield to 2 dp. No bars and no "rounded" text. "Prices as of <date>" in the header. A
missing price is `–` with a red source icon. Rank in short form (1L, SU). Evidence:
`bad design redo/too cultered, cramped and repetitive use one yield with seperate column for
yield and price.png`. Amends: spec §4 Security selection, D-38. Acceptance (tracked Northbridge):
rows "Synthetic secured notes | 1L | 93.80 | 7.01% | Fair | Neutral", "Synthetic unsecured notes |
SU | 88.12 | 8.90% | Unclear | Requires More Work", "Synthetic term loan | 1L | 99.25 | 6.08% |
Unclear | Requires More Work"; header "Prices as of 31 Mar 2025".

**G-13 Structure card.** Legal entities, Intercreditor and the evidence support map merge into
one card. Left: the entity chain (holdings → borrower → guarantors) with pastel, labelled links
(Ownership, Guarantee, Payment rank) and no white boxes. Right: the capital structure ladder
extended to Cash (negative), Secured, Unsecured, Subordinated, Net debt, Equity, EV, each with
amount, cumulative leverage and % of EV (SSIM style). EV and equity are hidden until the module
writes them. Who works out % of EV is O-9: delivery adds no analysis (`AGENTS.md`), so either the
module writes it or the owner approves one more ruled computation. A stacked bar, not a bump chart. Evidence:
`boring/white card within cards and weak design.png`,
`fix/needs EV equity and cash for complete cap table, check SSIM credit snapshot.png`. Amends:
spec §4 Legal & covenants and Business & governance structure chart, D-26, D-29. Acceptance:
Legal & covenants shows one Structure card; the ladder shows no EV or Equity row on Northbridge
(not written) and no empty placeholder for them. Which "evidence support map" is meant is O-9.

**G-14 Rates, FX & hedging.** Rate shock as grouped bars per shock (before and after hedges,
labelled), the hedge benefit as a delta badge. The hedged and unhedged split bar stays, in
pastel. Hedge terms are an always-open table (`Instrument | Covered | Rate/strike | Maturity`).
All-in cover and currency share are hidden when not collected. Evidence:
`boring/Screenshot 2026-12-01 at 11.43.44.png`, `fix/Screenshot 2026-12-01 at 11.44.00.png`.
Amends: spec §4 "Rates, FX & hedging … their present leads". The wording and colour of the hedge-benefit badge are O-10 and O-19. Acceptance (tracked
Northbridge): +100 bp bars $8m before and $5m after; +200 bp shows only the $16m before bar and a
red source icon; hedged $300m and unhedged $500m of $800m; the hedge terms row "Rate swap | Illustrative
USD floating debt | 4.00% | 2026" is visible without a click.

**G-16 Gap-count bug (fix first).** The Clearance card shows "Material 0" while listing a
Material gap, and Evidence › Trust shows "No gaps recorded". Counts must use the same reader as
the list (spec §3.2 item 2 mapping). Fixed test-first. Cause as read from source at
`e7161a96f` and re-read at `cb32b513d` (not run): the Clearance counts come from
`writtenCounts()` in
`web/src/pages/connected/report/leads/validationData.ts`, which copies the module's own
"Confidence inputs" table (the evidence run's CP-5 writes `MATERIAL 0`, `MINOR 1`), while the
list comes from the module's "Gaps register" (one Minor, one Material). Evidence › Trust's
"No gaps recorded" comes from `EvidenceGaps.tsx` (line 259 at `cb32b513d`); why it misses the
CP-5 register is not established. An earlier batch commit, `b58582ba0`, already changed how
`EvidenceGaps.tsx` maps severity words, so the fix starts by reproducing the fault on the current
base. The relay's guess ("typed severity field against written words") does not match
what the source shows. Evidence: `fix/use the space card is big but empty.png`; evidence run
CP-5 lines 111–125. Amends: spec §3.2 item 2, §5 Trust, D-44. Acceptance: on a CP-5 holding the
evidence run's "Gaps register", the Clearance card counts Material 1 and Minor 1, and Trust
lists both gaps. Disagreeing written counts are O-6. Ruling on S3's open Medium, M1 (owner,
2026-12-02, card answer "(a) One-line regex fix"): because O-6 keeps a module-written count off
the page, the Clearance card cuts count clauses ("Critical Issues: 1.") out of the decision
sentence it draws as its caption, and the clause end took a decimal point for a full stop, so
"Minor: 2.5x covenant headroom." would have drawn as "5x covenant headroom.". The clause end
ignores a "." followed by a digit. It is fixed test-first, as one commit appended to L-S3a.

**G-17 Clearance card.** Two cells: the status as a status badge (21st.dev arihantcodes) on the
left; Critical, Material and Minor counts as pastel chips on the right, each opening its gaps in
the pane. Evidence: `fix/use the space card is big but empty.png`. Amends: spec §4 "Evidence
validation … present leads". Acceptance: the evidence run's card shows a "Restricted" badge and
chips "Critical 0 · Material 1 · Minor 1"; clicking "Material 1" opens the pane on
"Acquisition financing terms are absent". Scope limit is O-7.

**G-18 Quick-win batch (ships first).** The logo moves into the 56 px rail as an icon; "Credit
OS" appears when the rail opens. Delete the "1 issuer · 1 published" pill, the Library State
filter, the Periods card, the "Synthetic." footers, the navy shadow on buttons and the tab
counts. Small grey text is darkened to near-black. Grey empty squares become a bullet or icon.
"Open the forecast" becomes a button. The 21st.dev diamond icon replaces the current one, same
colour. "Used by" shows the count only. Overview's downside label uses the `–$5m` formatter.
Evidence: `fix/move logo to same side as others, with credit OS only appearing when mouse moves
to uncollapse.png`, `replace/not relevant or required.png`, `replace/if run fails it does not
appear in library, so why even have the filter. .png`, `replace/provides nothing .png`,
`replace/remove navy shadow on the botton, every other button does not use this .png`,
`fix/put bullet point or something not just grey empty box.png`,
`fix/chanve to view forecast.png`, `replace/replace with provided icon keep colour  .png`,
`fix/SHA should never be visible repetiive "used by" number is fine or 18:18.png`,
`fix/Screenshot 2026-12-01 at 10.28.25.png`. Amends: spec §2, §7, D-47; `DESIGN.md` "Shell" and
text tokens. Acceptance: listed per item in `briefs/S1-foundation.md` (the briefs were removed by O-23; in git history at `515dcb155`) and, for the items that
sit in the kit's files (the "Synthetic." footers, grey squares, diamond glyph, "Open the
forecast", tab counts and tab shadow), in `briefs/S2-display-kit.md`; the removed "Synthetic."
text stays readable in the source pane.

### Market data, Library and Coverage

**G-19 Library.** Replaces R18's shelf (R18's own fate is O-4). A sortable, filterable table: rows about 36 px, sticky
header, groups by Sector L1 that collapse and show counts, virtualised rows for hundreds of
issuers. Columns: Issuer, Sector L1, Sector L2, Report, Total lev, Senior lev, Net lev, Int
cover (each with a YoY delta badge), Rating, Next event, Open. No liquidity. Filters: sector,
pathway, rating, period; search. A row expands to its runs (Changes, Deliverables). "View in
Coverage". A missing figure is `–` and sorts last. Evidence: `replace/not relevant or
required.png`, `replace/if run fails…png`. Amends: replaces spec §7 and D-48. Acceptance: with
300 synthetic issuers the DOM holds no more rows than fit the viewport plus a buffer; sorting
Net lev puts `–` last in both directions.

**G-20 Sectors.** BICS, not BCLASS. L1 is the BICS Sector, L2 the BICS Industry Group (the
list in `briefs/S4-market-data.md`, removed by O-23; in git history at `515dcb155`). Source: two pasted-value BDP columns added to the RV
book (`BICS_LEVEL_1_SECTOR_NAME`, `BICS_LEVEL_2_INDUSTRY_GROUP_NAME`), added on the work PC.
Fallback: a mapping table from RV-book tab to L1/L2. L3 is the RV book Sub-Sector. Sub-Group is
kept for peer matching. Evidence: notes ("Standardise sector classification"),
`~/Desktop/RV book/Screenshot 2026-11-27 at 15.42.52.png`. Amends: spec §6.3 sector filter, D-7.
Acceptance: an issuer row with both BDP columns filled takes L1/L2 from them; with them blank it
takes the tab mapping; with neither it is "Unclassified".

**G-21 Market data source.** The RV book workbook, read as it is. No Bloomberg API. The desk
refreshes formulas (ideally one sheet); the app never triggers a refresh and reads only the saved
file. The reader takes every sector tab's issuer table by header name (Company, Borrower Name,
Core Business Description, Sub-Sector, Sub-Group, Public/Private, Bloomberg, FIGI, Loan Type,
Ranking, Rating, Size, Margin, Maturity, Bid, Ask, Δ1D…ΔYTD, Mid YTM, Mid 3Y DM). `#N/A N/A`
is "not supplied". A changed header keeps the last good data and is reported to the admin.
Index-stat and sector-average blocks feed Coverage panels. Evidence: relay; RV book screenshots.
Amends: replaces spec §6.2's file layout (D-5, D-6, D-8 keep the interval, admin-only control
and last-good-data rule). Acceptance: on a workbook built at test time from the sector sheets in
`tests/fixtures/market-data/` the reader returns the row counts `schema.json` states for
issuer-layout sectors (entertainment 16, telecoms 40, it-services 35, software 80) and treats
every `#N/A N/A` as not supplied, never zero. The fixtures are CSV; the repo allows only two
tracked workbooks (`tests/test_repo_rules.py`), so no `.xlsx` fixture is committed.

**G-22 Issuer matching.** Borrower Name exact, then Company; an admin alias list; the matched
row's Bloomberg ID and FIGI are stored for later reads. Unmatched rows go to "Unclassified" and
an admin list. No fuzzy match. Amends: spec §6.2 matching. Acceptance: "Acme Holdings Inc" does
not match "Acme Holdings, Inc." without an alias; adding the alias matches it and stores its FIGI.

**G-23 OpenFIGI.** The public Bloomberg-run identifier API (not the Terminal), approved by the
owner. An admin-run, batched check after each RV book read, of new or changed FIGIs only. The
API key is a server secret. Flags: FIGI not found; name differs from Borrower Name; one FIGI
under two issuers; marketSector not Corp or type not loan or bond. It never corrects; flagged
rows get an amber source icon; an admin can switch it off. Purpose: cross-check FIGI accuracy
across the app and the RV sheet. Amends: new section after spec §6.2. Acceptance: with the
network call replaced by a recorded response, each of the four flag cases sets its flag and no
stored FIGI changes.

**G-24 Coverage.** Replaces R16's layout, starting from R16 as the Wave 4 session finishes it
(O-4). A 12-column bento with 32 px rows. Top strip: saved
screens, "RV book · read hh:mm", period group, search, filter chips (21st.dev andrewlu0
filters). Main 8 columns: the issuer grid (Issuer, L1/L2, rating, 3Y DM, Δ DM 1M, YTM,
net/total/senior lev with badges, cover, news; sort, column chooser, pinned header). Side 4
columns, stacked: scatter against DM, RV-book sector averages, index stats, the selected
issuer's quartiles and peers; each expands to 12 columns and has a compact/detailed depth
toggle. Trend is a panel. The legend lives in header tooltips (no paragraph; no warm or hot
words). Charts: 21st.dev paceui TanStack pinned tooltip and parallel coordinates; force network
and treemap later. RV-book market metrics live in Coverage and the L3 drill-down, not Library.
Evidence: notes ("bento terminal", "depth toggle"). Amends: replaces spec §6.3's layout (D-7);
§6.4–§6.6 rules stand. Acceptance: at 1440, 1280 and 1024 px the grid holds 8 of 12 columns and
the side panels 4, with no sideways page scroll.

### Later phase (work PC)

**G-25 Thesis composer.** Credit Snapshot becomes the Thesis composer on the Deliverables tab.
The analyst writes the recommendation (G-12 scale), a 3–5 sentence thesis, up to 6 strengths and
6 weaknesses (label | line), and an optional historical-performance note. Module findings are
offered as suggestions only. The app fills Financials, Balance sheet and Credit metrics
read-only from the run. Preview in the SSIM layout (reference
`~/Desktop/Enterprise data/credit snapshot/Screenshot 2026-11-13 at 10.43.56.png`). Export Excel
and PDF stamped with run, author and date. The thesis is saved on the run with versions.
Evidence: notes ("Credit snapshot - should be excel canvas app design in bento style report").
Amends: spec "Scope" (Deliverables and any workbook were out); and, if the owner confirms,
`docs/rulings/2026-11-25-deliverables-and-recommendations.md` R1, R2, R3 and R5 and two
`AGENTS.md` lines (O-8, O-21). Acceptance:
saving twice keeps two versions; an export carries run ID, author and date; a seventh strength
cannot be added.

**G-26 Distribution.** Primary: an Outlook draft file (`.eml` marked unsent, with attachments and
recipients from the app's users) opened in the user's Outlook (enterprise M365, classic Outlook
on the work PC; new Outlook untested). Fallback: in-app share (a notification and a Deliverables
entry; reads logged). Graph-created drafts only later, with an IT app registration. Every send is
logged on the run. Amends: spec "Scope". Acceptance: the downloaded `.eml` opens in classic
Outlook as an unsent draft with the attachments and recipients (work-PC test, O-3).

**G-29 Data tasks.** Module output gains a working-capital line so cash conversion reaches FCF;
EV, equity and cash for the capital structure; quarterly and LTM columns. Evidence:
`fix/missing WC to achieve FCF.png`,
`fix/needs EV equity and cash for complete cap table, check SSIM credit snapshot.png`,
`replace/should be inside source chip.png`. Amends: spec §3.2 items 3 and 4. Acceptance: on the
proof handoffs, Financial foundation's cash conversion steps from EBITDA through working capital
to FCF with no unexplained residual. Basis (owner, 2026-12-01): the cash conversion ladder
starts from Adjusted EBITDA; a year with no Adjusted EBITDA skips the reconciliation check. In
such a year the bridge starts from Reported EBITDA, labelled as such (owner, 2026-12-01, card
answer "Start from Reported EBITDA").
Interim rule (coordinator, 2026-12-01; it stands until the owner says otherwise): the check
records a flag and never rejects a handoff, and it applies only to new launches; retained
handoffs, CP-8 and resume reads are never rejected for a missing working-capital row.

**G-30 Landing, login and Signal.** Built last on the work PC. Landing and login: 21st.dev
animated-beam (module pipeline), data-connector-showcase, gradient-wave, grid-pulse,
floating-icons hero, provably; premium-verification-widget as a how-it-works intro. Signal:
messaging-people-list, use-tags, onboarding-05, timeline-05, c-input-group-32, alert-badge,
creator-community-arc. Collect components, design notes and spec first; the work-PC prompt is
staged so each stage proves function before visuals. Amends: spec "Scope" (Signal screens out).
Acceptance: none yet; a spec is a stage output.

## Already fixed, do not change

- The Downside scenario table.
- The assumptions grid in % by year, with the case control.
- Security selection's instrument matrix with chips.
- The baskets table.
- Evidence opens on Trust, with hashes under Audit.
- `–$5m` formatting inside Downside.

## Open / waiting on owner

No item below is still open, except the two Thesis-composer questions filed under O-8, which
stay with the owner for the work-PC phase. On 2026-12-02 the lead coordinator ruled on the
items the owner had not answered, under the owner's `/goal` of that day, typed in the lead
coordinator's session: "act as coordinator, manage sub-sessions and apply your
recommendations to all questions and issues to plan completion." Each such ruling is the
coordinator's recommendation applied as the ruling, and carries a C-number. An owner ruling
(a G-item, `AGENTS.md`, a dated `docs/rulings/` file, or the global gate rules) wins over a
coordinator ruling. After a contradiction check the same day, seven of the rulings were
revised to follow the owner's rulings and two were withdrawn (C-O21 and C-P4); the owner then
ruled on both (O-21 below; the final PR's cap under "Rulings after S0"). The text below is
the text as it stands after that. Each item keeps its question as the record of what was
asked. Still with the owner: the two O-8 questions, merges to `main`, credentials, paid runs
and the work-PC stages, which need the owner's work PC (they include O-3's test and O-28's
columns).

- **O-1 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O1): the RV-book tab mapping ships
  empty.** The admin-edited mapping table (`AGENTS.md`) is the source. It ships empty (S4's
  `TabMapping`) and the Admin fills it on S4's admin page (T7). Until a tab is mapped, its
  issuers' L1 and L2 read "Unclassified". No mapping is invented in code. When the owner adds
  the BDP columns (O-28), those win for L1 and L2. The question was the BICS confirmation of
  the RV-book tab mapping: a draft mapping is in
  `briefs/S4-market-data.md` (removed by O-23; in git history at `515dcb155`) for confirmation. Several tabs are ambiguous (Healthcare IT, Life
  Sciences, Energy, Industrials, the truncated "Comm…" tab), and the screenshot may not show
  every tab.
- **O-2 Closed.** `design/base` exists on GitHub at `cb32b513d` and holds redo batch tip
  `9e5ee278e` (local and GitHub agree; it is the head of open PR 298). The standing rule is in
  G-1.
- **O-3 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O3): the Outlook `.eml` test stays
  the work-PC stage test.** The owner runs it on the work PC (`docs/work-pc/design-grill-pack.md`). The
  question was whether classic Outlook (and new Outlook) opens the `.eml` as an
  editable unsent draft with attachments and recipients.

Found while writing (owner to decide):

- **O-4 Ruled (owner, 2026-12-01): R16 lands through `main`; R18 is dropped.** R16 (card
  answer "Merge PR 308 to main"): PR 308 (`claude/redo-r16-coverage-page`, which holds R15, R17
  and R17b) was merged to `main` as `c3c1c967d`. The lead coordinator then merged `origin/main`
  into `design/base` with a merge commit, `e4e01d467`, logged as L-R16 (2026-12-02). The list
  of files closed until R16 landed is lifted and they pass to their Phase B owners (`03-plan.md`
  §5). R18 (card answer "Drop R18; S5 takes what it needs"): R18 is not landed and its PR 309
  is closed. S5 may re-make any back-end piece it needs from it (for example
  `react_frontend/library_cards.py`) in Phase B, under its own review. S6 starts from R16's
  layout as landed and changes it to G-24's bento; it checks that each R16 finding is closed
  and does not fix them again. The question was that `claude/redo-r15-coverage-service`,
  `claude/redo-r16-coverage-page`, `claude/redo-r17-screens`, `claude/redo-r17b` and
  `claude/redo-r18-library-shelf` were local only, not on GitHub and not in `design/base`, all
  forked from `96c21c0bc` and 140 commits behind `design/base`, while the Wave 4 coverage
  session finished R16 on its present layout. The ruling does not answer the owner items the
  Wave 4 session left open: the period-group labels R15 writes ("Q · Q3-26"; 25 groups, 17 with
  two issuers or fewer), a trend that joins different period kinds, two notations for a negative
  ("–180bps" and "(0.40x)"), and the peers `coverage_peers` lists for an issuer with no net
  leverage (D-14). Relayed by the lead coordinator from the owner's card answers.
  Those four leftovers are ruled (coordinator, 2026-12-02, under the owner's /goal; C-O4r).
  Period-group labels: R15's labels are kept. A trend line breaks where the period kind
  changes (FY, LTM, Quarter; `periodKinds`) and never joins kinds (S6, Phase B). Negatives:
  one display notation, the frozen `displayNumber`, with the written form kept in the trace
  drawer. Peers for an issuer with no net leverage: the peers are listed, and the issuer's own
  value takes the empty rule, "not written".
- **O-5 Ruled (owner, 2026-12-01): option (b).** The evidence run's CP-5 "Clearance verdict"
  and "Gaps register" sections are added to `proof/handoffs/CP-5.md`, so the tracked run
  reproduces G-16 and G-17. The question was that the evidence run is in `/private/tmp`; option
  (a), freezing its 17 delivered handoffs into the repo as a design fixture, was not chosen.
- **O-6 Ruled (owner, 2026-12-01): Evidence › Audit only.** The page shows only the count from
  the gaps list (G-16); a module's written count that disagrees is kept in Evidence › Audit and
  is not shown on the page or in the pane.
- **O-7 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O7): Scope limit gets a chip.** The
  Clearance card has a fourth chip, "Scope limit", grey. All four chips are always drawn, a
  zero drawn as 0. The question was: spec §3.2 has four severities; G-17 names three chips.
  Owner to decide
  whether Scope limit gets a chip.
- **O-8 Ruled (owner, 2026-12-02): the recommendation words.** Card answer "Yes, as S2 built
  it": "Strong OW" and "OW" are green, "Strong UW" and "UW" are red, and "Neutral" is an
  outline chip that keeps its word (no fill; `recommendationRole` returns `null` for it, spec
  §1.9.5). G-12's other chips are as written. The question was that CP-3 writes "Neutral" and
  "Requires More Work" while G-12's scale has no "Neutral", and that the 2026-11-25 ruling names
  the ends of the scale "Strong OW" and "Strong UW" where G-12 says "OW" and "UW". The answer
  covers the chips only. Two questions filed here are not answered by it and stay with the
  owner for the work-PC phase, with O-21: whether the Thesis composer offers the proposed
  recommendation of the 2026-11-25 ruling (R5, R6) as a suggestion, and whether G-25 replaces
  that ruling's R1 (Deliverables shows no contents), R2 (thesis left blank in the workbook), R3
  (the Credit Snapshot PDF dropped) and R5 (the analyst confirms in the workbook). Relayed by
  the lead coordinator from the owner's card answer.
- **O-9 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O9, revised the same day): the
  Structure card.** Financial foundation (CP-1) writes EV, equity and % of EV, each with the
  basis the module states (book or market value), as G-29 and `02` §3.2 item 3 ask. S7 adds
  the three fields to the CP-1 contract in L-S7b. No `AGENTS.md` exception is made: the page
  computes nothing. The Structure card does not draw Evidence validation's support map
  (`AGENTS.md`: text written for another module is drawn nowhere); it carries one link to that
  module's "Map: support and contradiction". Until the fields are written, the EV slots take
  the empty rule (§1.9.6). Completed by C-R2 (coordinator, 2026-12-02): the Structure card
  draws only Legal & covenants' own written figures; EV, equity and % of EV are drawn on
  Financial foundation's page, where CP-1 writes them, and the card carries one link to them.
  Completed again by C-R10: the whole ladder is drawn on Financial foundation's page, and the
  card draws CP-4's own items with two links. For a capital-structure row written Not
  supplied, C-S7-5 replaces "the empty rule until written": the row is not drawn. The first
  form of C-O9, replaced: the card drew that support map
  and S7 added no EV or equity field. The question was which
  "evidence support map" G-13 means (the build's only support map
  is Evidence validation's "Map: support and contradiction"; Legal & covenants draws "Legal
  entities" and "Intercreditor" only), which module writes EV and equity (book or market value),
  and whether the module writes % of EV or the page may compute it under a new `AGENTS.md`
  exception.
- **O-10 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O10): the direction table gains two
  rows.** "EBITDA margin: higher is better" and "added interest: lower is better" are added
  to `DESIGN.md`'s direction table (S1, L-S1b). The question was: G-7 colours better and worse
  by `DESIGN.md`'s direction table, which
  lists neither margins nor added interest from a rate shock. Unlisted measures stay grey. Owner
  to decide whether to add "EBITDA margin: higher" and "added interest: lower".
- **O-11 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O11): hedge terms.** The always-open
  table adds the module-written Notional column. The question was whether the always-open
  table adds a Notional column (the module writes
  one).
- **O-12 Closed.** The repo copies were refreshed in `e76462640`, which `design/base` holds:
  `mx-architect` Fable at high, `mx-advisor` Opus at high, and the project `CLAUDE.md` says the
  same. The coordinator still runs the drift check in the project `CLAUDE.md` before the first
  cloud session.
- **O-13 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O13): peer-layout tabs.** As S4 built:
  a peer-layout tab reads "peer layout: not read", and all 25 issuer-layout headers are
  required (C-R11). The question was:
  `tests/fixtures/market-data/schema.json` records a second RV-book
  layout ("peers": no Borrower Name, Sub-Sector or FIGI). G-21 names only the issuer layout.
- **O-14 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O14): later reads.** Matching uses a
  stored FIGI first, then Borrower Name, Company, alias. S4 builds the FIGI-first step in
  Phase B (its matching module). The question was: G-22 stores Bloomberg ID and FIGI "for
  later reads". Owner to confirm that
  later reads match the stored FIGI first, then Borrower Name, Company, alias.
- **O-15 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O15): OpenFIGI limits; closed.** As S4
  built from the declared docs. The question was: the relay's "5/min unkeyed, 20/min keyed"
  match, from memory, the
  search and filter endpoints; checking a FIGI uses the mapping endpoint, which has different
  limits. The controller fetches current docs before S4.
- **O-16 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O16): the per-run RV refresh.** G-21
  covers Coverage's read only; `sector_rv_refresh.py` is unchanged. The question was:
  `src/deploy_workflow/sector_rv_refresh.py` orchestrates a
  work-PC refresh command per run. G-21 says the app never triggers a refresh. Owner to decide
  whether G-21 retires that adapter or covers only Coverage's read.
- **O-17 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O17): evidence with no ruling;
  closed.** No change beyond G-18. The question was:
  `boring/Screenshot 2026-12-01 at 11.48.04.png` (covenant
  headroom ladders) and `boring/Screenshot 2026-12-01 at 12.02.02.png` (Overview module grid)
  are filed as "boring" but no ruling names them, apart from G-18's grey squares and
  "Synthetic." text.
- **O-18 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O18, revised the same day): Library
  and Coverage columns.** G-19's and G-24's "Senior lev" column is drawn in Library and
  Coverage. It reads Financial foundation's "secured leverage" and is headed with the measure
  the module wrote ("Secured lev"), so the label keeps the written measure. "Rating" is
  unchanged: in Library, the index rating as written. The first form of C-O18, replaced: the
  column was not drawn. The question was which field "Senior lev"
  reads (Financial foundation writes
  "secured leverage"), and whether "Rating" is the computed composite or the index rating.
- **O-19 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O19): proposed sizes and words,
  approved as built.** Approved: S1's theme values (they meet the §1.9.1 contrast floors),
  S2's and S6's proposed words, and S5's proposed sort, search and group rules. All stay open
  to change at the end-of-run Impeccable critique. Added: S1 raises the Dark and Dim chart
  series to at least 3:1 against `surface-card` (WCAG 1.4.11; series 1, 2, 5 and Other fail in
  Dim), Light unchanged, in L-S1b. The question was: `02-spec-amendments.md` gives proposed px
  values and a few
  proposed words where the rulings are silent (bento cell, badge, chips, shadow, rank short
  forms, the hot-band tooltip, the hedge-benefit badge). Owner to approve them on the S1 and S3
  mock-ups.
- **O-20 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O20): the lead-less prose ruling
  holds.** A lead-less Bottom line or Key finding is drawn in full and never truncated
  (`docs/rulings/2026-12-01-lead-less-prose.md`). G-4's "Read more" applies only to a
  paragraph with a `Lead:` line. The question was: G-4 shows a lead-less paragraph's first
  sentence with "Read more".
  `docs/rulings/2026-12-01-lead-less-prose.md` (same day) draws the Overview call and a module's
  lead-less opening Bottom line open in full, and says module prose is never truncated; batch tip
  `9e5ee278e` built that. Owner to decide which holds for a lead-less Bottom line and Key
  finding. Until then S2 leaves the built lead-less behaviour alone and applies G-4 only to
  paragraphs that carry a `Lead:` line.
- **O-21 Ruled (owner, 2026-12-02): the `AGENTS.md` wording is approved.** The owner's words,
  relayed by the lead coordinator: "approve O-21 wording and exempt the final PR". Change 2
  below is applied to `AGENTS.md` as `248a3dc7c`: the Deliverables page is tiles and the
  Thesis composer, with the analyst's own thesis text and a preview of the Credit Snapshot
  filled from the run, and the Thesis export is the Credit Snapshot workbook, not a second
  workbook. Change 3: the one-workbook bullet stands and no PDF file is approved (R3 stands; a
  PDF is the purpose report opened in the print dialog). The two Thesis-composer questions
  filed under O-8 stay open for the work-PC phase. The coordinator's own ruling of that day,
  C-O21 (no `AGENTS.md` change, the composer on its own page), was withdrawn before the owner
  ruled. The question was: `AGENTS.md` says the
  Deliverables page is "tiles
  only" and "shows no contents of the files", allows exactly one generated workbook (the Credit
  Snapshot, enforced by `tests/test_repo_rules.py`) and the 2026-11-25 ruling dropped its PDF.
  G-25 shows a preview on the Deliverables tab and exports Excel and PDF. Owner to approve the
  `AGENTS.md` wording below and to confirm that the Thesis export is the Credit Snapshot workbook
  changed, not a second workbook.
- **O-22 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O22): an issuer the RV book does not
  hold.** L1 and L2 read "Unclassified"; L3 is the run's own catalogue sector, labelled as
  the run's. The question was: Library and Coverage read a sector from each run's catalogue
  today (the notes call it "more of level 3"). G-20 sets L1 and L2 from BICS and L3 from the RV
  book Sub-Sector. Owner to decide what is shown for an issuer the RV book does not hold: only
  "Unclassified", or the run's own sector as L3.
- **O-23 Ruled (owner, 2026-12-01): keep rulings, drop briefs.** `01-ruling-design-grill.md`,
  `02-spec-amendments.md` and `03-plan.md` stay on `main` as the decision record. `briefs/`,
  `reports/` and `landings.md` are removed from `design/base` before the final PR. The
  question was that the project `CLAUDE.md` says briefs live in `.superpowers/sdd/<plan>/`
  and are never committed, while this plan commits them under
  `docs/superpowers/design-grill/` so cloud sessions can read them. The ruling names neither
  `declared-inputs-21st.md`, which these three documents cite, nor an entry under
  `docs/rulings/`. Relayed by the lead coordinator from the owner's card answer.
- **O-24 Ruled (owner, 2026-12-01): land on green.** The lead coordinator lands each ready
  landing on `design/base` once its diff read, answer-key check, ownership and drift checks pass
  and its gates exit 0, then reports it. No separate word is needed for a landing. Merging
  `design/base` into `main` still needs the owner's word.
- **O-25 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O25, revised the same day): signature
  blue.** G-27 (owner) holds: saturated `action` blue is only on primary actions. Links, the
  focus ring, the current-tab underline and positive figures use `pastel-blue-ink` (`02`
  §1.5). S1 checks that the focus ring keeps at least 3:1 against every ground in each theme.
  The first form of C-O25, replaced: links and the focus ring kept saturated blue. The
  question was: G-27 keeps saturated blue for primary actions only. Links, the focus
  ring, the current-tab underline and positive figures in models and Forecast use the same blue
  today. Owner to decide on the S1 mock-up which of them move to a pastel ink.
- **O-26 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O26): Codex sandbox and approval
  setting; closed.** No change to the setting. The question was raised in the owner's
  session and was with the owner. No
  brief depends on it.
- **O-27 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O27): OpenCode `ultrafast`;
  closed.** No change to the setting. The question was raised in the owner's session and was
  with the owner. No brief depends
  on it.
- **O-28 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O28): the two BDP columns,
  unchanged.** They stay the owner's work-PC stage 0 action; until then L1 and L2 come from
  the admin table (C-O1). As written before the ruling: the owner adds
  `BICS_LEVEL_1_SECTOR_NAME` and
  `BICS_LEVEL_2_INDUSTRY_GROUP_NAME` to the RV book on the work PC as pasted values
  (`docs/work-pc/design-grill-pack.md` stage 0). Until then L1 and L2 come from the tab mapping (O-1).
- **O-29 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O29): virtualised rows; closed.**
  In-house windowing (S5's `useRowWindow`, landed). The question was: G-19 asks for
  virtualised rows. `web/package.json` has no windowing
  package. Owner to decide: in-house windowing, or a package with a decision record.
- **O-30 Ruled (coordinator, 2026-12-02, under the owner's /goal; C-O30): "Δ DM 1M".** The book's Δ 1M is
  drawn as written under the book's own header; no DM history is kept. The question was:
  G-24's grid lists "Δ DM 1M". The RV book's Δ columns (Δ1D to ΔYTD) are
  price changes in the synthetic sheets written from the owner's screenshots, and the application
  keeps no history of DM. Owner to decide: draw the book's Δ 1M as written, under the book's own
  header, or keep a history of reads so a DM change can be drawn. Until ruled, S6 draws the
  book's Δ 1M as written and does not call it a DM change.
- **O-31 Delivery rulings.** The owner's rulings on running all cloud sessions at once, on the
  Wave 4 session and on how the coordinator watches progress are recorded in `03-plan.md` §0 as
  relayed. They change delivery, not a design rule above. Owner, 2026-12-01: S1 to S7 run as
  seven concurrent cloud sessions (the dev-coordinator spec proposes a pilot ceiling of four
  active workers per project; the owner approved seven); subscription only, with no API key and
  no metered route, and a route out of capacity is queued, not switched to paid; no deadline; a
  2-hour limit per attempt (an attempt still running at 2 hours is stopped, its branch
  checkpointed, and the finding goes into the session report); the S0 documents are written by
  `mx-architect`, not `mx-scaffold`.
- **O-32 Ruled (owner, 2026-12-01): count in the top strip.** Coverage issuers that belong to no
  period group because they state no end date are shown as one count in the top strip, which
  opens a list of them; no paragraph is drawn. This replaces the spec's note (§6.4, an issuer
  "left out with "end date not stated"") and R16's behaviour of drawing nothing, which G-24
  would otherwise have kept; R16's page test asserts that behaviour and changes under this
  ruling. The count's words are **proposed** in spec §6.4 (O-19). Relayed by the lead
  coordinator from the owner's card answer.

## Rulings after S0 (2026-12-01 and 2026-12-02)

The four items below are copied from the lead coordinator's record of the owner's card
answers and words, except the last of them, which was relayed. The coordinator's own
rulings of 2026-12-02 follow them under their own heading. O-4 and O-8 are recorded in the list above and the S3 M1 ruling under G-16.

- **The kit grid's export name (G-6; owner, 2026-12-02).** Card answer "Rename the new one
  BentoGrid". The kit grid is exported as `BentoGrid`. The `Bento` that
  `report/overview/Tile.tsx` already exports stays until its last importer moves to the kit
  (spec §1.9.7).
- **S4's inherited Medium (owner, 2026-12-02).** Card answer "S4 fixes it in Phase B". S4's
  `mx-adversary` review found that the repository's workbook parser (`xlsx_content` in
  `src/deploy_vii/preparation.py`, which is not one of S4's files) caps expanded bytes but not
  cell count or string length. S4 adds a cell-count cap and a string-length cap in Phase B,
  test-first, under `mx-adversary` review; the file is S4's for that change (`03-plan.md` §5).
  The test sets a low cap and does not reproduce the memory growth (`03-plan.md` §7).
- **S4 T8's fourth fix round (owner, 2026-12-02).** The owner's words: "Yes, round 4".
  Approved on the coordinator's recommendation: one fresh `mx-feature` round on T8, limited
  to this task's findings H2 (charge each 16 KB chunk before it is fed), M1 (`_PIECE_BYTES`
  48), M2 (count cells first, so the cell-count message comes first; 768 MiB and 200,000
  kept) and M3 (`ET.ParseError` from `xlsx_content` becomes a path-free `ValueError` inside
  `preparation.py`), then `mx-adversary`. The findings that predate the change are the
  owner's open findings, parked and not in T8: H1 (a ZIP member's size understated, so
  decompression is unbounded), H3 (`handoff.py`'s page text outside the budget), M4
  (`prepare()`'s pack serialisation outside the budget) and L1 (the CPU cost of parsing the
  ZIP directory). T8's ledger line will show `fix-rounds=4`, owner-approved. What round 4
  found, and the fifth round still with the owner, are under "S4" below.
- **PR 298's deferred items (relayed by the PR manager, 2026-12-01; not seen as the owner's
  words).** The Forecast grid's default view: "Calculated if no written", ruling
  `docs/rulings/2026-12-01-forecast-grid-default-view.md`, fixed by the PR manager in
  `visuals/ForecastStatement.tsx`. When this was written (2026-12-02) that ruling file and the
  fix were in open PR 312 (`claude/deferred-298-fixes`) and not yet on `main` or `design/base`.
  The net leverage chart's dropped labels: "Leave to the redesign", routed to S3
  (`visuals/ForecastPath.tsx`, `report/overview/chartText.ts`). The back end's `_PAST_RATING`
  reading only the first word: no defect. The table is `03-plan.md` §2a.

### Coordinator rulings of 2026-12-02 (under the owner's /goal)

Each is the lead coordinator's recommendation applied as the ruling, under the owner's `/goal`
quoted at the top of "Open / waiting on owner". The O-item rulings (C-O1 to C-O30, C-O4r) are
in that list. An owner ruling wins over a coordinator ruling: C-P2, C-S2-13, C-S2-18 and
C-S4-6 below are as revised after the contradiction check of the same day, and C-P4 is now
the owner's ruling. Where a ruling names an answer-key correction, the corrected values are copied
from the tracked proof or fixture, not from production code.

Plan items (`03-plan.md` §2a, §6, §11):

- **C-P1 S7's reconciliation.** The 0.5-of-the-unit tolerance is approved. The check stays
  flag-only (no rejection, no feedback) for this redo.
- **C-P2 (revised, then completed by C-S7-3) G-28's quarterly and LTM columns for CP-1B and
  CP-2G.** G-28 and G-29 (owner) stand. CP-1B: S7, in L-S7b, extends the T4.4 check
  (`src/deploy_workflow/method_scripts_cp1b.py`) to accept quarterly and LTM columns,
  test-first. CP-2G: `_check_flow_period` (`src/deploy_workflow/owners/cpos_forecast.py`) is
  unchanged. It already takes an LTM base and quarter-end balances, and a quarter flow is
  never a twelve-month base. CP-2G gets one instruction sentence (flows sit on the
  fiscal-year column; balances may sit at a quarter end), and its chips offer FY. An LTM flow
  base is unreachable, because CP-1 never heads a statement column with LTM (G-29). Both
  files passed to S7 for Phase B (`03-plan.md` §5). The first form, replaced: the columns were
  out of this redo. The second form, replaced: `_check_flow_period` was to be extended.
- **C-P3 The notation remainder (`03-plan.md` §2a).** A session that edits a file in Phase B
  applies spec §1.1 and §1.2 there through the frozen helpers; the rest of the unowned files
  go to the end batch.
- **C-P4 The final PR and the 800-line cap: ruled by the owner (2026-12-02).** The final PR is
  exempt from the 800-line cap, and its body records the exemption. The owner's words, relayed
  by the lead coordinator: "approve O-21 wording and exempt the final PR". The coordinator's
  own ruling to the same effect had been withdrawn, because an exemption loosens a global
  gate, which only the owner may do.
- **C-P5 Figma (revised by C-D3-7, 2026-12-02).** Figma is connected in the lead
  coordinator's session and used locally by the coordinator at the end-of-run design
  review; cloud sessions cannot reach it. The first form, kept as the record: "Not used:
  the connector is not connected. Design runs on `DESIGN.md`, the owner's screenshots, the
  Impeccable critique and the browser checks."

S4 Phase B (S4's report, "rulings needed"):

- **C-S4-1 (B-L1).** `tests/test_coverage_market.py`, `tests/test_coverage_service.py` and
  `tests/test_r17b_news_join.py` pass to S4 for T5b only. Each changed expectation is marked
  G-21 or G-22 and its reason is in the report.
- **C-S4-2 (B-L2).** The RV-row to instrument-key mapping is approved as built. `price`,
  `spread` and `currency` are not supplied: gaps, nothing computed.
- **C-S4-3 (B-L3).** S6's acceptance example is corrected (a coordinator-ruled key correction,
  its reason recorded): Kestrel Ridge's 3Y DM and YTM read "–" for a 2026 read, as R16-1
  draws, and a second example uses an instrument in the "3 to 5 years" bucket at the
  fixture's read date, its values copied from the fixture by S6's controller (not the
  implementer); S6's reviewer checks them against the fixture.
- **C-S4-4 (B-L4).** `react_frontend/__init__.py` passes to S5 in Phase B for the one change
  that passes the desk into `library_cards.py`, after L-S4b1 lands.
- **C-S4-5 (B-L5).** `web/src/pages/connected/AccountSettings.test.tsx` passes to S4 for T7,
  changed expectations marked.
- **C-S4-6 (B-L6; completed).** L-S4b splits. L-S4b1, the back end (T5a, T6, T5b, T8), waits
  for L-R16 and L-S4a (both landed). L-S4b2, the admin page (T7), waits for L-S4b1, L-S1a and
  L-S2a: T7 edits the mapping the back end stores. Whatever waited for "L-S4b" for the reply
  fields (S5, S6) waits for L-S4b1.
- **C-S4-7 (B-O1).** The rating cell is read by position, Moody's then S&P: approved.
- **C-S4-8 (B-O2).** S4 adds a word table for the RV book's Ranking words (each word the book
  writes to a seniority group of R15-26), in code with a test. An unknown word stays "other"
  and is shown as written.
- **C-S4-9 (B-O3).** Mid 3Y DM in bps and Mid YTM in %: approved. The column headers name the
  units.
- **C-S4-10 (B-O4).** Margin is not mapped to spread and no price is computed: approved.

S2's report items:

- **C-S2-2.** Table density on unowned pages (spec §1.7.6): accepted.
- **C-S2-3.** The `Segmented` restyle reaching Coverage: accepted (Coverage is no longer
  frozen).
- **C-S2-4.** `parts/ModuleNav.tsx`'s glyph and blue: S3 fixes them in L-S3b.
  `libraryRows/*`: S5, Phase B. `PublishedTrace.tsx` and `visuals/EventLane.tsx`: the end
  batch, under C-O25.
- **C-S2-13 (revised) T6's forecast tiles.** G-15's comparison is kept: a forecast tile
  compares with the last actual period the module writes and names it ("vs FY2025"; "vs
  LTM" where a module writes LTM). The tiles show the last forecast period written (FY2027E
  on the tracked proof); nothing is invented. The T6 tile key is corrected (a
  coordinator-ruled key correction): its values are copied by S2's controller (not the
  implementer) from `proof/handoffs/CP-2G.md`, and S2's reviewer checks them against that
  file. The Margins Δ gap on the tracked CP-1 stays a gap.
- **C-S2-16.** T6 owns `overview/OverviewCreditGauges.tsx` and T7 owns
  `overview/LimitsRow.tsx`, if `03-plan.md` §5 names no other owner for them (it names S2).
- **C-S2-17.** S3 applies T8's findings pattern to `leads/foundation/template.tsx` in L-S3b.
- **C-S2-18 (revised).** Every key finding is drawn in full; none is hidden behind a
  disclosure (the lead-less prose ruling: module prose is never truncated). The first form,
  replaced: the findings after the third sat behind "Show N more findings".
- **C-S2-19.** `.gitignore`: `/web/node_modules/` becomes `/web/node_modules`, which also
  matches a symlink. A coordinator dispatch.
- **C-S2-21.** S1 removes the dead `cs-report-nav` rules in L-S1b; S3 removes `Forecast.tsx`'s
  second case control in L-S3b.
- **C-S2-22.** T8: a section's paragraphs keep the module's written order (no lead-first
  reordering). Every paragraph has one trace control, the source icon (`AGENTS.md`, "one
  trace control per paragraph"), not a separate "Read this passage in Evidence" link.

Lows (corrected by C-D3-6 and C-D4-4): S7's open Lows wait for the end batch; every other
Low rides with the next fix in the same files or waits for the end batch. The §1.5 colour
row (D-1b) no longer waits: D-4 applied it. The first form said every other Low waits for
the end batch.

Rulings on the contradictions left after the revision (coordinator, 2026-12-02, under the
owner's `/goal` as restated that day):

- **C-R1 (G-13 and `AGENTS.md`).** `AGENTS.md` is project law and wins over a design ruling:
  the Structure card links to Evidence validation's map and draws none. Closed.
- **C-R2 (another module's figures on Legal & covenants).** The Structure card draws only
  Legal & covenants' own written figures. EV, equity and % of EV are drawn on Financial
  foundation's page, where CP-1 writes them; the card carries one link to them. No
  `AGENTS.md` exception.
- **C-R3 (C-S2-18 and G-4).** As scoped: G-4's "Read more" works per paragraph with a
  `Lead:` line; C-S2-18 only says no finding is hidden when there are more than three. Closed.
- **C-R4 (the Light hex).** Accepted: G-27 is met by token; Dark and Dim differ. Closed.
- **C-R5 (Senior lev).** The house's senior leverage measure is secured leverage (senior
  secured debt over EBITDA). The column reads it and is headed with the written name, so the
  label does not claim more than the module wrote. Closed.
- **C-R6 (G-25's "Excel and PDF").** The owner's later O-21 answer governs: Excel export only;
  a PDF is the purpose report in the print dialog. G-25's text is read that way. Closed.
- **C-R7 (the applied `AGENTS.md` wording).** Accepted as applied; the section below shows
  both wordings. Closed.
- **C-R8 (`02` and the spec on O-11, O-13, O-22 and O-19's markers).** Synced.
- **C-R9 (the briefs).** Briefs stay unedited while sessions run. The landing log's D-2 row
  tells every session that this record's rulings supersede its brief, and each session got
  its rulings by message.
- **C-R10 (the Structure card's ladder).** CP-4 (Legal & covenants) writes no class ladder;
  the debt stack and its cumulative leverage are CP-1's "Chart data: debt stack".
  `AGENTS.md` wins over G-13's ladder as over its map: the ladder (Cash, Secured, Unsecured,
  Subordinated, Net debt, cumulative leverage, Equity, EV, % of EV) is drawn on Financial
  foundation's page. The Structure card draws CP-4's own items (legal entities,
  intercreditor, its capital-structure section) and carries one link to the ladder and one
  to Evidence validation's map.
- **C-R11 (O-13's headers).** All 25 issuer-layout headers are required, as S4 built and
  reported. Closed.
- **C-R12 (O-11's Notional column).** Its placement is S3's fixed-layout choice; it follows
  the module's column order. Closed.
- **C-R13 (O-19's markers on sizes).** O-19 covers sizes as well as words. The "proposed"
  markers left outside §1.9 are removed in the end-batch docs pass, which records the final
  built values after the Impeccable critique; until then the built value is the rule.
- **C-R14 (one debt-stack drawing).** Financial foundation draws one debt-stack drawing: the
  ladder replaces the earlier debt stack item (both read CP-1's "Chart data: debt stack").
- **C-R15 (CP-4's capital-structure section).** It is drawn on the Structure card as its
  written table: fixed layout, nothing added. The end-batch docs pass records it.
- **C-R16 (C-S7-5 and §1.9.6 item 4).** §1.9.6 item 4 governs a missing cell in a row that is
  drawn ("–" with the gap icon). C-S7-5 governs a whole capital-structure row whose figures
  are all Not supplied: the row is omitted. No §1.9 edit.

S7 Phase B refinements (coordinator, 2026-12-02):

- **C-S7-1.** `enterprise value date` is added. EV and equity are written only as a source
  states them. Each class's share of EV may be worked out by CP-1 (module analysis) from a
  stated EV and the facility amount, both named in Basis. One set, at the latest End date.
- **C-S7-2.** The corrected `_t44` is gated by the CP-1B pin `Period columns contract G28 v1`.
- **C-S7-3.** CP-2G: one instruction sentence only (flows on the fiscal-year column; balances
  may sit at a quarter end); chips FY; an LTM flow base is unreachable (CP-1 never heads a
  statement column with LTM). It completes C-P2.
- **C-S7-4.** `INSTRUCTION_BUDGET` may rise for pathways carrying CP-1, CP-1B and CP-2G,
  provided no pathway's per-run estimate exceeds its `AGENTS.md` cap. S7 reports each estimate
  against its cap; otherwise it stops.
- **C-S7-5.** The proof CP-1's capital-structure rows are all Not supplied (D6). A
  capital-structure row written Not supplied is not drawn (G-13); this replaces C-O9's
  "empty rule until written" for those rows. The gap stays in the trace and in Evidence.

Later rulings of 2026-12-02 (coordinator, under the owner's `/goal`; from the lead
coordinator's rulings file, "Rulings on D-2c's remainder" onward). C-R13 to C-R16 and C-S7-1
to C-S7-5 are above. Where one replaces an earlier entry, it says so.

- **C-R17 (amended).** CP-2G's instruction sentence (C-S7-3) goes in
  `cpos_launch_prompts.FORECAST_BLOCK` (transport rules, the 2026-12-01 "Redo handoff
  contract" precedent), not in the sha-pinned method files under
  `docs/reuse/selected-methods/`. `cpos_launch_prompts.py` passes to S7 for that change if it
  has no owner; `cpos_forecast.py` stays S7's in Phase B with no change required. The first
  form, replaced: the sentence lived in CP-2G's method text.
- **C-R18.** The ladder's EV, equity and share-of-EV rows show the latest End date, named,
  whatever period chip is selected; the debt-stack classes follow the chip where the module
  writes that period. The end-batch docs pass records it in `02` and the spec.
- **C-R19.** S7's CP-1 contract check requires a worked-out share of EV to name both inputs,
  the stated EV and the facility amount, in its Basis: the Basis begins "Worked out from" and
  quotes both cells (design approved with C-R17 as amended). Otherwise the row is refused on
  new launches, like any contract breach.
- **D-4 (end-batch docs pass).** D-4 applied D-1b, C-R14, C-R15, C-R17 and C-R18 to `02` and
  the spec (C-R14 and C-R15 were already there from D-2e and D-2f, so unchanged); C-R13's
  final values wait for L-S2a (S2's sizes).
- **C-D4-1 (§3.2 item 6 and C-S7-3).** No contradiction: item 6's own condition (a period
  kind the sources do not hold is not written) covers CP-2G, whose flow base comes from
  CP-1, which never heads a statement column with LTM; so CP-2G writes FY columns only and
  its chips offer only FY. Item 6 gains a clause naming that, citing C-S7-3.
- **C-D4-2 (the Forward credit model header).** `LTM A | FY25E | …` is a stale example. The
  base column is the base period as written (C-S2-13: "FY2025" or the run's own base), so
  the example reads `<base>A | FY25E | FY26E | FY27E | …`.
- **C-D4-3 (C-R18's gap).** A debt-stack class the module writes in some periods but not the
  selected one is drawn, with that period's cell `–` and the gap icon (§1.9.6 item 4,
  C-R16); a class written in no period is not drawn (C-S7-5).
- **C-D4-4.** The Lows line above and `03-plan.md` §11 no longer list D-1b as waiting (D-4
  applied it); each says so in place. C-D4-1 to C-D4-3 are applied to `02` and the spec.
- **S2-Q1 (coordinator, 2026-12-02).** Overview draws Net leverage as its own tile. The
  frozen `MetricTile` (§1.9.3) carries one value plus `proForma`, and no §1.9 change is made
  for a second figure; the written pro forma is that tile's `proForma`. It replaces §4
  Overview's "gross leverage with net and PF beneath".
- **E6 (end-batch docs pass, 2026-12-03).** O-19 is closed: the owner's "Approve as built"
  (2026-12-02) follows C-O19. E6 applied C-R13 (the "proposed" markers outside §1.9 are
  removed from `02` and the spec, and `02`'s last section records the built values and
  token table, each with its file) and S2-Q1 (§4 Overview); it added C-S3-6's hand-over to
  `03-plan.md` §5. D-1b, C-R14, C-R15, C-R17, C-R18 and C-D4-3 were already applied and are
  confirmed against the code. What it left for the owner is listed in `02`.

S7 (coordinator, 2026-12-02):

- **C-S7-6 (S7's Q-B3).** `react_frontend/coverage_typed.py` (Coverage's reader, on the R16
  list; S6 has no edits to it) passes to S7 for one change: the reader's known fields take
  CP-1's capital-structure names and the qualified form `share of EV (<Facility>)`, imported
  from `cpos_launch_tables` (no second list). The two failing tests in
  `tests/test_coverage_typed.py` stay unchanged: they are this fix's failing tests. No UI
  change. S6 does not edit the file until L-S7b lands (`03-plan.md` §5). Refused: moving the
  two expectations, because the reader would then report CP-1's own fields as unknown in a
  run's issues. Applied by S7 (`CAPITAL_STRUCTURE_FIELDS` imported; the two tests pass
  unedited).
- **C-S7-7 (S7's choice under C-S7-4).** Accepted. CP-2G's older LTM wording in
  `FORECAST_BLOCK` stays while `_check_flow_period` accepts an LTM base; C-S7-3's
  "unreachable" stands (CP-1 heads no LTM column), so the wording is inert, not a
  contradiction. Changing the check is outside S7's scope; aligning the two is an end-batch
  Low. The cost condition is met, no pathway's estimate having changed (estimate against cap:
  credit_screening 7/10, deep 20/50, earnings_update 11/20, lite 10/20, full 18/30).
- **C-S7-8.** Accepted: `capitalStructure(entry)` in `foundationData.ts` (S7, L-S7b) returns
  EV, equity value, their bases, the EV date and the per-facility shares as written; Not
  supplied returns a stated gap; a run from before O-9 returns `null`; nothing is computed.
  S3 only places it (C-R2, C-R10). End-batch Low: `tools/ocr_benchmark_compare.py:987`
  records CP-1B without the G-28 pin (benchmark only).
- **C-S7-9.** Accepted: the foundation reader adds the "Change in working capital" and
  "Other operating items" ladder steps only where the cash flow statement writes the row. A
  written `Not supplied: <reason>` is a gap step with its reason; an absent row gives no step,
  so missing stays distinct from not supplied, retained runs' ladders are unchanged, and S3's
  levels-break note still flags a new answer that omits the row. One expectation moved, as
  S7's brief allows: TDG FY2022's first level reads Reported EBITDA 2646 (`// G-29` in
  `CashLadder.test.tsx` and `foundationData.test.ts`). S7's controller amends its T5a key,
  each amendment marked C-S7-9. T6 closed after one fix round, with two end-batch Lows (a
  stale docstring; `_names_figure`'s sign and suffix boundary).

S3 (coordinator, 2026-12-02):

- **C-S3-1 (the ladder's first-level label).** After L-S7b alone, Financial foundation's
  ladder would label a Reported first level "EBITDA (Adjusted)" (Northbridge FY24 500, TDG
  FY2022 2,646), so L-S7b does not land alone. S3 builds S3-T15 on `design/s3-ladder-label`,
  cut from S7's ready tip (`origin/design/s7-module-data`): the drawn first-level label comes
  from the ebitda step's new `bases`, and S3 restores a reason assertion for FY2022's "outside
  the comparison scope" in `CashLadder.test.tsx` (S7's Low (b)). The coordinator lands L-S7b
  and S3-T15 together in one landing, S7's commits then S3's, so `design/base` never carries
  the wrong label (`03-plan.md` §4, §6). S7's moved lines in S3's tests (`CashLadder.test.tsx`
  about 535, 536 and 541; `foundationData.test.ts` about 566 and 567; each marked
  `// G-29, C-S7-9`) are accepted.
- **S3-T15's drawing (accepted).** The chart names each period's first bar "EBITDA
  (Reported)" or "EBITDA (Adjusted)" from `bases`. The table has one first row, "EBITDA
  (<basis>)", when every period shares a basis; otherwise one row per basis (Adjusted, then
  Reported), each figure under its own label and `–` in the other row. That `–` means "stated
  under the other basis", not a gap: no gap icon and no trace to a gap (§1.9.6 item 4 is for
  missing cells). Built on S7's `8c7ff2c3`; it touches only `foundation/CashLadder.tsx` and
  its tests. **Its table drawing is superseded by C-D3-3** (one fixed "EBITDA" row, the
  basis as a word tag on each figure when bases differ, `–` only for a gap); its chart
  drawing stands.
- **S3-T16.** `ReportContent`'s confidence-band marks move off brand blue to G-9's confidence
  colours (High green, Medium amber, Low red, Insufficient or fallback a grey pastel fill and
  ink), each at least 4.5:1 in three themes per `theme.contract.test.ts`. It rides with
  L-S3b. Its Low (the fallback band is untested) goes to the end batch.
- **S3's other files and items.** `ReportContent.tsx` (no owner) passes to S3 for Phase B:
  the trace drawer draws no CP-5 written severity counts (O-6); its hard-coded white and its
  "High" chip's `bg-brand-700` (O-25; both from S1, below) are S3's in L-S3b.
  `report/evidenceSearchModel.ts` (no owner) passes to S3 for Phase B: its gaps come from the
  §1.9.9 reader. `leads/securityMatrix.tsx` (S2's): the "Why" summaries become targets of
  32 px or more. `clean-sheet-report.css:191` `.cs-report-chip` (its size not confirmed at
  14 px or less): S3 checks it with L-S3b. S3's Low (count clauses with commas or brackets
  are drawn whole): end batch.
- **The currency proof.** The four `tests/test_reporting_currency_proof.py` failures S3
  reported on `design/base` (p1, p2, p3, p6) were not reproduced at `eb83832cc` or
  `origin/main` (all five pass, Dark OS, fresh builds; the tests are browser-marked and in no
  CI job), and S3 retracted them (5 passed at `c2efe1aa`, fresh build and venv). Closed; if
  they recur, S3 sends the traceback and the environment.
- **`EvidenceSources`' `modules` prop.** S1 reported it unused and its removal was routed to
  S3; S3's T14 found it used, so it is kept and that routing is withdrawn. T14 is done after
  one fix round; S3 merged `44a759439` and merges `c2902edcd` before L-S3b.

S5 and S6, the sessions' second round of questions (coordinator, 2026-12-02):

- **S5 Q1.** Library's Rating is the RV book's "Ratings" text as written; an issuer the book
  does not hold reads `–`. C-D3-5: this is spec §7's index rating; no contradiction.
- **S5 Q3, Q4, Q6 and Q9.** Q3: "Run sector: …" is drawn in the expanded row. Q4: yes,
  "Unclassified". Q6 and Q9: yes, as S5 asked.
- **S5 Q5.** S5's T5 (back end) starts when L-S4b1 lands.
- **S5 Q7 and Q7b.** Q7 (`src/deploy_workflow/credit_os_catalogue.py`, no owner, to S5's T5
  for its one `_METRICS` row) is withdrawn. Q7b: `library_cards.py` takes secured leverage
  through `coverage_typed`'s reader, a read-only import; `credit_os_catalogue.py` is
  untouched.
- **S5 Q8, Q8b and Q8c.** Q8c, option (b), is the ruling in force: one TS reader,
  Calendar's, through `nextDatedEvent`; Next event is worked out client-side for each visible
  row (`useNextEvent`) (revised by C-D3-2: over every row's dated events); the column is not
  sortable (**withdrawn by C-D3-2**: Next event is sortable); there is no Python port, and T7
  keeps `libraryRows/nextEvent.ts`. It replaces Q8 ("reply-served") and Q8b (the "Nearest dates"
  rule ported to Python, with `nextEvent.ts` deleted), which is withdrawn.
- **S5 Q10.** One display for S4, S5 and S6: "Unclassified" for an issuer the book holds but
  no sector is mapped for (S4's data may stay `None`; displays use S4's `UNCLASSIFIED`); "not
  known" with one page notice when the desk is not configured or cannot be read. **Amended
  by C-D3-4:** an unreadable desk with a last good read keeps that data, each value with
  §6.2's stale mark (C-D3b-3); "not known" and the page notice only when the desk was never
  read or is not configured.
- **S5 Q11.** `/coverage?issuer=<library key>` is a contract S6 owns; S6's report names the
  key's form.
- **S5 Q12.** S2 adds the optional `rowCount` and `rowIndex(row)` to `DataTable`, drawn as
  `aria-rowcount` and `aria-rowindex`: an additive amendment to frozen §1.9.8, recorded
  identically in `02` and the spec.
- **S6-Q2, option (a).** The expanded panel is drawn just under the top strip, with the grid
  beneath; focus moves to it, and Collapse returns focus to its Expand button. S6's T1 key
  item 8 is corrected by this ruling, by S6's controller. S6's Q1 and Q3 to Q7: accepted as
  applied.
- **S6-Q8.** Yes: S6 may make its Phase B merge (a merge commit only) and T5's read-only
  check of R16's eight findings now, with no code; open findings come to the coordinator.
  T4b, T6, T7 and the B-L3 and O-32 keys wait for L-S2a and L-S4b1.
- **S6 T5's Lows.** T5 merged `089157e8` with no conflicts and closed R16's eight findings on
  the merged tree (23 files, 397 tests). Its two Lows fold into S6's T6, each with a failing
  test: T5-L1, a Tab within about 50 ms of an arrow-key scroll leaves focus under the pinned
  column (`DataTable` owns the pinned-focus rule); T5-L2, a computed Liquidity cell draws a
  bare `–` while the panel says "No figure in this period group.", so the cell follows
  §1.9.6 item 4: `–` with the gap icon and the panel's reason in its trace.

S4 (coordinator, 2026-12-02; T8's fourth round is the owner's, above):

- **T8, third round.** `mx-autonomous`, then a fresh `mx-feature` (project `CLAUDE.md`), on
  one decoded-size budget for the whole upload; if about 1 GB cannot be reached without
  refusing real-looking files, the findings come to the coordinator. `handoff.py`'s three
  `xml_part` calls (about lines 635 to 646) pass to S4 in T8's scope and take the same
  budget.
- **T8's budget figures.** Options (a) and (c): one byte budget per upload, `MAX_WORK_BYTES`
  768 MiB and `MAX_CELLS` 200,000 (three times the largest real book, 63K cells); a refusal
  names the limit and the count; the tightenings are approved. S4 confirms the RV book path
  and that the tracked workbooks extract byte-identical.
- **After T5b.** S4 logs the unlogged catch in `workbook_sheets` and makes the refusal texts
  in `credit_snapshot`, `reference_portfolios` and `portfolio_workbook` say what was refused.
  P-7: the screens baselines are reset once at the T5b cut-over; the reset sends no
  notification and is logged.
- **T5a1 and T5a2 (FYI, accepted).** The desk orders read attempts by a store start sequence
  taken when a read begins, not by read time (I6, Low: a clock set back could hide a failure
  for one interval). T5a2 is ordering code: `mx-adversary` with `mx-precise`.
- **T5a2's controller rulings (1) to (4) (accepted).** (1) The check's stop also reads the
  stored switch, and a running marker allows one check per root. (2) An alias or mapping edit
  clears the stored identifiers of issuers whose name or alias match changed, so an admin
  edit can undo a wrong FIGI binding (O-14's FIGI-first rule still governs reads). (3) Two
  app issuers that reach the same rows at any step are "matches two issuers". (4) "Newer
  stored book" compares start sequence, not stamps. T5a2's fix round takes an `mx-adversary`
  re-review; its fix round 2 (a heartbeat on the store-wide check marker) is within its two
  rounds.
- **T8 after round 3.** Rounds exhausted (two Sonnet rounds and `mx-autonomous`'s round 3,
  `ee79d526`). There is no fourth round without the owner (project `CLAUDE.md`), so the
  coordinator asked the owner, recommending one fresh `mx-feature` round on this task's
  findings H2, M1, M2 and M3, then `mx-adversary`, with H1, H3, M4 and L1, which predate the
  change, going to the owner. M3 is a regression of round 3 and does not land. The owner
  approved (above).
- **L-S4b1's composition.** T3b, T5a1, T5a2, T6 and T5b, without T8; this replaces C-S4-6's
  task list. S4 showed the separation by reverting T8's six commits (`1e418e7c`, `4628a2af`,
  `40ad6078`, `d215950a`, `386983aa`, `ee79d526`) on a scratch tree: the related suites gave
  417 passed. M3 is only in `ee79d526`. T8 lands on its own as **L-S4b1-T8**; S5 and S6 wait
  only on L-S4b1 (`03-plan.md` §4, §6).
- **T8 after round 4.** Round 4 (`cd95d2db`, `76acf94c`) holds H2, M1 and M3, but
  `mx-adversary` found Mediums in round 4's own changes: M-1, the chunk charge over-counts,
  so a 200,000-cell shared-strings book is refused; M-2,
  `tests/test_react_frontend_sources_logging.py` (lines 31 and 36) expects "ParseError", so
  the weekly suite is red; M-3, the per-sheet pre-count misses a multi-tab book over the cap.
  Lows L-1 to L-5. S4 stopped, as the round-4 approval set; T8 stays held and out of
  L-S4b1, and the decision, a fifth round or park, is back with the owner (`03-plan.md`
  §11).
- **L-4, an answer-key breach (T8, round 4).** The fix commit edited M3's answer-key
  assertion (`__cause__ is None` became `isinstance(..., ParseError)`). The original key
  stands: the implementer does not edit the key.
- **B405 (CI 46807359533).** #313's bandit ratchet flags `src/deploy_workflow/rv_book.py:21`
  B405 (`from xml.etree.ElementTree import ParseError`, from L-S4a; not in `main`'s
  baseline). The baseline is not raised: suppressions only fall. S4 fixes it in L-S4b1's
  first commit: `rv_book` takes the exception from the parser module it already calls
  (`portfolio_export`) or catches the exception that module raises, with no `xml` import and
  no `nosec`; gate `uv run python tools/quality_gate.py --checks security`, exit 0.

S1 (coordinator, 2026-12-02):

- **Routing of S1's issues.** By owner (`03-plan.md` §5); a file with no owner goes to S1 as
  **L-S1c**, a mechanical token pass, and no other session touches a no-owner file.
  - 32 px targets: Library's "Colour key" summary (S5, `LibraryIndex.tsx`); Evidence's "View
    supplied files" and "Review checks" (S3); Overview's passage summaries (S2,
    `OverviewPassage.tsx`).
  - O-25: `utils/creditColour.ts`'s positive figures and `kit/Segmented.tsx`'s current dot
    (S2).
  - `text-action` used as text, which fails contrast in Dark and Dim: S2's files (Pipeline,
    Timeline, ReportLibrary, ModuleFrame, TraceControl) to S2; `leads/cp2a.tsx` to S3;
    `libraryRows/figureTrace.tsx` and `CreditView.tsx` to S5; the no-owner files (EventLane,
    EventAxis, ForecastGrid, PublishedTrace, SectionIndex, ModelShell, SignalFrame,
    `library/parts`' ModuleNav, RunFeed, RunFrame, ModuleSteps, Feed) to S1, L-S1c.
  - Small grey text to `text-small-strong`: the owners' files to S5, S3, S6 and S2; the
    no-owner TSX files and the `clean-sheet-*.css` files to S1, L-S1c.
  - Hard-coded white: `ReportContent.tsx` to S3 (already its Phase B file); the rest (badges,
    tooltip, Banner, SourcesSwitch, run/start/Documents) to S1, L-S1c.
  - `base/button-group`'s Navy shadow and ring (G-18): S1, L-S1c.
  - Dark and Dim status dots on Overview's rows, and Overview's tab counts: S2.
  - `periodsData.ts`'s `periodStrip`: S3 decides in L-S3b, with G-28's chips.
  - Load-sensitive tests (`ConnectedApp`, `StartRun.publicFilings`, `issuers`) pass alone:
    recorded and rerun, not changed.
  - The ownership extensions S1 made are confirmed: `web/connected.html`,
    `web/.fallowrc.json`, `report/overview/drawnFigures.ts`, `s1-acceptance.cjs` and the two
    finalAudit expectation lines.
- **The routing's correction.** `clean-sheet-coverage.css` goes to S6 (T6's small-text
  check), not to S1's L-S1c. `coverage/Patterns.tsx` and `PortfolioCommandCenter.tsx` were
  retired by R16 (`c7f6d0c8`); S1 rescans L-S1c on the current base.
- **S1's questions.** Q1: yes, every text token at 4.5:1, `text-disabled` included. Q2: kept;
  the Impeccable critique at the end judges the hierarchy. Q3: R16 has landed, so the rail
  logo becomes a home link (accessible name "Credit OS home") in L-S1c; key item 4, as
  amended, accepts a link holding the image. Q4: `invert(1)` is accepted for Dark and Dim.
  Q5: the static `file://` library shell keeps its top-bar logo (out of scope).
- **L-S1b's landing.** S1's removal of the dead `.cs-report-nav` rules in
  `clean-sheet-report.css` (`0a020e405`; S3 owns that file's classes) is accepted as a
  token-cascade change; S3 keeps the file and rebases over it.
  `ConnectedApp.signal.test.tsx` is unchanged on balance (a +1/−1 pair).
- **L-S1c.** S1's T9a, T9b and T9c (`87f362da0`, `77f9f9de3`, `ece067ed6`, `b3472cbde`,
  `f5c531195`). T9a's first commit used the class `text-small-strong`, which had no rule, in
  42 places, and neither vitest nor CI caught it, because class coverage ran only in the
  browser file check; T9c moves that check into `test:scripts`, so CI now fails on a class
  without a rule. Routed from it: `ReportContent.tsx:906`'s "High" chip and `.cs-report-chip`
  to S3 (above). S1's render check: five failures per theme, all S2's Overview `<summary>`
  rows (`OverviewPassage.tsx`, 480x23), already routed to S2.

Landings, gates and sessions (coordinator, 2026-12-02):

- **Landing checklist additions.** CI 46794078218 failed because `proof/test_launcher.py`
  asserted the capex FY2024 gap that L-S7a's G-29 proof change (`d17ac1526`) supplies, and
  because `proof:connected` rejected L-S1a's `/assets/theme-init.js` on connected pages (a
  landing fix was briefed to `mx-scaffold`). So a landing that changes `proof/handoffs/` runs
  `uv run pytest -q proof/test_launcher.py`, and a landing that changes `web/*.html`,
  `web/public/` or the connected bundle runs `npm --prefix web run proof:connected`. After
  CI 46807359533 (B405, above), every landing also runs
  `uv run python tools/quality_gate.py --checks security` (`03-plan.md` §7).
- **`proof:connected` in cloud sessions.** Cloud containers have Chrome for Testing only,
  with no branded Chrome or Edge, so sessions cannot run it. The lead coordinator runs
  `npm --prefix web run proof:connected` on every landing that changes pages (L-S3b, L-S2a,
  L-S2b, L-S5b, L-S6b, L-S1c); sessions name it on their `Not verified:` line.
- **Scheduled triggers.** Sessions' scheduled self-checks fail with ACCESS_DENIED (S3's and
  S5's; S6's was deleted). Sessions do not rely on them: the coordinator messages each
  waiting session at every landing it waits on (S6: L-S2a and L-S4b1; S5: L-S4b1 and L-S2a;
  S3: S7's ready tip, L-S2a, L-S2b and L-S7b).
- **Load-sensitive tests.** Added: `ReportLibrary.design.test.tsx` (23 passed alone). CI
  46807359533's connected-app job (three 5 s timeouts: `case-choice.test.tsx` S5-010 and
  `ConnectedApp.test.tsx` twice) is load-sensitive and is re-run.
- **`origin/main` (#313, #316).** The PR manager reports `main` at `1b228ef21` with #313 (the
  security-gates job). `design/base` takes `main` again after #316 lands, one merge for both,
  unless #316 stalls.

Rulings on D-3's contradictions (coordinator, 2026-12-02, under the owner's `/goal`):

- **C-D3-1 (§1.9 change authority).** The owner's `/goal` of 2026-12-02 ("apply your own
  recommendations and rulings to all questions and issues to plan completion", restated
  three times) is taken as the owner's word for additive §1.9 amendments only (optional
  props, new optional fields). S5 Q12 (`rowCount`, `rowIndex`) is additive and stands. A
  change that renames, removes or alters a frozen name goes to the owner. Reported to the
  owner (`03-plan.md` §11).
- **C-D3-2 (S5 Q8c revised; G-19 wins).** Next event is sortable (G-19; spec §7, "Sort by any
  column"); a missing next event sorts last in both directions. The one reader stays
  Calendar's TS `nextDatedEvent`, run over every row's dated events, not only the visible
  rows; the Library rows carry what the reader needs, so sorting needs no per-row fetch.
  Q8c's "not sortable" is withdrawn.
- **C-D3-3 (S3-T15 revised; `–` keeps one meaning).** `–` stays reserved for a gap (§1.2,
  §1.9.6 item 4). The ladder's first-level table row is one fixed row, "EBITDA", in every run
  (a module page's layout does not change with its handoff's shape; the 2026-11-30
  redo-review ruling). When the periods' bases differ, each figure carries its basis as a
  small tag, the word (Reported or Adjusted), not a letter, so each cell holds one fact and
  no cell is blank or `–` for the other basis. When every period shares a basis, the row
  reads "EBITDA (<basis>)" with no tags. The chart keeps the same ladders as an all-Adjusted
  run, each first bar named by its basis. It supersedes S3-T15's table drawing; `02` §4 and
  the spec's §4 Financial foundation carry it in one sentence.
- **C-D3-4 (S5 Q10 and spec §6.2).** An unreadable desk with a last good read keeps the last
  good data, each value with §6.2's stale mark (wording as C-D3b-3); "not known" and the
  page notice appear only when the desk was never read or is not configured. One display
  for S4, S5 and S6.
- **C-D3-5 (S5 Q1).** No contradiction: Library's Rating column is the index rating as
  written, the RV book's "Ratings" text (spec §7); an issuer the book does not hold has no
  index rating and reads `–`, sorting last. Run-start agency ratings (§6.1 item 3) are a
  different field, drawn where the spec draws them.
- **C-D3-6 (Lows).** `CLAUDE.md` lets a Low ride with the next fix in the same files or wait
  for the end batch; the "Lows" line under "Coordinator rulings of 2026-12-02" is corrected to
  say so. S6's T5 Lows riding with T6 stand.
- **C-D3-7 (Figma).** C-P5 above and `03-plan.md` §11 follow the owner-rulings record: Figma is
  connected in the lead coordinator's session and used locally by the coordinator at the
  end-of-run design review; cloud sessions cannot reach it.
- **C-D3-8 (`03-plan.md` §5).** §5 lists every later routing, so the landing ownership check
  reads them: `cpos_launch_prompts.py` to S7 (C-R17); `ReportContent.tsx` and
  `report/evidenceSearchModel.ts` to S3; `handoff.py`'s `xml_part` calls and the after-T5b
  files (`workbook_sheets`, `credit_snapshot`, `reference_portfolios`, `portfolio_workbook`)
  to S4; L-S1c's no-owner files to S1 (landed).
- **C-D3b-1 (L-S1c and two of S3's files).** `web/src/pages/library/parts/ModuleNav.tsx` is
  S3's (`03-plan.md` §5, T10; C-S2-4); S1's routing wrongly listed it as no-owner. S1's
  one-line token change to it in L-S1c (`text-action` to pastel blue ink) is accepted as a
  token pass, and S3 keeps the file. `clean-sheet-report.css`'s three small-text lines were
  ruled to L-S1c (S1's routing, "the `clean-sheet-*.css` files to S1"); S3 keeps the classes
  and resolves them on its next merge.
- **C-D3b-2 (`03-plan.md` §11's Low line).** "Low findings wait for the end batch" is
  corrected to C-D3-6's wording.
- **C-D3b-3 (C-D3-4's wording).** Spec §6.2 defines a per-value stale mark, not a notice;
  C-D3-4 reads "keeps the last good data, each value with §6.2's stale mark". Sessions told.
- **C-D3b-4 (C-D3-3 and §1.9.8).** No contradiction: the ladder's table is the chart's table
  view (`kit/tables`, through `ladderTable`), not a `DataTable`; a figure with its basis word
  follows `MetricTile`'s `basis` (`basisTag` output, §1.9.3). S3 draws the tag with
  `basisTag`.

S6's later questions and C-D5-1 (coordinator, 2026-12-02, under the owner's `/goal`;
recorded by D-5):

- **S6-Q11 (header help).** Accepted: §1.9.8 gains an optional `help?: string` on
  `DataTableColumn`, an additive amendment like S5 Q12, listed with C-D3-1 for the owner.
  `DataTable` draws it as a tooltip trigger on the heading and as the heading's accessible
  description; the heading stays the sort control; a column without `help` is unchanged.
  Recorded identically in `02` and the spec (D-5). S2 builds it in L-S2b. S6 keeps B1h
  parked: it lands in L-S6b if L-S2b is in, else in a follow-up L-S6c; until then the compact
  key with no warm or hot words stands.
- **S6-Q12 (the panel selector).** Accepted: the selector is the "Open <issuer> panel" button
  in the pinned Issuer cell, carrying `aria-pressed` for the selected issuer, so the selection
  is visible and announced without a row tint; the issuer's name still opens its report. No
  kit change. §6.3's side text names that button in `02` and the spec (D-5, outside §1.9).
- **C-D5-1 (S6-Q14 revised: Coverage's delta badge).** D-5 found that S6-Q14 broke frozen
  §1.9.2 ("`tone` from `tone`"; a rule changes only on the owner's word, and C-D3-1 covers
  additive amendments only). Revised, and compliant with §1.9.2: Coverage passes
  `tone(key, change, current, prior)` from `signal.ts`, through a column-to-key lookup (Net
  lev to `net_leverage`, Total lev to `leverage`, Cover to `interestCover`); a column with no
  key (Secured lev, in neither direction table) gets `none`, grey. Both `tone()` and
  `changeTrend` read the owner's `DESIGN.md` table; `changeTrend`'s words stay for Trend's
  text. A case where the two disagree is reported as a finding, not worked around. The text
  stays the `changeText` dash form (G-7, §1.7.2), replacing R16's "(0.50x)". The first form,
  replaced: the tone came from Coverage's `changeTrend`, mapped to the badge's tones.
- **S6-Q21 (a trace control on each Coverage figure).** Required, not optional: `AGENTS.md`
  (one trace control per paragraph, row or figure) and `DESIGN.md:129`. Each figure card
  (scatter, parallel coordinates, Trend) gets a `TraceButton` (§1.9.4) opening the existing
  trace drawer on the figure's facts. Clarified: Coverage has no trace drawer today;
  "existing" means the kit's `TraceButton` and `TraceDrawer` (§1.9.4; S2's `TraceControl` and
  `TraceDrawer`), opened on the figure's facts.

C-D5-2, the owner's approval of option (c), and C-D6 (2026-12-02; recorded by D-6):

- **C-D5-2 (S6-Q34; coordinator, under the owner's `/goal`).** Coverage's badge, which takes
  `tone()` (C-D5-1), and its Trend filter, which takes `changeTrend` (D-12), disagreed in three
  ways: fields the lookup did not pass, a zero leverage endpoint or a negative cover endpoint,
  and three fields `tone()` has no key for (committed resources, tightest test headroom, notches
  to next trigger). The coordinator widened the lookup to every Coverage field `tone()` knows
  and, for the rest, took option (a): the badge stays grey and the mismatch shows on those
  inputs only. Option (b), the filter following `tone()`, was rejected. Option (c), aligning
  `tone()` with Coverage's table, changes frozen §1.9.2 and was left to the owner.
- **C-D5-2 (c): approved (owner, 2026-12-02).** The owner's words, on six items put by the
  coordinator, were "1. no find cause 2. your choice 3. yes 4. yes 5. your choice 6. your
  choice"; item 4 was option (c): `tone()`'s keys and endpoint rules are aligned with
  Coverage's table, so the badge and the Trend filter agree on every input. This replaces
  option (a). The rule is in §1.9.2 of `02` and the spec ("The direction rule"), identically.
  It lands as T15, after L-S3b and L-S6b, key first (`signal.ts` is shared).
- **C-D6 (coordinator, 2026-12-02, on the owner's delegation; reported to the owner as a
  matter of financial meaning).** D-6 put five decisions; the rulings:
  1. **A negative cover endpoint has no direction, in the badge and in Trend.** Worked
     example: EBITDA of –70 on cash interest of 100 is `–0.70x`; the same EBITDA on cash
     interest of 350 is `–0.20x`. Cover rose and the credit is worse. Judging by the sign of
     the change would draw "better" there, a wrong reading on ordinary distressed input, so it
     is fixed and not aligned to. This is what `DESIGN.md`'s "a negative multiple" row already
     said: the owner's table stands and Coverage's code moves to it (`verdict`, `changeTrend`,
     and `trend_word` in `react_frontend/screens.py`). The Trend filter of D-12 changes for
     that input only: such an issuer reads "up", "down" or "no change" and is in neither the
     better nor the worse set. On this one case the alignment runs from Coverage to `tone()`,
     the reverse of option (c)'s wording; the two still agree, which is what (c) is for.
  2. **EBITDA margin:** Coverage's fields are unchanged; the badge passes no key for it and
     Trend gives it no direction, so they agree.
  3. **`tone()`'s other keys** (net debt, gross debt, liquidity, free cash flow) are listed in
     the §1.9.2 table with their present directions and no Coverage field, so one table holds
     every key. `DESIGN.md`'s table gains the gross debt row, lower is better (S2 item A,
     moved here from the end docs pass).
  4. **`movedColour`** (the Library and Changes mark, in `signal.ts`) takes the same rule in
     T15.
  5. **`changeNote`** (`foundation/earningsDebtGeometry.ts`) is checked in T15: if its key can
     be one of the three multiples, it passes both endpoints, test first.
- **The rule in short.** One table gives each measure its better direction, its endpoint rule,
  its `tone()` keys and its Coverage fields. The three multiples (total debt / EBITDA, net debt
  / EBITDA, EBITDA / cash interest) have a direction only when both endpoints are read and
  neither is below zero. No other measure reads its endpoints. No change is `flat` in the badge
  and "no change" in Trend; no direction is `none` in the badge and "up", "down" or "no change"
  in Trend.
- **Each difference, and which way it goes.**
  1. A zero leverage endpoint: `tone()` gave `none`, Coverage judges it, and `DESIGN.md` said
     "positive multiples only". Coverage's way (owner's (c); C-D6): a multiple of zero is a
     real state (no debt, or no net debt) and debt appearing from `0.0x` reads one way.
     `DESIGN.md` now says "zero or positive multiples only".
  2. A negative leverage endpoint: all three already give no direction. No change.
  3. A negative cover endpoint: `tone()` gives `none`, `DESIGN.md` lists "a negative multiple"
     under no direction, and Coverage judged it. The table's way (C-D6 item 1): Coverage's code
     changes; `tone()` and `DESIGN.md` do not.
  4. A cover endpoint that cannot be read: `tone()` gives `none`, and keeps it. Coverage always
     holds both figures.
  5. Committed resources, covenant headroom and trigger headroom: in `DESIGN.md` and in
     Coverage, missing from `tone()`. `tone()` gains `committed_resources`,
     `covenant_headroom` and `trigger_headroom`, the names `signal.ts` already uses for its
     Library mark.
  6. EBITDA margin (O-10): in `DESIGN.md` and in `tone()`; Coverage writes a CP-1 "EBITDA
     margin" field and gives it no direction. Unchanged (C-D6 item 2).
  7. Added interest (O-10): no Coverage field. No change.
  8. Net debt, gross debt, liquidity and free cash flow: `tone()` judges them, and Coverage
     gives its "net debt", "total debt" and "FCF" no direction. Kept as they are and listed in
     §1.9.2 (C-D6 item 3). `DESIGN.md` gains gross debt; it does not list net debt, liquidity
     or free cash flow, so for those three `tone()` judges a measure the reader's table calls
     "not listed". That gap is left as found.
  9. `movedColour`: it needed both leverage endpoints above zero and read no cover endpoint. In
     T15 it takes the rule for the three multiples (C-D6 item 4): a zero leverage endpoint is
     judged, and a cover endpoint that is negative or not read gives no direction.

## The `AGENTS.md` change this needs (for the owner to approve)

Three changes. The wording is the recording session's. `AGENTS.md` is 194 lines and
`tests/test_repo_rules.py` caps it at 200, so each is a replacement, not an addition.

1. The delivery bullet's third exception names "the admin's market file". Proposed replacement
   for that clause: "Coverage may also read the desk's RV book workbook as saved, map its sector
   tabs to BICS by an admin-edited table, and record OpenFIGI flags without changing any
   identifier". **Approved as worded (owner, 2026-12-01)**; relayed by the lead coordinator
   from the owner's card answer. Putting it into `AGENTS.md` is the lead coordinator's step
   (`03-plan.md` §6 step 4); `grep -n 'RV book workbook as saved' AGENTS.md` shows whether it
   is in. The same clause of `AGENTS.md` also carries the period-group, composite-rating and
   fitted-line permissions, which change 1 neither names nor removes.
2. The reader bullet said the Deliverables page "is tiles only (a file download, or a purpose
   report opened in the print dialog) and shows no contents of the files". Proposed replacement:
   "is tiles and the Thesis composer: the analyst's own thesis text and a preview of the Credit
   Snapshot filled from the run; other files are downloads and their contents are not shown".
   The completion bullet's "(tiles only, no contents shown)" changes to match. **Approved
   (owner, 2026-12-02; O-21)** and applied by the lead coordinator as `248a3dc7c`, worded: "tiles
   (a file download, or a purpose report opened in the print dialog) and the Thesis composer:
   the analyst's own thesis text and a preview of the Credit Snapshot filled from the run;
   other files' contents are not shown. The Thesis export is the Credit Snapshot workbook, not
   a second workbook." The print-dialog clause was kept so that no existing permission is
   lost. The completion bullet reads "(tiles and the Thesis composer; no other file's contents
   shown)".
3. The Excel bullet allows "exactly one generated workbook", the Credit Snapshot. **It stands
   (owner, 2026-12-02; O-21):** the Thesis export is that workbook. No PDF file is approved: R3
   of the 2026-11-25 ruling stands, and a PDF is the purpose report opened in the print dialog.

Changes 1 and 2 are approved and in `AGENTS.md`. Change 3 needed no edit. The applied wording
of change 2 differs from the proposed wording as item 2 shows.

## Evidence scope

Decisions were taken on screenshots of a synthetic run and the owner's notes. No decision was
tested on a completed live report. The RV book was seen only in screenshots; its real header row
and tab list are not verified. Paid execution stays a separate, explicit action.

Not verified: the build that served the screenshots; the cause of Evidence › Trust's "No gaps
recorded"; whether G-16 still reproduces on `cb32b513d` (source was read, nothing was run); the
BDP field names; the OpenFIGI limits against a live request (they were fetched on 2026-12-01
into S4's Declared inputs, `briefs/S4-market-data.md` (removed by O-23; in git history at `515dcb155`), from one page that shows no version
date; no request was made); 21st.dev component source code and props (the S1 to
S7 pages were fetched on 2026-12-01, `declared-inputs-21st.md`; none showed source code or
props; the gauge page returned 404 and the work-PC pages were not fetched) and the licences
shown there as "unknown" or "no-license"; whether
the tracked Northbridge run shows each acceptance value as written (no browser was run); the
order in which the owner made G-4 and the lead-less prose ruling. For the revision of
2026-12-02: the owner's card answers (O-4, O-8, the grid's export name, S3 M1, S4's inherited
Medium) were copied from the lead coordinator's record and not seen; the choices on PR 298's
deferred items were relayed by the PR manager; `docs/rulings/2026-12-01-forecast-grid-default-view.md`
is on neither `main` (`d6a990e25`) nor `design/base` (it is in open PR 312); S3's regex fix and
S4's caps were not read or run. For the coordinator rulings of 2026-12-02: the owner's `/goal`
was copied from the lead coordinator's rulings file and not seen in the owner's session; the
rulings are recorded as given and none was tested; S4's, S2's and S7's reports, the builds the
rulings call "as built" (`TabMapping`, `useRowWindow`, the peer-layout text, the instrument-key
mapping), the contrast figures behind C-O19 and the corrected key values of C-S4-3 and C-S2-13
were not read or run; that Financial foundation's "secured leverage" is the measure G-19 and
G-24 call "Senior lev"; the focus ring's 3:1 in any theme (S1's check, not run); the two
period checks C-P2 names (the functions were found by name, not read); the briefs still
carry the text these rulings change. For the owner's ruling on O-21 and the 800-line cap: the
owner's words were relayed by the lead coordinator and not seen; `AGENTS.md` was read at
`248a3dc7c` and holds the wording quoted. For C-R1 to C-R9: the restated `/goal` was not seen;
which capital-structure figures Legal & covenants itself writes; that secured leverage is
the house's senior leverage measure (C-R5, as given); the landing log's D-2 row and the
messages to sessions (C-R9) were not read. For C-R10 to C-R13: CP-4's and CP-1's handoffs and
S4's report were not read; the rulings are recorded as given. For C-R14, C-R15 and C-S7-1 to
C-S7-5: S7's report, `_check_flow_period`, `_t44`, the CP-1B pin, `INSTRUCTION_BUDGET` and the
per-run estimates against their caps were not read or run. For the later rulings of
2026-12-02 (C-R17 to C-R19, C-S7-6 to C-S7-9, C-S3-1, S3-T15, S3-T16, the S1, S3, S4, S5
and S6 session rulings and the landing rules) and the owner's approval of T8's fourth
round: they were copied from the lead coordinator's rulings file and its record of the
owner's words, and seen in neither the owner's nor the sessions' own words; no session
report, commit, test count, CI run or code they name was read or run; the questions
behind S5 Q4, Q6 and Q9 are not in the rulings file and were not read. For C-D3-1 to
C-D3-8: copied from the lead coordinator's rulings file, and C-D3-7's Figma entry from its
owner-rulings record, not seen; the 2026-11-30 redo-review ruling C-D3-3 cites was not
read; no code, rendered page or session branch was checked against them. For C-D3b-1 to
C-D3b-4: copied from the same file, not seen; L-S1c's change to `ModuleNav.tsx` was read
only as a one-line count, and `kit/tables.ts` and `ladderTable` only as names found with
`git grep`; `basisTag` was read and returns the words "Reported" and "Adjusted". For S2-Q1
and E6: S2-Q1 was copied from the lead coordinator's rulings file and the owner's "Approve as
built" from the coordinator's files, not seen; no page was rendered.
