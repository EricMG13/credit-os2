# Verification record

Keep one running record here. A pass applies only to the stated scope. Earlier verification of the
engine is in [EricMG13/final-workflow](https://github.com/EricMG13/final-workflow)'s
`VERIFICATION.md`, which also keeps the retained runs this copy leaves out.

## 2026-12-02 — Design grill: `origin/main` merge (#319 to #334) into `design/base` (`c43771500`)

`origin/main` `930f56724` (free market sources S0/S2a/S3, refactoring sweep #321, PR manager role, Codex labels, Decision Maker tool,
CI #333: web tests in four shards, superseded runs cancelled) merged into `49310f3cb` with a merge commit. Conflicts:
`VERIFICATION.md` (both sides' entries kept, oldest trimmed); `react_frontend/market.py` imports (base's); `EvidenceSources.test.tsx`
(both tests); `cp1a`/`cp2g` (base's `WrittenSections`; main's `LeadParagraphs` then had no user and is removed); `cp4` (base's imports
with main's `chartGapTile`). `AGENTS.md`: two wrapped lines of base's own paragraphs joined, words unchanged, for the 201-line cap.
Gates on `c43771500`: 173 affected Python test files 7,338 passed, 2 skipped, and 5 that failed only on this Mac's temp path length
(over 80 characters); those three files pass (52) with a short `--basetemp`. Quality gate `--base origin/main` 0 and `--base 49310f3cb` 0,
`--checks security` 0; `lint-imports` 0; gitleaks 0; compare_1_9 0; repo rules 0; web lint, format, typecheck 0; web tests 12,788 passed,
1 failed under load (`MarketFileSettings.m1fix.test.tsx:139`, 9 of 9 pass alone; end batch); audit, unused, duplication, build,
test:scripts, test:file:gates 0; Fallow 0; `proof:connected` 0 (Chrome and Edge).

- M2: agent=mx-feature fix-rounds=0 gates-first-pass=n (only the `VERIFICATION.md` markers and the `AGENTS.md` cap, both the coordinator's).
- Not verified: a render of Evidence's written-file origin in the three themes (browser run at L-S5c or the end of run).
- CI: run 46968925834 on `c3f2e3782`, all 16 jobs success (the four web test shards included).

## 2026-12-02 — Design grill L-S3c: S3's end-batch Lows (count clauses, confidence fallback, report chip) (`6a93df18f`)

`design/base` `6cc52eae4` → `6a93df18f`. S3's seven L-S3c commits (`204985c60`, `f1bb507ef`..`8ba6c9c04`) and two coordinator fix
commits, no conflict; the files equal `design/ls3c-fix`. S3 stopped without a ready line (owner, 2026-12-02), so the coordinator
reviewed and gated them. `withoutCounts` cuts comma-joined and bracketed count clauses whole; the confidence-band fallback has a
test; `.cs-report-chip` (12 px) uses small-strong ink; two stale Reported EBITDA comments corrected (C-D6-4). Test first each.
Review: mx-precise found M1 (a bracketed count running on into a sentence was cut mid-sentence), fixed test first by mx-feature
(`b851af26f` red, `6a93df18f`); re-review pass, the reviewer's probe exits 0. Gates: web gates 0 (911 files, 12,779 tests); audit,
unused, duplication, build, test:scripts, test:file:gates 0; Fallow 0; `proof:connected` 0 (Chrome and Edge); quality gate
`--base 6cc52eae4` 0, `--checks security` 0; gitleaks 0; repo rules 0; compare_1_9 0. Render: Overview, CP-1, CP-5, Evidence,
`--stress`, light/dark/dim at 1440/1280/1024, 0.

- S3-L3c: agent=unrecorded fix-rounds=1 gates-first-pass=unrecorded (S3's session ended without ledger lines; the fix round: mx-feature, gates-first-pass=y).
- Low to the end batch: the regex modifier `(?-i:…)` needs Chrome/Edge 125+. Not verified: Impeccable (end of run). CI 46968925834 success on the `main` merge tip `c3f2e3782`, which holds it.

## 2026-12-02 — Design grill L-S4b2: RV book admin page, clear-binding route, one match rule, screen leavers; T23 (`981c1e639`)

`design/base` `f88ddcea2` → `b95d8d07e` (S4) → `981c1e639` (T23). S4 (46 picks, `05808badd..afa85b075` first-parent without merges and the four report
commits), no conflict; patch-ids equal S4's and the 28 changed files equal `afa85b075`. T7: the RV book admin page (K7; mapping
rows from the read tabs and the alias editor, C-S4-T7-M1/M1a/M2). The clear-binding HTTP action and `bindings` status (K-CB-HTTP).
C-S4-H1/H1a: a stored FIGI identifies the Borrower Name and every match step takes that whole name's rows. C-S4-P7f/M1/M1b: an
unknown member leaves when a known filter fails, and one exit tells one "left" (`left_pending`). `issuer_index_ratings` (S5-Q16).
`validate-input rv` and `portfolio` name the typed refusal clause (C-S4-T9). Architect Lows L1, L3, L4 (L5 withdrawn). Keys in
their own commits; the key corrections are the ruled ones (C-S4-T9 clause, C-S4-H1 `bdf67ce7a`, C-S4-T7-M1 `ad466a860`); the P7f
change to `tests/test_screens_rv_cutover.py` follows C-S4-P7f but sat in a fix commit (accepted). Outside S4, as ruled:
`inputs/portfolio.py`, `inputs/rv_quotes.py`, comments in `react_frontend/__init__.py` and `coverage.py`. Gates on `b95d8d07e` (re-run from the
start by the new coordinator): S4's affected tests 2,821 passed, 1 skipped (APFS); `test_react_performance.py` 0; quality gate
`--base f88ddcea2` 0, `--checks security` 0, `--checks imports` 0; `lint-imports` 0; gitleaks 0; repo rules 0; compare_1_9 0; web
gates 0 (910 files, 12,768 tests); audit, unused, duplication, build, test:scripts, test:file:gates 0; Fallow 0; `proof:connected`
0 (Chrome and Edge). After T23: lint, format, typecheck, unused, duplication, build, its 6 test files (90), Fallow, gitleaks, quality gate 0. Render (proof server and a scratch local-admin server on a synthetic book): `/coverage` (fixture, `--stress`), `/library`, `/settings`, `/admin` in light, dark and dim at 1440/1280/1024, 0; `/settings` with 171 book rows, mapping, alias and one binding, and its `--stress` light run, 0 (a first run failed on four 22 px targets, fixed by T23); K1-B 0, K4-B 0, K-N-B 0.
Reviews (S4): mx-adversary on the clear-binding route; mx-precise on T7, the back end and C-S4-H1/H1a; mx-invariants on
C-S4-P7f; no open High or Medium.

- S4-CBR: agent=mx-feature fix-rounds=0 gates-first-pass=n. S4-IIR: agent=mx-feature fix-rounds=0 gates-first-pass=y. S4-H1: agent=mx-feature fix-rounds=1 gates-first-pass=n. S4-P7f: agent=mx-feature fix-rounds=2 gates-first-pass=n. S4-T7: agent=mx-feature fix-rounds=2 gates-first-pass=n. Each model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=unrecorded cost=subscription.
- T23: agent=mx-scaffold fix-rounds=0 gates-first-pass=y (coordinator landing fix, test first: the admin page's summaries and RV book link were 22 px targets, classes that predate L-S4b2).
- M3: S4's P-6/P-14 browser run with the alias step was on its merged candidate `ac313e2c7` (before the L5 revert; Chromium 1440×900, synthetic book).
- Known limits as worded in the final PR draft. Not verified: the full web suite on T23 (CI); Impeccable (end of run); a real RV book; any live OpenFIGI call; S4's own extra architect review (a High or Medium becomes L-S4b3). CI: run 46955878258 on `6cc52eae4`, all 11 jobs success.

## 2026-12-02 — Design grill L-S2h: GapTile region label and an inline TraceButton (`084a62408`)

`design/base` `bded611d0` → `084a62408`. S2 (3 picks: `423838cbe`, `1b36785c5`, `e256fef3f`), no conflict. S2's end-batch kit
Lows done early (ruling L-S2h): `GapTile` takes a `regionLabel` its card can blank (no S3 import); `TraceButton` takes
`opens: "dialog" | "inline"`, default unchanged, inline drops `aria-haspopup` and requires `expanded` (type test). The wheel
item was already on base (L-S2e). Each change test first. Gates: web gates 0 (906 files, 12,710 tests); audit, unused,
duplication, build, test:scripts, test:file:gates 0; `proof:connected` 0; quality gate `--base bded611d0` 0; Fallow 0;
gitleaks 0; repo rules 0; compare_1_9 0. Render: `/library`, Overview, CP-1, CP-2E, CP-3, `--stress`, light/dark/dim, 0.

- S2-L-S2h: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Callers to switch to `opens="inline"` (end batch): `libraryTable/NoteMark.tsx:47` (S5), `MarketFileSettings.tsx:563` (S4). Not verified: Impeccable (end of run). CI 46946114628 success.

## 2026-12-02 — Design grill T15: one direction rule for tone, movedColour, verdict and trend_word (`da96c74bb`)

`design/base` `705c5eed6` → `da96c74bb`. Coordinator task T15 (owner C-D5-2 (c), coordinator C-D6, C-D6-4), 6 picks from
`design/t15-tone`, no conflict; the T15 files equal the branch tip. `directionRule.ts` holds the 15 rows of spec §1.9.2 and
one verdict function; `tone()`, `movedColour`, `verdict` and `TONE_KEY` read it; the endpoint rule applies to the three
multiples only (zero judged; a negative or unread endpoint gives no direction); `reported_ebitda` is higher-is-better
(C-D6-4); Python `trend_word` matches for full and bare field names. `DIRECTION`/`TYPED_DIRECTION` stay hand-written and key
D2 checks they agree with the table. Keys: `627bc5d15` (A–F, both languages; red only for the stated causes) and the
coordinator moves `479868379` (three S3 foundation tests, Reported EBITDA better) and `f448ba0c2` (D2); the code commit
changes no test. Review: mx-precise pass (one Low, bare names in Python, fixed test first `d78fe3561`/`f5759cc75`, the
reviewer's probe exits 0). Gates: web gates 12,703 passed with 1 failure (`start/requests.golden.paths.test.tsx`, passes
alone: load, end batch); audit, unused, duplication, build, test:scripts, test:file:gates 0; `proof:connected` 0; quality
gate `--base 705c5eed6` 0; Fallow 0; gitleaks 0; repo rules 0; compare_1_9 0; screens pytest 160 passed. Browser: Coverage
check-render light/dark/dim 0, K1-B 0, K4-B 0, K-N-B 0; Library, Overview, CP-1 and Changes check-render light/dark/dim 0;
`s1-acceptance --landing all` 0.

- T15: agent=mx-feature fix-rounds=0 gates-first-pass=n (key by mx-scaffold; the review Low by mx-feature, no round counted).
- Known limit (k): a saved Trend cover screen may send one "left" note (the rule correction). Not verified: Impeccable (end of run). CI 46938416272 success.

## 2026-12-02 — Design grill L-S2g: a "below" label keeps off the as-of line (`1ef8c2625`)

`design/base` `e470ffbbb` → `1ef8c2625`. S2 (2 picks: `eaad2195e`, `0117cb564`), no conflict; `visuals/EventAxis.tsx` and its new
test equal S2's tip. A period label drawn whole on its own row ("below", C-S2-OI3b) goes through the same `struck(rule, …)`
check as side labels: it moves to the side of the as-of rule that holds its bar's end, or to the next row, and one that must
cross the rule leaves the rule visible (C-S2-EA extended to S2 for this fix, L-S2g ruling). Test first
(`EventAxis.belowRule.test.tsx`). Gates: web gates 0 (903 files, 12,594 tests); audit, unused, duplication, build,
test:scripts, test:file:gates 0; `proof:connected` 0 (Chrome and Edge); quality gate `--base e470ffbbb` 0; Fallow 0;
gitleaks 0; repo rules 0; compare_1_9 0. Render: check-render on `#calendar`, `#modules/CP-2E` and `#overview` of a served
synthetic run, `--stress`, light, dark and dim, 1440/1280/1024, all 0. S2's review: pass; its own full run on the candidate
had two load timeouts (`ConnectedApp.test.tsx`, `case-choice.test.tsx`) that pass alone (end batch).

- S2-L-S2g: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Not verified: Impeccable (end of run). CI 46935218212 success.

## 2026-12-02 — Design grill O-19 closed: S1 acceptance item 6 at the approved card size (`d3239ef42`)

The owner approved S3's module card sizes as built ("Approve as built", 2026-12-02; metric 3/12, list and chart 6/12, prose
6/12 two rows tall, table 12/12; at 1024 metric 4/12, others 8/12). Coordinator key change (`mx-scaffold`, own commit, marked
O-19): S1's `s1-acceptance.cjs` item 6 expects Financial foundation's Debt maturities as a chart card, 6 of the bento grid's
12 tracks at 1440 and 8 at 1024, measured from the grid's computed tracks and gap; its "no Periods card" half is unchanged.
Check: `s1-acceptance.cjs --landing all` on the served synthetic run (`3810aa5c6` plus the key) exit 0, every item PASS;
item 6 reads 524.0 px of 6 tracks at 1440 and 448.0 px of 8 tracks at 1024. `node --check` and prettier 0.

- Not verified: 1280 (between the two measured widths, the 6/12 rule applies). CI 46933681400 success.

## 2026-12-02 — Design grill L-S6c1: Coverage credit columns, StaleMark, R16 re-points (`7770890a4`)

`design/base` `54035b8dd` → `7770890a4`. S6 (19 picks, `daa4d2ca1..79e1333f9`), no conflict; the tree equals S6's
`79e1333f9` plus L-S2f, L-S4b1b and the records, minus S6's report. Keys C1a/C1b (deltaTone secured pin, GridView help heading,
bento K4-8/9, fixture change 5, K1-1/K1-3 re-key, K2-7, K-SM, K-N-B items 1, 2, 3, 3a) and two key corrections that compare
exactly; C1r/C1r-2 re-point the R16 tests to the credit columns by heading (PC-Q18, G-24); C2s `components/gap/StaleMark.tsx`
(PC-Q5 ownership exception); C2 the credit columns Total lev, Secured lev and Composite rating (T4b credit half), Δ Int cover
by column id (review M1). Keys in their own commits; each removed assertion is re-keyed to the thirteen default columns or
replaced by an exact one. Gates: web gates 0 (902 files, 12,590 tests); audit, unused, duplication, build, test:scripts,
test:file:gates 0; `proof:connected` 0 (Chrome and Edge); quality gate `--base 54035b8dd` 0; Fallow 0; gitleaks 0; repo
rules 0; compare_1_9 0. Browser: check-render Coverage `--stress --fixture` light, dark, dim 0 at 1440/1280/1024; K1-B 0,
K4-B 0, K-N-B 0 (the served synthetic Northbridge run). S6's task reviews: no open High or Medium.

- S6-C1a: agent=mx-scaffold fix-rounds=0 gates-first-pass=y. S6-C1b: agent=mx-feature fix-rounds=0 gates-first-pass=y. S6-C1r: agent=mx-feature fix-rounds=0 gates-first-pass=y. S6-C2s: agent=mx-scaffold fix-rounds=0 gates-first-pass=y. S6-C2: agent=mx-scaffold fix-rounds=1 gates-first-pass=n.
- H3: S6's hold on `coverage/model.ts` ends here; T15 may land. Composite rating reads NR on the synthetic run (no desk); B+ and StaleMark's drawn 32 px row are L-S6c2.
- Not verified: Impeccable (end of run; the 13 default columns scroll sideways in the 8-span card); the cross-page check (after L-S5c). CI 46933134871 success.

## 2026-12-02 — Design grill L-S4b1b: Coverage reply fields, the RV book cut-over, clear_binding, refusal texts (`eaec4a26d`)

`design/base` `3365fd39d` → `eaec4a26d`. S4 (63 picks: K6 keys `757881d4`, `14e5ddab`, then `c2c9baa3..951f2b452` first-parent without
merges or reports), no conflict; the tree equals S4's `05808badd` plus L-S2f and the records, minus S4's report. T6: the
Coverage reply's market fields (K6a–d, PC-Q4): `market.sectors` through `coverage_market.issuer_sectors` (FIGI-first, O-14),
`market.matched`, `currency` null when the book omits it (C-S4-T5b-3). T5b, the desk cut-over (three rounds): one bound for
reader and store (M1/M1a, mutation-proved), screens judged per issuer at the cut-over with store-wide `market_cut_over` and
`market_matched` (C-S4-P7a–e, A1, D-P7e-2), unknown per input, no fallback for an absent `matched`; spread filters kept
(C-S4-T5b-L3). `clear_binding` back end (route and page in L-S4b2). T9 (two rounds): refusal texts name what was refused with
no path or exception text; `WorkbookRefused(ValueError)` with `reason`, T8 messages byte-identical, `Source.limitation` still
"(ValueError)"; LZMA/BZIP2 damaged members refused, not crashing. Keys in their own commits; the cut-over answer key is
unedited; the mixed commits change S4's own unit tests with the design. Outside S4, as ruled: `inputs/portfolio.py` and
`rv_quotes.py` refusal text and DAMAGED classes, `docs/templates/README.md` row. Gates: S4's affected tests (68 files)
2,723 passed, 1 skipped (APFS); quality gate `--base 3365fd39d` 0; `--checks security` 0; `lint-imports` 0; gitleaks 0;
repo rules 0; build 0; `proof:connected` 0 (Chrome and Edge). Reviews (S4): mx-precise on T6, T5b, clear_binding, T9;
mx-adversary on T5b and clear_binding; mx-invariants on T5b rounds 1–3; no open High or Medium.

- S4-T6: agent=mx-feature fix-rounds=0 gates-first-pass=n. S4-T5b: agent=mx-feature+mx-autonomous fix-rounds=3 gates-first-pass=y (round 3 mx-autonomous then a fresh mx-feature). S4-CB: agent=mx-feature fix-rounds=0 gates-first-pass=y. S4-T9: agent=mx-feature fix-rounds=2 gates-first-pass=y.
- Open for L-S4b2: `validate-input rv` reports a cell-count refusal as "not a readable .xlsx file" (`tests/test_preparation_caps.py` edit not confirmed); the clause comes through `refusal_reason`, test first.
- Known limits (final PR): (d)–(h). Not verified: the grid drawing `market.sectors` (L-S6c2) and the Library sector column (L-S5c); a browser run on this tip (S4's ran on T5b's `6a43c979`); the weekly full suite. CI 46931206694 success.

## 2026-12-02 — Design grill L-S2f: QoQ changes on consecutive quarters; whole EventAxis labels (`3c5de2fdb`)

`design/base` `3f704f65b` → `3c5de2fdb`. S2 (14, picked in S2's order; each patch id equals S2's). OI-1 (C-S2-OI1, an additive
amendment to the frozen `leads/kit/changes.ts`): key `a3289ad6f` in its own commit; `changeBetween` and `comparisonOf`
also pair two consecutive actual quarters (same form, same unit, both labels fiscal-prefixed or neither), labelled QoQ by
G-28's badge key; a fast-check property test against an independent exact decimal difference over three label forms; every
caller pinned in `quarterCallers.test.tsx` (Earnings and debt, `gaugeChange`, `earningsDeltaData`, the CP-1 cover, the periods
strip, cash ladder, net debt and segments now compare quarters; `shortSnapshotData` stays year-only); comment-only edits in
S3's three files. OI-3 (C-S2-EA, C-S2-OI3, C-S2-OI3b): controller key change `5c686bac4` (the lane has no 720 px floor);
`EventAxis` gains `minPlotPx` (default 720, Calendar's F5e pins unchanged), the CP-2E lane passes 0; a period label that
fits neither inside nor beside its bar is drawn whole on its own row (Calendar too); `leads/parts.tsx` one prop and its
comment (S3 informed). Removed assertions are import or reflow lines only. Gates: `npm --prefix web run gates` 0 (899
files, 12,571 tests, 10 todo); `audit`, `unused`, `duplication`, `build`, `test:scripts`, `test:file:gates` 0;
`proof:connected` 0 (Chrome and Edge); quality gate `--base 3f704f65b` 0; Fallow 0; gitleaks 0; repo rules 0; `compare_1_9` 0;
render check (CP-2E, CP-2D, CP-0, CP-3C, CP-1, Overview, Calendar; 1440/1280/1024 `--stress`) light 0, dark 0, dim 0; CP-2E
at 1024 dark looked at: every Hedge dates label whole, no sideways scroll.

- S2-OI1: agent=mx-scaffold+mx-feature fix-rounds=1 gates-first-pass=n. S2-OI3: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Not verified: a quarterly CP-1 on a real run (no proof handoff has one; fixtures only); the "below" label against the as-of line (end batch). CI 46928125006 success.

## 2026-12-02 — Design grill L-S5b: the Library is one table (G-19) (`23253bba3`)

`design/base` `89e2e54c6` → `23253bba3`. S5 (19 picks in S5's order, keys first: K6a `07fba22c2` and three amendments in their own
commits, none removing an assertion), no conflict; S5's files equal its `f4ef04ee8`; `connected-proof.mjs` keeps L-S6b's
Coverage check and S5's Library check (G-19 names). Delivers the Library as one table: reply-to-row adapter, columns and parts,
row windowing, the shelf rows removed (T7), the RowHeight-36 override dropped after L-S2e (C-S5-RH); `CleanShell.tsx` net
unchanged (T7's removal of `useHasSignal` reverted by its fix round), `CleanShell.test.tsx` waits on the table rowheader.
Reads no L-S4b1b field (without `rv` it draws "Sector not known" and the notice). Gates: `npm --prefix web run gates` 1 on
one load-sensitive test (`start/loading.test.tsx`, "Loading run options" not found under load; 1/1 alone), the rest of the
suite 894 files and 12,529 tests passed; `audit`, `unused`, `duplication`, `build`, `test:scripts`, `test:file:gates` 0;
`proof:connected` 0 (Chrome and Edge); quality gate `--base 89e2e54c6` 0; Fallow 0; gitleaks 0; repo rules 0;
`compare_1_9` 0; check-render `/library` on the synthetic run (`--stress`) and with `library-300.fixture.cjs`, 1440/1280/1024:
light, dark and dim 0 each; S5's K6 probe (`library-probe.cjs`, 300 issuers, three themes) 0.

- S5-T6a agent=mx-feature fix-rounds=1 gates-first-pass=n
- S5-T6b agent=mx-feature fix-rounds=2 gates-first-pass=n
- S5-T7 agent=mx-scaffold fix-rounds=2 gates-first-pass=y
- S5-T6R4 agent=mx-feature fix-rounds=0 gates-first-pass=y
- S5-T6R3 agent=mx-autonomous+mx-feature fix-rounds=3 gates-first-pass=y
- Not verified: Impeccable (end of run); the sector column with L-S4b1b's `issuer_sectors` (L-S5c). CI 46919411476 success.

## 2026-12-02 — Design grill L-S6b: Coverage as one bento page (Phase B); T22 K4-B correction (`1b103cd1e`)

`design/base` `4cb73ceed` → `376522656` (S6, 79 commits, `a487718c4..b8f082bed` without merges or reports, no conflict) →
`1b103cd1e` (T22). The landed tree equals S6's `b8f082bed` plus L-S1f and the records, minus S6's report. Keys K1-H, K1–K5,
K1-B, K4-B and their corrections are in their own commits; `b8f082bed` is the C-S2-Q5 amendment ("sortable column <help>",
exact); the format commit `7cb82435a` only reflows (and anchors `.prettierignore`, S6-Q35). Delivers the Phase B Coverage
page: one bento grid (no View group), the grid with header help, Scatter against DM and Trend with depth, Quartiles and peers,
B7's three-theme layout fixes (C-S6-B7); the proof's Coverage check follows it. T22 (coordinator key correction,
`mx-scaffold`): K4-B item 8/8p (c) failed 6x on this Mac (also on S6's own `b8f082bed`) because the compact Trend table
inside a closed `<details>` reports a 0x0 rect; the scroll-box test now requires a drawn box, as the text test beside it
does. Gates on `376522656`: `npm --prefix web run gates` 0 (896 files, 12,525 tests, 10 todo); `audit`, `unused`,
`duplication`, `build`, `test:scripts`, `test:file:gates` 0; `proof:connected` 0 (Chrome and Edge); quality gate
`--base 4cb73ceed` 0; Fallow 0; gitleaks 0; repo rules 0; `compare_1_9` 0; check-render `/coverage` with
`coverage-fixture.cjs`, 1440/1280/1024 `--stress`: light 0, dark 0, dim 0; K1-B 0; K4-B 0 after T22.

- S6-B0 agent=mx-scaffold+mx-feature fix-rounds=0 gates-first-pass=n/a
- S6-B1a agent=mx-feature fix-rounds=0 gates-first-pass=y
- S6-B1a-2 agent=mx-feature fix-rounds=1 gates-first-pass=y
- S6-B2a agent=mx-feature fix-rounds=1 gates-first-pass=y
- S6-B2b agent=mx-feature fix-rounds=0 gates-first-pass=y
- S6-B3 agent=mx-feature fix-rounds=1 gates-first-pass=y
- S6-B4a agent=mx-scaffold fix-rounds=0 gates-first-pass=y
- S6-B1b agent=mx-feature fix-rounds=2 gates-first-pass=n/a
- S6-B1h agent=mx-feature fix-rounds=0 gates-first-pass=n/a
- S6-Bkit agent=mx-feature fix-rounds=0 gates-first-pass=n/a
- S6-B4b agent=mx-feature fix-rounds=1 gates-first-pass=n/a
- S6-B5 agent=mx-feature fix-rounds=1 gates-first-pass=n/a
- S6-B6a agent=mx-feature fix-rounds=1 gates-first-pass=n/a
- S6-B6a-2 agent=mx-feature fix-rounds=1 gates-first-pass=n/a
- S6-Bfmt agent=mx-scaffold fix-rounds=0 gates-first-pass=y
- S6-B7 agent=mx-feature fix-rounds=2 gates-first-pass=y
- T22: agent=mx-scaffold fix-rounds=0 gates-first-pass=y.
- Not verified: Impeccable (end of run; the Issuers card's empty space at 1440 is for it); Northbridge acceptance (L-S6c1, L-S6c2); a drawn scroll box outside its card under T22 (no probe; the guard only skips zero-size boxes). CI 46915548132 success on attempt 2 (attempt 1: `ReportLibrary.place.test.tsx` under load, passes alone; end batch).

## 2026-12-02 — Design grill L-S1f: the hover-expanded rail overlays the page; only the pinned rail pushes it (`df1dffc38`)

`design/base` `ef7a4c53a` → `df1dffc38`. S1 (C-S6-B7-M1): keys `e2f63856e` (`NavigationRail.overlay.answerKey.test.tsx`,
`railOverlay.test.cjs`) in their own commit, fix `5a5b44f0e` (`.cs-rail-content` overlays at 240 px above the page and top
bar while the 56 px slot stays; the stored "Pin navigation" state alone widens the slot; `nav.cs-rail` gains
`data-pinned`), key amendment `d7e5c77f5` (review Medium: the acceptance probe measures `.cs-rail-content` and checks main
does not move; no assertion removed). S1's `3196a56da` (check-render through `launchBrowser()`) was already on base as
T20b: only a comment conflicted, base kept, the pick skipped. Landed files equal S1's `21d411f45` except that comment. S1's
live proof: main moved on hover in 30/30 loads before, 0/30 after; the click hit its link 30/30. Gates: `npm --prefix web
run gates` 0 (867 files, 12,242 tests, 10 todo; `test:scripts` includes `railOverlay` at 1440/1280/1024); `audit`,
`unused`, `duplication`, `build`, `test:scripts`, `test:file:gates` 0; `proof:connected` 0 (Chrome and Edge); quality gate
`--base ef7a4c53a` 0; Fallow 0; gitleaks 0; repo rules 0; `compare_1_9` 0; render check (`/library`, Overview, CP-1,
Forecast, Evidence; 1440/1280/1024 `--stress`) light 0, dark 0, dim 0; `s1-acceptance.cjs --landing all` 1: 17 pass, item 6
fails (the "Debt maturities" tile spans its row, an L-S1b key) because L-S3b's G-6 draws it as a 6/12 chart card (524 of
1,064 px); L-S1f does not touch it; it joins O-19 (card sizes, owner).

- S1-T14: agent=mx-feature fix-rounds=0 gates-first-pass=n (the duplicate launcher fix). S1-T15: agent=mx-scaffold fix-rounds=0 gates-first-pass=y.
- CI: `checks.yml` run 46911050469 on `4cb73ceed`: success.
- Not verified: the account-menu-open overlay in a browser (same `data-expanded` path as hover); Impeccable on the overlay (end of run).

## 2026-12-02 — Design grill L-S2e: S2's Lows, C-S2-Q5 help descriptions and C-S5-RH row heights (`21debe23b`)

`design/base` `1a626f20b` → `21debe23b`. S2 (8, picked in S2's order): `0e484d8b` (an empty Tile label draws no
`aria-label`), `11c1d879` and `e6cb003d` (the pinned-focus correction window ends on the user's own wheel, pointer or
touch; comment), C-S2-Q5 (`2e199d90` controller key amendment in its own commit: a sortable helped heading's description is
"sortable column " then the help, exact; `bc362ee2`; `54cca28c` review High fixed, a note had landed as header-row text),
C-S5-RH (`bd787778` test first: body-cell padding per `rowHeight`, 40 none, 36 `py-0.5`, 32 `py-1`; `559e2fab`). Each
landed commit's patch id equals S2's; the tree equals S2's own replay on `1a626f20b` (`9db8680d6`). S2's measured rows in
Chromium with the built CSS: 36 with a ~32 px control 40 → 36, others unchanged; no `rowHeight` caller on `design/base`
(Library and Coverage pick it up at L-S5b and L-S6b, each measured there). Gates: `npm --prefix web run gates` 0 (866
files, 12,239 tests, 10 todo); `audit`, `unused`, `duplication`, `build`, `test:scripts`, `test:file:gates` 0;
`proof:connected` 0 (Chrome and Edge); quality gate `--base 1a626f20b` 0; Fallow 0; gitleaks 0; repo rules 0; `compare_1_9` 0.

- S2-L-S2e-lows (Tile label, wheel window, comment): agent=mx-feature fix-rounds=0 gates-first-pass=y. S2-Q5: agent=mx-feature fix-rounds=1 gates-first-pass=n (review High). S2-RH (C-S5-RH): agent=mx-feature fix-rounds=0 gates-first-pass=y.
- CI: `checks.yml` run 46905381072 on `f7a401aef`: success.
- Not verified: no page on `design/base` sets `rowHeight`, so no rendered change here; S6's `GridView` 32 px row (S6 measured 32 px at L-S6b).

## 2026-12-02 — Design grill L-S3b: module layouts, chart tables in Evidence › Audit; T21 proof follows them (`03bfb90b4`)

`design/base` `5b2bee6ab` → `05e113444` (S3, 110 commits and a reconcile) → `03bfb90b4` (T21). S3's commits on
`design/s3-module-layouts` (Phase A `d146945d` T2, T3, T12–T16; Phase B `23627323` to `7aa2e4b4`, T4–T11, X, I2, U, T9b,
T9c), replayed in order without S3's base merges; 5 conflicts (S3's own merge resolutions) taken from `e9c112a1` in the
reconcile commit, so the tree equals `e9c112a1` except S3's report and M-S3 PNGs (kept on S3's branch; O-19). Key check:
answer-key edits are in their own commits (G-21 marks) except S3-T4 `2d36358e4`, which adds the new required `size` field
to S2's `unfilledSlots` key fixture with every expectation unchanged (marked C-S3-3 in `cc3033cee`). Delivers G-6, G-7,
G-11, G-13, G-14, G-17, G-28, G-29, G-31 and rulings 17, C-S2-I2, C-S3-1 to C-S3-15 on the nine module pages, Forecast
and Evidence. T21 (coordinator landing fix, `mx-feature`): `proof:connected` failed in Chrome and Edge at its
`#forecast/run-charts` focus wait because G-31 moved the chart tables to Evidence › Audit (S3 could not run the proof);
the proof now opens Evidence › Audit and waits for "Chart tables from this run", reads S3-T7's rate-shock bars by label
(+200 bp after hedges is G-14's "Not supplied" chip, "No hedge sensitivity retained"); the removed focus assertion read an
element G-31 removed; every figure assertion kept. Gates on `05e113444`: `npm --prefix web run gates` 0 (865 files,
12,231 tests, 10 todo); `audit`, `unused`, `duplication`, `build`, `test:scripts`, `test:file:gates` 0; quality gate
`--base 5b2bee6ab` 0; Fallow 0; gitleaks 0; repo rules 0; `compare_1_9` 0. On `03bfb90b4`: `proof:connected` 0 (Chrome
158, Edge 158); prettier 0; render check on a synthetic Northbridge run (`proof.serve`), 9 module pages, `#forecast`,
`#evidence`, `#evidence/audit` at 1440/1280/1024 `--stress`: light 0, dark 0, dim 0 (36 PNGs each, two looked at).

- S3-T0 agent=mx-feature fix-rounds=0 gates-first-pass=n/a model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=6m cost=subscription
- S3-T0b agent=mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=low/unverified wall=1m cost=subscription
- S3-T1 agent=mx-feature fix-rounds=3+owner gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=44m cost=subscription
- S3-T2 agent=mx-scaffold fix-rounds=1 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=low/unverified wall=13m cost=subscription
- S3-T3 agent=mx-feature fix-rounds=1 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=8m cost=subscription
- S3-T4a agent=mx-feature fix-rounds=0 gates-first-pass=n/a model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=7m cost=subscription
- S3-T3b agent=mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=low/unverified wall=2m cost=subscription
- S3-T4b agent=mx-scaffold fix-rounds=0 gates-first-pass=n/a model=sonnet/claude-sonnet-5-5 effort=low/unverified wall=3m cost=subscription
- S3-T4c agent=mx-feature fix-rounds=0 gates-first-pass=n/a model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=6m cost=subscription
- S3-T13 agent=mx-feature fix-rounds=1 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=7m cost=subscription
- S3-T14 agent=mx-feature fix-rounds=1 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=3m cost=subscription
- S3-T15 agent=mx-feature fix-rounds=1 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=9m cost=subscription
- S3-T16 agent=mx-scaffold fix-rounds=0 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=low/unverified wall=14m cost=subscription
- S3-T4d agent=mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=low/unverified wall=1m cost=subscription
- S3-T12 agent=mx-feature fix-rounds=1 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=11m cost=subscription
- S3-T4 agent=mx-feature fix-rounds=3 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=60m cost=subscription
- S3-T5 agent=mx-feature fix-rounds=1 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=30m cost=subscription
- S3-T6 agent=mx-feature fix-rounds=3 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=55m cost=subscription
- S3-T7 agent=mx-feature fix-rounds=1 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=30m cost=subscription
- S3-T8 agent=mx-feature fix-rounds=1 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=25m cost=subscription
- S3-T9 agent=mx-feature fix-rounds=3 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=95m cost=subscription
- S3-T9b agent=mx-feature fix-rounds=1 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=25m cost=subscription
- S3-T10 agent=mx-feature fix-rounds=2 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=25m cost=subscription
- S3-T11 agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=25m cost=subscription
- S3-X agent=mx-feature fix-rounds=2 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=25m cost=subscription
- S3-I2 agent=mx-feature fix-rounds=1 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=30m cost=subscription
- S3-U agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=15m cost=subscription
- S3-gates agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=23m cost=subscription
- T21: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- CI: `checks.yml` run 46902440975 on `1a626f20b`: success.
- Not verified: S3's open items OI-1 and OI-3 (moved to L-S2f); O-19 card sizes (owner); focus on arrival at the Evidence chart tables (the app has none); 768 and 390 px (desktop only).

## 2026-12-02 — Design grill T20b: check-render launches CI's browser; its spawned tests assert the exit code (`74bac9558`)

`design/base` `4addd67c1` → `74bac9558` (coordinator landing fix). T20's tests 8 and 9 spawn `check-render.cjs`, which called
bare `chromium.launch()`; CI installs `chrome msedge` only, so the child crashed (test 8 failed; test 9 passed on the crash).
Test first (`a3fe87927`): the child's exit code is asserted (test 8 non-zero, test 9 zero); with an empty
`PLAYWRIGHT_BROWSERS_PATH` both failed at `4addd67c1` on "Executable doesn't exist". Fix: check-render launches through
`test-browser.cjs`'s `launchBrowser()` (Chrome, bundled Chromium, `CHROMIUM_PATH`/`CHROME_PATH`), which also gives cloud
sessions a browser-path setting (S3 OI-7). Gates: the empty-browsers reproduction 0 (10 pass); `test:scripts` 0 (104
pass); prettier 0; gitleaks 0.

- T20b: agent=mx-scaffold fix-rounds=0 gates-first-pass=y (its forbidden `git checkout` was refused by the permission check; HEAD never moved).
- CI: `checks.yml` run 46890565730 on `5b2bee6ab`: success.
- Not verified: the bundled-Chromium and `CHROMIUM_PATH` fallbacks (this Mac used Chrome).

## 2026-12-02 — Design grill T20 and D-7: check-render fixture status; plan amended for the L-S4b1 split (`956031c8d`)

`design/base` `3a27adc57` → T20 (`5497fe031` test, `9eb0e1d1c` fix; coordinator landing fix, S6-Q39) and D-7 (docs,
`mx-architect`, Fable). T20: a `--fixture` function may carry `status(url, status)`, which sets each fulfilled `/connected/*`
response's status, so a render-check fixture can answer a designed 404 (`/connected/screens` on the proof server) with 200
and an empty list; no console allowance. Test first: with `status` returning 200 the console-error failure is gone (failed at
`3a27adc57`); without it the failure still shows (regression guard). Gates: `test:scripts` 0 (104 pass); prettier 0;
gitleaks 0. D-7: `03-plan.md` §4 splits L-S4b1 into L-S4b1a (landed) and L-S4b1b (T6, T5b), marks L-S4b1-T8 landed at
150,000 cells, adds L-S5c (S5-T5d), replaces the void L-S6c with L-S6c1 and L-S6c2, adds T15's row; §5 gives the two
`screens.py` files to S6 (PC-Q3) and `StaleMark.tsx` to S6 (PC-Q5); §11 records the owner's T8 rounds. Repo rules 0.

- T20: agent=mx-scaffold fix-rounds=0 gates-first-pass=y. D-7: agent=mx-architect (Fable) docs.
- CI: `checks.yml` run 46885343140 on `4addd67c1`: failure in `test:scripts` test 8: the spawned check-render called bare `chromium.launch()`, which needs Playwright's headless shell that CI does not install; test 9 passed vacuously. Fixed by T20b.
- Not verified: `status` combined with `--stress` or `--theme`; a proof-server run on `/connected/screens` (S6's render check covers it).

## 2026-12-02 — Design grill L-S4b1-T8: one workbook budget and a 150,000-cell cap on the upload path (`407c2d31b`)

`design/base` `33d04e6cb` → `407c2d31b`. S4 T8 rounds 1–4 (8 commits, from `1e418e7c` to `76acf94c`), then the coordinator's
owner-approved rounds on `design/t8-round5`: T14 root cause; round 5 (keys `64ced25ba` restore the round-4 key line
`__cause__ is None` and add the 150,000 cap, malformed-XML `ParseError`, exact-cap books and the two-tab count; fix
`1bf6977ca`; stale B314 baseline line dropped `cdbd661e0`); round 6 (keys `f3ea6eddb`; fix `00bc01175`: duplicate worksheet
targets refused before any part is decompressed, sharedStrings no longer moves the cell refusal); the set follow-up
`5e3cfe8af`. Every touched file equals `design/t8-round5`. Upload `xlsx_content`: one decoded-byte budget (768 MiB) for the
whole upload, `MAX_CELLS` 150,000 counted exactly across all sheets before the parse, refusals naming the count and limit;
invalid UTF-8 → a path-free `ValueError` with no chained cause; tracked workbooks extract byte-identically (13 books).
Gates: 33 test files 1,467 passed, 2 skipped (`pypdfium2` absent; T19's APFS skip), `-m "not slow"`; quality gate `--base
33d04e6cb` 0; `--checks security` 0; `lint-imports` 0; gitleaks 0; probes `m2_distinct_cpu`, `m3_dup_cpu`, `m3_precedence`,
`m1_scaled` (15,000 of 150,000) and `m3_multitab` 0. Reviews: `mx-adversary` on round 5 (two Medium, to the owner), on
round 6 (M2 and L1 fixed; a new quadratic duplicate check, to the owner); the set fix verified by its probe without a
round (owner).

- S4-T8: agent=mx-feature+mx-autonomous fix-rounds=7 gates-first-pass=n (rounds 1–3 S4; 4 owner-approved; T14 root cause; 5, 6 and the set fix owner-approved one at a time; above 3, so reported to the owner, who approved each round past 3). model=sonnet effort=medium cost=subscription.
- Known limits (final PR): M1, a book of inline strings with any non-ASCII character is charged 14x (refused at about 96% of the cap) and an Excel-maximum styles part stays charged (about 198 MiB), so those shapes reach the budget before 150,000 cells; L2, `x:`-prefixed cells are pre-counted 0 (message only).
- CI: `checks.yml` run 46882253433 on `3a27adc57`: first attempt failed on a `ConnectedApp.test.tsx` findBy timeout (load-sensitive, end batch); attempt 2 success.
- Not verified: a real 150,000-cell book (largest tested 30,000, scaled /10 probes); process RSS against the charges; the parked H1, H3, M4 and L1.

## 2026-12-02 — Design grill L-S4b1a: RV desk store, FIGI-first matching and admin actions (`bce0b0d23`)

`design/base` `897fecb5b` → `bce0b0d23`. S4 (16): keys `8440ec8d` (K5a1, K5a2) and `b051db5d` (FIGI) in their own commits,
then T3b (FIGI-first issuer matching, O-14), T5a1 (RvDesk: store v2, migration, Snapshot v2, linked file refused after the
open) and T5a2 (admin actions, OpenFIGI check thread, attempt sequence; round 3 by `mx-autonomous` + fresh `mx-feature`:
claim closure, run fence, name encoding, table shape). No key file edited after its key commit; S4's own tests changed with
review (round 1's stale/kept readings, FIGI rows re-asserted). The 11 touched files equal `design/s4-market-data` blob for
blob. T8 (8 commits) and the K6 keys stay out. Landing fix T19 (`bce0b0d23`, test-only): the lone-surrogate path test skips
where the filesystem refuses the name (APFS, Errno 92 at setup); any other `OSError` re-raises. Gates: 21 affected Python
files 559 passed + T19's skip (`test_rv_desk.py` 108 + 1 skipped); quality gate `--base 897fecb5b` 0; `--checks security`
0; `lint-imports` 5 kept; gitleaks 0. No `web/` change. Reviews: `mx-adversary` and `mx-invariants` on round 3, no High or
Medium (1,000-case fuzz: no unmatched-list change between reads, no FIGI stored for two issuers).

- S4-T3b: agent=mx-feature fix-rounds=1 gates-first-pass=unrecorded. model=sonnet effort=medium cost=subscription.
- S4-T5a1: agent=mx-feature fix-rounds=2 gates-first-pass=unrecorded. model=sonnet effort=medium cost=subscription.
- S4-T5a2: agent=mx-feature fix-rounds=3 gates-first-pass=n (round 3 mx-autonomous then a fresh mx-feature, within the coordinator's approval; round 1's security gate flagged B608). model=sonnet effort=medium cost=subscription.
- T19: agent=mx-scaffold fix-rounds=0 gates-first-pass=y.
- Renamed L-S4b1a (coordinator correction C-L4b1-split): the plan's L-S4b1 also held T6 and T5b; they land next as L-S4b1b (D-7).
- CI: `checks.yml` run 46880585732 on `33d04e6cb`: success.
- Not verified: the lone-surrogate refusal on this Mac (Linux CI covers it); browser and Impeccable (RvDesk is not on a route until T5b); multi-machine clock skew; the live OpenFIGI API. "unrecorded": S4 did not log the first-pass result before its container restarted.

## 2026-12-02 — Design grill T17: check-render measures rotated SVG text at its real size (`0a147206b`)

`design/base` `1026f3ce4` → `0a147206b` (coordinator landing fix, C-S3-15). S3 found `check-render.cjs` scaling SVG text by
`getScreenCTM().a`, which is 0 at 90°, so CP-3's rotated scatter y-axis title (13 px in Chrome) failed as "text at 0.0px" at
every width and theme. Test first (`4183605bf`, failing at `1026f3ce4` with `text at 0.0px` for both cases): rotated 13 px text
passes, rotated 10 px text fails as `text at 10.0px`. Fix (`df62bce36`): scale by `Math.hypot(a, b)`; prettier on the tests
(`0a147206b`). Gates: `npm --prefix web run test:scripts` 0 (102 pass); gitleaks 0. Tooling only; no web or Python change.

- T17: agent=mx-scaffold fix-rounds=0 gates-first-pass=y. model=sonnet effort=low/unverified cost=subscription.
- CI: `checks.yml` run 46877785918 on `897fecb5b`: success.
- Not verified: skew or non-uniform SVG transforms; a rendered scatter page (S3's render check covers it at L-S3b).

## 2026-12-02 — Design grill L-S2d: Overview gauges read CP-1 through the module page's reader (`a3b891f10`)

`design/base` `6e7caa9ad` → `a3b891f10`. S2 (5): `aee90ec2` (key), `ad8a4e50`, `0780d890` (controller key amendment:
MetricTile draws "<period> · <basis>" in one span, so the exact "Adjusted"/"Reported" texts become anchored
`/^\S+ · Adjusted$/`-style matches, basis still exact), `ea3b940f`, `8f0d5b77`; `web/` equals `design/s2-display-kit`. No code
commit edits a key. Item T (C-S2-T): the Overview credit-gauge strip reads CP-1 through `foundationGaugeReading` (typed
Coverage data first, chart table second) with that source's basis tag and written net pro forma; the change on both pages
comes from one `gaugeChange` → `changeBetween`, so a gap year, a half-year against a year, or ends not a year apart draw
no badge on either page. On the proof handoff only the trace drawer's basis text changes ("Leverage table"). Gates: `npm
--prefix web run gates` 1 on two load-sensitive tests (`ConnectedApp.test.tsx`, `CustomRun.test.tsx`; 266/266 alone), the
remaining steps 0; `proof:connected` 0 (Chrome and Edge, this Mac); quality gate `--base 6e7caa9ad` 0; `--checks security` 0;
Fallow 0; gitleaks 0. S2's planned landings are complete.

- S2-itemT: agent=mx-scaffold+mx-feature fix-rounds=2 gates-first-pass=n (round 0 High, the Overview badge without the period check; round 1 Medium, end dates dropped; round 2 approve). model=sonnet effort=low+medium/unverified cost=subscription.
- CI: `checks.yml` run 46875113282 on `1026f3ce4`: first attempt failed on two `ConnectedApp.test.tsx` timeouts at 5,000 ms (the file took 490 s; load-sensitive); rerun of the failed job success.

## 2026-12-02 — Design grill D-6: one direction rule for `tone()` and Coverage's Trend (`3b0b48ae1`)

`design/base` `63313a49b` → `3b0b48ae1` (docs only; `mx-architect`, Fable). Owner approved C-D5-2 (c) ("4. yes"). §1.9.2 gains
"The direction rule": one 15-row table gives each measure its better direction, endpoint rule, `tone()` keys and Coverage
fields. The three multiples (both leverage rows and EBITDA / cash interest) have a direction only when both endpoints are
read and neither is below zero, and a zero endpoint is judged. C-D6 (coordinator, financial meaning, reported to the owner):
a negative cover gets no direction in the badge or in Trend. –0.70x → –0.20x can be interest rising from 100 to 350, so
judging it by the change would be wrong; Coverage's code moves to `DESIGN.md`'s "a negative multiple" row. `DESIGN.md`: the
leverage row reads "zero or positive multiples only", a gross debt row is added (S2 item A), and a pointer to §1.9.2.
`01` records C-D5-2 (c) and C-D6. Checks: the §1.9 compare is identical (530 lines each side); `test_repo_rules.py` 32
passed. The code change is T15 (brief written, gitignored), which lands after L-S3b and L-S6b.

- D-6: agent=mx-architect fix-rounds=1 gates-first-pass=y (the follow-up applied C-D6; the first draft judged a negative cover).
- Not verified: no code ran against the rule (T15's key is unexecuted); `DESIGN.md` still omits net debt, liquidity and free cash flow, which `tone()` judges (end-batch docs pass); saved-screen alerts on the membership change (T15 traces them).

## 2026-12-02 — Design grill L-S1e: check-render's hidden-select skip, preview keys in CI, kit row heights, with a landing fix (`806aacc23`)

`design/base` `23563b638` → `806aacc23`. S1 (7): `561461f8` (key), `33614a27`, `03749000` (keys), `c260fec9`, `4210db55`,
`e334baf6` (S1's own key (d) narrowed to the coordinator's rule after review: accepted), `b4c2c19a`; S1's files equal
`design/s1-foundation`. Landing fix `806aacc23` (T13): `test-browser.cjs` and `check-render.cjs` resolve `playwright` from
`web/` (a bare `require` from `docs/` never reaches `web/node_modules`, so `test:scripts` failed 2 of 90 here and would in
CI; S1's container had a global playwright). Delivers S5-Q15 (check-render skips only aria-hidden untabbable controls),
`test:scripts` running the preview keys with a CI-safe browser launch, and DataTable's kit row classes winning over the
unlayered house table rhythm (plain rows unchanged on S1's 11 measured pages). Gates: `npm --prefix web run gates` 1 on one
load-sensitive test (`Record.finalAudit.test.tsx`, 14/14 alone ×3), the remaining steps 0 (audit, unused, duplication,
build, `test:file:gates`); `test:scripts` 100/100 after T13; `proof:connected` 0 (Chrome and Edge, this Mac); quality gate
`--base 23563b638` 0; `--checks security` 0; Fallow 0; gitleaks 0.

- S1-T12: agent=mx-feature fix-rounds=0 gates-first-pass=y; S1-T13: agent=mx-feature fix-rounds=2 gates-first-pass=n (rounds by mx-scaffold: High, then Medium). model=sonnet effort=medium/unverified cost=subscription.
- Landing fix T13: agent=mx-scaffold fix-rounds=0 gates-first-pass=y.
- Not verified: a DataTable row in the app (no page on base mounts one yet; the key only); pages outside S1's 11. CI: run 46869178580 on `63313a49b` success.

## 2026-12-02 — Design grill L-S2c: regionLabel, lead-less prose, the ruled money map, restored checks (`bd33b4fcd`)

`design/base` `e0c425a9d` → `bd33b4fcd`. S2 (17, keys before code): `f563b7f0`..`2ecf60c5` as listed in S2's report;
applied without conflict; result tree `344c5b6d3` equals the tree S2 built. Keys: no code commit edits a key. Ownership:
S2's files only (`EarningsDebt.tsx`/`earningsDebtGeometry.ts` for item P, outside C-S3-6's period-kind pass). Delivers
C-S3-12 `FigureTile` `regionLabel`; item I (a lead-less paragraph drawn in full in every S2 section, "Read more" only with
a `Lead:` line, section subheadings); item P (symbol → code only by the money-unit ruling's table, `US$m` as written; a
no-badge cell draws the exact stated difference with no word); C-S2-T10's two restored checks (exact published zero with
`aria-valuenow` 0; the source pane's Basis reference, whose restoration caught a T15 regression fixed test first); the
findings key scoped to its own finding (C-S3-13). Gates: `npm --prefix web run gates` 0 (828 files, 11,945 tests);
`proof:connected` 0 (Chrome and Edge, this Mac); quality gate `--base e0c425a9d` 0; `--checks security` 0; Fallow 0;
gitleaks 0; `test_repo_rules.py` 32 passed.

- S2-regionLabel: agent=mx-feature fix-rounds=0 gates-first-pass=y; S2-itemP: agent=mx-scaffold+mx-feature fix-rounds=1 gates-first-pass=n; S2-itemI: agent=mx-scaffold+mx-feature fix-rounds=2 gates-first-pass=n; S2-CS2T10: agent=mx-feature fix-rounds=0 gates-first-pass=y. model=sonnet effort as routed/unverified cost=subscription.
- Not verified: S3's `answerKey.I2` on the combined tree (at L-S3b). CI: run 46866848714 on `23563b638` success.

## 2026-12-02 — Design grill L-S2b: the display rules on the pages, with two landing fixes (`de467f603`)

`design/base` `756cb75b7` → `de467f603`. S2 (78, keys before code): `df263e0e`..`fa1d515c` as listed in S2's report;
applied without conflict, and `web/` equals S2's built tip `6104c92e0` (T5c changed only Python). Keys: one code
commit edits a key, `f8ab6306`, which drops an unused helper from `disclosureCue.answerKey.test.tsx` (typecheck; no `expect`
changed; accepted). Ownership: every non-test file is S2's by plan §5 or a ruling, and `signal.ts` gains only C-O10's two keys. Removed
non-key assertions (T10, `mx-feature` read-only): about 70 follow a ruling, about 50 moved, and 4 weakened (Low;
C-S2-T10, restored in L-S2c and L-S3b). Landing fixes: `8f7256379` (T11) shares the HeadlineFigures fixture with
`gaugeGaps.test.tsx` (jscpd was 3.02% > 3.0%, now 2.97%; no assertion changed); `de467f603` (T12) has
`proof:connected` read the Forecast cases as the kit's radio chips (G-10; `pressed` → `checked`, the same names; its
subject also says "moved notes", but only the case chips changed). Delivers G-3/G-7/G-9/G-15 tiles, badges and gauges on
the pages, G-8 caveats and notes in the source control, G-10 tabs and case chips, G-4/O-20 findings, O-25 blue, and
`DataTableColumn.help`. Gates: `npm --prefix web run gates` 0 (822 files, 11,913 tests); `test:scripts` 0 after
T12; `proof:connected` 0 (Chrome and Edge, this Mac); quality gate `--base 756cb75b7` 0; `--checks security` 0;
Fallow 0; gitleaks 0; `lint-imports` 0; `test_repo_rules.py` and `test_react_performance.py` 53 passed.

- S2-T9: agent=mx-feature fix-rounds=0 gates-first-pass=y; S2-T10: agent=mx-feature fix-rounds=1 gates-first-pass=n; S2-T11: agent=mx-feature fix-rounds=1 gates-first-pass=y; S2-T11b: agent=mx-scaffold fix-rounds=0 gates-first-pass=y.
- S2-T8: agent=mx-feature fix-rounds=1 gates-first-pass=n; S2-T13: agent=mx-feature fix-rounds=1 gates-first-pass=n; S2-T8b: agent=mx-feature fix-rounds=0 gates-first-pass=n; S2-T14: agent=mx-scaffold fix-rounds=0 gates-first-pass=y.
- S2-T6: agent=mx-feature fix-rounds=1 gates-first-pass=n; S2-T6r2: agent=mx-feature fix-rounds=2 gates-first-pass=n; S2-T6r3: agent=mx-autonomous+mx-feature fix-rounds=3 gates-first-pass=n (third round by the mx-autonomous route).
- S2-T7: agent=mx-feature fix-rounds=2 gates-first-pass=n; S2-T7b: agent=mx-feature fix-rounds=1 gates-first-pass=n; S2-T9b: agent=mx-feature fix-rounds=0 gates-first-pass=y; S2-T15: agent=mx-feature fix-rounds=2 gates-first-pass=n.
- S2-T16: agent=mx-feature fix-rounds=1 gates-first-pass=n; S2-T17: agent=mx-scaffold fix-rounds=0 gates-first-pass=y; S2-gatefix: agent=mx-feature fix-rounds=0 gates-first-pass=n; S2-help: agent=mx-feature fix-rounds=0 gates-first-pass=n.
- S2-evidencegaps: agent=mx-feature fix-rounds=1 gates-first-pass=y; S2-routed: agent=mx-feature fix-rounds=0 gates-first-pass=y; L-S2a's missing lines: S2-knip: agent=mx-scaffold fix-rounds=0 gates-first-pass=n; S2-S6Q26: agent=mx-feature fix-rounds=2 gates-first-pass=n.
- Landing fixes: T11 agent=mx-feature fix-rounds=0 gates-first-pass=y; T12 agent=mx-feature fix-rounds=0 gates-first-pass=y. All lines model=sonnet (opus for mx-autonomous) effort as routed/unverified cost=subscription.
- Not verified: S2's render check on this tree (last run on `3ef477ef`; 1 per theme, the CP-3 axis title, S3's); the Impeccable critique (end of run); screen-reader announcement of `help` and the badge sentences. CI: run 46859385763 on `e0c425a9d` failed one web test, C3-012's document title (a race between two title effects that predates L-S2b; end batch); the rerun (attempt 2) succeeded.

## 2026-12-02 — Design grill L-S5b part 2: S5-T5c, Secured lev carries its source line (`740015fc1`)

`design/base` `0f44c5ef7` → `740015fc1`. S5 (3): `d60550d33` (K5c amendment 2 and the source key, before code),
`4ebb04b54` (`run_secured_leverage` adds `line` and `source: {output, sha256}` inside `securedLeverage`; no new index
field), `c42bf6ca8` (key docstring re-wrap only); tree-equal to `design/s5-library` for their 4 files. Gates: Python
128 passed (performance, library cards, the three keys, repo rules); quality gate `--base 0f44c5ef7` 0;
`--checks security` 0; `lint-imports` 0; gitleaks 0; build 0; `proof:connected` 0 (Chrome and Edge, this Mac).

- S5-T5c: agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet effort=medium/unverified cost=subscription (S5's report; mx-precise pass, no findings).
- CI: run 46849047595 on `756cb75b7` success.

## 2026-12-02 — Design grill L-S2a: the display kit (`ae55cf8ce`)

`design/base` `097a982c3` → `ae55cf8ce`. S2 (30, keys before code): `0ee48d82`..`10a13667` as listed in S2's report;
the result tree `7e508252a` equals the tree S2 built (`s2/lsa`). No conflicts. Keys: no code commit edits a key
file except `ed7b016a` (the owner's `Bento` → `BentoGrid` rename, §1.9.7, no `expect` changed); key fixes
`e3e605ee`, `5bbc73ab` change fixture shape and typing only. Outside S2's files: `gapReader.ts` (the `GapRow`
unexport, assigned) and `Kit7d.test.tsx` (the existing table's rows follow G-11's 40/32 px). Delivers the kit
(DeltaBadge, MetricTile, chips, status chip, BentoGrid, TraceButton look, DataTable and SelectMenu with
`rowCount`/`rowIndex`, unfilled-slot rows) and S6-Q26 (a focused cell is never under the pinned column);
heading contrast measured by S2 at 13.55/12.77/7.74:1 (S6 L2). Gates: `npm --prefix web run gates` 1 on one
load-sensitive test (`ConnectedApp.test.tsx`, 232/232 alone), the remaining steps 0 (audit, unused,
duplication, build, `test:scripts`, `test:file:gates`); 779 files, 11,755 tests passed in the full run;
`proof:connected` 0 (Chrome and Edge, this Mac); quality gate 0 (no Python); `--checks security` 0; gitleaks 0;
Fallow 0; `test_repo_rules.py` 32 passed.

- S2-T1: agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet effort=medium/unverified cost=subscription.
- S2-T2: agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet effort=medium/unverified cost=subscription.
- S2-T3: agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet effort=medium/unverified cost=subscription.
- S2-T4: agent=mx-feature fix-rounds=0 gates-first-pass=n model=sonnet effort=medium/unverified cost=subscription.
- S2-T5: agent=mx-feature fix-rounds=0 gates-first-pass=n model=sonnet effort=medium/unverified cost=subscription.
- S2-T12: agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet effort=medium/unverified cost=subscription.
- S2-T12b: agent=mx-scaffold fix-rounds=1 gates-first-pass=n model=sonnet effort=low/unverified cost=subscription.
- Not verified: S2's own full gates on the candidate (running when landed; the coordinator's gates above are on the identical tree); the S6-Q26 handler's 300 ms window undoes a wheel gesture inside it (S2's Low, end batch); S2's ledger lines for the S6-Q26 and knip commits are in the L-S2b entry. CI: run 46848664085 on `0f44c5ef7` success.

## 2026-12-02 — Design grill L-S1d: C-P3 notation remainder and C-D3-5b (`d0c3af383`)

`design/base` `164ebe334` → `d0c3af383`. S1 (6): `9d1b0dc7` (C-D3-5b, `DESIGN.md` inline-basis exceptions), `c9f14f96`
(answer key: notation scan of the 55 in-scope unowned files), `e520e0b8`, `f6111b7a` (key exemptions), `08e38abe`,
`49add32a` (key exemptions); tree-equal to `design/s1-foundation` `49add32a1` for their 30 files. No conflicts. The
key's `NOT_DISPLAY` (12 entries, each with exact code and reason; a stale entry fails) holds only CSS geometry,
written period keys compared by equality, an accessible name's words and generated axis-tick formatting: none
is a module-written figure (coordinator's check). Four test files also change on S2's branch; hunks do not
overlap. Gates: `npm --prefix web run gates` 0 (761 files, 11,682 tests); `proof:connected` 0 (Chrome and Edge,
this Mac); quality gate `--base 164ebe334` 0 (no Python changed); `--checks security` 0; gitleaks 0; Fallow 0;
`test_repo_rules.py` 32 passed.

- S1-T10 C-P3 notation pass: agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet effort=medium/unverified cost=subscription.
- S1-T11 C-D3-5b `DESIGN.md`: agent=mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet effort=low/unverified cost=subscription.
- CI: run 46840258458 on `097a982c3`, success.
- Not verified: S1's render check shows only S2's two Overview `<summary>` targets (fixed on S2's branch).

## 2026-12-02 — Design grill L-S5b part 1: S5-T5a (Secured lev reader, calendar payload) with landing fix (`3a30ac39b`)

`design/base` `ad7525953` → `3a30ac39b`. S5 (10, keys before code): `6833635c8`, `91d7a8352`, `c84fdeaf3`,
`b15e557ce`, `0cd82b9bc`, `d478b510e`, `5fd5d5342`, `011a46cbe`, `70d6cf774`, `941e436b5` (tree-equal to
`design/s5-library` `6d7ac1431` for their 9 files). No conflicts. Keys: K5c amendments `c84fdeaf3`, `0cd82b9bc`
stricter (explicit gaps for `None`; added cases); K5b `70d6cf774` re-wraps the docstring only (no code or
assertion changed). `react_frontend/__init__.py` passes `calendar` (C-D3-2) and `securedLeverage` (O-18 revised).
Landing fix `3a30ac39b` (mx-scaffold): `tests/test_react_performance.py` and `connected-proof.mjs`
`checkCompactLibrary` pin the index's run fields exactly and now include both (exact sets kept, size bound
kept); S5's gates did not include either. Gates: `npm --prefix web run gates` 0 (760 files, 11,634 tests,
before the fix); after the fix lint 0, `test:scripts` 0, build 0, `proof:connected` 0 (Chrome and Edge, this
Mac); Python 125 passed (performance, library cards, both keys, repo rules); quality gate `--base ad7525953` 0;
`--checks security` 0; `lint-imports` 0; gitleaks 0; Fallow 0.

- S5-T5a-1 Secured lev reader: agent=mx-feature fix-rounds=2 gates-first-pass=n model=sonnet effort=medium/unverified cost=subscription.
- S5-T5a-2 calendar payload: agent=mx-feature fix-rounds=0 gates-first-pass=n model=sonnet effort=medium/unverified cost=subscription.
- T9 landing fix (index field sets): agent=mx-scaffold fix-rounds=0 gates-first-pass=n (ruff E501 on its comment, rewrapped) model=sonnet effort=low cost=subscription.
- Not verified: 4 local pytest failures (`test_react_frontend_failure_logging.py` x2, `test_react_frontend_run_activity_modules.py` x2) are this Mac's 119-character pytest temp root against `inbox/layout.py`'s 80-character limit, unrelated (CI runs them); the desk fields (K5) wait for L-S4b1; (CI run 46833615979 on `164ebe334`: success).

## 2026-12-02 — Design grill D-5: S6's later questions into the spec (`dd14f03d8`)

Spec and `02` (`compare_1_9.py` identical, 474 lines each): §1.9.8 gains the additive `DataTableColumn.help`
(S6-Q11; S2 builds it in L-S2b; listed for the owner with C-D3-1); §6.3's side text names the "Open <issuer>
panel" button as the selector (S6-Q12). `01` records S6-Q11, S6-Q12, S6-Q21 (a `TraceButton` on each Coverage
figure) and C-D5-1: D-5 found the first S6-Q14 (tone from Coverage's `changeTrend`) broke frozen §1.9.2, so the
coordinator revised it to `tone()` through a column-to-key lookup. `03` §4 adds L-S6c (B1h, only if L-S2b
lands after L-S6b) and L-S2b's `help`; §11 lists `help`. Protected paths unchanged; `test_repo_rules.py` 32 passed.

- D-5 docs: agent=mx-architect fix-rounds=0 gates-first-pass=y model=opus/claude-opus-5-5 (Fable limited until 07:00) effort=xhigh/unverified cost=subscription.
- CI: run 46829710589 on `ad7525953`, success.
- Not verified: `help` and the column-to-key lookup in code (S2 and S6 build them); Markdown rendering.

## 2026-12-02 — Design grill: `origin/main` merge (#318) into `design/base` (`be15d4d11`)

`origin/main` `0a5bc8ffc` (#318: screens survive a Signal-store outage and a corrupt market store;
`react_frontend/{coverage,market,screens}.py`, `market_file.py`, `signal/issuers.py`; the work-PC change pack)
merged with a merge commit; one conflict, `VERIFICATION.md` (both new entries kept; base's trim of the
2026-11-26/28 entries kept). Gates on `be15d4d11`: affected Python (market store corrupt, screens Signal
outage, market, screens, coverage, Signal issuers, RV book, repo rules) 449 passed; quality gate
`--base 2e4ebb6aa` 0; `--checks security` 0; `lint-imports` 0; gitleaks 0; web build 0; `proof:connected` 0
(Chrome and Edge, this Mac). No web source changed, so the web gates were not rerun locally.

- CI: run 46825398140 on `688bf0bfd`, all 12 jobs success (web gates included).
- Not verified: the web gates locally on this merge (CI ran them).

## 2026-12-02 — Design grill L-S7b (CP-1 capital structure, period columns, cash ladder steps) with S3-T15 (ladder first level)

`design/base` `7d463e6c0` → `366cf40d7`. S7 (17): `8e34118d9`..`7b8bdbdd7` (S7's files tree-equal to `7b8bdbdd7`); then
S3-T15 (7): `0039d8b68`..`eef84c81d` (tree-equal to `design/s3-ladder-label` `154f72604`), landed together so the
first level is never drawn "EBITDA (Adjusted)" for a Reported value (C-S3-1). No conflicts. Answer keys: key
files changed only by key commits or by S7's controller, each amendment marked (C-R19, C-S7-9); implementer
commits moved existing expectations only with `# O-9`, `# G-28`, `# G-29` markers; S3's fix commits changed
its test file by format and lint only. C-D3-3 drawing: one fixed EBITDA row with `basisTag` words when bases
differ. S7 fidelity: every new ladder figure equals its CP-1 cell. Gates on `366cf40d7`: Python (proof launcher,
capital structure, period columns, cpos launch and tables, credit screening, method scripts, coverage_typed,
repo rules and every test reading `proof/handoffs`) 2,234 passed, 1 skipped; `npm --prefix web run gates`
11,590 of 11,591 (the one failure `ReportLibrary.design.test.tsx`, load-sensitive, 23 passed alone) and every
step after `test` 0; `proof:connected` 0 (Chrome and Edge, this Mac); quality gate `--base 7d463e6c0` 0
(18 files, 1,389 lines); `--checks security` 0; `lint-imports` 0; Fallow 0; gitleaks 0.

- S7-T3b: agent=mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/unverified effort=low/unverified wall=1m cost=subscription.
- S7-T5 cash ladder steps, capital-structure reader: agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=60m cost=subscription.
- S7-T6 CP-1 capital structure (O-9, C-R19): agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=27m+unverified cost=subscription.
- S7-T7 CP-1B/CP-2G period columns (G-28): agent=mx-feature fix-rounds=1 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=14m cost=subscription.
- S3-T15 ladder first level (C-S3-1, revised C-D3-3): agent=mx-feature fix-rounds=1 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=9m cost=subscription (the C-D3-3 revision followed a coordinator ruling, not a finding).
- Not verified: render check by the coordinator (S7's and S3's runs only, three themes, 0); the basis-tagged cells left-align until S2's `LeadFrame` `NUMERIC` fix. CI 46819274961 success.

## 2026-12-02 — Design grill: `origin/main` merge (#317) into `design/base` (`f7b2655a9`)

`origin/main` `0d7d1d869` (#317: the screens evaluator survives errors, one traceback per outage, Signal
names, market-outage screens; `react_frontend/coverage.py`, `screens.py`, new `failure_streak.py`,
`signal/live/libraryBridge.tsx`) merged with a merge commit; one conflict, `VERIFICATION.md` (both kept).
Gates on `f7b2655a9`: `npm --prefix web run gates` 0 (11,564 tests); `proof:connected` 0 (Chrome and Edge,
this Mac); affected Python (failure streaks, screens membership, react coverage, coverage_typed, repo
rules) 165 passed; quality gate `--base 5a21755a8` 0; `--checks security` 0; `lint-imports` 0; gitleaks 0.

- Not verified: CI on the merge until written.

## 2026-12-02 — Design grill: S4's bandit B405 fix landed ahead of L-S4b1 (`5ab035dd4`)

`design/base` `261b58e6c` → `5ab035dd4`, cherry-pick of S4 `7fcc1c357`: `rv_book.py` catches `SyntaxError`
(xml's `ParseError` subclasses it) instead of importing `xml`, so #313's bandit ratchet passes without
raising the baseline; tests: a not-well-formed sheet still raises `MarketFileError`, and an AST check that
`rv_book.py` imports nothing from `xml`. Gates: `tests/test_rv_book.py` 67 passed; `quality_gate.py --checks
security` 0; quality gate `--base 261b58e6c` 0; gitleaks 0. Scoped review (`mx-feature`): PASS, no findings.

- S4 B405 fix: agent=S4's controller (implementer per S4's ledger) fix-rounds=0 gates-first-pass=y; review agent=mx-feature PASS.
- Not verified: the helpers `portfolio_export` imports (`xlsx_content`, `csv_text`, `rv_quotes`) were not read for other `SyntaxError` sources; CI result until written.

## 2026-12-02 — Design grill D-4: end-batch docs items needing no further landing (`68e2a7dc3`)

Spec and `02` (identical where quoted; `compare_1_9.py` identical, 468 lines each): §1.5 Recommendation row
names §1.9.5's set (D-1b); C-R17 in §1.7.7; C-R18 and C-D4-3 in §4 Financial foundation; §3.2 item 6 names
CP-2G's FY-only columns (C-D4-1); the §4 Forward credit model header example reads `<base>A | FY25E | …`
(C-D4-2). C-R14 and C-R15 were already recorded (D-2e, D-2f). `01` records D-4 and C-D4-1 to C-D4-4; `03` §11
no longer lists D-1b. `test_repo_rules.py` 32 passed. C-R13's final values wait for L-S2a.

- D-4/D-4b docs: agent=mx-architect fix-rounds=0 gates-first-pass=y model=opus/claude-opus-5-5 (Fable limited until 07:00) effort=xhigh/unverified cost=subscription.
- Not verified: the batched docs review (end); "vs LTM" examples in §1.2, §1.7.1 and §4 are inert for CP-2G under C-D4-1 and left as written; Markdown rendering.

## 2026-12-02 — Design grill D-3: rulings since D-2f recorded (docs only)

`01`, `02`, `03` and the spec record every coordinator ruling made since D-2f and the owner's T8 round-4
ruling: C-R13 to C-R19, C-S7-6 to C-S7-9, C-S3-1, the S1/S3/S4/S5/S6 session rulings, the landing checklist
additions, and the rulings on D-3's own contradiction checks (C-D3-1 to C-D3-8, C-D3b-1 to C-D3b-4: Next
event sortable by the owner's G-19; the ladder's first level one fixed row with basis word tags; an unreadable
desk keeps last good data with §6.2's stale mark; additive §1.9 amendments under the owner's /goal, reported
to the owner). §1.9.8 gains `DataTable`'s optional `rowCount` and `rowIndex(row)` (S5 Q12), identical in `02`
and the spec (`compare_1_9.py`: identical, 468 lines each). `03` §4/§6: L-S4b1 without T8, L-S4b1-T8 held
for the owner, L-S7b lands with S3-T15; §5 adds the later routings; §11 lists the owner's open T8 findings.
`test_repo_rules.py` 32 passed. No session branch edits these four files.

- D-3/D-3b/D-3c docs passes: agent=mx-architect fix-rounds=0 gates-first-pass=y model=opus/claude-opus-5-5 (Fable limited until 07:00, owner routing 2026-12-01) effort=xhigh/unverified cost=subscription.
- Not verified: the batched docs review (`mx-feature`) runs with the end-batch docs pass; Markdown rendering.

## 2026-12-02 — Design grill L-S1c (token pass on unowned files, rail home link, class coverage in CI)

`design/base` `41ed2788a` → `a965e8c0f`. `design/s1-foundation` `87f362da0`, `77f9f9de3`, `ece067ed6`, `b3472cbde`,
`f5c531195` (S1's files tree-equal to `f5c531195`). T9a: `text-action` used as text → pastel blue ink, ≤14 px
grey → `text-small-strong`, white → theme tokens, in the files no session owns (ruled to L-S1c) and the
`clean-sheet-{ops,report,signal}.css` small text; one moved expectation marked `// O-25`
(`ForecastStatement.test.tsx`). T9b: rail logo is the home link "Credit OS home" (Q3); `base/button-group`
draws no shadow or ring (G-18). T9c: class coverage runs on the built stylesheets in `test:scripts`, so CI
fails on a class with no rule (T9a's first commit had used a missing class in 42 places, which vitest and CI
passed). Gates on `a965e8c0f`: `npm --prefix web run gates` 0 (754 files, 11,549 tests); `proof:connected`
0 (Chrome and Edge, this Mac); quality gate `--base 41ed2788a` 0 (no Python); Fallow 0; gitleaks 0. S1's
render check: 5 failures per theme, all S2's Overview summary rows (fixed on S2's branch, lands with L-S2a/b).

- S1-T9a token pass: agent=mx-scaffold fix-rounds=1 gates-first-pass=n model=sonnet/unverified effort=low/unverified wall=39m cost=subscription.
- S1-T9b rail home link, button group: agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/unverified effort=medium/unverified wall=16m cost=subscription.
- S1-T9c class coverage in CI: agent=mx-feature+mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/unverified effort=medium+low/unverified wall=9m cost=subscription.
- Not verified: the security job (red on `design/base` since the #313 merge for `rv_book.py` B405; S4 fixes it in L-S4b1); render check by the coordinator; Impeccable (end of run).

## 2026-12-02 — Design grill: `origin/main` merge (#313, #316) into `design/base`

`design/base` `a212449db` → `1b9f85120` (+ fix `ac0bdbd4d`), merging `origin/main` `f3512ed08` (#313 security-gates job: bandit,
pip-audit, npm audit; #316 redo Low/Info batch: Coverage, Trend and Signal UI). Conflicts: `VERIFICATION.md`
(both sides' new entries kept; main's 2026-12-01 Redo entries kept; the 2026-11-26 and 2026-11-27 entries
trimmed to stay under the cap) and `web/src/styles/clean-sheet.css` (S1's `--cs-shadow-card: var(--shadow-card)`
kept; main's new `--cs-edge-shade` added, used by `clean-sheet-coverage.css`). Gates on `1b9f85120`:
`npm --prefix web run gates` 1 then 0: the theme key failed twice (#316's `--cs-edge-shade` depends on a token Dark and Dim set, so S1's export paper must re-declare it; fix `ac0bdbd4d`, mx-scaffold); on the rerun 11,545 of 11,546 passed, the one failure `ReportLibrary.design.test.tsx` (load-sensitive: 23 passed alone), and the steps after `test` (audit, unused, duplication, build, scripts, file gates) 0; `proof:connected` 0 (Chrome and Edge, this Mac); `tsc` 0; quality
gate `--base a212449db` 0 (10 Python files, 1,561 lines in scope); targeted Python (coverage_typed, final
audit tools, quality gate, r17d, screens membership, repo rules, react coverage) 268 passed; `lint-imports` 0;
Fallow 0; gitleaks 0.

- Merge fix (export paper token): agent=mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/unverified effort=low/unverified wall=1m cost=subscription.
- Not verified: the CI run until written; #313's new security job on `design/base` (first run).

## 2026-12-02 — Design grill: S5 T10 (S1's contrast and target findings in the Library)

`design/base` `c2902edcd` → `ad8eb3529`. S5 `2c8080a45`, `6add0b6b9` (tip `256f5ee5`; the seven files tree-equal):
Colour key summary at ≥32px, `text-action` used as text → pastel blue ink in `figureTrace.tsx` and
`CreditView.tsx`, small grey text → `text-small-strong` in `IssuerRow.tsx`; tests added with the fix.
Gates: `npm --prefix web run gates` 0 (750 files, 11,523 tests); `proof:connected` 0 (Chrome and Edge, this Mac); quality
gate `--base c2902edcd` 0 (no Python); Fallow 0; gitleaks 0. S5's render check `/library` 1440/1280/1024
`--stress` in Light, Dark, Dim: 0.

- S5-T10 S1 findings: agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet/Sonnet 5.5 effort=medium/unverified wall=14m cost=subscription.
- Not verified: the render check by the coordinator (S5's run only); browser acceptance and Impeccable (end of run).

## 2026-12-02 — Design grill: CI landing fix and `origin/main` merge into `design/base`

`design/base` `44a759439` → `62cfc5b1c` → `97233a4e4`. CI run 46794078218 (L-S1a, L-S3a and earlier
landings) failed two jobs, both stale expectations: `proof/test_launcher.py` asserted the capex FY2024 gap
that L-S7a's G-29 proof change supplies (3 failures, 41 fixture errors), and `proof:connected` rejected
L-S1a's before-paint script `/assets/theme-init.js` on connected pages. `62cfc5b1c`: capex FY2024 = 90
(`proof/handoffs/CP-1.md:203`), the gap check moves to EBITDA margin FY2024 (`:202`); the bundle check
allows exactly `/assets/theme-init.js` and requires it to load. Local: `proof/test_launcher.py` 27 passed;
`proof:connected` 0 in Chrome 158 and Edge 158. Landings now run `proof/test_launcher.py` when
`proof/handoffs/` changes and `proof:connected` when page files change. Merge `97233a4e4` brings `origin/main`
`2ff8a3599` (#310 SHA-pinned actions, #314 six CI shards, #315 dead Coverage data exports); one conflict,
`VERIFICATION.md` (both sides' entries kept). Gates on `97233a4e4`: `npm --prefix web run gates` 0 (750 files, 11,522 tests);
`tsc` 0; repo rules, CI shards, `test_react_coverage`, `test_coverage_typed` 104 passed; quality gate
`--base 44a759439` 0; Fallow 0; gitleaks 0.

- Landing fix (CI expectations): agent=mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/unverified effort=low/unverified wall=2m cost=subscription.
- Not verified: the CI runs on `97233a4e4` until written; Windows.

## 2026-12-02 — Design grill L-S1b (quick wins, DESIGN.md, search, FCF / debt, S1 Lows)

`design/base` `d129be982` → `d72edecf9`. `design/s1-foundation` S1's own 22 commits `5bcc6402a`..`0a8868198`
in branch order (S1's report listed `1e2bcffd4`; the commit is `1e2bcffd1`), leaving out report commits,
`7da671eba` (screenshots) and the L-S1a commits already landed. S1's files tree-equal to `0a8868198`
(the one difference, `ConnectedApp.signal.test.tsx`, is main #312's line, which S1's branch predates).
Answer keys: `designDoc.contract.test.ts` unedited since `1e2bcffd1`; `s1-acceptance.cjs` item 4 amended
by `5bcc6402a` (ruling Q3). S1's removal of dead `.cs-report-nav` rules in `clean-sheet-report.css`
(S3's classes) accepted as a token-cascade change. Gates on `d72edecf9`: `npm --prefix web run gates`
0 (752 files, 11,538 tests); quality gate `--base d129be982` 0 (no Python in scope); Fallow 0; gitleaks 0;
`test_repo_rules.py` 0; `lint-imports` 0.

- S1-AK answer keys: agent=mx-feature fix-rounds=0 gates-first-pass=n/a model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=23m cost=subscription.
- S1-T2a pill, State filter, Periods card, Used by, downside label: agent=mx-scaffold+mx-feature fix-rounds=2 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=low+medium/unverified wall=56m cost=subscription.
- S1-T2b rail logo: agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=18m cost=subscription.
- S1-T3 DESIGN.md: agent=mx-architect fix-rounds=0 gates-first-pass=y model=fable/claude-fable-5-2 effort=high/unverified wall=5m cost=subscription.
- S1-T4 search: agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=35m cost=subscription.
- S1-T5 FCF / debt: agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=23m cost=subscription.
- S1-T7a Lows: agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=8m cost=subscription.
- S1-T7b Lows: agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=11m cost=subscription.
- S1-T8a coordinator rulings: agent=mx-feature+mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium+low/unverified wall=17m cost=subscription.
- S1-T8b coordinator rulings: agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/unverified effort=medium/unverified wall=1m cost=subscription.
- Not verified: render check and browser acceptance by the coordinator (S1's runs only: answer-key probe item 3 and the render check fail on pre-existing targets assigned to S2, S3, S5); Impeccable (end of run); CI result when written.

## 2026-12-02 — Design grill: S5 T8/T9 (rating rank, Secured lev) and S6 T1b (expanded panel order)

`design/base` `eb83832cc` → `fb3d25f17`. S5 `0078568f6`, `0b7ed0838`, `5382f0d75`, `3f40f1e7e` (tip `c170c15ab`;
`libraryTable/` tree-equal to `3f40f1e7e`); the key commit `5382f0d75` adds the Secured lev column to the
L-S5a keys (O-18 revised; additions only, each marked). S6 `d02bc046c` (key item 8 corrected under
S6-Q2, by S6's controller) and `57743a991` (tip `fb3d25f17`; `coverageBento/` tree-equal). Gates:
`npm --prefix web run gates` 0 (751 files, 11,531 tests); quality gate `--base eb83832cc` 0; Fallow 0;
gitleaks 0.

- S5-T8 rating rank: agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/Sonnet 5.5 effort=medium/unverified wall=3m cost=subscription.
- S5-T9 Secured lev: agent=mx-feature fix-rounds=0 gates-first-pass=n model=sonnet/Sonnet 5.5 effort=medium/unverified wall=1m cost=subscription.
- S6-T1b expanded panel order: agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=4m cost=subscription.
- Not verified: nothing is wired into a page yet (S5, S6 Phase B); browser behaviour.

## 2026-12-02 — Design grill L-S1a (tokens, three themes, theme switch) and L-S3a (G-16 gap reader)

`design/base` `76d993951` → `5dad316f3`. L-S1a: `design/s1-foundation` `e982bacd4`..`1082f73ec` (8) and
the preview fix `ccc803366`, `b518049a5` (tip `c27957d67`); S1's files tree-equal to `b518049a5`;
answer keys (`theme.contract.test.ts`, `s1-acceptance.cjs`) unedited since `e982bacd4` (S1's later key
edit `5bcc6402a` is L-S1b's). L-S3a: `design/s3-module-layouts` `fd1d8d071`..`668a1131c` (8) and
`6757c70eb` (M1, owner ruling (a)), tip `005cec5de`; files tree-equal to `668a1131c` and `6757c70eb`;
`CP-5.md` equals `cp5_g16_register.md`; the answer key changed once after its commit, a locator only.
Landing fix `5dad316f3`: the gate's kit check emulates `prefers-color-scheme: light` (CDP
`Emulation.setEmulatedMedia`), because L-S1a's System theme follows the OS and this Mac is Dark: before
it, `test:file:gates` failed two kit focus-colour checks here (CI on Linux was unaffected).
Gates on `5dad316f3`: `npm --prefix web run gates` 0 (750 files, 11,522 tests); quality gate
`--base 76d993951` 0; Fallow 0; gitleaks 0; `test_repo_rules.py` 0; proof-handoff Python tests 1,726
passed, 1 skipped (needs a retained run folder). S1 ran the render check in three themes: 14 failures
per theme, identical to base (S2's, S3's and S5's targets, assigned). CI run 46794078218 dispatched.

- S1-T1a themes: agent=mx-feature fix-rounds=2 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=49m cost=subscription.
- S1-T1b switch and Button: agent=mx-feature fix-rounds=2 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=64m cost=subscription.
- S1-T1d accent text: agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/unverified effort=medium/unverified wall=6m cost=subscription.
- S1-T6 preview tool: agent=mx-scaffold fix-rounds=1 gates-first-pass=n model=sonnet/unverified effort=low/unverified wall=1m cost=subscription.
- S3-T0 answer key: agent=mx-feature fix-rounds=0 gates-first-pass=n/a model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=6m cost=subscription.
- S3-T0b key locator: agent=mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=low/unverified wall=1m cost=subscription.
- S3-T1 gap reader: agent=mx-feature fix-rounds=3+owner gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=44m cost=subscription (M1 went to the owner after round 3; ruled (a)).
- Landing fix (gate colour scheme): agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/unverified effort=medium/unverified cost=subscription.
- Not verified: the render check in Dark and Dim by the coordinator (S1's run only); browser acceptance and Impeccable (end of run); CI result when written.

## 2026-12-02 — Design grill L-S7a: G-29 cash bridge contract and flag, G-28 period kinds (not drawn)

`design/base` `987f8f3b5` → `b316e8af8`. Cherry-picked `design/s7-module-data` `a4b185951`..`bdb6c068d`
(13, tip `11813f783`); one conflict in `owners/cpos.py`'s imports, resolved keeping both sides. Files
owned by S7 tree-equal to `bdb6c068d`; the three shared files (`cpos.py`, `cpos_launch.py`,
`run_start/submissions.py`) carry the same change. Landing fix `3bcf3c8d8`: `tests/test_coverage_typed.py`
(R15) followed S7's CP-1 proof (line pin 202→209; its gap case now supplies its own gap row, since
S7 filled capex). S1's `ccc803366` was not landed (its proof path resolves to `docs/proof`).
Gates: `npm --prefix web run gates` 0 (746 files, 11,388 tests; a first run during the Python suite
failed one load-sensitive Settings test that passes alone); quality gate `--base 987f8f3b5` 0;
`lint-imports` 5 kept; Fallow 0; gitleaks 0; the 95 Python files S7's files touch: 7,181 passed, 4
failed, then all four files 210 passed after the fix (three were load-sensitive); answer keys edited
after their commits only for typing and lint (no value). Docs in the same push: rulings D-2 to D-2d
(`a2c70c106`..`b316e8af8`), `AGENTS.md` O-21 (`248a3dc7c`, owner), `.gitignore` (`8af648c4d`). CI run
46789192275 dispatched.

- S7-T0 answer keys: agent=mx-feature fix-rounds=0 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=15m cost=subscription.
- S7-T1 CP-1 contract and bridge flag: agent=mx-feature fix-rounds=2 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/medium wall=62m cost=subscription.
- S7-T2 `periodKinds`: agent=mx-feature fix-rounds=0 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=6m cost=subscription.
- S7-T3 methodology record: agent=mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=low/unverified wall=1m cost=subscription.
- S7-T4 proof handoff rows: agent=mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=low/unverified wall=16m cost=subscription.
- Landing fixes (coverage test, `.gitignore`): agent=mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/unverified effort=low/unverified cost=subscription.
- Rulings D-2..D-2d (docs): agent=mx-architect fix-rounds=0 gates-first-pass=y model=fable/Fable 5.2 effort=high/unverified cost=subscription.
- Not verified: no live model has read the new CP-1 instructions (no provider call); the reconciliation flag on a real launch; render with `--theme` (L-S1a not landed); browser and Impeccable (end of run).

## 2026-12-02 — Design grill L-S4a, L-S6a and S5's follow-ups (back end and models, not wired)

`design/base` `2ca7eaa0b` → `8b239714e`. Cherry-picked: S5 `3c38ffd0c`, `8c8782921` (as `4f82f0f78`,
`b3eea8939`); S4 `d458dfb1`..`f37488dc` (26, tip `1b59758b9`; `.importlinter` conflicts resolved
keeping both sides' modules); S6 `ee9b4ec48`..`d32244e8b` (12, tip `487f7ae55`). Each session's
files are tree-equal to its ready SHA. Landing fix `07f5ecafc`: ruff I001 import order in
`tests/test_openfigi_answer_key.py`, no assertion changed. Docs `33b7df748`, `8b239714e`: the
2026-12-02 rulings in `01`, `02`, `03` and the spec (§1.9.7 `BentoGrid`, §1.9.5 as S2 built it).
Gates: `npm --prefix web run gates` 0 (745 files, 11,372 tests); Fallow 3.51.0 dead-code 0; quality
gate `--base 2ca7eaa0b` 0 after `07f5ecafc` (first run: that one finding), `--checks code` and
`--checks imports` 0; `lint-imports` 5 kept, 0 broken; S4 tests and `test_repo_rules.py` 260 passed;
gitleaks over `2ca7eaa0b..HEAD` 0; answer keys edited after their commits only for format, import
order or S6's authorised import-path rename. CI on `design/base` (run 46783891170): all four checks green.

- S4-T0 answer keys: agent=mx-feature fix-rounds=0 gates-first-pass=n/a model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=6m cost=subscription.
- S4-T1 RV book reader: agent=mx-feature fix-rounds=2 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=17m cost=subscription.
- S4-T2 BICS sectors: agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=2m cost=subscription.
- S4-T3 matching: agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=3m cost=subscription.
- S4-T4 OpenFIGI check: agent=mx-feature fix-rounds=2 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=14m cost=subscription.
- S6-T0 answer keys: agent=mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=low/unverified wall=13m cost=subscription.
- S6-T1 layout model: agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=10m cost=subscription.
- S6-T2 RV-book panels: agent=mx-feature fix-rounds=1 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=24m cost=subscription.
- S6-T3 parallel coordinates: agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=13m cost=subscription.
- S6-T4: agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/claude-sonnet-5-5 effort=medium/unverified wall=12m cost=subscription.
- Landing fix (S4 answer-key import order): agent=mx-scaffold fix-rounds=0 gates-first-pass=y model=sonnet/unverified effort=low/unverified cost=subscription.
- D-1 and D-1b rulings sync (docs): agent=mx-architect fix-rounds=0 gates-first-pass=y model=fable/unverified effort=high/unverified cost=subscription.
- Not verified: browser behaviour (nothing wired; S4 and S6 Phase B); any live OpenFIGI call; the real RV book; confidence-review, rewrite-tournament, sweep and Impeccable (run on `design/base` at the end); the CI result when this was written.

## 2026-12-02 — Design grill L-S5a: Library table model and row windowing (not wired)

`design/base` `9e1f0d004` → `2e178576a`, cherry-picked from `design/s5-library` `60342c58e`..`84e667450`
(new folder `web/src/pages/connected/libraryTable/` only; tree equal to the session branch).
Gates on `2e178576a`: `npm --prefix web run gates` 0; Fallow 3.51.0 dead-code 0; quality gate
`--base 9e1f0d004` 0; `tests/test_repo_rules.py` 0; gitleaks over the landing 0; answer keys
(`fixture300.ts`, `model.key.test.ts`, `useRowWindow.key.test.tsx`, `parts.key.test.tsx`)
unedited since their commits. CI dispatched on `design/base`. Landed ahead of L-S1a (owner).

- S5-T0 answer keys and fixture: agent=mx-feature fix-rounds=1 gates-first-pass=n/a model=sonnet/Sonnet 5.5 effort=medium/unverified wall=2m cost=subscription.
- S5-T1 table model: agent=mx-feature fix-rounds=0 gates-first-pass=y model=sonnet/Sonnet 5.5 effort=medium/unverified wall=3m cost=subscription.
- S5-T2 `useRowWindow`: agent=mx-feature fix-rounds=1 gates-first-pass=n model=sonnet/unverified effort=medium/unverified wall=8m cost=subscription.
- S5-T3 columns and parts: agent=mx-feature fix-rounds=0 gates-first-pass=n model=sonnet/Sonnet 5.5 effort=medium/unverified wall=11m cost=subscription.
- Not verified: browser behaviour (36 px rows, real scrolling; S5 Phase B); confidence-review, rewrite-tournament, sweep and Impeccable (run on `design/base` at the end); one Low open (run ids with spaces), fixed in `3c38ffd0c`, not yet landed.

## 2026-12-01 — Design grill S0 ledger (docs on `design/base`, before S1–S7)

Docs only on `design/base` (`fa18b0081`, `e025093e0`, this commit); landing log
`docs/superpowers/design-grill/landings.md`. Requested `mx-architect` Fable 5.2 high, observed
unverified; cost: subscription. Gate: `tests/test_repo_rules.py` exit 0 each round.

- S0-T1 documents copied, plan records, `VERIFICATION.md` trim: agent=mx-architect fix-rounds=0 gates-first-pass=y (a first `mx-scaffold` attempt was stopped when the owner routed docs to Fable).
- S0-T2 spec revision 2: agent=mx-architect fix-rounds=0 gates-first-pass=y.
- S0-T3a spec contracts §1.9.8–§1.9.9 and rulings: agent=mx-architect fix-rounds=1 gates-first-pass=y.
- S0-T3b plan and briefs after `/advisor` (`mx-advisor` Opus 5.5 high: 4 High, 7 Medium, 5 Low, all ruled): agent=mx-architect fix-rounds=1 gates-first-pass=y.
- S0-T4 batched `mx-feature` docs review (0 High, 3 Medium, 9 Low) fixed: agent=mx-architect fix-rounds=1 gates-first-pass=y.
- `AGENTS.md` delivery exception: Coverage's market-file clause replaced by the RV book, BICS mapping and OpenFIGI wording the owner approved (2026-12-01), other permissions kept; applied by the lead coordinator.
- Not verified: Markdown rendering; spec contracts against code; cloud `/goal`; 21st.dev from the cloud (refused by the container's network policy, S1).
## 2026-12-02 — PR manager follow-ups: no `--auto` merges; #327 closed (`claude/pr-manager-no-auto`)

- Scope: one bullet each in `.agents/skills/pr-manager/SKILL.md` and the PR-manager ruling (merge only after every check passes; never `gh pr merge --auto`, which merged #330 at once because the repo has `allow_auto_merge: false` and no required checks), one phrase in `test_pr_manager_role_is_wired`. #327 closed as a duplicate of merged #326. #330's CI finished after its merge: all checks passed except the connected-application build, still running when last read.
- Ledger: `agent=mx-scaffold fix-rounds=0 gates-first-pass=y`. Review: one `mx-feature` PASS (`0H/0M/3L`, parked); coordinator D12 took the docs/config review path. Gates: `tests/test_repo_rules.py` 33 passed; quality gate 0 findings.
- Not verified: `--auto` behaviour re-run (inferred from settings and the #330 incident).

## 2026-12-02 — PR manager role, cross-client (`claude/pr-manager-agent-1d0531`)

- Scope: ruling `docs/rulings/2026-12-02-pr-manager.md` (owner D5–D8, D10; coordinator D9), skill `.agents/skills/pr-manager/SKILL.md`, command `.claude/commands/pr-manager.md`, 5-line `AGENTS.md` section (199/200 lines), `test_pr_manager_role_is_wired`. No runtime code.
- Plan: `mx-architect` ruling and plan; `mx-advisor` 3H/5M/5L, all ruled; scoped re-check 2M fixed. Clean-env pre-flight: `env -i PATH HOME TMPDIR` repo-rules 32 passed, `tsc --version` 0.
- Ledger: Task 1 `agent=mx-scaffold fix-rounds=0 gates-first-pass=n/a` (test red by design until Task 3; ruff 0); Task 2 `agent=mx-feature fix-rounds=3 gates-first-pass=n` (`mx-precise` 1M one-coordinator line → probe 0); Task 3 `agent=mx-scaffold fix-rounds=0 gates-first-pass=y`; Task 4 `agent=mx-scaffold fix-rounds=0 gates-first-pass=y` (`mx-feature` PASS, 2L parked).
- Gates: `tests/test_repo_rules.py` 33 passed; advisor drift check 0; `quality_gate.py --base origin/main` 0 findings.
- Finish: `confidence-review` 1 fixed (Task 1 flag); `rewrite-tournament` nothing to compare; `/sweep refactoring discover changed-update` no defects (S1–S3 structural). Pre-merge `mx-architect` (Fable 5.2) `adversarial-reviewer` FAIL (`2M/7L`: merge not bound to SHAs; clean env not covering gates) → Fix Round 2 (Task 2 `fix-rounds=2`) → scoped re-review PASS (`0H/0M/3L`) → Lows batched. `/code-review` (high) 3 important/5 nits (hooks load outside `env -i`; one-coordinator line lost; rule-file docs routed to `mx-adversary`) → Fix Round 3 via `mx-autonomous` plan + fresh `mx-feature` (skill 120→114 lines, points to ruling sections; test guards safety phrases); owner D11 kept PR-manager-only merges. `/security-review`, `mx-adversary` not required (no sensitive code).
- Not verified: Codex and Antigravity loading the skill by name; browser proof under `env -i`; `range-diff --remerge-diff` on a real conflict resolution; file-held logins under `HOME` stay reachable to proofs.

## 2026-12-02 — Free market sources: S0/F0, S2a, S3 (#319, #320, #322) and the BoE User-Agent fix (#328)

- Scope: spec revision 3 (`docs/superpowers/specs/2026-12-02-free-market-sources.md`), owner-approved 2026-12-02 ("approved"); rulings `docs/rulings/2026-12-02-free-market-sources.md` and `2026-12-02-ice-bofa-series-kept.md` (D-02, owner: "Approved - except do not remove ICE BofA"). F0 fixtures: NY Fed, ECB, BoE and GLEIF answers captured 2026-12-02, with hand-written contracts. Offline; no provider run; USD 0.
- S0/F0 (#319, docs/data): `mx-architect` on Opus xhigh (Fable limited) drafted; `mx-feature` docs review 1M (R-1 missing, fixed). CI fix `da55f1f83` (ruff I001 from the merged S3 branch).
- S2a-1 (#320, cloud session): agent=mx-feature fix-rounds=2 gates-first-pass=n.
- S3-1 (#322, then #329 merged `620e093b7`): agent=mx-feature fix-rounds=6 gates-first-pass=n (rounds 4–6 owner-approved beyond the 3-round limit, a process breach for the owner's record; round 3 via `mx-autonomous`, C1 root fix one carry per draft; reviews in #329). S3-2: agent=mx-feature fix-rounds=1 gates-first-pass=n. CI fix `520995e69` (knip unused export).
- BoE fix (#328): live `BOE:IUDSOIA` got HTTP 403 with `Python-urllib`; BoE now gets Signal's feed User-Agent, other hosts unchanged. TDD (2 tests fail on main for the cause); live after the fix BoE/FRED/ECB 200; `mx-precise` PASS (1L). agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Post-merge checks on main `c6f2566e9` (the checklists were not verified before merge): #319 fixture hashes, repo rules, links and attribution constants pass; #320 four Signal test files 281 passed, quality gate 0 findings, lint-imports 5 kept, notices equal the ruling's text, CLI round trip on a temp root, live ECB GETs return CSV; #322 three pytest files 180 passed, Evidence vitest 36 passed, the review sheet's SEC list excludes written records (`tests/test_run_start_public_origins.py:651`); `proof:connected` 2/2 (Chrome, Edge), browser-marked tests 17/17.
- Not verified: browser and Impeccable on the Evidence written-origin lines and the backdrop table at 1440 px (S2b acceptance); `tests/signal_reader_check.py` on ECB/BoE/ICE snapshots; the cloud sessions' pre-merge steps beyond their PR bodies; BoE's own confirmation of the 403 cause; weekly full suite.

## 2026-12-02 — Codex agent labels and drift check (#323, `chore/codex-agent-labels`, merged `b932e3d4f`)

- Scope: docs/config only (six `.codex/agents/mx-*.toml` descriptions, `CLAUDE.md`). Quality gate 0; `tests/test_repo_rules.py` 32 passed; new Codex drift check 0 on the PR head; CI green. One `mx-feature` review PASS. Ledger: `agent=mx-scaffold fix-rounds=0 gates-first-pass=y`. Not verified: no Codex session used these agent files; `~/.agents/RULES.md` is machine-local.

## 2026-12-02 — Decision Maker mod; `mx-*` agents get its tool (`claude/decision-maker-mod-849be3`)

- Scope: the repo change is the eight `.claude/agents/mx-*.md` tool lists (`mcp__decision-maker__LogDecision`), copied from `~/.claude/agents` (drift check exit 0). The mod itself lives outside the repo (`~/.claude/mods/decision-maker`, commit `666185c`).
- Mod gates: `claude plugin validate` 0, `tsc` 0, `claude plugin test` 70 pass / 0 fail; a fresh `claude -p` session listed `mcp__decision-maker__LogDecision`.
- Reviews & Ledger: `mx-precise` PASS (`2L`), `mx-adversary` FAIL (`3M`) → Fix Round 1 → Re-Review PASS; fresh `mx-architect` `adversarial-reviewer` FAIL (`2M`) → Fix Round 2 → Re-Review PASS. Ledger: `agent=mx-feature fix-rounds=2 gates-first-pass=y`.
- Not verified: cards, band and clicks in the desktop app; live auto-answer detection; same-millisecond ID race across sessions; subagent receipt of the prompt section; `confidence-review`, `rewrite-tournament` and the `/sweep` discover step did not run on the mod.

## 2026-12-02 — Refactoring sweep, changed-update since `7ec20130b` (`claude/sweep-prepare-30b072`)

Offline from main `0a5bc8ffc`; no provider ran; USD 0. Owner: "Run discover", then "Launch them" (R-02–R-08). Register: `docs/sweeps/refactoring/runs/2026-12-02/register.md`.

- T1 R-02 gate keeps a ruff finding whose range covers a changed line (I001 missed on #318): agent=mx-feature fix-rounds=0 gates-first-pass=y.
- T2 R-03/R-05/R-08 six gate findings, shared `_strip_comments`, dead `_first_failure`: agent=mx-scaffold fix-rounds=0 gates-first-pass=y.
- T3 R-04 one `_live_binding` for both CP-OS entries (spend-cap binding): agent=mx-feature fix-rounds=0 gates-first-pass=y.
- T4 R-06/R-07 shared chart-gap tile and paragraph list in report leads: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- T5 R-09 four import blocks the old gate could not see: agent=mx-scaffold fix-rounds=0 gates-first-pass=y. T6 review Lows (accept-path and gap-branch tests): agent=mx-feature fix-rounds=0 gates-first-pass=y. T7 /code-review fixes (R-10 meter `TypeError` now a refusal; gate exits 2 without `end_location`): agent=mx-feature fix-rounds=0 gates-first-pass=y. T8 second-review nits (non-str tool type; ruff row without `location`): agent=mx-scaffold fix-rounds=0 gates-first-pass=y.

Fidelity (R-06/R-07, presentation scope: CP-1A, CP-2D, CP-2G, CP-3C, CP-4 leads): 85 test renders byte-identical base vs candidate, every gap branch included; proof:connected Chrome and Edge at `d1508a92c`; Impeccable on the five module pages of one synthetic run, base and candidate builds: identical findings (7, all pre-existing). Gates: quality gate code/imports/security and the whole-range gate exit 0; 2,076 targeted pytest; Vitest 11,291 in 8 shards; lint, format, types, unused, Fallow 3.51.0, duplication, build, scripts, file gates, gitleaks exit 0. Pre-merge `mx-architect` (Fable 5.2, fallback review: skill not loadable) PASS.

Post-merge (#321, `eaf2c7734`): `mx-adversary` security and correctness review PASS, no High or Medium; no refusal or cap path loosened (63,908-body refusal differential, `_live_binding` AST-identical); two Lows parked for the end batch: a tool `type` that is not a string now gets a 403 where it crashed, which the PR body called unchanged, and the `!=` to `>` mutant at `cpos.py:1293` survives (no test of an executor cap below the run cap), contrary to the PR body's "every mutant killed". Checklist tests 211 passed on main `c6f2566e9`.

Not verified: weekly full pytest; Vitest coverage threshold (shards ran without coverage); a live provider run; ruff ranges for codes other than I001 under the real tool; GitNexus re-index (fails on invalid UTF-8). Owner items: R-01 (merge before CI), `run_comparison` live accept path untested at base.

## 2026-12-02 — Screens survive a Signal-store outage and a corrupt market store (`claude/owner-items-ef`)

Offline from main `0d7d1d869`; no provider ran; USD 0. The PR manager's ruling, following the owner's precedent for #317 ("Fix after #316", "Same"); the owner may override: a Signal-store outage and a corrupt market-store row must not halt the screens evaluator; each fix starts with a test that fails for the reported cause. Coordinator rulings OI-17–OI-22 and the /advisor rulings in the plan: a Signal outage also skips market screens (their issuer identities need Signal's links); any malformed part of a stored market read makes the whole read an outage, never a partial read (a dropped row could change a composite rating and invent a notification); a corrupt Signal alias list is a StoreError.

- T-E Signal-store outage: probe and inputs fail open with a stated fingerprint value; Signal-dependent screens skipped with a stated WARNING reason; corrupt alias list raises StoreError: agent=mx-feature fix-rounds=0 gates-first-pass=n (quality gate flagged format and imports first).
- T-F corrupt market store (`MarketStoreCorrupt`): a bad read time, rows, entry or options row is an outage, caught where the store errors are: agent=mx-feature fix-rounds=0 gates-first-pass=n (quality gate flagged TRY004 first).
- Review Lows (Library read outside the Signal guard, newsError copy test, E-K5 recovery assertions, tournament rewrite of probe, inputs docstring): agent=mx-scaffold fix-rounds=0 gates-first-pass=y.

Gates at `4ad9de134`: 291 targeted pytest passed, quality gate exit 0; 29 of the 30 new tests fail on main for their cause (the 30th fails on the branch before its fix). Task reviews (mx-precise) PASS; branch confidence review, rewrite tournament and sweep discover: no High/Medium (sweep rows SW-1, SW-2 to the next phase sweep). Pre-merge (mx-architect on opus at xhigh, Fable limited) at `4ad9de134`: PASS, 2 Low, 4 Info. Fidelity: Coverage in Playwright Chromium at 1440 and 1280 on a disposable two-issuer root with the stored read time set to "not a time": main answers `/connected/coverage` with 500 and "Coverage could not be loaded"; the candidate answers 200, draws "market data unavailable" and blanks the market columns; handoff figures unchanged. Owner items: the market refresh thread still ends on a corrupt options row and the Admin market page cannot repair it (OI-21); a missing `signal.db` on a hosted root still reads as "no Signal" (OI-22); Index rtg draws "NR" for every issuer while market data is unavailable (also on main); a locked Signal store can stretch one tick to about two minutes; deeply nested stored JSON (RecursionError) is not caught.

Not verified: a live server with a real locked or failing store over time (outages made on disposable stores); the evaluator's own thread (tests call `tick`); stores written by unmerged branches; 1024 wide; browsers other than Chromium.

## 2026-12-02 — #316 owner items: evaluator survives, one traceback per outage, Signal names, market outage (`claude/owner-items-316`)

Offline from main `f3512ed08`; no provider ran; USD 0. Owner (via the PR manager): fix #316's three owner items, then the market-store outage, in one PR; each fix starts with a test that fails for the reported cause. Coordinator rulings OI-1–OI-16 in the plan: the Signal fix makes the page read names the way the store does (no reply change); a failed pass keeps no fingerprint; one failure streak per screen; skip lines once per screen and reason, WARNING only for an unreadable market store.

- T-A evaluator logs and survives any error; one screen's failure no longer stops the others: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- T-B one market and one news store traceback per failure streak, held on the desk: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- T-C Signal page normalises issuer names as the Signal store does: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- T-D screens keep running through a market-store outage; market screens skipped with a stated reason: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Branch fix round (no false recovery for an unevaluated screen; two tournament rewrites): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Skip-memory tests: agent=mx-scaffold fix-rounds=0 gates-first-pass=y.

Gates: at `d6dff9ac7` lint, typecheck, unused, format, duplication, build, proof:connected and the quality gate exit 0; full Vitest 11,284 of 11,285 (one report-page test failed under load and passes alone; no web file of that page changed). At `bd100dea8` pytest 2,466 passed and the quality gate exit 0. Pre-merge (mx-architect on opus at xhigh, Fable limited) at `893be6d7e`: PASS. Fidelity: Signal in Playwright Chromium at 1440, 1280 and 1024 on a disposable store holding "Acme 2" linked and "Acme ２" unlinked: the linked name shows its Library card on five surfaces, the unlinked one none; main shows the defect on all five; no console errors. Log volume: one persistent market-store failure gives 2 tracebacks per outage against 121 an hour on main. Owner items: a Signal-store outage still halts every screen (mirror of T-D); a market store that breaks between the evaluator's read and its build delays one notification up to an hour (also on main).

Not verified: a live server with a real failing store (outages simulated); browsers other than Chromium; thread interleavings beyond the reviewers' probes.
