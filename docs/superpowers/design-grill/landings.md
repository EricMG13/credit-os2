# Landing log: design grill

What has landed on `design/base`, one row per landing (`03-plan.md` §6). Only the lead
coordinator writes this file, at each landing, once the landing is green. A session never edits
it. A session reads it at its start and on every resume:

`git show origin/design/base:docs/superpowers/design-grill/landings.md`

A landing a session waits for has landed when its row is here. The SHA is the tip of
`design/base` after the landing's last cherry-pick.

| Landing | design/base SHA | Date | Notes |
|---|---|---|---|
| S0 | `ad26de050` | 2026-12-01 | design-grill documents committed; the tip after the S0 fixes (`e025093e0`) and the merge of `origin/main` `c21970951` |
| S0b | `fd2184e74` | 2026-12-01 | review fixes; `AGENTS.md` Coverage clause now allows the RV book workbook, BICS mapping and OpenFIGI flags (owner approved) |
| L-R16 | `e4e01d467` | 2026-12-02 | R16 Coverage page (with R15, R17, R17b) via PR 308, merged to `main` as `c3c1c967d` (all four checks green), then `main` merged into `design/base`. Owner (O-4): R16 lands through `main`; R18 is dropped (PR 309 closed), so S5 may re-make what it needs from it in Phase B. The "must not touch until R16" list (`03-plan.md` §5) is lifted: those files pass to their Phase B owners (S4: `react_frontend/market.py`, `coverage_market.py`; S6: Coverage page files). Also routed by the owner: the net leverage chart's dropped labels go to S3 (`visuals/ForecastPath.tsx`, `report/overview/chartText.ts`); Overview's "FCF / debt" fix goes to S1 (`StressRow.tsx`). |
| L-S5a | `2e178576a` | 2026-12-02 | S5 table model, row-windowing hook `useRowWindow` and table parts in `web/src/pages/connected/libraryTable/`, not wired; S5 commits `60342c58e`..`84e667450` (8). Landed ahead of L-S1a on the owner's word. `3c38ffd0c` (run-label id fix) is not in it and lands with S5's next landing. |
| L-S5a follow-ups | `b3eea8939` | 2026-12-02 | S5 `3c38ffd0c` (run-label id from position, not raw run id) and `8c8782921` (test dedupe), as `4f82f0f78`, `b3eea8939`. |
| L-S4a | `1b59758b9` | 2026-12-02 | S4 RV book reader, BICS sectors, RV matching, OpenFIGI check and `market_file` path check (back end, not wired); S4 commits `d458dfb1`..`f37488dc` (26). `.importlinter` conflicts resolved keeping both sides' modules. Answer-key import order fixed at landing (`07f5ecafc`, no assertion changed). S4 Phase B (T5, T6) had already started on the owner's word. |
| L-S6a | `487f7ae55` | 2026-12-02 | S6 Coverage bento layout model, RV-book panels and parallel-coordinates figure in `web/src/pages/connected/coverageBento/`, not wired; S6 commits `ee9b4ec48`..`d32244e8b` (12). |
| D-1 | `8b239714e` | 2026-12-02 | Rulings of 2026-12-02 in `01`, `02`, `03` and the spec: kit grid exported as `BentoGrid` (§1.9.7; `Tile.tsx`'s `Bento` stays until its last importer moves); §1.9.5 `recommendationRole` as S2 built it (O-8 ruled); O-4 ruled; S3 M1 ruled (a), one test-first commit appended to L-S3a; S4 adds the `xlsx_content` caps in `src/deploy_vii/preparation.py` in Phase B with a low-cap test; §5 owners; §7 per-task web tests run `cd web && npx vitest run <files>`. |
| L-S7a | `b316e8af8` | 2026-12-02 | S7 G-29 cash bridge contract (CP-1 `working capital`, pin `Cash conversion contract G29 v1`), the flag-only reconciliation note, `periodKinds`, CP-1 proof rows; S7 commits `a4b185951`..`bdb6c068d` (13, tip `11813f783`). Landing fix `3bcf3c8d8` (R15's `test_coverage_typed.py` follows the new CP-1 proof). S1's `ccc803366` not landed (wrong proof path; returned to S1). |
| D-2 | `b316e8af8` | 2026-12-02 | **Read `01-ruling-design-grill.md` on every resume: its rulings supersede your brief where they differ.** Every open O-item ruled (coordinator, under the owner's /goal; owner on O-21 and the final PR's cap exemption), C-numbers in `01`. `AGENTS.md`: Deliverables holds the Thesis composer and a Credit Snapshot preview (O-21, `248a3dc7c`). L-S4b splits into L-S4b1 (back end) and L-S4b2 (admin page); S5 and S6 wait for L-S4b1. Owners added in `03` §5. |
| main #312 | `979a81f91` | 2026-12-02 | `origin/main` `fabff669a` (PR 312, deferred #298 fixes, `78bca4e80`) merged into `design/base` with a merge commit: Forecast grid default view (`docs/rulings/2026-12-01-forecast-grid-default-view.md`, `visuals/ForecastStatement.tsx`), notation in `Calendar.tsx`, `ForecastBreaks.tsx`, `forecastData.ts`, `IdentityBand.tsx`, `web/scripts/connected-proof.mjs` (S6's in Phase B). Web gates 0 (746 files, 11,396 tests). Docs D-2e and D-2f (`b9dbf2b1f`, `8fcbf9f55`) ride with it. |
| L-S1a | `c27957d67` | 2026-12-02 | S1 tokens, Dark and Dim themes, pastel roles, theme switch and before-paint script, `--theme` probe option; S1 commits `e982bacd4`..`1082f73ec` (8) and the preview-tool fix `ccc803366`, `b518049a5`. S1's answer-key edit `5bcc6402a` waits for L-S1b. |
| L-S3a | `005cec5de` | 2026-12-02 | S3 G-16 one gap reader (`report/gapReader.ts`, §1.9.9) feeding the Clearance card, Trust and What's missing; CP-5 proof Gaps register; S3 commits `fd1d8d071`..`668a1131c` (8) and `6757c70eb` (M1). Landing fix `5dad316f3`: the gates' kit check measures Light whatever the OS appearance. |
