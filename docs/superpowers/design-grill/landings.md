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
