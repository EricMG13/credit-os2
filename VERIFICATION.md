# Verification record

Keep one running record here. A pass applies only to the stated scope. Earlier verification of the
engine is in [EricMG13/final-workflow](https://github.com/EricMG13/final-workflow)'s
`VERIFICATION.md`, which also keeps the retained runs this copy leaves out.

## 2026-12-08 — Lows batch: G3 app shell and cost visibility

Gates (exit 0): `npx vitest run src/pages/connected/` (704 files, 8,276 tests); `tsc --noEmit`, eslint `--max-warnings=0` and prettier `--check` on the changed web files; pytest `test_cap_changed_admin_figure`, `test_cost_visibility_answer_key`, `test_pathway_tiers`; `tools/quality_gate.py --base origin/main` and `--checks security`. Red first: the chunk-failure test failed on main's `ReportLibrary.tsx` (no tab boundary); the Admin figure test failed on the figure-free refusal; the role-pending test failed with the guard removed.

- #594 L4 failed tab chunk contained to the tab with a retry (`retryableLazy.tsx`, `TabLoadBoundary`): agent=mx-feature fix-rounds=0 gates-first-pass=y
- #587 L1 Admin changed-cap refusal states the figure again (`submissions.CapChanged`): agent=mx-feature fix-rounds=0 gates-first-pass=n
- #588 Admin resume approval waits for the role read (`CostRolePending`): agent=mx-feature fix-rounds=0 gates-first-pass=y
- #588 fallback "Spend, loading" gating test committed from the probe: agent=mx-feature fix-rounds=0 gates-first-pass=y
- #606 review Lows (retry scope, boundary key): agent=mx-feature fix-rounds=0 gates-first-pass=n

Not verified: a real failed chunk load in a browser; the role-pending window in the running app (tested through the providers, not `useAdminAccess` timing); Admin refusal over the other submit routes (resume preview keeps its own header check); C-b2 items left to their PR.

## 2026-12-08 — Shaped Credit Narrative, Impeccable & Adversarial Remediation (`restore_credit_narrative`, base `8c1b80bc0` → `2110bd556`)

- **Scope:** Full approved Revision 5 plan (`docs/rulings/2026-12-08-shaped-credit-narrative.md`, `docs/superpowers/specs/2026-12-08-shaped-credit-narrative.md`, `docs/superpowers/plans/2026-12-08-shaped-credit-narrative.md`, ledger run `shaped-credit-narrative-2026-12-08`; owner overrides: Neon `Model="inherit"` for all `mx-*`, concurrency cap 20x, D-01..D-08 defaults, `xloop=no`, `USD 0` paid LLM spend). PR 0 replay superseded by merged `#589`–`#593` on live `origin/main` (`8c1b80bc0`, preserving `#594` lazy `Modules` split, `#596` Teams, `#598` perf budget). Delivered across stacked `<= 800`-line commits: PR 1 (claim-first `narrativeModel.ts`, `ShapedNarrative`, `CommentaryGrid`, Overview D-01/`ModuleViewsRow`/C-09/`StressRow`/`DatesRow`, W-08 `TraceDrawer`/`PublishedTrace`), PR 2a (`BentoGrid` `items-start`, `ConfidenceGauge` D-05, `ModuleFrame`/`ReportContent`/`slotContent`), PR 2b (atomic `Modules.tsx` Tier 1/Tier 2 switch-over, 17 leads + `#594` `cp2gSlots`/`cp3Slots` cleanup, `reportView.ts` D216), PR 2c-1 (`CP-1`..`CP-1D`), PR 2c-2 (`CP-2`/`EdgeMap`, `CP-2A`, `CP-2E`/`CP-0`/`EventAxis`, `CP-3`/`CP-4`/Stage 05 rail), PR 3 (`News` open findings + `#modules/issuer-news` slug in `api.ts`, `Calendar` D-06/pagination/crowding, `EvidenceGaps` W-10, `Changes` N-04, `Forecast`/`CP-2G` C-08 with zero unlabelled delivery arithmetic, `ReportLibrary` Deliverables captions & `Run progress` pill), PR 4a (`Coverage`, `Charts & Compare` W-06, `Library` W-03, `EvidenceHub` W-02), and PR 4b (`Start Run` W-07/D-08/`run_expectations.py`, `Run Activity`/`Run Progress` C-12/`delivered-with-gaps`/`_cpnews_view_hash`, `Signal`, `Settings`, `Help`).
- **Gates, Browser & Reviews:** On `2110bd556`: `quality_gate.py --base origin/main` (`0` findings across 7 files / 1,406 lines), `git merge-tree --write-tree origin/main HEAD` (`0` conflicts), `.agents/agents` mirror (`0`), `gitleaks` (`0`), `test_repo_rules.py` (`33/33`), reconciled Python pytest (`453/453` + pre-rebase `2,785/2,785`), full Web Vitest (`1,031/1,031` files / `13,426` passed pre-rebase + `341` targeted post-rebase), `eslint`, `prettier`, `tsc`, `npm audit` (`0`), `knip` (`0`), `jscpd` (`<= 3%`), `vite build`, `bundle-split.test.mjs` (`4/4`, `ReportLibrary` `244.2 kB`, `Modules` `80.6 kB`), `classes.test.mjs` (`23/23`), `test:scripts` (`124/124`), `test:file:gates` (Chrome `PASS connected HTTP News, Trace and Evidence` + all routes). Real-Chrome `proof.serve` (`http://127.0.0.1:8789`) `check-render.cjs` across 19 routes × `1440/1280/1024 px` × Light/Dark/Dim + 8 interactive walkthrough flows + PNG Impeccable visual audit caught and fixed 4 UI defects (`LibraryTable` `min-h-8`, `HelpPage` Glossary `[C]`/`[M]` + `min-h-8`, `IssuerNameLink` `min-h-8`, `News` open findings), re-verifying `0` failures on `#news`, `/coverage` (Light/Dark/Dim), `/help`, and `0` target failures on `/` (only pre-existing `origin/main` `LibraryTable.tsx:615` scroll-region note). `mx-advisor` plan critique; per-task `mx-precise` PASS (`H=0, M=0`); `confidence-review` + `rewrite-tournament` (`splitClaim` Challenger 2c linear $O(N)$ applied; `writtenLiquidityFromForward` Incumbent holds + `activeModuleEntry` fail-closed fix); whole-branch `mx-architect` `adversarial-reviewer` initial FAIL (`2H, 2M, 5L` — H-1 `Cash+Undrawn` removed, H-2 rebased onto `8c1b80bc0`, M-1 `_cpnews_view_hash` self-trust removed, M-2 `run_expectations.py` pure amendment fixed, L-1..L-4 fixed) → fresh `mx-architect` re-review **PASS (`H=0, M=0, L=0, I=3`)**.
- **Ledger:** pr1-1a-narrative: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr1-1a-overview-fixes: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr1-1a-tracedrawer: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr1-1b-overview: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr2a-bento-frame: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr2b-modules-leads: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr2c1-cp1-foundation: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr2c1-cp1a-to-1d: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr2c2-cp2-2a-2e-0: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr2c2-cp3-4-rail: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr3-news-cal-ev-chg: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr3-forecast-cp2g: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr3-report-library-polish: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr4a-coverage-risk: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr4a-charts-library: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr4b-start-run: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr4b-activity-ops: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; arch-fixes (H-1/M-1/M-2/L-1..L-4): `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`.
- PR manager CI fix (proof follows the 2026-12-08 ruling; LibraryTable collapse 20 s budget): agent=mx-scaffold fix-rounds=1 gates-first-pass=n; pre-merge fix round 1 (M1 `RunC12.test.tsx` Spend test rendered as Admin; M2 `claimSplit.ts` keeps a signed figure after a bold label): agent=mx-feature, pre-merge fix round 1; D476 restored three weakened answer-key checks
- **Not verified:** Weekly CI full repository pytest/Vitest suite on final post-rebase SHA `2110bd556` (targeted 453 Python + 341 Vitest + full `test:scripts`/`test:file:gates` ran on `2110bd556`; full 1,031-file Vitest & 2,785-test pytest ran immediately prior to the final rebase/fix commits); live Chrome DevTools MCP (`DevToolsActivePort` not enabled on user Chrome — interactive browser proof & `check-render.cjs` ran via Playwright real Google Chrome against offline `proof.serve`); live Signal-enabled `/connected/notifications` endpoint and live paid issuer LLM runs (`USD 0`, never authorized); single legacy `6f30d1f8b` (`472670f57`) commit is 834 lines (mostly `drawnFigures` deletions) if opened standalone rather than split.


## 2026-12-08 — Light theme is the default (owner request)

Gates: `web/src/shell/theme.test.tsx` failed first (2 of 8: unknown stored value and nothing stored expected `light`, got `system`), then passed after `readChoice()` fell back to `"light"`; the CleanShell Account-menu test's default radio changed from System to Light. vitest on `src/shell`, `src/clean-sheet`, `src/pages/connected/ConnectedApp*` and `ReportLibrary*` 0; `tsc --noEmit` 0; eslint `--max-warnings=0` and prettier on changed files 0; `tests/test_repo_rules.py` 0. A stored choice (including System) is still honoured.
Fix round 1 (pre-merge M1): `web/public/assets/theme-init.js` still defaulted to `system` at first paint. Its tests in `theme.test.tsx` were changed first (nothing stored with OS dark, `sepia` and blocked storage expect `light`; stored `system` follows the OS) and failed 3 of 9, then passed once the script defaulted and fell back to `light` and accepted a stored `system`; probe `602-first-paint-default.sh` exit 1 then 0. `DESIGN.md` and the `kit-chrome.mjs` comment now say Light default.
- Light default: agent=mx-scaffold fix-rounds=1 gates-first-pass=n
- Not verified: browser rendering of the first-visit theme; full web suite (weekly CI).

## 2026-12-08 — Last items C-b1b (#588): run detail, run page and resume preview hide costs from non-admins (C3a second half, C4c; mx-adversary M2 from #587)
Gates (as the PR reports): AK-C4 failed first on the base; targeted pytest pass; quality gate and `--checks security` 0; lint, typecheck, prettier pass. PR manager (D470): merged #587 + main; RunProgress.tsx conflict with the #594 sweep refactor resolved by mx-feature, role gating re-applied in `RunPipelineTile` and `RunProgressFallback`; tsc, eslint 0; 13 vitest files / 116 tests incl. `costVisibility.answerKey.test.tsx` pass. Ledger line added by the PR manager; the implementing agent was not recorded by its session.
- C3a second half, C4c: agent=unrecorded fix-rounds=0 gates-first-pass=unrecorded
- Not verified: browser AK-C16 and Impeccable; `/activity.js` and listing cost fields (C-b2); full suite (weekly CI).

## 2026-12-08 — Last items C-b1a2 (#587): run costs hidden from non-admins (spec §6; D363, D379; splits D440, D442)
Gates: quality gate 0; security gate 0; AK-C1 failed first on main; AK-C1/2/3/5/6/13/14 service tests and AK-C15 page test passed; mutmut on the gate 10/10 killed; size 761 vs C-b1a1. `proof:connected` Chrome and Edge pass at cad6db952; built-in browser: analyst context, Purpose and Review show no cap, estimate, meter or USD; Admin context keeps `submission_caps_usd`. CI fast-tests shard 2 failed once on `test_coverage_perf_budget` (concurrency p95 ~550 ms on the runner); the test passed locally on this head and on #586's, and the failed job was re-run. Reviews: mx-precise PASS (2 Lows parked); mx-adversary 2 Medium + 1 Low → fix round 1 (idempotent analyst resubmit, figure-free cap refusal) → re-review PASS, 5 probes exit 0; coordinator confidence-review, tournament, sweep: M2 (resume preview) moved to C-b1b, `/activity.js` to C-b2 (D441); pre-merge (mx-architect) PASS, 3 Lows parked; /code-review 4 nits, parked; /security-review no finding at or above the bar.
- C3a (context, summary, Submit), C4a cost half, C5: agent=mx-feature fix-rounds=1 gates-first-pass=unrecorded (the implementer's first-run gate report was not kept).
- Not verified: analyst Submit end to end (needs a verified Copilot seat; AK-C15 vitest covers it); resume preview and run page (C-b1b); `/activity.js` and the listing (C-b2); Entra sign-in mode; Impeccable (end of run); full suite (weekly CI).

## 2026-12-08 — Last items PR D (#596): Teams Adaptive Cards, no cost, DESIGN.md colours (D363, D364)
Gates (as the PR reports): quality gate 0; security gate 0; `tests/test_inbox_teams.py` + `tests/test_repo_rules.py` pass; `node --test tools/teams_brand_images.test.mjs` pass; 620 changed lines. CI 20/20 green at 088c38341. Reviews: mx-precise D1 PASS, D2 PASS (2 Low, 3 Info parked); confidence review no defect; pre-merge mx-architect (PR comment). Ledger line added by the PR manager (D467); the implementing agent was not recorded by its session.
- D1 Teams cards: agent=unrecorded fix-rounds=0 gates-first-pass=n/a
- D2 brand images: agent=unrecorded fix-rounds=0 gates-first-pass=n/a
- Not verified: D3 owner post to a Teams test channel in light and dark (Work PC); `rendered-light-dark-2x.png` still old; full suite (weekly CI).

## 2026-12-08 — Coverage perf budget: freeze the collected-suite heap during the benchmark (D454)
Cause (mx-autonomous): in a sharded CI process a full GC over the collected suite (~785k tracked objects, ~240 ms) landed inside `test_perf_budgets`'s 20-request concurrency window, so conc p95 read ~530 ms against 100 ms on #587/#588 shard 2; no leak, no production cause, no #587 test in that shard. Fix: `gc.collect(); gc.freeze()` around the benchmark (test-only); budgets unchanged. New test forces a full collection in the window over ~1M ballast objects: p95 171.9 ms and failed before the fix, passes after. Gates: perf file 5 passed; local shard-2 prefix with a forced collection 368 passed (p95 ~41 ms); quality gate and `--checks security` 0.
- Perf-budget GC freeze: agent=mx-scaffold fix-rounds=0 gates-first-pass=y.
- Not verified: margin on the 2-core CI runner beyond this PR's own CI; other timing tests (e.g. `test_json_limits_and_isolation`, shard 6) that may share the fragility.

## 2026-12-08 — Unified `both` sweep (`app_performance_optimization_sweep`, section `app`, base `799803503` → `33f7ba94f`, reconciled with `origin/main` `36c44d80d`)

- **Scope:** Connected app refactoring + optimization (`web/`, `react_frontend/`, `apps/issuer-library/`, excl. Signal news per `OD-1`; `USD 0` live spend `OD-3`; zero new deps `OD-5`; zero `*.answerKey.test.*` edits; `docs/sweeps/both/runs/2026-12-07/report.md`). Stage A (`ec336e693`, `5139d3d2c`, sealed `5139d3d2c`): Overview decoupling (`REF-001`), `RunProgress`/`Monitor`/`MonitorRatingTabbedCard` complexity reduction (`CC 82/60/55 -> 9/5/10`, max `18/16/14`; `REF-002..003`), 4 prod clones removed (`jscpd 2.80% -> 2.78%`; `REF-004`), `# type: ignore 1 -> 0` / `PLR0913 6 -> 5` / Fallow warning `1 -> 0` (`REF-005`), and TDD defect fixes in `gapReader.ts` (`REF-006`) and `libraryTable/model.ts` (`REF-007`). Stage B (`059ae801c`, `d399b21af`, `18cd34270`, `5628e8a96`, `6c58e8f45`, Low batch `33f7ba94f`, re-baselined on `5139d3d2c`): `PERF-001` (`ReportLibrary` `1,566.8 -> 236.4 KiB` raw `-84.9%` / `480.1 -> 79.0 KiB` gz9 `-83.6%`; `0` Recharts in `ReportLibrary`, `Forecast` `113.2 KiB`, and `Evidence` `91.1 KiB`), `PERF-002` (`admission_published_hit_120` peak alloc `71,324.9 -> 517.2 KiB` `-99.3%`, latency `-10.5%`, `library_index_120` `-13.1%`, cold-miss single-read fix `5628e8a96` zero regression), `PERF-003` (`sources.scoped` admitted `9.586 -> 0.213 ms` `-97.8%`), `PERF-004` (`coverage_v2_query_miss_120_real` `0.93 -> 0.51 ms` `-45.7%`; `perf-1000` cold miss `44.15 -> 40.04 ms` `-9.3%`, same-cohort page `21.98 ms` `-50.2%`), `PERF-005` (`scale120/report_overview` ready `241.3 -> 144.1 ms` `-40.3%`, `report_forecast` ready `313.5 -> 145.5 ms` `-53.6%`, `AbortController` on discarded `trackAhead`), `PERF-008` (`scale120/library` script `193.1 -> 165.5 ms` `-14.3%`, long task `165 -> 92 ms` `-44.2%`), `PERF-009` (`coverage._order` `1,312 -> 48` `asOf` reads `-96.3%`), `PERF-010` (`live_market.run_stores` ancestor cache, `live_builder_universe_120` `-13.7%`). `PERF-006` reverted (`-7.80 KiB` < `10 KiB` floor); `PERF-007` declined (`D-PERF-007=NO`); `PERF-011` deferred.
- **Gates, Browser & Reviews:** `quality_gate.py --base origin/main` (`0`), `--checks security` (`0`), `mypy react_frontend` (`0`), `gitleaks` (`0`), `.agents/agents` sync (`0`), `test_repo_rules.py` (`33/33`), affected pytest (`1,919` passed in-scope), `eslint`/`prettier`/`tsc`/`knip`/`fallow@3.51.0`/`jscpd` (`2.78%`)/`build`/`bundle-split.test.mjs` (`4/4`)/`test:scripts` (`128/128`)/`test:file:gates` (`97/97`), affected Vitest (`477/477`, `5,464` passed + `4/4` cold-cache `32/32`). `proof:connected` `2/2` PASS (Chrome `158.0.8127.108`, Edge `158.0.4370.61`); live `browser` subagent (`Model: "flash"`, host-verified `http://127.0.0.1:18421`, `1440×900`) `5/5` journeys + Impeccable PASS (`0` console/page errors). Pre-dispatch `mx-advisor`, per-task `mx-precise`/`mx-adversary`/`mx-invariants`, `confidence-review` (`0`), `rewrite-tournament` (Incumbent holds), whole-branch `mx-architect` `adversarial-reviewer` **PASS (`CLEAN`, `0H/0M/5L/3I`)**, Low batch (`33f7ba94f`) applied.
- **Ledger:** A1: `agent=mx-feature model=pro fix-rounds=0 gates-first-pass=y`; A2: `agent=mx-feature model=pro fix-rounds=0 gates-first-pass=y`; A3: `agent=mx-feature model=pro fix-rounds=0 gates-first-pass=y`; B1 (incl. Recharts/Evidence & Low batch): `agent=mx-feature model=pro fix-rounds=3 gates-first-pass=n`; B2: `agent=mx-feature model=pro fix-rounds=1 gates-first-pass=y`; B3: `agent=mx-feature model=pro fix-rounds=1 gates-first-pass=y`.
- **Not verified:** Weekly CI full suite + 80% global coverage; Windows I/O & no-GIL Python; OS-limit thread exhaustion (`<= 8` threads macOS cap); `mx-adversary` at `xhigh` (ran at coordinator `high`); live paid runs (`USD 0`).

## 2026-12-08 — ALSN live remediation stack #589–#593 (PR manager; no coordinator recorded)

Five stacked PRs from a session no local client claims (owner D449: the PR manager pushes). PR manager fixes, test first:
#590 CI failure, the D-ORC-008 pins test could not read `SHOCKS`/`SCENARIOS` (`133593831`); #589 code-review Lows
(`dda0f8fda`); #589 mx-adversary M1 (split key in the compaction KeyReflected message) and M2 (summariser charge booked twice
across the call boundary) (`c039ee330`), re-review PASS; #593 CP-1 gross profit read "Revenue" before "Total revenue"
(`0caf7bd4f`, D452). Merged up the stack by merge commits. Gates on the fix commits under `env -i`: quality gate and
`--checks security` 0; targeted pytest and vitest 0; reviewer probes 0 (idle-timeout case pre-existing, D451).

- ALSN-1 (#589): agent=unrecorded fix-rounds=1 gates-first-pass=unrecorded (PR manager round: mx-feature, gates-first-pass=y).
- ALSN-2a (#590): agent=unrecorded fix-rounds=1 gates-first-pass=n (CI failed on the pins test; PR manager round: mx-feature, gates-first-pass=y).
- ALSN-2b (#591): agent=unrecorded fix-rounds=0 gates-first-pass=unrecorded.
- ALSN-3 (#592): agent=unrecorded fix-rounds=0 gates-first-pass=unrecorded.
- ALSN-4 (#593): agent=unrecorded fix-rounds=1 gates-first-pass=unrecorded (Low fix D452 and pre-merge Medium fix 2f32cca0b, CP-1 gross profit on multi-line statements: mx-feature, gates-first-pass=y; re-review PASS).
- Lows to the end batch: open-span charge matched by value, two open spans at a boundary. D451 follow-up PR: idle-timeout and summed-path compaction double-booking (pre-existing).
- Not verified: ALSN browser render and Impeccable (the live run is not on this Mac; CI `proof:connected` covers the fixture); live Copilot event order; full suite (weekly CI).

## 2026-12-08 — Work-PC go-live, PR B: old prompts out, links re-pointed (D336, D446)
Docs only, stacked on #595: `WORK-PC-INIT-AND-VALIDATION-PROMPT.md` removed; `WORK-PC-INIT-PROMPT.md` renamed unchanged to `docs/audit/2026-11-16-final/work-pc-init-prompt.md`; seven files re-pointed per the brief's disposition table; hash evidence (`provenance.json`, `installed-tools.log`) and dated spec citations untouched. Gates: quality gate 0; repo rules and work-PC delta tests 59 passed; link and anchor check 0 bad. Review: mx-feature, rename pure (sha256 equal), dispositions exact; 1 Medium (a cached quote or unsettled hold must never become a new submission, lost with the old prompt) + 7 Lows → restored in prompt rule 6, P22, P28–P30, R6, R23, R26; coordinator read the fix diff.
- WPC-B: agent=mx-scaffold fix-rounds=1 gates-first-pass=n/a (docs; fix by mx-feature).
- Follow-up: P29 names the `validate-input` kinds, `--as-of` and `--json` (usage-error exit 2 spot-checked); the three 2026-12-05 specs cite the new homes with "(was …)"; SUMMARY explains why the rehearsal evidence hash differs from the moved file. Not verified: P29 fixtures not run.
- Follow-up 2: development skills saved in `.agents/skills/` (`grilling`, `prior-art`, `confidence-review`, `rewrite-tournament`, `adversarial-reviewer`, `sweep` copied unchanged from `~/.claude/skills`; `security-review` written new; Impeccable and `project-gates` not copied), go-live prompt step 1 item 8, step 3 workflow and step 4 install, Platform P31–P35. Review: mx-feature (2 Medium, 4 Low, all applied). Gates: quality gate 0, repo rules and delta tests 59 passed, link check 0 bad, gitleaks clean. Not verified: whether the work PC seat loads `SKILL.md` folders; the sweep chain not run without git.

## 2026-12-08 — Work-PC go-live prompt and checklists, PR A (D334–D347, D445, D446, D448)
Docs only: `docs/work-pc/WORK-PC-GO-LIVE-PROMPT.md`, five checklists under `docs/work-pc/checklists/`, work-PC-only list in `docs/TODO.md`, README, three links in `WORK-PC-PROMPT.md`. Gates: quality gate 0 (0 lines in scope); repo rules and work-PC delta tests 59 passed; relative link and anchor check 0 bad; size 696. Reviews: mx-advisor on the plan (2 High, 5 Medium applied to the brief); mx-feature review against answer key A1–A14: all rows hold, 1 Medium (office sign-in before gate 4) + 3 Lows → fix round 1 → scoped re-review PASS; credentials read by hand (gitleaks allowlists `docs/work-pc/`).
- WPC-A: agent=mx-architect fix-rounds=1 gates-first-pass=n/a (docs; fix by mx-feature). Update for #586 (merged) and open #587–#596: Admin presses Submit, R24 cost hidden from non-admins, R25 launcher typical time, R4/R6 Copilot recovery and 1M tier, S13 Teams light/dark; mx-feature, links 0 bad, 59 passed. REPORT.md saved by the coordinator on owner's word (D448) after a host guard refused the agent's write.
- Not verified: every work-PC fact (Fusion name and price, Copilot search callability, Playwright policy, share path, IT test address); PR B (old prompt removal, audit rename, remaining link re-points); confidence-review, tournament, sweep and pre-merge review skipped as a docs-only PR (CLAUDE.md).


## 2026-12-08 — Last items C-b1a1 (#586): launcher typical time and depth (D424, D425; splits D440, D442; D443)
Gates: quality gate 0; security gate 0; AK-C17 failed first on main; pytest pathway-profile answer key + react_frontend 122 passed, gate unit tests passed; vitest start/api 991 passed, lint and typecheck 0; size 569 (with the cost-gate module moved in, D442). `proof:connected` Chrome and Edge pass at 10be09fc6 and (with C-b1a2 on top) cad6db952; built-in browser: cards show "N base modules" and the depth bar. Reviews: mx-precise PASS (3 Lows parked); pre-merge (mx-architect, second account) PASS, Lows 1 (resumed runs, ruling D443) and 2 (sub-minute median) fixed; /code-review 5 nits, one fixed (narrowed-module runs not timed, D443), rest parked.
- C4a profile: agent=mx-feature fix-rounds=0 gates-first-pass=y (D443 figure fixes by mx-feature, Lows, no round counted).
- Not verified: Impeccable on the rendered cards (end of run); context-reply cost with a large state folder; full suite (weekly CI).

## 2026-12-08 — Last items B2b (#584): RV peer selector, rule D377 (spec §4.2–4.5)
Gates: quality gate 0; lint-imports 0 (5 kept); 33 selector tests passed (answer key AK-P1–P6, P9–P11, hypothesis properties, edges); mutmut 570/577 killed, 7 equivalent; size 753. Reviews: mx-precise FAIL (order key used FIGI) → fix round 1 → PASS; coordinator confidence-review, tournament, sweep: no defect; pre-merge (mx-architect, second account) PASS, 4 Lows parked, Low 1 raised as owner decision D439 (added loans and the three-issuer minimum, needed before B2c); reviewer probe exit 0; /code-review 5 nits, parked.
- B2.2: agent=mx-feature fix-rounds=1 gates-first-pass=y. CI fix (bandit B101, three asserts → explicit raises): mx-scaffold, no round counted.
- Not verified: wiring and receipt (B2c, B3); a real desk workbook; full suite (weekly CI).

## 2026-12-08 — Last items B1b (#582): RV header search (F1, F10, AK-F9), v3 consumers, D437 Loans refresh guard
Gates: quality gate 0; targeted pytest 344 passed (guard) and AK-F9 failed first on main; size 229. Reviews: mx-precise PASS (B1.2, B1.3, D437 guard; probe `probe_d437_loans_detection.py` exit 0); coordinator confidence-review, tournament, sweep: no defect (header-search cost parked); pre-merge (mx-architect, second account) PASS, D436 answered by D437 (a formula-bearing Loans book gets a failed receipt and its values are withheld until B3a); /code-review 4 nits, parked.
- B1.2: agent=mx-feature fix-rounds=0 gates-first-pass=y. B1.3: agent=mx-feature fix-rounds=0 gates-first-pass=y. D437 guard: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Not verified: full suite (weekly CI); header-search cost on large non-RV sheets; resume of a failed Loans receipt end to end; a real desk workbook.

## 2026-12-08 — Last items B2a (#583): RV helpers moved to rv_dimensions (spec §4.1)
Gates: quality gate 0; lint-imports 0; mypy on analytics, query_engine, service_projections 0 (after the review fix); 411 tests passed; size 195 + fix. Reviews: mx-precise PASS (equivalence probe 0 mismatches); pre-merge (mx-architect, second account) PASS, Low fixed (9 mypy attr-defined: `finite` imported from rv_dimensions where used); /code-review 3 nits, parked.
- B2.1: agent=mx-scaffold fix-rounds=0 gates-first-pass=y (review Low fixed by mx-scaffold, no round counted).
- Not verified: full suite (weekly CI).

## 2026-12-07 — Last items B1a1 (#579) and B1a2 (#580): RV Book v3 `Loans` layout, Universe refusal (D356, D382, D400, D401, D430)
Gates: quality gate 0 (both); targeted pytest 723 passed (B1a1, v2 tests unedited) / 727 passed (B1a2); sweep of 133 rv/market/coverage/snapshot/cp8/sector files 0; sizes 449 and 474 (B1a split from 844 by the plan's default). Reviews: mx-precise PASS (7 deviations ruled acceptable); coordinator confidence-review, tournament, sweep: no defect; pre-merge (mx-architect, second account) PASS both; /code-review 8 nits, parked. D430: a Loans book with no Index & Sector RV sheet is accepted.
- B1.1: agent=mx-feature fix-rounds=0 gates-first-pass=y (split and 3 review Lows by mx-feature, no round counted). B1.4: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Not verified: the owner's real workbook header rows (synthetic fixtures, S-D2); full suite (weekly CI); no UI change.

## 2026-12-07 — Last items A-b1 (#577) and A-b2 (#578): launcher sector selects, sponsors, tickers, loan checklist (D352–D355, D381, D427–D429)
Gates: lint, typecheck 0; vitest start + api + ConnectedApp 1088 (A-b1) / 1093 (A-b2) passed; goldens unchanged; A-b1 800 lines (D427 split); `proof:connected` Chrome 158 and Edge 158 pass at 99527a25f and addbf99fb. Reviews: mx-precise FAIL (listed_equity, AK-L11 on Private) → round 1 PASS; pre-merge (mx-architect, second account) FAIL (carried sector shown not sent; carried loans replaced) → round 2 (D428, D429) PASS; /code-review important (rename on a copied run erased sector / loans) → mx-autonomous root cause, round 3 PASS. Lows parked.
- A3: agent=mx-feature fix-rounds=3 gates-first-pass=y (round 3 via mx-autonomous plan).
- Not verified: Impeccable on the rendered Issuer details (end of run); live RV Book; AK-L12 server refusal by construction only.

## 2026-12-07 — Last items C-a (#576): issuer name opens the latest report (D362, D426)
Gates: lint, typecheck 0; vitest workbench + libraryTable 44 files 339 passed; `proof:connected` Chrome 158 and Edge 158 pass at a93bb3b70 (Workbench row `/report/` link asserted); CI 20/20 at ea250758b. Reviews: mx-precise C1 PASS, C2 PASS; pre-merge (mx-architect, second account) FAIL M1 proof lookup, M2 Movers card → fixed, re-review PASS; /code-review 7 nits parked. CI fix: quality-loop harness strips the served `bics` key (main red since #574).
- C1: agent=mx-scaffold fix-rounds=0 gates-first-pass=y. C2: agent=mx-feature fix-rounds=2 gates-first-pass=y (proof port; Movers card).
- Not verified: Impeccable on the rendered pages (end of run); real Tab+Enter; Firefox/WebKit.

## 2026-12-07 — Last items PR 0 (#573, docs) and A-a (#574): launcher identity fields, BICS list served, match loans
Gates: quality gate 0; targeted pytest (identity key, context, market match, react frontend) 0; web lint, typecheck, api.test 0. Reviews: mx-precise pass after round 1 (H1 `bics` stripped before post); confidence-review no defects; sweep R1 Low parked; mx-architect pre-merge (second account) pass; /code-review 0 High/Medium.
- PR0: agent=mx-architect fix-rounds=0 gates-first-pass=n/a. A-a: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Not verified: browser and Impeccable (no visible change until A-b); CI not run on PRs (weekly suite).
- A-a nits (#575): agent=mx-feature fix-rounds=0 gates-first-pass=y (match loans skip id-less/repeated rows, loan-id dedup strips, sponsors in shared loop; 3 tests failed first on main).

## 2026-12-07 — Coverage W6 integration (#508, #509, #557–#559, #562) with the CP-8 Credit Direction comparison (D387)

- **Scope:** one integration PR (#572) merging the W6 stack over main after #570 and #571. Capital structure is drawn by written structure only (D385): named EBITDA columns only from an exact handoff header, every other multiple on its own row with its basis and trace, chart Amount never shown as Principal, debt-stack chart tables only from reader sections. The risk gauge shows a prior date only from a published CP-8 `comparable` Credit Direction record (D387, D402–D404, D407; `docs/rulings/2026-12-07-cp8-credit-direction-comparison.md`). Synthetic fixtures only (D403): no retained paid CP-8 response.
- **Launch reservation (paid-run code):** with the plan flag and CP-2 scheduled, the CP-8 hold adds the largest possible `credit_direction` entry for the pinned prior; unflagged plans reserve exactly as before; no cap or price constant changed. Frozen probes: 49 prior × current pack outcomes (the no-table entry is the unique maximum and equals the allowance) and three unreadable-scorecard dispatches on both launch routes with and without prior CP-2 (`probes-t1r2`, 19 passed; the missing-prior probe in `probes-t1` 1 passed). The re-review's adaptation of the earlier blocked-scorecard probe measured 566 of 590 and 594 of 618 bytes used.
- **Checks:** T2b sharded suite (`test_changes*`, `test_cp8*`, `test_update_library*`, `test_cpos*`, repo rules) 4,031 passed, 1 skipped; T2 fix re-review 1,198 passed; T1 fix 2 targeted 814 passed; socket-free answer keys 523 passed; D387 web probes 9 passed and gauge/companion tests 18 passed; `lint-imports` and the quality gate exit 0.
- **Reviews:** capital re-reviews 1–2 raised four Mediums (prose basis parsing, dropped aggregate leverage, gauge marker from a non-comparable CP-8 row, a Sources-section table drawn); D385 and D387 replaced the parsing; re-review 3 PASS at `c3f0a4e7d`. D387 T1 review raised a reservation Medium (missing prior CP-2), fixed by fix 1 (`0ff6551ab`); its re-review raised a second (unbounded scorecard diagnostic), closed by D407 and fix 2, adversary re-review PASS at `07706f0e8`. T2 review raised two Mediums (publication trusted a refused register; canned answers hard-coded views); re-review PASS at `dc211e4d1`. T3 review PASS.
- **Ledger:** W6 capital: agent=mx-feature fix-rounds=5 gates-first-pass=n (round 2 followed an `mx-autonomous` plan; rounds 4–5 by owner D416 and D417 after the pre-merge review). D387-T1: agent=mx-feature fix-rounds=2 gates-first-pass=n (fix 2 followed an `mx-autonomous` plan and owner D407). D387-T2: agent=mx-feature fix-rounds=1 gates-first-pass=n. D387-T2b: agent=mx-feature fix-rounds=0 gates-first-pass=n (first Ruff format and lint runs exited 1). D387-T3: agent=mx-feature fix-rounds=0 gates-first-pass=n. D387-T4 (ruling): agent=mx-architect fix-rounds=0 gates-first-pass=n/a. CI timeouts, method hash, knip: agent=mx-scaffold fix-rounds=0 gates-first-pass=y. Layout fix: agent=mx-feature fix-rounds=0 gates-first-pass=n (route: Codex quota ended mid-task, finished on agy `claude-sonnet-5-5-medium`).
- **Browser and Impeccable (Chrome, 1440/1280/1024, synthetic cases A–C plus outdated retained TransDigm CP-1):** gauge marker, trace targets, Changes register and capital content pass. The first pass found the capital table off-screen (1,551–2,643 px in a 410–490 px card) and gauge Source controls outside their tiles; after `add07b93f` Tranche and Principal are visible at 1024 with a sticky Tranche column and every control sits in its tile; `check-render` failures fell from 15 to 1, a pre-existing 8×8 band button. Two P2 table readability items are parked.
- **Pre-merge (`mx-architect`, Fable, second account):** FAIL on M1, T4.18 Principal drawn in millions for any bare currency code (GBP thousands 600000 drew £600,000m). Owner D416 allowed fix 4 (scale only from T4.18's own declaration, as main's `principal_unit`; `dfe39b686`); its re-review found R1, a USD row in a GBP-declared register drawn in GBP; owner D417 allowed fix 5 (`81c35ebb2`), re-review confirmed. R1R-1, glued units (`USDbn`), was parked as unusual input (D418). Paid-run cap, publication, gauge and compatibility held.
- **Claude reviews at `81c35ebb2`:** `/security-review` no High or Medium (reservation re-measured never smaller than the real entry, margin 0–110 bytes). `/code-review` one Medium, CR-1: a resumed pre-D387 run with a prior is refused; this is the designed fail-closed behaviour stated in the ruling and probed in the pre-merge review, so no change. Lows CR-2–CR-5 and SR-1 parked. CI 20/20 green.
- **Not verified:** a live CP-8 response; executor behaviour at an actual cap or context boundary; Edge, dark and dim themes.

## 2026-12-07 — Coverage W5 integration (#495–#504, #506, #507)

- **Scope:** one integration PR (D276) merging #507's head (the stack #495–#506) over main after #567 and #568, with the previous PR manager's reconciled candidates carried by source commit. D-W4-01: Workbench is the only `/coverage` surface and 88 legacy Coverage files are retired; an AST import scan found zero surviving references. `direction.ts` and the retained `directionRule.answerKey.test.ts` assertions match main. D331: the client-side Screener sort keeps JS lowercase (casefold parity parked). W4 behaviour on main (D-W4-03, non-blank name selection, ranking tie key) holds.
- **Checks:** with sockets on `2462d2335`: Coverage HTTP, IDOR, screens, watchlists answer keys, perf budget, auth deny-by-default and repo rules 142 passed. Codex sandbox: 1,663 offline Python tests; W4 frozen probes 17/17 and the seven TSX probe files; Workbench vitest 114; typecheck, knip, ESLint, lint-imports and the quality gate exit 0. In-process query-miss p95 on a quieter host: 34 ms (150 issuers, budget 50) and 131 ms (1,000 issuers, budget 200).
- **Fixes:** Codex adversary review raised six figure Mediums and a perf regression; fixes 1–2 (`e4705fe0d`) fixed them and restored the 1,000-issuer p95 to #507's cost. Fix 3 (`8168905fb`) parsed qualified bases; re-review 2 still found a nested inclusion computing. Owner D348 replaced the parsing: 24M liquidity coverage is computed only when both sides are the plain consolidated group at the same date, else withheld with a reason (fix 4); D350 reads an undated row as its handoff's date (fix 5, `85fec0dc5`). The frozen probe `probes-r2/...::test_identically_named_legal_perimeter_computes` fails by ruling (D348).
- **Checks (fix 5):** risk extractors and risk answer key 30 passed; W4/W5 frozen probes 25 passed; nine TSX probes and the direction answer key 114 passed; targeted Coverage suite 661 passed and answer keys 523 passed with the 71 socket-bound nodes deselected; `lint-imports` and the quality gate exit 0.
- **Perf (CI):** after the main merge, the rebuilt-cache miss missed its 50 ms budget. Field availability is now kept with the authorized projection (`c1510895f`), and trace records are stored as compact JSON bytes (`a8f69b245`); retained objects per 20 misses fell from 8,933 to 120. The real test passed 3/3 locally against #507 at a similar cost.
- **Pre-merge and Claude reviews:**
  - Pre-merge `mx-architect` (Fable, second account) found two Mediums: the Total liquidity and maturity-wall sums lacked `computed` and their Trace operands. Owner D351 allowed fix 6. Its re-review found a mixed ratio Trace (owner D357, fix 6b) and then a wrong group label (fix 6c, `7d2bcf6be`).
  - `/security-review`: no findings.
  - `/code-review`: one Medium, a shared cache cap; fixed at `518ae9d1f`.
  - Lows L1–L3 and four code-review Lows are parked for the end batch.
- **Checks at `518ae9d1f`:** Coverage, live, projections, answer keys and repo rules with sockets 1,153 passed, perf budget included.
- **Perf harness (D375):** the miss benchmark held its 22 decoded replies, so a 25–28 ms generation-1 GC pause fell inside timed requests (about 60 ms on CI). It now checks and drops each reply (`877a5cd8d`); the requests, checks and 50 ms budget are unchanged. Local rebuilt p95 18.8 ms, budget test 3/3. The web overlaid-trends test has a 15 s timeout (`0d06c9570`).
- **Ledger:** W5 integration agent=mx-feature fix-rounds=6 gates-first-pass=n. Fix 3 followed an `mx-autonomous` plan. Fixes 4–5 were under owner ruling D348 and the coordinator's reading D350, and fix 6 under D351 and D357. The perf and `/code-review` fixes are not counted as rounds.

## 2026-12-06 — Coverage Workbench Redesign Wave 6 companions, global shell `⌘K` search & live browser/Impeccable proof (`feat/cov-w6d-global-shell-search`, base `#559` `e656cbc92`)

- Scope: Persistent `⌘K` header trigger, expanded `CommandPalette` (Issuers on `/` and `/?tab=evidence`, Coverage presets/metrics, Watchlists, Saved Views, Signal headlines via `/signal/api/snapshot?format=2`, Evidence Hub `/?tab=evidence`), degraded-results status banner + `/signal/api/snapshot` `401` session watch, and `.cs-filter-bar > div` `11rem` min-width Impeccable fix (`782` LOC).
- Reviews: `mx-architect` PASS (`0H/0M`); `mx-precise` Round-1 scoped re-review PASS (`0H/0M/0L/0I`).
- Live browser & Impeccable: `docs/design/preview/check-render.cjs` 36/36 PASS on `/report/r1`, `/coverage`, `/signal` (`1440`/`1280`/`1024` × `light`/`dim`/`dark` + `--stress light`); live `browser` subagent (`Model: "flash"`, host-verified `http://127.0.0.1:8765`, `final_step_100.png` + `final_step_111.png`) PASS across `/` (6 issuers, 5-chip `R/F/C/M/S`, `11rem` filters, `⌘K`), `/?tab=evidence` (6 PDFs, `176px` `Issuer` dropdown, `⌘K` Issuers), `/report/r1` (Overview 3-col cockpit + `ScopedSignalStrip`, `CapitalStructureView`, `CP-2` Scorecard), `/signal` (`Split pane` + `RunChangesRail`), `/coverage` (`0` `GET /connected/coverage`, `0` `GET /connected/snapshot` on `/`, `/?tab=evidence`, `/coverage`, `0` console/HTTP errors); `npm --prefix web run proof:connected` 2/2 PASS (Chrome + Edge) on final committed HEAD.
- Gates: targeted Vitest 41/41 (`538/538`), `theme.test.ts` 74/74, `EvidenceHub` + `LibraryIndex` 7/7; `eslint`, `prettier`, `typecheck`, `audit` (`0`), `knip` (`0`), `duplication` (`2.83%`), `build`, `test:scripts` (`120/120`), `test:file:gates`, `classes.test.mjs` + `connected-proof-coverage.test.mjs` `25/25`, `fallow@3.51.0` `0`, `quality_gate` `0`, `test_repo_rules.py` `33/33`. Not verified: populated Signal stories & CP-1 debt-stack/maturities sub-tables in live demo (covered by unit tests); full 4-shard Vitest `--coverage` runs in CI.

## 2026-12-07 — Signal S2 integration (#549–#556)

- **Scope:** one integration PR (D276) merging #556's head (the stack #549–#555) over main `4bff29625`, after #567, #568 and #569. It carries owner decisions D-PR-29 and D-PR-37 to D-PR-43 from the previous PR manager's reconciled candidates.
- **Reviews:**
  - Codex adversary review: four Mediums, fixed in fix 1 (HTML-encoded portal hosts, redirect hops, parallel identical retains, the unconfigured Signal gap).
  - Re-review 1: one regression (repair of an unreadable retained file), fixed in fix 2; re-review 2 passed.
  - Pre-merge `mx-architect` (Fable, second account): one Medium (the CP-NEWS turn screen ended a run on the model's own text). An `mx-autonomous` plan led to fix 3, which screens host-supplied turns only; re-review 3 passed.
  - `/security-review`: no findings.
  - `/code-review`: two important findings (binary-mode atomic writes, a false excerpt redaction), fixed at `18328856f`.
  - Browser check with Impeccable: one P1 (valid CP-NEWS `news_pack:` citations labelled "Basis item not recognised" in Trace and Evidence), fixed at `9a09adf0e` with a failing-first test; three P2s parked for the end batch.
- **Checks:**
  - With sockets at `18328856f`: Signal, run start, auth and answer keys, 1,707 passed.
  - The connected browser proof passed in Chrome and Edge at `387c4af7e`.
  - S1a frozen probes: 15 pass, plus their 8 accepted failures. S1b: 23 pass, plus D327 and a stale control that expects 12 migrations.
  - Browser re-check at `9a09adf0e` (Chrome, 1440×900): the resolved citation keeps its `Vendor login` link with no gap text, an unknown id is still flagged, and News shows no vendor URL or id. Loopback suites at `9a09adf0e`: 887 passed.
  - `lint-imports` and the quality gate exit 0.
- **Ledger:** S2 integration agent=mx-feature fix-rounds=3 gates-first-pass=n (fix 3 followed an `mx-autonomous` plan; the CI and `/code-review` fixes are not counted as rounds).
- **Not verified:** native Windows I/O; live providers and vendor portals; the full suite (weekly).

## 2026-12-07 — Signal S1.4–S1.6 integration (#533–#548)

- **Scope:** one integration PR (D276) built by merge commits over main after #568, replacing #533–#548. Carried owner decisions: D-PR-34 (frozen "interrupted" for $0 briefings), D-PR-35 (stable account identity for briefing ownership and quota), D-PR-36 (digest with permitted inputs), D289 (provisional D-PR-17, SEC topics title-only). S1a's D316 and D324 vendor cards and round 8 claim return are unchanged. `StoryCard` draws `displayOnlyUrl` as an external `Vendor login` link only.
- **Reviews:** Codex adversary review of the integration: changes requested, three Mediums (briefing web searches exceeded eight across quota deferrals; web hits could carry a vendor portal URL to the model and citations; the Focused Research topic was not screened for AI-revoked vendor prose) and a merge regression (server teardown failed with Signal unconfigured). The #533 three-horizon reader Medium was confirmed fixed. Fix 1 (migration 13 per-run search count, quota check before search, Signal's Brave client refuses redirects, portal-host screening of web hits, topic screened with the web-query comparison) and scoped re-review 1: PASS at `ea003d2c8`, no new High or Medium.
- **Checks:** with sockets on `c76efb789`: auth deny-by-default, Signal, Intel, watchlist and CP-DR web search suites exit 0; inbox, run-start and repo rules 1,115 passed. On `5389350f7` (CI fix and main with #567): Coverage, Signal, auth, watchlist, recommendation and repo-rules suites 3,585 passed; lint-imports and typecheck exit 0. Pre-merge `mx-architect` (Fable 5.2, second account) on `5389350f7`: PASS, no High or Medium; seven Lows parked for the end batch. Codex sandbox runs: CP-OS 2,700 passed; frozen S1b probes 14 pass (the Digest authored-brief case is parked as D327); S1a frozen probes show only the 8 ruled failures; typecheck, knip, ESLint, lint-imports and the quality gate exit 0.
- **Code review and fixes 2–3:** `/code-review` at `818aadb81` raised two Mediums (a capped user's queued runs blocked other users; a requeued run lost the web evidence it had searched for), a dead later-event filter, an unindexed feed order and an all-or-nothing briefings list; all five fixed in fix 2 (`983a022dd`, migration 14 keeps screened hits per run). Re-review 2 failed (cached hits ignored a revocation before reservation and a resumed window); `mx-autonomous` root-cause plan and a fresh fix 3 (`16d9d2d7e`) re-check cached and live prompt evidence inside the reservation transaction and filter to the resumed window; re-review 3 PASS. With sockets on `16d9d2d7e`: auth, Signal, Intel, watchlist, CP-DR web search and repo rules 2,838 passed. A CI web test that rendered 61 cards got a per-test 15 s timeout.
- **Ledger:** S1b integration agent=mx-feature fix-rounds=3 gates-first-pass=n (fix 3 followed an `mx-autonomous` root-cause plan).

## 2026-12-07 — Coverage W4 integration

- **Scope.** Resolved Workbench W4 head `58c3f7b70` into W2–W3 head `531a085de` against `origin/main` at `8e9d40212`. D-W4-03 preserves issuer outlook and representative bond watch as separate filter matches. The slash-key issuer route keeps its 400 response for invalid input, and the field registry includes stated revenue growth.
- **Offline fidelity.** The carried D-W4-03 case failed before the fix and passed on the integrated worktree. Two RV fixtures verified the Negative and Watch positive filters, no-watch fallback, and Monitor watch precedence. Coverage, Screens, and Watchlists passed 1,165 tests that run in the sandbox. Repository rules passed 33 tests. Import and scoped quality gates passed.
- **Fix-round fidelity.** On the uncommitted M1–M8 patch over `91a1c15f5` with local `origin/main` at `3fbcf7279`, component tests checked the per-sector counts and means, withholding for missing ratio currency, and written Size notation. Live offline fixtures checked RV index values, tranche filters, selected CSV rows, and a 150-issuer query under the response cap. Loopback, real-browser, and Impeccable evidence for this patch remain pending.
- **Currency filter fidelity.** On the uncommitted follow-up over `f8b5bdd3d` against local `origin/main` at `3fbcf7279`, the Screener menu probe replayed HTTP responses captured from the RV workbook fixture. Instruments offered GBP and USD. The HTTP metadata kept EUR for issuers, and each instrument currency selected its written tranche.
- **Round 3 Monitor fidelity.** Uncommitted patch `47d8a335ce62` on `2ce4bdec7`, integrated base `50dffe947`. Frozen failures reproduced before the fix and passed after it. Retained fixtures checked the neutral valuation label, history availability, window and scope changes, weighted rating, and 410 for newly registered traces after purge. The Workbench replay opened exact service operands for Scale 2, 2, 3 and leverage 4.00x, 5.00x, 6.00x. The 150-issuer HTTP-handler fixture paged within 4 MiB. The changed-code gate passed against local `origin/main` `7741511c2`.
- **Round 3 browser scope.** The Impeccable source detector reported zero Workbench findings. Loopback binding returned EPERM and local browsers could not start. Rendered fidelity and Impeccable inspection remain pending on this candidate.
- **Round 4 Monitor fidelity.** Code patch `2f8fb80fd158` on `1137af94d` against `b3129a75a`. The frozen service probe confirmed zero matched ratings and the exact “Quote date after cutoff” gap. The Workbench component replay rendered the stored spread gap from the captured service response. Both probes reproduced the defect before the repair and passed afterward. Real-browser and rendered Impeccable evidence remain pending.
- **Main merge and code-review rounds.** Main with #481 merged at `60a5656e4` (31 hunks; every modified file committed). PR code review (Claude): negated outlook/watch filters on list-valued marks, blank display name, headroom unit check for every operator; plus browser Medium D320 (GBP and USD instruments of one issuer indistinguishable) and the CI knip failure, fixed at `af4f61f74`. Re-review: whitespace-only names still blank (Medium); round 6 (owner D323, `mx-autonomous` plan, fresh `mx-feature`) made every drawn name the first non-blank candidate else the issuer key, including Inspector, Monitor and recommendation labels, at `7de26d1ae`; re-review found keyless instruments tied in the recommendation; round 7 (owner D326) appended the instrument name to `_tie_key` at `1d1356793`; re-review 7 PASS, 200 parent/candidate recommendation readings identical. Pre-existing on main and parked (D325): `coverage.py` and `market.py` raw name selection.
- **Browser (Chrome headless, 1440x900, captured service replies) at `1d1356793`:** Instruments rows read `Alder Fabrication Inc USD · ALDER 30` and `… GBP · ALDER 31`; Issuers grain shows the issuer only; a run named with spaces shows its key `bolt`; computed labels and trace operands, "Quote date after cutoff" and the GBP/USD currency filter unchanged; `proof:connected` exit 0 on Chrome and Edge; no console errors; Impeccable on the name cells: nothing at Medium or above. Not exercised: heatmap legend in the page (fixtures carry no scores), `neq` through the drawer (the drawer emits `in` only).
- **PRs replaced:** #473, #474, #484, #485, #486, #487, #488, #489, #491, #494 (D276 integration; branches kept).
- **Reviews:** Codex adversary review M1–M8, fixed; re-review 1 found a Currency-filter regression, fixed (round 2) and passed; pre-merge `mx-architect` (Fable 5.2) FAIL with 3 Medium (banned valuation words, retention notice, computed-figure operands); round 3 (mx-autonomous plan, fresh mx-feature) fixed M1 and M3; round 4 (owner D313) carried the quote-cutoff reason and strengthened `test_snapshot_revision_changes_for_each_input` for the two new key fields. Mixed-scope cutoff wording parked for the end batch (owner D317).
- **Checks:** at `1d1356793` (main `f72d73cc9`): scoped Coverage, screens, market, recommendation and repo-rules suite with sockets 1,947 passed; web typecheck, knip and lint 0; Workbench vitest 62 passed; all frozen probes pass; quality gate 0 findings.
- **Ledger:** W4 integration agent=mx-feature fix-rounds=7 gates-first-pass=n (owner exceptions D313, D323 and D326; round 5 acted on PR code-review Mediums; rounds 3 and 6 via `mx-autonomous` plans).
- **Not verified:** mixed-scope "Quote date after cutoff" wording (D317, parked); Windows CI; full suite (weekly CI).

## 2026-12-07 — #473 and #474 Coverage Workbench with issuer outlook and bond watch (D-W4-03)

- **Scope:** Workbench baseline `1c0c7f62d2117af3e6db01c97a57f0e598642984` to `7265d6695000f398616c62d701e73d34f7df1c2c`; D-W4-03 follow-up `7b4b89a430aab8acae0f7a88a397d571c5f02eaa`. The frozen comparison failed when Watch positive removed an issuer from Negative. The repaired issuer matches both, and a bond with no watch leaves only the entered outlook.
- **Checks:** Baseline 109 Python and 14 web cases. Follow-up 103 Python cases, scoped quality and clean build. Fable 5.2 Medium re-reviewed the follow-up with zero High or Medium findings.
- **Browser fidelity:** Signed-in offline Chrome 158 at 1280×900 returned one Northbridge fixture for each separately applied filter, Negative and Watch positive. The authored 2.25x remained visible. Zero scoped Impeccable findings. Follow-up receipt SHA-256 `88f73e27c96b2cbe58e7343a294432bd0cec03911a52f615b9884de5132a7ede`.
- **Not verified:** other browser profiles, hosted CI, and merge.

## 2026-12-06 — Coverage Workbench Redesign Wave 4 live browser & Impeccable proof (`feat/cov-w4d-browser-proof`, base `#491` `7592b6d10`)

- Scope: Wave 4 Monitor & Screener live acceptance (`PR 4A-1`..`PR 4C-2`, `#473`–`#491`) on `/coverage?workbench=1`, plus 5 Impeccable visual/UX polish fixes (`WorkbenchBentoCard` single-visible-child full 12-col span hiding no-op `Expand`, opaque `bg-surface-card` `IssuerInspector`/`TraceDrawer`, `whitespace-nowrap` tranche maturity + stacked `Peers` heading, `ScopeBar` `items-end` baseline alignment, grouped `MonitorSummary` header actions).
- Live browser & Impeccable: `npm --prefix web run proof:connected` 2/2 PASS on candidate code commit `ba10d2dd4` (`proof-artifacts/run-zL7fTn`, Google Chrome 158.0.8127.108 + Microsoft Edge 158.0.4370.61; exercises connected upload/submit/report + `/coverage`); `docs/design/preview/check-render.cjs` 9/9 PASS on `/coverage?workbench=1` (`1440`/`1280`/`1024` × `light`/`dim`/`dark`, plus 3/3 `--stress light`); live `browser` subagent (`Model: "flash"`) PASS on `/coverage?workbench=1` across 6 seeded issuers (`Industrials` & `Telecoms` + RV book), KPI Ribbon, Summary Table (no Expand), Filter Drawer (4 tabs + chip + Clear all), Issuer Inspector (opaque surface in Light/Dark, single-line dates, stacked Peers) + Trace Drawer (layered `Escape`), Expand/`Escape`, Screener (`Issuers`/`Instruments`, 5 Column Packs, sort, checkboxes, Export CSV), `1440`/`1280`/`1024` pinned auto-stacking, Light/Dim/Dark, `0` console/network errors, `0` raw `CP-*` leaks outside Trace.
- Gates: workbench + `linkStyle` Vitest 45/45; `typecheck`, `eslint`, `prettier`, `knip`, `duplication`, `build`, `classes.test.mjs` 23/23, `fallow@3.51.0` 0, `quality_gate --checks all` & `--checks security` 0, `tests/test_repo_rules.py` 33/33 PASS.
- Not verified: `prefers-reduced-motion: reduce` media emulation (`page.emulateMedia` unavailable in browser sandbox); populated `Credit Score × Valuation` cell click (seeded demo had no reference-linked coordinates); `browser` / `check-render.cjs` were run on the pre-R1 polish build (`4e268f7e0`, whose lone-card `Expand` suppression in `ba10d2dd4` is verified by `MonitorBentoRow3.test.tsx`); full weekly CI suite.

## 2026-12-07 — Signal S1.1c–S1.3 integration (#514–#532)

- **Scope:** one integration PR (D276) built by merge commits over main (#513, #566 and #481 landed), replacing #514–#532. Carried owner decisions: D-PR-15, D-PR-16, D-PR-31, D-PR-33, D289 (provisional D-PR-17, SEC topic matching title-only), D281 (D-PR-18: a refused launch keeps completed run folders; CP-8 reopens the workspace it verified), #531's three Mediums (CLI storage modes, watcher staging claim, drop-directory privacy), D314 (frozen probe judged by intent) and D316 (non-Bloomberg vendor mail publishes one subject-only card with an empty excerpt; a display-only portal link only when exactly one approved URL; no headline, date or classification from body text; Bloomberg per-deal cards unchanged).
- **Reviews:** Codex adversary review and re-reviews 1–4 (M1–M6 and the Bloomberg H1 fixed); pre-merge `mx-architect` (Fable 5.2) FAIL with one High (body prose as headlines for four other vendors); fix 6 and re-review 5 (M7 portal links, BNP digest High); fix 7 under D316 and re-review 6 PASS at `a57950419`, no new High or Medium. Frozen-probe conflicts under D316: `test_bnp_dated_digest_does_not_publish_the_deck_with_excerpts_off[headlines-only]` and `[headline-with-deck]` assert body headlines; their fixtures pass with the D316 expectation. Parked: pre-merge 3 Low and 3 Info. Dropped body-derived metadata (S&P body rating keys, body issuer hints, article timestamps and body classifications) is listed in the fix 7 report. PR code review (Claude) then found two data-loss Mediums (unmatched Bloomberg rows dropped; drop-directory claim deleted after a transient store error) and a blank-title Low (D321). Round 8 (`mx-autonomous` root-cause plan, fresh `mx-feature`) returned failed claims to `incoming/` with a no-replace `os.link`/`unlink`, retried a failed startup audit on the same watcher, and gave blank subjects a `<family> update` title; re-review 8 passed those and failed the widened Bloomberg row grammar (commentary became a card; comma issuers still dropped). Round 9 (owner D324): Bloomberg cards only for strict rows, plus one subject card with no body text when any listing line is unmatched; re-review 9 PASS at `9d07c4ebb`. `/security-review`: no finding at confidence 8 or above. Parked (D322): Bloomberg HTML-table rows and the no-Message-ID identity fold; code-review nits 4–10.
- **Checks:** scoped Signal, Intel, inbox, auth and repo-rules suite with sockets 2,864 passed on `9d07c4ebb`; on the main-merged `d50393b50` the wider suite with Coverage and screens passed 3,930 and the 157 React reader checks 648 with web dependencies; lint-imports 5 kept; quality gate 0 findings. Frozen probes: 15 pass; the 8 failures are the ruled conflicts (2 D316 BNP, 4 D314 type mismatch judged by intent, 2 D324 in `probes-rereview8/`). Browser: Signal feed shows Bloomberg per-deal cards and one subject card per other vendor, no body text; the display-only link renders from S1.6c (#548).
- **Ledger:** S1a integration agent=mx-feature fix-rounds=9 gates-first-pass=n (owner exceptions D304, D312, D316, D321 and D324 authorised rounds beyond three; rounds 6–9 followed `mx-autonomous` root-cause plans or owner simplifications).
- **Not verified:** real vendor mail corpus (inputs are synthetic); Windows drop-directory DACL path on Windows (simulated Win32 calls only); Windows CI; full suite (weekly CI).

## 2026-12-07 — Standing holdings feed Coverage's proposed recommendation (#481, T2 vocabulary)

- **Scope:** candidate over main `32ef9631e` (#477 base merged; #493 and #513 landed). D282 applied. Loans are valued on the exact `Mid 3Y DM` only when the workbook or retained snapshot establishes a non-percent basis; ambiguous values still display with Valuation left blank; one captured standing read feeds the snapshot key, listing and calculation; the winning tranche keeps its canonical id.
- **Reviews:** Codex adversary review FAIL (H1 percent margin read as bp, M1 holdings swap during cold build, M2 tranche identity, M3); fix 1 broke the frozen RV-book answer key (`Mid 3Y DM` unit); root-cause plan (mx-autonomous) and a fresh fix; scoped re-review PASS; pre-merge `mx-architect` (Fable 5.2) PASS, 0 High/Medium, L1–L5 parked (L1: bonds get no Valuation, owner decision on the measure).
- **Checks:** frozen `tests/test_rv_book_answer_key.py` and five frozen probes pass; scoped Coverage/market/RV-book/screens suite with sockets 2,606 passed on `5542e6e88`; four frozen answer keys 25 passed; quality gate and import lint exit 0.
- **Ledger:** #481 agent=mx-feature fix-rounds=2 gates-first-pass=n (fix 1 broke the frozen key). Main merge resolution (`live_builder` signal inputs with the single standing read) agent=mx-feature fix-rounds=0 gates-first-pass=y. `/code-review` fix (D309: a non-percent DM below 1 is ambiguous; free-text group periods survive re-validation; v2 level error message) agent=mx-feature fix-rounds=1 gates-first-pass=y. Main merge with #566 (five conflicted files) agent=mx-feature fix-rounds=0 gates-first-pass=n: the coordinator first committed only the conflicted files, leaving out the evaluator and fingerprint adaptations; scoped re-review 2 caught it (2 High, probes in `probes-rereview2/`), and both probes pass at `5542e6e88`.
- **Not verified:** browser fidelity and Impeccable (no web consumer of the proposal at this candidate, D311; general connected proof 2/2 passed); real desk workbooks and holdings; Windows CI; full suite (weekly CI).

## 2026-12-07 — #481 fix-round export fidelity

- On the patch over `e920fb7a9` against `origin/main` at `3fbcf7279`, the frozen CSV probe and saved-workbook service regression verified that `rec.final` exports `Modest OW (Proposed)`. The issuer detail and query comparison still use `Modest OW` with proposed status. Browser fidelity and Impeccable remain pending.

## 2026-12-07 — #481 and #461 integration

- **Scope** · Working tree from candidate `169b1af80` and target `3fbcf7279`, the docs-only successor to #461 merge `4eb4e653d`. The Coverage service retains D282’s scoped proposed recommendation and #461’s request validation and deadlines.
- **Checks** · 1,483 targeted tests passed, including all 18 frozen #481 cases and the synthetic `Modest OW` to `MW` refresh. The deadline probe confirmed that an expired query stops after the first evaluated row and leaves the response cache empty. All five import contracts passed and the quality gate found zero issues.
- **Not verified:** 91 socket cases stopped at loopback bind with EPERM. Browser fidelity, Impeccable, HTTP performance, hosted CI and real issuer data remain open.

## 2026-12-07 — #481 Coverage vocabulary and D282

- **Candidate** · Uncommitted D282 patch on merge `90337b94bd9c1d83d12ec4f2bf4f3efd13673646` of PR head `bfdde8b1f` and main `8e9d40212bfd1259b325f95fb3932bff7b5e9aff`.
- **Synthetic service fidelity** · A published 17-factor scorecard at credit 2 and a B loan at 400 bp and price 99 against five CLO names at 300 bp yielded `Modest OW` with `status=proposed`. Issuer detail, the `rec.final` filter, the tenor filter and selected-reference CSV matched their independent expectations. Replacing holdings at the same listing timestamp yielded `MW` on the new revision while the pinned revision still returned `Modest OW`.
- **Checks** · 906 targeted tests passed, including all 18 cases in the byte-identical #481 frozen wiring answer key. Five socket cases failed during bind with sandbox EPERM. `lint-imports` kept all five contracts and `tools/quality_gate.py --base origin/main` reported zero findings.
- **Not verified:** Browser rendering and Impeccable for the proposed badge, Workbench HTTP performance, five socket cases, hosted CI and real issuer data. The Coverage v2 service has no application route on this candidate.

## 2026-12-07 — Coverage W2–W3 integration (#462, #463, #464, #472)

- **Scope:** one integration PR (D276) built by merge commits over main `4eb4e653d` (#461 landed): Wave 2 Astra fixes and two-account IDOR suite, v2 screens HTTP (schema negotiation, CAS, share policy) and the unified v2 evaluator. Carried owner decisions: D-W3-04 (schema-2 GET/POST on `/connected/screens`, superseding #490's expectations; the only frozen-key edit), D-W3-05 (comparable-period threshold alerts), D277 (RV alert identity by FIGI, else Bloomberg id), D291 (issuer-level RV compared when no representative tranche exists on either read).
- **Reviews:** Codex adversary review 2 Medium (CP-1 crossing suppressed on tranche replacement; false crossing on RV row swap), fixed and re-reviewed pass; pre-merge `mx-architect` (Fable 5.2) pass, 0 High/Medium. Lows L1 (owner's screen hidden under schema 2 after its watchlist is unshared), L2, L3 parked for the end batch.
- **Checks:** scoped Coverage/screens/HTTP suite with sockets 1,507 passed on `0904a4a70`; frozen evaluator key sha256 `9f1ff3da…` unchanged; lint-imports 5 kept; quality gate 0 findings.
- **Ledger:** merge resolution agent=mx-feature fix-rounds=0 gates-first-pass=n (the #490 expectation update). Review fix M1/M2 agent=mx-feature fix-rounds=1 gates-first-pass=n (frozen key). D291 agent=mx-feature fix-rounds=2 gates-first-pass=y. `/code-review` fix (background screens own a snapshot cache; null-unit guard; policy getattr guard) agent=mx-feature fix-rounds=1 gates-first-pass=y; scoped re-review pass at `9f95a3da6`.
- **Not verified:** browser (no UI change); Windows CI; full suite (weekly CI); D-W3-05 on real mixed-period handoffs.

## 2026-12-07 — Intel email sanitizer (#513)

- **Scope:** the vendor-mail sanitizer (`intel/sanitize.py`) on main. Owner decisions carried: D272 (frozen 21-case key), D274/D275 (roster entries), D284 (capitalised clause-start contact labels, no phone guessing), D286 (clause punctuation, case-insensitive line-start labels, digit-free parentheses; newly found layouts parked), D290 (pre-merge H1, M1, M4–M6: linear forward and boilerplate scans, HTML block forwards quarantined, unsafe portal paths refused, MIME depth 50), D293 (M7: HTML source wrapping ignored in the forward projection).
- **Reviews:** Codex precise and adversary reviews, re-reviews; pre-merge `mx-architect` FAIL (H1, M1, M4–M6) then M7, each fixed and re-reviewed pass at `780f00e92`. Accepted residuals: four `probe_redaction.py` layouts (D274/D286). Parked Lows: M2, M3, L1–L15.
- **Checks:** sanitizer suites 304 passed on the main-merged candidate; every frozen and reviewer probe passes except the four accepted residuals; lint-imports 5 kept; quality gate 0 findings.
- **Ledger:** D272 agent=mx-feature fix-rounds=1 gates-first-pass=n. D274 agent=mx-feature fix-rounds=2 gates-first-pass=n. D284 agent=mx-feature fix-rounds=3 gates-first-pass=n. D286 agent=mx-feature fix-rounds=4 gates-first-pass=y. D290 agent=mx-feature fix-rounds=5 gates-first-pass=y. M7 (D293) agent=mx-autonomous then mx-feature fix-rounds=6 gates-first-pass=y (owner rulings D284, D286, D290 and D293 authorised each round beyond three). /code-review fixes (D299: body view source wraps and NBSP, stub plain part) agent=mx-feature fix-rounds=7 gates-first-pass=y; `/security-review` 0 findings; re-review pass.
- **Not verified:** real vendor mail corpus (inputs are synthetic); Windows CI; full suite (weekly CI).

## 2026-12-07 — PR #479 follow-up: owed compaction, VACUUM lock, cache key, restored projection, downgrade-safe side tables (#493)

- **Scope:** candidate `b60c66b36` on main `4eb4e653d`. D283 parks D-PR-05 (backward clock step after restore). D295: four fix rounds accepted and the 800-line cap waived. Review fix (M1/M2): a read proven to come from a superseded projection file no longer updates the accepted projection or the persisted pins; pins are reconciled before a snapshot cache hit and the key hashes the pins the universe uses.
- **Reviews:** Codex adversary 2 Medium, fixed and re-reviewed pass; pre-merge `mx-architect` (Fable 5.2) pass, 0 High/Medium; `/code-review` 0 important; `/security-review` 0 findings. Parked: overlapping compactions leave the store owed up to 15 min; inode stamp element unused; same-generation older stamp can regress the stored stamp; delete race returns no projection for one read; alert stays until Refresh status after self-recovery (D297); raw exception text in the admin alert; alert lacks the Error token's fill and edge.
- **Checks:** store/builder/market/admin/screens suites with sockets 1,011 passed; vitest `MarketFileSettings` 74 passed; real-browser check of pending, alert-after-3-failures and cleared states against the real store (screenshots kept outside the repo); quality gate 0 findings; lint-imports 5 kept.
- **Ledger:** #493 agent=mx-feature fix-rounds=4 gates-first-pass=y (owner accepted, D295).
- **Not verified:** Windows work-PC path; real disk-full behaviour (failure induced with a read-only folder); the worker's 15-minute automatic retry; `tsc` in the candidate (shared node_modules lacks `fast-check`; CI runs it); formal Impeccable skill run.

## 2026-12-07 — Coverage v2 HTTP routes and admission gate (#461 with #505)

- **Scope:** #461 adds the Coverage v2 HTTP routes, admission gate and cooperative deadline; #505 (merged into it) adds reservation cleanup and per-instrument deadline checks. Candidate `b6e0ea8ad` on main `8e9d40212`; D-W2-06 separates Coverage validation (400) from accidental failures (fixed 500 and a service log); D287 publishes a cold build that finishes past the deadline before refusing the late caller.
- **Reviews:** Codex adversary pass; pre-merge `mx-architect` (Claude Opus 5.5 xhigh while Fable was limited) 1 Medium (D287), fixed and re-reviewed pass; `/code-review` 0 findings; `/security-review` 0 findings. Lows L1–L3 and I1 parked for the end batch.
- **Checks:** scoped suite with sockets 1,402 passed; lint-imports 5 kept; quality gate 0 findings; CI on `b6e0ea8ad`.
- **Ledger:** #461 three earlier rounds (`mx-autonomous` then `mx-feature`; first gate result unknown). #505 agent=mx-feature fix-rounds=2 gates-first-pass=y. D-W2-06 agent=mx-feature fix-rounds=1 gates-first-pass=y. D287 agent=mx-feature fix-rounds=1 gates-first-pass=y.
- **Not verified:** browser proof of the Coverage journey (no UI in this PR); full suite (weekly CI).

## 2026-12-06 — #477 coverage vocabulary registry (T1)

- **Scope:** Adds the standard-library-only `coverage_vocabulary` field registry at the bottom import layer and extends `.importlinter`. This is an additive registry with no production callers. Stacked PR #481 is its first consumer. The fixed answer key remains unchanged.
- **Review:** `mx-precise` found one Medium (`legacy:` metric resolution), fixed and re-reviewed in round 1. The round-2 pre-merge review found two Mediums, fixed and re-reviewed, plus Low findings fixed in the same round. Basis-point units for `bench.*` follow ruling 1.5. The PR review also records first-round tests were not fully red-before-code.
- **Historical evidence:** the earlier integrated tree `a29303b8947c085ef10666404726140e8e7f7777` against `40e845998c445eaea57a686cb2ac1647cfbbe3d9` had 247 targeted tests, five import contracts kept, and zero quality-gate findings. Its checks are not attributed to this candidate. CI had 16 successful checks on earlier candidate `862fdb55a`.
- **Current integrated candidate:** base `f427fb37d4e02e3dc382188a48a04f631fc95d25`. Clean-environment targeted tests: 247 passed. `lint-imports`: 5 kept, 0 broken. Scoped quality gate: 0 findings in 24 changed files, 4,649 lines in scope.
- **Ledger:** `agent=mx-feature fix-rounds=2 gates-first-pass=n`.
- **Not verified:** CI on the integrated candidate; runtime use of the registry after stacked #481 lands; full test suite; browser behavior (no consumer/UI in this PR); `confidence-review`, `rewrite-tournament` and `/sweep` were not run in the earlier review.

## 2026-12-07 — S1.0a: Credit Intelligence ruling installation and #510 handoff

- **Historical completion:** commit `99c485f2730a6e4c41212e0b72b998f9c00744a6` on `feat/ci-s1-0a-rulings` installed the approved Credit Intelligence rulings/draft and added the seventh delivery exception (one modified `AGENTS.md` line). Primary `.superpowers/dev.sqlite`, run `credit-intelligence-2026-12-05-f9668188`, event `decision:s1-0a-done` linked to `s1-0a-review`: `mx-scaffold` build, `mx-feature` review, zero fix rounds, gates first-pass, 493 changed lines and 82 post-commit tests passed; both attempts settled at zero.
- **Current policy:** `AGENTS.md` keeps Credit Snapshot as the seventh delivery exception and adds CP-NEWS as the eighth.
- **Historical integration only:** 16 hosted checks passed on older merge `2efd8fcf` (parents `f427fb37` and `1916729f`). Those checks are not attributed to this current-main integration.
- **Current integrated candidate:** PR head `1916729f527d258f39d83ae5224a485f7233f918` merged with live main `c00d75676639a373d7c1eae81ba9cfa701fc3498` as `df2fccaa4200b97ada7b7fcd386e4ad95bc5ba02`, tree `a36117237b1c12e9f8a1d03f936e0141a0168a05`. `tests/test_repo_rules.py`: 33 passed.
- **Not verified:** hosted CI on this integration; full/slow tests, browser proof, and provider execution.

## 2026-12-07 — S1.0b: Credit Intelligence plan and audit handoff

- **Historical completion:** commit `44375070494960fd5faef04670fcda55a9aa76e9` on the original S1.0b branch added the approved Rev 13 plan and audit (625 lines). Primary `.superpowers/dev.sqlite`, run `credit-intelligence-2026-12-05-f9668188`, event `decision:s1-0b-done` linked to `s1-0b-review`: `mx-scaffold` build, `mx-feature` review, zero fix rounds, first-pass gates, and 33 post-commit tests passed. These are original historical results.
- **Current policy:** the reviewed plan is Rev 13; later approved D-PR-08, D-PR-28 and D-PR-29 govern follow-on work. The current delivery exception order is Credit Snapshot seventh and CP-NEWS eighth.
- **Current integrated candidate:** source head `44375070494960fd5faef04670fcda55a9aa76e9` merged with prospective #510 target `70ebaf73ce7548194dc5b7d4397115c644ac7306`; #510 is not recorded as merged here. `tests/test_repo_rules.py`: 33 passed on this candidate.
- **Not verified:** #510 hosted CI/merge status; full or slow tests, browser proof, provider execution, and implementation of later plan slices.

## 2026-12-07 — S1.1a: calendar windows, fusion and entity grounding

- **Historical provenance:** source PR head `807c88378082a6abca4295e7684ba10e3119542a` is based on `44375070494960fd5faef04670fcda55a9aa76e9`. The S1.1 ledger event `decision:s1-1-done` records the whole three-branch S1.1 slice (18/18 probes, all gates green); that umbrella history is not attributed as #512-specific candidate evidence. The reviewed staged payload includes the approved Unicode repair and D-PR-28/29 behavior and oracle additions.
- **Tested code/oracle payload:** source head merged with prospective #511 target `28cfd7b8cd9bcadc05ca2318039fdd7e4db1cf52`; exact payload tree `926cac2375ea4f134adf4ba9c3aac6689927ea76`. This is a local preview, not a claim that #511 has merged. Target-to-payload scope is nine files, 627 changed lines. Tests: `tests/test_repo_rules.py` plus `tests/test_intel_math.py`, `tests/test_intel_fusion_mmr.py`, and `tests/test_intel_windows_same_day.py`: 45 passed. `lint-imports`: five contracts kept, zero broken. Scoped quality gate against the prospective target: zero findings in seven changed Python files (628 lines in scope).
- **Not verified:** hosted CI or #511 merge status; full/slow tests, browser behavior, provider execution, and later S1.1 branches.

## 2026-12-06 — PR #475 Lows fixed: unclosed-comment faults, gap words, launcher readers, linear regexes (PR #492)

- **Scope:** all three round-2 Lows of #475 and the four still-live pre-merge Lows (H5 vs launcher readers, gap words, two quadratic parser paths, parity BOM and split), test-first; base main `98841085`, merged with main `7a04db8b` (no overlap), candidate `d8783254`. Owner decisions left open: governance (`fallow` pin 3.8.1 in the audit bundle and ruling vs 3.51.0 in CI; no D-02/D-03 record behind `docs/TODO.md` #17) and H4a scope (`prior_metric` ±7-day fallback applies to every ISO-dated period).
- **Fidelity check (presentation):** real Chromium on a dev build of the candidate, snapshot patched with `parse_source`/`forecast_register` output for two fixture handoffs (not read from disk): Evidence draws the unclosed-comment diagnostic once, straight after its paragraph, one anchor id, no duplicate-key warning; the Forecast scope tile and the Evidence register draw "may be incomplete" (tile in reader words, no line number). Bullet threshold, bridge and Coverage wordings checked by vitest/pytest only.
- **Reviews:** `/advisor` on the plan and on Task C (all accepted: shared-file tasks sequential, `_t2ds_rows` fail-open kept, both regex copies, every gap site). `mx-precise`: C3 and B clean; A+C1/C4 2 Medium (register "is incomplete", source line on Forecast) and C2 1 High + 1 Medium (edge map must stay strict, bridge rewrote the gap word), all fixed and re-reviewed clean. `mx-architect` pre-merge (Fable): 0 High, 2 Medium (bullet threshold rewrote "Not applicable", the paid-verdict test missed the verdict), fixed in `d8783254` and re-reviewed clean. `/code-review` (high): two of six nits were fixed in `3ba76a14`; the remaining four are queued below. No `/security-review` (not sensitive code).
- **Checks:** quality gate 0 findings; pytest targeted 505 passed, `test_cpos_launch*` + register scope 1499 passed 1 skipped; vitest targeted 316 files / 3514 tests passed; web lint, format, typecheck, knip exit 0.
- **Ledger:**
  - Fix A (raw start, register warning): agent=mx-feature fix-rounds=1 gates-first-pass=y.
  - Fix B (unique keys, one anchor): agent=mx-feature fix-rounds=0 gates-first-pass=y.
  - Fix C1+C4 (launcher `\|` rows, parity BOM/split): agent=mx-feature fix-rounds=1 gates-first-pass=y.
  - Fix C2 (stated-gap words): agent=mx-feature fix-rounds=2 gates-first-pass=y.
  - Fix C3 (linear regexes): agent=mx-feature fix-rounds=0 gates-first-pass=y.
  - Fix code-review nits (cited threshold reason screened; `registerFault` for a register lost before its heading), `3ba76a14`: agent=mx-feature fix-rounds=0 gates-first-pass=y; `mx-precise` re-review clean.
  - Fix pre-merge Medium (bullet row sub-label drew the raw threshold cell, leaking a citation and a unit onto a gap; now direction only for a stated gap, value unchanged) plus a `read_model` `registerFault` pass-through test, test-first (sub-label test failed on `f00ebf2ee`): agent=mx-feature fix-rounds=1 gates-first-pass=y.
  - Rounds 2–3: Fable 5.2 High found Table-view loss of gap category; `mx-autonomous` scoped the fix. Round 2 `9534b3d7`, round 3 `61af46c88`: agent=mx-feature fix-rounds=3 gates-first-pass=n. Final targeted Vitest: 14 passed; TypeScript, lint, Prettier, Fallow audit and pinned dead-code check exit 0. Browser: isolated Chromium `LegacyVisuals` with a source link showed the working Table with exact `5.0` and the readable authored gap text, with the citation screened. The standalone Table had no Evidence link and retained the full authored cell including the citation. A synthetic on-disk handoff in the connected CP-4 view showed its source drawer with the raw citation. Impeccable isolated renderer at 1280×720: 0 findings.
- **Lows queued:** pre-merge L1 blank Period accepted after an edge-pipe row (`chart_issues` has no blank-Period check, older); L2 edge map draws a bare `Not supplied:` as a node (matches Python); L4 launcher passes BOM text to other checks; L5 `gapReason` alias now test-only; L6 Coverage counts `Not calculable:` as a gap but its fact keeps `gap: False`; L7/code-review wall-clock regex tests may flake; code-review: a second truncated register section gets no warning; Evidence's fault-only register block has no visible heading; display-only narrow gap words in `RunCharts.tsx`, `figureData.ts`, `coverage_periods.py`; naive `|` splitters in `credit_snapshot.py`, `credit_snapshot_workbook.py`, `confidence.py`; `<!--` shows as a font ligature in the Evidence raw block.
- **Earlier fidelity check:** confidence-review, rewrite-tournament, `/sweep`, Impeccable and `adversarial-reviewer` skills were absent in the original cloud run; GitHub reuse search was skipped (bug fixes); the original browser check fed a patched snapshot, not handoffs read from disk.
- **Integrated checks:** on the tree integrated with main at `40e845998c445eaea57a686cb2ac1647cfbbe3d9`, 470 targeted Python tests and 110 focused Vitest tests passed; the quality gate reported zero findings. `npm run build` and `npm run proof:connected` passed in Chrome 158.0.8127.108 and Edge 158.0.4370.61 (one connected workflow proof case passed in each browser). Proof output: `proof-artifacts/run-lu7viC`.
- **Not verified:** integrated CI and the full or slow test suites.

## 2026-12-06 — #465, #560 and #561: CP-2A designates the downside and CP-2G copies it

- **Scope and ruling** [D1–D3](docs/rulings/2026-12-06-cp2a-downside-designation.md) require Control, exactly one stressed Downside and Sensitivity in marked T2DS.1; CP-2G copies the designated shocks under its marker, and the Downside page reads by header. #560 adds one warning when unreadable shocks prevent the check and keeps readable all-zero shocks silent. #476 delivered designation-first Coverage extraction.
- **Owner-approved answer keys** `proof/handoffs/CP-2A.md` T2DS.1 designations, `proof/handoffs/CP-2G.md` shocks `0.20 / 0.05`, FY2026E `1.80x / 6.67x` and FY2027E `1.44x / 7.82x` by hand, and `tests/test_cpos_launch_tables.py` FY2027E `7.82x`. The owner-approved Coverage expectations in `tests/test_coverage_risk_answer_key.py` and `tests/test_coverage_risk_extractors.py` were hand-read from T2DS.4, s00 → s02 FCF `10.00 → -5.1250`, cover `3.10 → 1.40` and leverage `1.25 → gap`. The two 2024-09-30 TransDigm tables are outdated alternative-issuer evidence for table scope only.
- **Historical and integrated verification** #465 `5208a414` passed 271 targeted Python cases, 33 Downside web cases and 16 hosted checks. The combined probe and targeted tests passed 111 at `faf2f704` against `f427fb37`. Offline Chrome and Edge at `6f77d86f` retained three synthetic Downside cases, written FCF `10.00`, `0.00` and `-5.1250`, and missing leverage versus zero (2/2, `proof-artifacts/run-XFr1rh/proof.json`). The Impeccable review passed with zero detector findings. `df4156fb` passed 199 Python, 26 web, the scoped quality gate and offline Chrome/Edge using synthetic handoffs. Its browser receipt SHA-256 is `2677034ed44b2a58ac661e2b7b194b89801a8a23eebd56b0589e54b2042205c5`. Earlier published integration `11ea467a` passed 16 hosted checks on its earlier base. [Exact scope in #561](https://github.com/EricMG13/credit-os2/pull/561).
- **Run ledger** #465 `agent=mx-feature fix-rounds=3 gates-first-pass=n model=sonnet effort=medium/unverified cost=subscription`. #560 `agent=pr492_round3_writer fix-rounds=0 gates-first-pass=y` (TDD red intentional), Fable 5.2 High requested. `cp2a-budget: agent=mx-scaffold fix-rounds=0 gates-first-pass=y`; only the Lite instruction ceiling changed, to `697,746`. D-PR-10 authorized the follow-up and D-PR-12 the combined draft and 1,135-line size exception.
- **Not verified:** live or paid CP-2A/CP-2G, the purpose report's T2DS.1 exhibit, the skipped retained historical case, the full suite, hosted CI for the #560 draft and the current integrated revision, or `confidence-review`, `rewrite-tournament`, `/sweep`, `adversarial-reviewer` and `/security-review` for original #465. Original #465 recorded five open Lows (owner aware) covering unchecked all-`20%` shocks, a gap-labelled row with `—` shocks counted as a scenario, `Downside` accepted on `0 | —`, `0/0` Sensitivity passing, and case-insensitive designations. [Original #465](https://github.com/EricMG13/credit-os2/pull/465) and [#560 follow-up](https://github.com/EricMG13/credit-os2/pull/560).

## 2026-12-06 — #460: the three Lows from #458's security review (merged `8c07414f8`)

- **Scope:** `accounts/screens.py` (a desk-default change bumps the revision and moves the baseline with it;
  `ScreenAccess` share/visibility/alert checks), `react_frontend/screens.py` (v1 409s, `omittedV2Only` when
  non-zero), `coverage_engine/authz.py` `ScreenAccessPolicy`, wired into the app's screens `Store`. Owner
  2026-12-06: accepted `omittedV2Only` only when non-zero, the policy-less `Store`, hiding a disabled owner's
  shared screens (later ruled visible when non-private; see the #478 entry); amended
  `test_screens_v2_store_answer_key.py:177` (revision 2 → 3). Review fixes landed in #478 (see “PR manager: #460 lands as integration PR #478”).
- **Gates:** each new test in `test_screens_security_lows.py` failed first; the first quality-gate run caught RUF022 (`__all__` ordering), fixed before the passing run. Targeted `env -i` pytest: 580 passed; quality gate: 0 findings; CI: 16/16 green on `34eb13b49`.
- **Ledger:** #460: agent=coordinator-direct fix-rounds=0 gates-first-pass=n.
- **Not verified:** no `mx-*` dispatch, `/advisor`, confidence-review, rewrite-tournament, `/sweep`,
  `mx-architect` pre-merge, `/code-review` or `/security-review`; v2 screen routes not on HTTP, so no browser
  check; full suite not run.

## 2026-12-06 — Coverage downside extractor reads CP-2A's Designation column (#476, `592e09e65`)

- **Scope:** `react_frontend/coverage_engine/risk_extractors.py` (`extract_downside_stress`, `_pick_designated`,
  `_designated_column`, `DownsideScenario.designation`) and appended tests in `tests/test_coverage_risk_extractors.py`.
  Owner ruling M6 (2026-12-06): with a `Designation` column in T2DS.1, `Control` is the base and the single `Downside`
  row the downside; zero/several of either, a designated scenario without a T2DS.4 column, or Control and Downside on
  one column is an explicit gap. Without the column the legacy name-regex path is unchanged. Owner 2026-12-06: a
  missing or duplicated `Control` stays a gap (no s00 fallback). Candidate `57515c1d5` on base `10730439`; merged on
  the owner's word naming PR, candidate and base.
- **Evidence:** 13 new tests written from a fixed answer key, red on their base for the stated cause; legacy test on
  `tests/fixtures/tdg_sol_high_2026_11_13/CP-2A-T2DS.1.md` green before and after. Four targeted files: 86 passed.
  Quality gate: 0 findings. CI on `57515c1d5`: 16/16 success.
- **Reviews:** `/advisor` on the plan; `mx-precise` (1 Medium, fixed); `mx-architect` pre-merge (manual, no
  `adversarial-reviewer` skill: no High/Medium); `/code-review` (1 important, fixed). Deferred Lows are listed in #476.
- **Ledger:** agent=mx-feature fix-rounds=2 gates-first-pass=n.
- **Not verified:** a real CP-2A handoff carrying the column (producer PR not yet on the remote); agreement between
  `cpos_launch.py`'s pinned downside shock (any T2DS.1 row) and the designated downside; browser check N/A (no page
  reads these fields); `confidence-review`, `rewrite-tournament`, `/sweep` (absent in cloud); weekly full suite.

## 2026-12-06 — #478 Lows 1–5 and the v2 screen PUT route (PR #490)

- **Scope:** five Lows left by #478's reviews, plus `PUT /connected/screens/<id>` with `?schema=2` or
  `X-Coverage-Schema: 2`, which the owner approved on 2026-12-06 ("yes, add a v2 PUT route"). PUT only; no v2
  GET or POST. The owner also chose, on 2026-12-06, that the v2 409 carries `currentRevision` (an int).
  The Lows:
  - a failed share check answers 503, a disabled or invalid owner 403, and a private selector 400;
  - the hidden desk-default clear takes only `{"deskDefault": false}`;
  - `update` judges the view once;
  - a non-owner deleting a hidden screen gets 404;
  - the alert pass remembers a failed owner lookup.
- **Answer keys:** `tests/test_screens_review478_answer_key.py`, `tests/test_screens_v2_put_answer_key.py`,
  `..._round1_...` and `..._round2_...`. Each key was committed before its fix. The coordinator amended its own
  keys three times:
  - `3e5bbd56`: the header case renames the screen, because an unchanged PUT is a store no-op. This is pinned
    elsewhere; the pre-merge review judged it sound.
  - `9cd1dd7a`: the handler double now uses a real `HTTPMessage`.
  - `388fbf16`: the stale-409 test expects `currentRevision`.

  `tests/test_screens_v2_store_answer_key.py` is untouched.
- **Reviews:**
  - `/advisor` on the plan.
  - `mx-precise`: pass, Lows only.
  - `mx-adversary`: 2 Medium, fixed in round 1. The rounds 1–2 re-review found no High or Medium.
  - `mx-architect` pre-merge: 2 Medium, fixed in rounds 1 and 2.
  - `/security-review`: no findings.
  - `/code-review`: nits only.
- **Checks:** targeted screens, watchlists and repo-rule tests: 501 passed. `tools/quality_gate.py`: 0 findings.
- **Ledger:**
  - #478 Lows 1–5: agent=mx-feature fix-rounds=0 gates-first-pass=y. model=sonnet effort=medium cost=subscription.
  - v2 PUT route: agent=mx-feature fix-rounds=2 gates-first-pass=y (round 1 Medium: v2 skipped the v1 level rule,
    and errors lacked the spec envelope; round 2: `currentRevision`, from the owner's ruling on that Medium).
    model=sonnet effort=medium cost=subscription.
- **Not verified:**
  - No browser check: there is no UI change, and no shipped client calls PUT. Full and slow suites not run.
  - Absent skills, skipped: `confidence-review`, `rewrite-tournament`, `/sweep`, `adversarial-reviewer`.
  - Accepted Lows:
    - An Admin can tell a hidden desk default exists from a 409.
    - In a race, an Admin can read the revision of a screen that has just become hidden.
    - Refusals made before the store (malformed id, unparseable body, bad selector) keep the v1 body.
    - A missing revision answers 409, not 400.
    - The header is ignored on GET and POST.
    - A v2 alert on a v2-only screen is skipped until the v2 evaluator ships (precondition for Workbench PR 5C-1).

## 2026-12-06 — PR manager: the copilot outer-timeout test outlasts a full garbage collection

- **Cause:** `tests/model/test_copilot_adapter.py::test_outer_timeout_keeps_usage` had a 0.3 s overall bound. One generation-2 collection of the suite's heap takes 0.38–0.73 s. Collection timing is set by allocation counts, so a collection that lands in the window lands there on every re-run of the same SHA. This is why #475 at `3448059ff` and `ql/fix-medium-calc-inputs` (2026-12-05) failed in shard 4. Found by `mx-autonomous`.
- **Fix:** test-only. The bound is now 3.0 s, and a 0.75 s start stall proves it holds. No assertion changed.
- **Ledger:** agent=mx-scaffold fix-rounds=0 gates-first-pass=n (ruff ASYNC251 and E501 on the first gate run).
- **Not verified:** CI timing on the runner, and the full suite. Two other wall-clock bounds in the file (lines ~893 and ~2594) have the same exposure.

## 2026-12-06 — PR manager: #459 lands as integration PR #479 (Signal pins and RV purge Lows)

- **Scope:** #459 head `25cea0b90` merged into main `4c553c0a8`, then review fixes added. The owner chose integration on 2026-12-06. Nothing was pushed to #459's branch.
- **Reviews:**
  - `mx-adversary` on #459: Lows only.
  - `/security-review`: no findings.
  - `/code-review`: 3 important findings and 2 nits. The 3 important findings and the ring nit were fixed test-first by `mx-feature`. The CI bandit ratchet's new B608 was fixed with a static SQL literal.
  - `mx-adversary` re-review of round 1: 2 Medium (M1 epoch freeze, M2 purge compaction), fixed in round 2. The round-2 re-review closed M1 and L3 but M2 stayed open: the pending compaction lived only in memory and the UI could not purge again. Round 3: `mx-autonomous` root cause and plan, then a fresh `mx-feature`: every desk connection sets `secure_delete`, an owed compaction is stored in the side table `store_compaction`, and the desk worker retries it at most every 15 minutes.
- **Ledger:**
  - #459 (original): agent=not known fix-rounds=not known gates-first-pass=not known.
  - PM fix epoch ordering: agent=mx-feature fix-rounds=1 gates-first-pass=n.
  - PM fix purge result: agent=mx-feature fix-rounds=1 gates-first-pass=n.
  - PM fix rollback generation: agent=mx-feature fix-rounds=1 gates-first-pass=y.
  - PM fix ring nit: agent=mx-feature fix-rounds=1 gates-first-pass=y.
  - PM fix B608: agent=mx-scaffold fix-rounds=0 gates-first-pass=n.
  - PM fix M1 self-healing epochs: agent=mx-feature fix-rounds=2 gates-first-pass=n.
  - PM fix M2 purge always compacts: agent=mx-feature fix-rounds=2 gates-first-pass=y.
  - PM fix L3 unmigrated column: agent=mx-feature fix-rounds=2 gates-first-pass=n.
  - PM fix M2 owed compaction (after `mx-autonomous`): agent=mx-feature fix-rounds=3 gates-first-pass=n.
- **Not verified:**
  - No browser check (no UI change).
  - Full and slow suites not run.
  - Multi-process publisher/desk runs not tested; the legacy-store compaction path is simulated, not run on a real old store.

## 2026-12-06 — PR manager: #460 lands as integration PR #478 (screen sharing and alert authorisation)

- **Scope:** #460 head `34eb13b49` merged into main `4c553c0a8`, then review fixes added. The owner chose integration on 2026-12-06. Nothing was pushed to #460's branch. The owner ruled on 2026-12-06 that a disabled owner's shared screens with non-private selectors stay visible while their alerts pause.
- **Reviews:**
  - `mx-adversary` on #460: Lows only.
  - `/security-review`: no findings.
  - `/code-review`: 5 important findings, all fixed test-first by `mx-feature`.
  - `mx-adversary` re-review of the fixes: Lows only. It found 0 mismatches between `non_private_selectors` and the authorizer over 1.19M selector pairs, and two-connection probes found no TOCTOU.
  - `/code-review` of the fixes: 3 important, fixed in round 2 by `mx-feature`: a missing owner is denied before the non-private shortcut; sharing keeps the owner's full principal check (`may_share`); the hidden desk-default clear is no existence oracle, never follows a failed lookup (`view_state` "unknown"), and asks for schema 2 on a v2-only screen. `mx-adversary` round-2 re-review: all three closed, no High or Medium.
- **Answer key:** #460's own commit `389a5540a` amends `tests/test_screens_v2_store_answer_key.py:177` (revision 2 → 3 after a desk-default-only change). It cites the owner's word, and the owner's merge instruction of 2026-12-06 covers it. The PR manager's fixes change no answer key.
- **Ledger:**
  - #460 (original): agent=not known fix-rounds=not known gates-first-pass=not known.
  - PM fixes 1–5 and nits: agent=mx-feature fix-rounds=0 gates-first-pass=n (format and line length on the first gate run).
  - PM fix missing owner denied: agent=mx-feature fix-rounds=2 gates-first-pass=n (`ruff format`).
  - PM fix `may_share`: agent=mx-feature fix-rounds=2 gates-first-pass=n (`ruff format`).
  - PM fix hidden desk-default path: agent=mx-feature fix-rounds=2 gates-first-pass=n (`ruff format`).
- **Not verified:**
  - No browser check: there is no UI change, and the screens HTTP is exercised by tests.
  - Full and slow suites not run.
  - Re-review Lows queued for follow-up:
    - a failed owner lookup is not memoised;
    - a transient lookup error or invalid role gives the share-policy 400;
    - the hidden desk-default clear accepts extra body keys and judges the view twice;
    - a hidden desk default on a v2-only screen cannot be cleared over HTTP until a v2 PUT route exists (409);
    - `delete` by a non-owner answers 403 for a hidden screen and 404 for an absent one.

## 2026-12-06 — PR manager: renderer handoffs H1–H5 (#466–#471) land as integration PR #475

- **Scope:** #470, #471, #466, #467, #468 and #469 were merged in stack order into main `4c553c0a8`. The owner chose integration on 2026-12-06. The only conflict was this file, resolved as the union of entries.
- **Reviews and fixes:**
  - `mx-architect` pre-merge review, done manually because there is no `adversarial-reviewer` skill: 0 High, 3 Medium. All three were fixed test-first by `mx-feature`:
    - M1: an unclosed `<!--` is now a reported parse fault, where it used to be a silent drop.
    - M2: a malformed table beside a paragraph is held in Evidence and no longer reads "No records".
    - M3: an unsigned basis-point change keeps its text and gets no sign.
  - The `mx-precise` re-review found 1 Medium, fixed: `50bps` with no space no longer gets a `+` that main did not give it.
  - `/code-review` found 3 important, fixed in round 2 by `mx-feature`: "must be stated" text cells use the strict `STATED_GAP` again; `STATED_GAP` is case-sensitive again; an unclosed `<!--` is a flagged `tableError` tail block and earlier sections still parse. `mx-precise` round-2 re-review: all three closed, no High or Medium, 3 Lows queued.
  - #468's web shard 4 failure (`ReportLibrary.place.test.tsx`) was traced to a timing failure that existed before the stack, from 2026-12-04; it passed on this head.
- **Ledger:**
  - #466–#471 (originals): agent=mx-feature, as recorded in their own entries above.
  - PM fix M1: agent=mx-feature fix-rounds=1 gates-first-pass=y.
  - PM fix M2: agent=mx-feature fix-rounds=1 gates-first-pass=y.
  - PM fix M3: agent=mx-feature fix-rounds=1 gates-first-pass=y.
  - PM fix unspaced bps sign: agent=mx-feature fix-rounds=1 gates-first-pass=y.
  - PM fix strict text-cell gap: agent=mx-feature fix-rounds=2 gates-first-pass=y.
  - PM fix exact `STATED_GAP`: agent=mx-feature fix-rounds=2 gates-first-pass=y.
  - PM fix unclosed comment tail block: agent=mx-feature fix-rounds=2 gates-first-pass=y.
- **Not verified:**
  - The confidence-review, tournament, sweep, Impeccable and `adversarial-reviewer` skills are absent in the cloud.
  - Full and slow suites not run.
  - Lows queued: H5 guidance vs launcher readers; gap words in web and Coverage; two quadratic parser paths; parity BOM and split; governance; H4a scope; an unclosed comment in `forecast.md` leaves an empty register with no issue; duplicate line key for a fault block sharing a line; tail `raw` starts at the last `<!--`.

## 2026-12-06 — PR manager: Coverage Workbench stack #438–#456 lands as integration PR #458

- **Scope:** 18 stacked PRs (#438–#456), green on their own heads, merged into `main` `b023b4623` as one
  integration PR (owner 2026-12-01 rule for stalled stacks; owner chose it 2026-12-06). The only conflict was
  `.importlinter`, resolved by union. `main` later moved to `99519612c` (#457, agent docs; no overlap), and it was
  merged into the branch. Ledger not read (no `.superpowers/dev.sqlite` in this cloud checkout).
- **Owner decisions 2026-12-06:**
  - D-W2-02 A and D-W2-03 A: 4th rounds on #450/#454.
  - H1: the run sector carries RV Level 2 only.
  - H4: drop computed debt/EBITDA and cover fallbacks.
  - M6: downside by designation only; the CP-2A key expects a gap.
  - Fix latent bugs now; defer design gaps M4/M5/M9 and the Lows as follow-up tasks.
- **Reviews on the integrated candidate:**
  - `mx-adversary` ×2 (auth/HTTP; concurrency/purge/pins) and `mx-architect` pre-merge (manual; no
    `adversarial-reviewer` skill): 4 High, 14 Medium.
  - `/code-review`: 5 important. `/security-review`: none.
  - Scoped re-reviews of every fix (`mx-adversary`, `mx-precise`).
  - All High/Medium fixed test-first by `mx-feature`. Each fix's test failed first.
- **Answer-key lines changed on owner rulings only:**
  - `test_market_match_answer_key.py:161` and `test_market_match_http.py:72` (H1).
  - `test_coverage_risk_answer_key.py` CP-2A dumbbells → gap (M6).
- **Gates (`env -i`, `uv run --no-sync`; deps synced once with the full environment because `env -i` strips the
  proxy CA; `pyproject.toml`/`uv.lock` unchanged):** see the PR for the final head's lint-imports, quality gate,
  bandit and targeted pytest results. Browser proof of Start Run pre-fill (Level 2) and RV history/purge in
  Chromium passed on `837453c90`.
- **Ledger lines** (originals: agent and gates-first-pass not established from PR evidence):
  - #438–#449, #451, #453, #455, #456: agent=not known fix-rounds=not known gates-first-pass=not known.
  - #450 (D-W2-02), #454 (D-W2-03): agent=mx-feature fix-rounds=4 (4th owner-authorised) gates-first-pass=not known.
  - PM fix D-W2-03 `_currency`: agent=mx-feature fix-rounds=0 gates-first-pass=y.
  - PM fix D-W2-02 pin lock/deadline/close: agent=mx-feature fix-rounds=0 gates-first-pass=n.
  - PM fix watchlist byte budgets: agent=mx-feature fix-rounds=1 gates-first-pass=y.
  - PM fix H1 sector Level 2: agent=mx-feature fix-rounds=0 gates-first-pass=y.
  - PM fix H2/H4 statements: agent=mx-feature fix-rounds=1 gates-first-pass=y.
  - PM fix M6 designation: agent=mx-feature fix-rounds=0 gates-first-pass=n.
  - PM fix H3/M1–M3/M7 query/service: agent=mx-feature fix-rounds=1 gates-first-pass=y.
  - PM fix history/Signal A–D: agent=mx-feature fix-rounds=1 gates-first-pass=n.
  - PM fix code-review statements/query/history/B608: agent=mx-feature fix-rounds=0 gates-first-pass=n.
  - PM fix code-review watchlist admin flags: agent=mx-feature fix-rounds=0 gates-first-pass=y.
  - PM fix screens v2 evaluator skip: agent=mx-feature fix-rounds=0 gates-first-pass=y.
  - PM fix delta_period LTM/FY tie (final re-review M1): agent=mx-feature fix-rounds=0 gates-first-pass=y.
- **Not verified:**
  - The `confidence-review`, `rewrite-tournament`, `/sweep` and Impeccable skills are absent in the cloud.
  - Coverage engine HTTP is not wired (latent code), so there is no end-to-end HTTP or browser test of it.
  - Full and slow suites not run. Logins under `HOME` stay readable to `env -i` runs.

## 2026-12-06 — Renderer Handoffs H4a: `prior_metric` 52/53-Week Period Parity (`feat/handoffs-h4a-prior-metric`)

- **Scope & base:** Base `origin/main` `99519612c` (2 files, +472/-10). Fixed `credit_os_catalogue.py::prior_metric` to preserve 52/53-week, glued quarter/half-year, span-qualifier, and basis-qualifier parity.
- **Gates & reviews:** `quality_gate.py --base origin/main` (0), `--checks security` (0), `lint-imports` (5 kept), `ruff`/`format`/`mypy --strict` (0), pytest (`176`+`165`+`244` passed), `gitleaks_pr_history.sh` (0); real Chrome 158 & Edge 158 `proof:connected` 2/2 PASS (`proof-artifacts/run-okdvBo`); `mx-precise` PASS, `mx-adversary` PASS (0H/0M, 35-template sweep), `mx-architect` whole-branch PASS (0H/0M/0L/2I).
- **Ledger:** `renderer-handoffs-H4a`: agent=mx-feature model=pro fix-rounds=1 gates-first-pass=y.
- **Not verified:** Full weekly pytest suite; live LLM runs.

## 2026-12-06 — Renderer Handoffs H4b: Stated Basis-Point Wording Fix (`feat/handoffs-h4b-stated-bps`)

- **Scope & base:** Base `origin/main` `99519612c` (4 files, +225/-22). Fixed stated basis-point wording in `earningsDeltaData.ts` (`docs/TODO.md` #17 & #19) with independent fidelity tests.
- **Gates & reviews:** Vitest 7 files (`278/278` passed incl. `notation.contract.test.ts`), `tsc`/`eslint`/`prettier`/`knip`/`build` (0), duplication `2.94%`, `gitleaks_pr_history.sh` (0); real Chrome 158 & Edge 158 `proof:connected` 2/2 PASS (`proof-artifacts/run-ZSLOiN`); `mx-precise` PASS (0H/0M/1L/1I), `mx-architect` whole-branch PASS (0H/0M/1L/1I).
- **Ledger:** `renderer-handoffs-H4b`: agent=mx-feature model=pro fix-rounds=0 gates-first-pass=y.
- **Not verified:** Full web suite; live LLM runs.

## 2026-12-06 — Renderer Handoffs H5: Prompt Escaping Guidance & Sweep-Doc Sync (`feat/handoffs-h5-prompts-docs`)

- **Scope & base:** Stacked on `feat/handoffs-h2-schemas` (5 files, +59/-17). Added `\|` pipe-escaping & `<!-- table-id: ... -->` placement guidance in `_VOICE_HEAD`, updated `LITE_INSTRUCTIONS_AT_BASE`/`INSTRUCTION_BUDGET`/SHA pins, synced `final-audit-sweep/{SWARM-PROMPT,CONTRACT}.md` (`mx-*` tiers, `fallow@3.51.0`).
- **Gates & reviews:** `quality_gate.py --base feat/handoffs-h2-schemas` (0), `lint-imports` (5 kept), `ruff`/`format`/`mypy` (0), pytest (`1,426`+`58` passed), `gitleaks_pr_history.sh` (0); `mx-architect` whole-branch PASS (0H/0M/0L/2I).
- **Ledger:** `renderer-handoffs-H5`: agent=mx-feature model=pro fix-rounds=0 gates-first-pass=y.
- **Not verified:** Live LLM adherence to `_VOICE_HEAD` prompt guidance (offline tests only); pre-existing `fallow@3.8.1` refs in `stages/0-baseline.md` & `stages/5-premerge-sendoff.md` (outside H5 scope).

## 2026-12-06 — Renderer Handoffs H2: Shared Stdlib Schema Registry & Launcher Parity (`feat/handoffs-h2-schemas`)

- **Scope & base:** Stacked on `feat/handoffs-h1-parser` (7 files, +395/-137). Added stdlib-only `src/deploy_workflow/handoff_schemas.py` (Layer 5 in `.importlinter`) unifying `handoff_fields.py` and `cpos_launch`/`cpos_launch_tables` parser parity.
- **Gates & reviews:** `quality_gate.py --base feat/handoffs-h1-parser` (0), `--checks security` (0), `lint-imports` (5 kept), `ruff`/`format`/`mypy` (0), pytest (`1,628`+`422`+`73`+`58` passed), `gitleaks_pr_history.sh` (0); `mx-precise` PASS, `mx-adversary` PASS (0H/0M), `mx-architect` whole-branch PASS (0H/0M/0L/1I).
- **Ledger:** `renderer-handoffs-H2`: agent=mx-feature model=pro fix-rounds=0 gates-first-pass=y.
- **Not verified:** Pure backend contract slice (no visible UI changes, no browser proof needed); full weekly pytest suite.

## 2026-12-06 — Renderer Handoffs H3: `tableId`-First React Reader & `tableWarnings` (`feat/handoffs-h3-react-reader`)

- **Scope & base:** Stacked on `feat/handoffs-h1-parser` (13 files, +493/-43). Added `tableId`-first table lookup in `read.ts` / `Downside` / `cp2a` / `stressData` and surfaced `tableWarnings` exclusively in Evidence/Record (zero leakage on Findings).
- **Gates & reviews:** Connected Vitest 182/182 files (`2,421/2,421` passed), `tsc`/`eslint`/`prettier`/`knip`/`build`/`test:scripts`/`test:file:gates`/`npm audit --omit=dev` (0), duplication `2.94%`, `gitleaks_pr_history.sh` (0); real Chrome 158 & Edge 158 `proof:connected` 2/2 PASS (`proof-artifacts/run-Km5Cmn`, Impeccable visual check pass); `mx-precise` PASS (0H/0M/0L/0I), `mx-architect` whole-branch PASS (0H/0M/1L/1I).
- **Ledger:** `renderer-handoffs-H3`: agent=mx-feature model=pro fix-rounds=0 gates-first-pass=y.
- **Not verified:** Full non-connected web suite; live LLM runs.

## 2026-12-06 — Renderer Handoffs H1: Parser Hardening & Per-Table Fault Isolation (`feat/handoffs-h1-parser`)

- **Scope & base:** Base `origin/main` `99519612c` (10 files, +637/-119). Escaped pipe (`\|`) & comment-aware Markdown table parsing in `source.py`, per-table `tableError` fault isolation, `tableId` propagation, `READER_STATED_GAP` vs strict `STATED_GAP`, and `tableWarnings` emission.
- **Gates & reviews:** `quality_gate.py --base origin/main` (0), `--checks security` (0), `lint-imports` (5 kept), `ruff`/`format`/`mypy --strict` (0), pytest (`675`+`139`+`188` passed), `gitleaks_pr_history.sh` (0); `mx-precise` PASS, `mx-adversary` PASS (0H/0M), `mx-architect` whole-branch PASS (0H/0M/1L/1I). Chrome/Edge `proof:connected` 2/2 PASS verified with H3.
- **Ledger:** `renderer-handoffs-H1`: agent=mx-feature model=pro fix-rounds=1 gates-first-pass=y.
- **Not verified:** Full weekly pytest suite; live LLM generation runs (offline retained fixtures only).

## 2026-12-06 — Align Gemini / Antigravity `mx-*` agents and `GEMINI.md` (`chore/align-gemini-mx-agents`)

- **Scope & base:** Base `origin/main` `b023b4623`. Aligned `GEMINI.md` (24 lines) and `.agents/agents/mx-*.md` with official Gemini 4 model names & target efforts in descriptions/rules, valid Antigravity YAML `model:` tiers (`mx-scaffold: flash`, `mx-feature`/`mx-precise: pro`, `mx-invariants`/`mx-autonomous`/`mx-adversary`/`mx-advisor`/`mx-architect: inherit`; no `effort:` key), unchanged `tools:` allowlists, `mx-advisor` `cross-task risks`, narrowed `mx-adversary` trust-boundary scope, `mx-architect` dev-leading-docs scope, and 2026-12-01 ledger/`21st.dev` rules. Overlap check across all 18 open PRs (`#438`–`#456`): 0 files overlapping `GEMINI.md`, `.agents/**`, or `VERIFICATION.md`.
- **Gates & reviews:** Clean `env -i` `pytest tests/test_repo_rules.py tests/test_gemini_hooks.py -k "not test_hook_ignores_eslint_ignored_web_file"` (54 passed, 1 deselected, exit 0); `quality_gate.py --base origin/main` (0 findings, exit 0); `yaml.safe_load` schema/tool probe (exit 0); `mx-advisor` critique applied; `mx-precise` Spec PASS / Quality PASS (0H/0M/0L); `mx-adversary` trust-boundary audit PASS (0H/0M/0L/3I); `confidence-review` complete (`rewrite-tournament` and `/sweep` N/A for config/prose).
- **Ledger:** `align-gemini-mx-agents`: agent=mx-feature model=pro fix-rounds=0 gates-first-pass=y.
- **Not verified:** GitHub CI and `mx-architect` whole-branch completion waived on owner's explicit `"no ci just merge"` / `"merge"` instruction; `/code-review` and `/security-review` (absent on Antigravity); `test_hook_ignores_eslint_ignored_web_file` (`web/node_modules` absent in fresh worktree); Antigravity runtime subagent YAML loader.

## 2026-12-05 — PR Manager Queue Resolution: 65 Original PRs + #435 + #437 (M-1–M-24)

- **Scope & prior handoff:** Resumed from exhausted Claude PR-manager session (`claude/launcher-pr-manager-339-345-9cf0d1`;
  prior `#419` `fix/audit-s12-coverage-controls` merged `187af24bb`). Closed superseded `#338`. Resolved, reviewed
  (`mx-precise` / `mx-architect` replacing `/code-review`, `mx-adversary` replacing `/security-review`), verified
  (clean `env -i` gates + 16/16 GitHub CI), and merged all 65 original open PRs (via `--merge --match-head-commit`,
  parent `head_match=True` verified) plus `#435` (CI timeout flake fix) and `#437` (`feat/cov-w1a1-rv-book-v2`).
- **Phase 1A (13 PRs, M-1):** `#409` (`39747e34a`), `#348` (`be787ca40`), `#349` (`d3bf9c87c`), `#350` (`8d3d8fd4d`),
  `#372` (`6c09a0439`), `#356` (`b6a048219`), `#367` (`1c6fa8f8a`), `#369` (`689868d88`), `#398` (`d77558897`),
  `#420` (`55fde3c7e`), `#421` (`6d6923ef6`), `#357` (`f7d58e70e`), `#359` (`d5c6aa0e3`).
- **Phase 1B (11 PRs — 10 Feature Audits + `#375`, M-2/M-3):** `#377` (`5b58276cf`), `#373` (`643a01d7f`),
  `#374` (`2607b90be`), `#380` (`30be1a380`), `#416` (`c71e08459`), `#376` (`359ab8a9b`), `#382` (`66423d3f1`),
  `#392` (`e595662e1`), `#397` (`77b4d7635`), `#401` (`35806549f`), `#375` (`9200d5290`).
- **Phase 2 (10 PRs, M-4):** `#388` (`1de2548cd`), `#355` (`07857d628`), `#407` (`2cd232cbf`), `#358` (`8ed4b1d58`),
  `#425` (`508af036f`), `#379` (`583121557`), `#363` (`8e0f14ccb`), `#368` (`79d75911f`), `#391` (`85e660ed9`),
  `#399` (`e416383be`).
- **Wave 3A (4 PRs landing 10 original PRs, M-7):**
  - `#429` (`71c0696cb`, snapshot units `#422`/`#423`/`#426`, `mx-adversary` PASS)
  - `#430` (`2871aa76f`, methods/research `#361`/`#371`/`#383`/`#396`/`#406`, `mx-adversary` PASS)
  - `#400` (`4a436c6ca`, `mx-architect` PASS)
  - `#427` (`10aa0b659`, `mx-precise` PASS)
- **Wave 3B (9 PRs landing 14 original PRs + `#435`, M-10/M-13/M-15):**
  - `#431` (`c51430f3c`, purpose reports `#402`/`#403`, `mx-architect` PASS)
  - `#395` (`c405ec4bb`, `mx-architect` PASS, bandit B101 ratchet `2->0`)
  - `#432` (`c7a5e8a0a`, QL tooling `#351`/`#353`/`#354`/`#362`/`#386`, `mx-adversary` PASS after `mx-autonomous` Round-3 + owner-authorized M-9 Round-4)
  - `#408` (`0208d328d`, `mx-architect` PASS, `jscpd 2.95%`)
  - `#435` (`ef760cf82`, `Coverage.s11b.audit.test.tsx:28` 5000ms timeout fix, `mx-precise` PASS)
  - `#394` (`369d1bbd9`, `mx-architect` PASS)
  - `#428` (`424654580`, `mx-precise` PASS)
  - `#364` (`036420047`, `mx-architect` PASS)
  - `#370` (`e53c38ea7`, `mx-architect` PASS)
- **Wave 3C (5 final QL PRs, M-17/M-19/M-20/M-21):**
  - `#412` (`573cf9b31`, `mx-architect` PASS)
  - `#366` (`3ff44078e`, `mx-architect` PASS)
  - `#405` (`a5a79978d`, `mx-architect` PASS)
  - `#404` (`b359730ba`, `mx-architect` PASS)
  - `#365` (`efebe937f`, `mx-architect` PASS after M1/L1 suffix-composition fix, 999 snapshot/D216/QL tests)
- **Phase 4A (`#437` + `#346`, M-22/M-23):**
  - `#437` (`feat/cov-w1a1-rv-book-v2`, merged `2d11f893f`, M-22 size waiver): `mx-architect` PASS + `mx-adversary` PASS
    (`0H/0M/0L`) after closing `M1` (`issuer_tabs()`/`issuer_rows()` excluding `legacy_peer`), `M2` (`_kept_in_cutover`),
    `L1`/`L2`; pre-existing `rv_book._unread_note` quadratic scan parked per M-22.
  - `#346` (`feat/host-mode-port`, merged `f96681886`, M-12 size waiver): `mx-architect` PASS + `mx-adversary` PASS (`0H/0M`)
    after closing `evidence.py::completed_responses` fail-open & P10 depth parity, `_host_delivered`/`finished_review`
    manifest SHA/symlink/module-path verification, and `--context`/symlink request-block injection (`3,273` + `1,608` tests).
- **Phase 4B (`#424`, M-24):**
  - `#424` (`claude/credit-snapshot-fable-design-19b9bd`, merged `070f31ea6`, M-12 size waiver): reconciled over post-QL `main`
    (`AGENTS.md` 200/200 lines with CS-R6 numbered seventh, `.importlinter` 5 kept); `mx-precise` PASS/PASS (`0H/0M/0L`) +
    `mx-adversary` PASS (`0H/0M/0L`) after Round-1/2 + `mx-autonomous` Round-3 (`_AsReportedRows`, `_canonical_source_cells`,
    `_Legacy.by_line`), `defusedxml` CI security gate (`0` findings), `preview.py` hardening, `_ltm`/`_with_pro_forma`
    cross-currency guards, D216/citation/comment sanitization, `_height_text`, and `test_audit_s9_run_kind.py` logger filter
    (`1,760` snapshot + `72` S9 tests, 16/16 CI).
- **Ledger (key fix-round counts):**
  - `#359` `fix-rounds=2`, `#357` `fix-rounds=3`, `#368` `fix-rounds=3`
  - `#430` `agent=mx-feature model=pro fix-rounds=2`, `#408` `agent=mx-feature model=pro fix-rounds=2`
  - `#432` `agent=mx-feature model=pro fix-rounds=4` (M-9 authorized)
  - `#365` `agent=mx-feature model=pro fix-rounds=3` (2 pre-reconcile + 1 reconcile M1)
  - `#437` `agent=mx-feature model=pro fix-rounds=1`, `#346` `agent=mx-feature model=pro fix-rounds=1`
  - `#424` `agent=mx-feature model=pro fix-rounds=3` (`mx-autonomous` Round-3 plan + fresh `mx-feature`, plus 1-line CI `caplog` filter)
- **Pre-existing / Info parked for owner:**
  - `rv_book._unread_note` quadratic scan (`#437` review, M-22)
  - `credit_snapshot.py:3098` unsanitized `file` in `market_sheet` (`#424` review, `probe_07`)
  - `credit_snapshot_model.py::_Builder._assemble` `LTM FY2025` `Model output` vs `primary.unit` Info note
- **Not verified:** live/slow pytest suites excluded from PR CI (`-m "not live and not slow"`), local `HOME`
  logins/environment state outside clean `env -i` runs, macOS-skipped non-UTF-8 APFS test (`test_rv_desk.py:972`),
  `test_cpos_launch.py:4584` (`CPOS_RETAINED_DIRECT_RUN` unset), Windows-native NTFS junction/`PureWindowsPath` execution,
  live provider/OpenFIGI calls, browser visual rendering of preview HTML, and desktop Excel/LibreOffice recalculation of
  generated `.xlsx` files.

## 2026-12-06 — Credit Intelligence Slice 1 Milestone (`S1.0a`–`S1.6c`, `feat/ci-s1-6c-milestone-polish`, candidate `a5b0ee797`, base `origin/main` `f96681886`)

- Scope: Offline synthetic verification (USD 0 live provider spend; `BAMLC0A0CM` OFF by default). Covers Signal v12 schema, vendor-email entitlement/revocation (`Vendor login`), 7-column `MarketTable`, server-backed feed window/market filters, watchlists/Coverage authz, Briefings (`Pulse`, `Focused Research`, withheld revocation), CP-OS provenance purge, and live `policyEpoch`/AI-on pagination reconciliation.
- Real-browser Chrome & Impeccable proof (`http://127.0.0.1:8742/signal` on candidate `a5b0ee797`, browser subagent `2aff2a1a`): **EX-1 PASS** (CreditSights summary + `Vendor login` + `target="_blank" rel="noopener noreferrer"`; S&P excerpt-OFF headline + `Vendor login` + no summary paragraph), **EX-2 PASS** (7-col `MarketTable` sticky `Series` at `1024px`, `US HY OAS`/`EUR HY OAS`/`US 10Y`/`US 10Y-2Y`, verbatim ICE notices; `GET /signal/api/feed?view=latest&window=1Y&market=CLOs` returns HTTP 200 `total_matching=1` with 9-month CLO story), **EX-3 PASS** (`Weekly Credit Pulse` with CreditSights `Vendor login` + SEC EDGAR + Market Backdrop link + `0` tables; `Private Credit Covenants Focus` `"Nothing material"` + `lanes_status`; `Revoked Vendor Audit Briefing` withheld with `0` withdrawn bytes; Focused Research public-search warning + private scope disabling `"Shared"`). `0` console errors, `0` HTTP `>=400`, `0px` horizontal overflow across `1024x768`, `1280x800`, and `1440x900` in Light, Dim, and Dark themes.
- Gates & reviews: `quality_gate --base origin/main` 0, `--checks security` 0, `lint-imports` 5/5, `gitleaks` 0, `82/82` Signal Vitest (`1,405` tests) + `173` targeted R3 Signal UI tests, `fallow@3.51.0` 0, `npm run build` 0. Final scoped milestone re-review (Codex B `gpt-6.2-astra @ high`, standard speed): **PASS** (`0H/0M/0L/0I`).
- Not verified: Paid live provider calls, real vendor inbox polling, and full weekly CI suite (`--slow`). Shell left-rail pin/hover dismissal after Account menu noted as minor non-blocking UX item.

## 2026-12-04 — Audit S6: the pinned portfolio template is read from its holdings sheet (#417, `fix/audit-s6-portfolio-template`, merged `9ce8865e1`)

- Scope: E-ST-09. The 8-sheet template is read from `Holdings_Detail` (`pct_nav` as weight; as-of from Mandate, else a single Exposure_Summary date). Two portfolio workbooks read together are refused, not mixed (D244). The template sheet is read whole, so blank rows between positions are skipped. Cells right of the last header are not read (`docs/templates/README.md:21-22`). Non-template workbooks are unchanged.
- Fidelity: a CLO portfolio replaced with the template shows "As of 2026-05-29 · 5 positions" (browser); stored values equal their cells.
- Gates: four portfolio test files 322 passed; quality gate 0; review probes `beyond_header`, `edges`, `pm2_blank_rows_two_readers`, `width_edges`, `red_check` exit 0.
- Reviews: `mx-precise` PASS; `mx-adversary` M1 (mixing) fixed, re-review PASS; finish step 2 no High or Medium; pre-merge `mx-architect` F1 (blank rows truncated) fixed; its re-review found R1 (cells right of the header became a position), fixed via an `mx-autonomous` plan and a fresh `mx-feature`, Opus re-review PASS; `/code-review` and `/security-review` no High or Medium (PR comment at `04221b435`).
- Ledger: `S6.1: agent=mx-feature fix-rounds=3 gates-first-pass=y`.
- Not verified: a workbook saved by Excel; the export path right of its header; par typed as text ("1e7") reads as missing; the fallback as-of ignores the date-order setting; `facility_id` not read as an identifier; header cells holding formulas with no cached value; full suite (weekly CI) and Windows CI.

## 2026-12-04 — Audit S10: Credit Snapshot file name, scope limits and 15-digit numbers (#415, `fix/audit-s10-workbook-delivery`, merged `9a488e427`)

- Scope: E-DL-02 download name `credit-snapshot-<issuer_id>-<as_of>.xlsx` (a late workflow-read failure is logged and falls back); E-DL-06 existing output folder exits 2 with one line; E-DL-03 scope limits under the reader rule; E-DL-04 computed cells written as numbers rounded to 15 significant digits, half-even (D144), Sources keeps exact text. Module-written figures are never rounded.
- Fidelity: base vs candidate cell dump of the three fixture cases identical; on the stressed model 7 cells text to number, each equal to an independent `Decimal.quantize` oracle (`p2_dump.py`, `p2_compare.py` exit 0).
- Gates: S10, fidelity and formulas 235 passed; workbook and snapshot 545 passed; `test_react_frontend -k "snapshot or deliverable or workbook"` 31 passed; quality gate 0. Mutation: 20 mutants, 16 killed, 2 equivalent, 2 justified (thousands-comma formats, none in any workbook row).
- Reviews: `mx-precise` per task PASS; `mx-adversary` S10.3 FAIL, fixed, PASS; finish step 2 PASS; pre-merge `mx-architect` one Medium (a test patched `workflow_run` globally) fixed, Opus re-review PASS; `/code-review` and `/security-review` no High or Medium.
- Ledger: `S10.1: agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `S10.2: agent=mx-feature fix-rounds=0 gates-first-pass=n`; `S10.3: agent=mx-feature fix-rounds=1 gates-first-pass=n`.
- Not verified: the workbook opened in Excel (no LibreOffice; cells checked by hand evaluation); a rounded median can draw whole (`675`, stored value unchanged; owner list); main's 500 on an OSError reading `workflow.json` (owner list); a 16-digit whole number in a General cell may draw in scientific notation (stored value right); a live download header; a real retained run.

## 2026-12-04 — Audit S8: compact period labels on Overview, Forecast span and Financial foundation (#413 merged `85f7d1fbf`, #414 merged `287156035`)

- Scope: E-RP-08, display only, under the period exception in `docs/rulings/2026-11-30-redo-review.md`. Draw sites use compact periods (`FY2026` to `FY26`); the Forecast span compacts each end, with an en dash when both are forecast (`FY25E–FY28E`), else an arrow. Keys, comparisons, drawer notes and gap reasons keep the written period. #414 also tightens two test negatives (`/FY(20)?24/`).
- Fidelity: Impeccable finish review PASS on Overview structure, Forecast span, Foundation tiles, drawer and Evidence at `203d707a9`; split check: both parts together equal that tree merged onto main. `proof:connected` 2/2 (Chrome, Edge) on #414's head `2945c8871`, run by the coordinator after the debt-label key moved to `FY26` (not in the PR bodies).
- Gates: vitest `report` and `visuals` 422 files, 4780 tests; tsc, eslint, prettier, quality gate 0.
- Reviews: `mx-precise` PASS on S8.1 and its fix rounds; finish step 2 PASS; pre-merge `mx-architect` PASS; `/code-review` one Medium (the joined span compacted to "LTM FY28E") fixed in round 3 via an `mx-autonomous` plan and a fresh `mx-feature`, Opus re-review PASS; `/security-review` not run (display only).
- Ledger: `S8.1: agent=mx-feature fix-rounds=3 gates-first-pass=n`; `S8 Low1: agent=mx-scaffold fix-rounds=0 gates-first-pass=y`.
- Not verified: restated and original columns of one year compact to the same label (owner list); the compacted "Forecast years" basis value has no unit test (browser only); a browser run on the split heads (Impeccable ran on `203d707a9`); full web suite (weekly CI).

## 2026-12-04 — Audit S16: Coverage report state reads Unverified as the Library does (#381, `fix/audit-s16-coverage-state`)

- Scope: candidate `885838486` (head `88583848649`), stacked on #378 (S11) at `545aa193a`; open, not merged. Coverage "Report state" reads Unverified for a published run whose publication is not verified (D194, carrying owner D146); `run_state` in `react_frontend/coverage.py` follows the Library's order; the filter offers Delivered, Partial, Unverified, Test preview. The parity pin in `tests/test_screens_parity_round.py` is re-keyed from "Delivered" to "Unverified" for a not-verified record, as D194 requires. Merge order: after #377 (S1) and #378 (S11).
- What changes for existing users: A screen saved with "Delivered" no longer matches unverified runs until "Unverified" is added to it, and such a screen with membership alerts will report those issuers as having left, once, at its next evaluation. Saved screens need no migration.
- D211 context: this PR alone carries the Coverage "Unverified, not Delivered" fix; it was removed from #384. The quality-loop D-WCV-015 tests pass at `88583848649`: 4 pytest, 52 vitest (run in a scratch copy).
- Reviews: `mx-precise` spec PASS, quality PASS, red at base confirmed; finish step 2 no High or Medium; browser filter list MATCH on a real server (listing checks route-intercepted); pre-merge `mx-architect` PASS, Lows parked; `/code-review` no High or Medium, one Low; Impeccable FIX on merge order only.
- Ledger: S16.1 `agent=mx-feature fix-rounds=0 gates-first-pass=n`.
- Not verified: a real unverified run end to end (no ordinary path produces one); Library and Coverage side by side in one app; `coverage/membership.test.ts` (fails to load at base, fixture path); the full web suite (weekly CI); gate exit codes (the PR body states none).

## 2026-12-04 — Unknown addresses show "Page not found"; one Coverage screen per save (#360, `claude/production-scale-local-testing-f999aa`)

- Scope: production-scale local test on stress-harness synthetic data (7 accounts, ~11.7k Signal stories, 24 run folders, 150-run index; real `web/dist`). F4: a signed-in browser GET no route answers (Accept `text/html`, outside API, asset, `/library/` and `/auth/` paths) gets 404 with the app page, so "Page not found" draws; JSON and file 404s and the auth gate unchanged. F8: Coverage "Save screen" sends one request per pending save. Candidate `53e02b27d`, base `2cb67cb4f`.
- Fidelity (presentation change): browser on the candidate as reader, analyst and admin: `/nope`, `/covrage` draw Page not found (HTTP 404); JSON Accept keeps JSON 404; signed-out stays 401; double-click Save screen adds one screen; every app route 200 per role; permission matrix unchanged. Impeccable on both states: no material issue.
- Gates: pytest `test_react_frontend`, `test_auth_deny_by_default`, `test_auth_gate` 165 passed; quality gate `--base 2cb67cb4f` 0; vitest Coverage 879 passed; tsc, eslint, prettier 0.
- Reviews: tests first; `mx-precise` PASS per fix; `confidence-review` no defect; `/sweep refactoring discover changed-update` no defect; pre-merge `mx-architect` (Fable 5.2, fallback review) PASS, one Low (`/sign-in` with sign-in on and no Entra, test-only configuration), fixed in `a543292c7` with the four `/code-review` nits (exclusions derived from `STATIC_DIRS`/`STATIC_FILES`, case-insensitive Accept, a name typed during a pending save kept, plain-404 test asserts the JSON body); `/security-review` no High or Medium.
- Ledger: `F4 unknown address page: agent=mx-feature fix-rounds=0 gates-first-pass=y`; `F8 Coverage save guard: agent=mx-scaffold fix-rounds=0 gates-first-pass=y`.
- Parked: Lows (Admin copy, Signal badge counts, palette focus); owner decisions (`/admin` by URL for non-admins, Signal comment links, signed-out unknown address 401).
- Not verified: the full suite (weekly CI); Entra sign-in and `/auth/*`; paid Submit/Resume; external fetches; `adversarial-reviewer` personas.

## 2026-12-04 — Three flaky web tests made deterministic (C2-002, K7, C3-012; `claude/confident-elgamal-6d65d1`)

- Scope: test-only, 3 files. Base `main` `3f5baf14a`. CI `web tests shard 2` failed at random on #332, #359, #360, #383, #387, #388 and #400. C3-012 (`report.auditFollowups`): `useReportTitle` writes the title in a passive effect; the test now awaits it as C1-014 does (reproduced 1/50 reading `Credit OS`). C2-002 (`ConnectedApp.leaving`): `useStepHistory` pushes a step's history entry in a passive effect, so Back could run first (reproduced 1/50, state `context` on the review sheet, CI's error); `atEntry(place)` waits for `history.state` before all ten Back/Forward calls. D231: test-side fix, no product change (the effect flushes long before a user can press Back). K7 (`ConnectedApp.options`): 5 s timeout, not a race; six whole-form label queries were ~1 s of ~2.7 s; scoped to the "Issuer market values" region, ~35% faster locally, same labels, values and expectation.
- Gates: 50 repeats (`{ repeats: 49 }`, removed) of C3-012, both C2-002 tests and K7 pass at load average 80-250; the three files pass (102 tests); `npm --prefix web run lint`, `typecheck`, `format:check` 0. Reviews: `/advisor` (plan amended); `mx-precise` PASS (one Info: region scoping drops an incidental label-uniqueness check); pre-merge `mx-architect` (Fable 5.2, fallback review, skill not invocable) C3-012 and C2-002 PASS, one Medium on K7: the K/B group's shared setup still runs 2-4 s on CI (pre-fix B2 4.3 s, K4 4.2 s), so a timeout can move to a sibling. Fix round stopped with no change: the profile shows the shared cost is per-step render and fetch work, not query breadth (a scoped variant gave 4%, inside noise). Medium open to the owner; the evidence is this PR's shard 2 durations.
- Ledger: `flaky C3-012: agent=mx-scaffold fix-rounds=0 gates-first-pass=y`; `flaky C2-002: agent=mx-feature fix-rounds=0 gates-first-pass=n` (first whole-file run hit an unrelated CleanShell timeout); `flaky K7: agent=mx-feature fix-rounds=0 gates-first-pass=y` (the stopped round fixed nothing, so it is not counted).
- Parked (pre-existing, owner): `StartRun.history.test.tsx:86,95` Back without waiting for the entry; 60 ms `settle()` before "Forward does not move" in the leaving file can false-pass; synchronous title checks in `ConnectedApp.reportLoadingTitle.test.tsx:29,37` and `ConnectedApp.leaveReportTitle.test.tsx:34`; the leaving file's CleanShell keyboard test (10 s `findByText` in a 5 s test); `Notifications could not read /connected/activity` noise from `StartRun.auth.test.tsx`.
- Not verified: CI shard timings on this PR; the full web suite; a real browser (no product change); `confidence-review` beyond the two reviews, `rewrite-tournament` (test-only tweaks) and `/sweep refactoring discover changed-update` were not run.

## 2026-12-04 — Audit S5: run-start service entry point, local user, no-cost dates, unread documents (#390, `fix/audit-s5-start-service`)

- Scope: merge `27e3a7ff7` landed on `e51b4a872`, candidate `e51e4e249` as merged (branch point `2cb67cb4f`). `python -m deploy_workflow.run_start` stops on Ctrl-C with no traceback; `--local-user` with no analyst name prints one line and the server starts; a no-cost test defaults to a supported case date and its refusal names the supported dates and four walkthroughs; `/connected/admin/market` answers PATCH, PUT, HEAD and OPTIONS with 405 and `Allow: GET, POST`; the reading reply lists `unread` by the launcher's own extractor (owner D188). Errors fixed: E-ST-04 (service part), E-ST-06, E-ST-07, E-ST-11 (service part), E-CV-06, E-ST-14 (server half).
- Answer-key change (CV-069): `tests/test_auth_deny_by_default.py` now expects the market route's own answers for those four methods on that one path (401 with no session, 403 for a non-admin, 405 for an Admin) and spies `_market_request` so a gate bypass fails the key; every other row unchanged. Ruling: `docs/rulings/2026-12-04-market-route-other-methods.md`.
- Reviews: `mx-precise` PASS S5.1-S5.5; PR390 review M1 (the spies did not see the market route, so a bypass passed; probe `probe_gate_bypass_logged.py`) fixed in `4bddaad10`. Finish step 2 no High or Medium. Pre-merge `mx-architect` on `39ec7b9f8`: one Medium (entry-point test temp root over 80 characters), fixed in S5.6 `648626d94`, PASS. `/code-review` no High or Medium, three Lows to the end batch; `/security-review` no High or Medium. The PR manager's `mx-adversary` on `4bddaad10` (relayed by the PR manager, not independently verified): 0 High or Medium, 900-request market matrix, 3 gate mutants caught.
- Ledger: S5.1 `agent=mx-feature fix-rounds=0 gates-first-pass=n`; S5.2 `agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; S5.3 `agent=mx-feature fix-rounds=0 gates-first-pass=n`; S5.4 `agent=mx-feature fix-rounds=0 gates-first-pass=n`; S5.5 `agent=mx-feature fix-rounds=0 gates-first-pass=y`; S5.6 `agent=mx-scaffold fix-rounds=0 gates-first-pass=y`; `PR390-fix (deny-by-default key, CV-069): agent=mx-feature fix-rounds=1 gates-first-pass=n` (the quality gate flagged PLR0911 once; the round fixed review M1, the spy gap, at 4bddaad10); `#390 ruling doc: agent=mx-architect fix-rounds=0 gates-first-pass=y` (e51e4e249).
- Parked: a scanned PDF with no text layer still refuses the whole reading (owner D201); Lows (trailing-slash market path, ordered-tuple hint check, possible SIGINT-loop flake) to the end batch.
- Not verified: `GET /api/submissions/<id>/reading` over a live server; real scanned or OCR PDFs; the page side of E-ST-04 and E-ST-14 (S3, S3b); Windows; the full Python suite (weekly CI); the PR manager's `mx-adversary` run (relayed, not independently verified); gate exit codes (the PR body states none).

## 2026-12-04 — Audit S9.5: resumed runs read their chain's run kind (#393, `fix/audit-s9-run-kind-chain`)

- Scope: merge `3f83621ca` landed on `3f5baf14a`, candidate `4ebecd4c2` as merged (the PR manager's main-merge on the owner's word, CI 16/16; code head before it `b5fddecd9`), stacked on #389. A resumed run reads the run kind its whole resume chain shows; mixed, cyclic, missing, linked or unreadable chains keep the recorded value and log the folder name only. One rule, `library_index.chain_execution`. Error fixed: E-DL-08c (owner D195); closes the S9.4 adversary H1.
- Reviews: `mx-precise` PASS (two Lows); `mx-adversary` FAIL on M1 (an earlier run not checked as the same run), fixed in one round, 30-mutant audit, re-review PASS. Finish step 2 no High or Medium. Pre-merge `mx-architect` PASS (L-1 fixed in S9.6, L-2 parked). `/code-review` two Mediums closed without code change after tracing; `/security-review` no finding.
- Ledger: S9.5 `agent=mx-feature fix-rounds=1 gates-first-pass=y`.
- Not verified: a real provider run and the real `HandoffPlan` delivery path beyond the chain tests; Library build time for long real logs across a chain (no depth cap, parked); browser; Windows; the full Python suite (weekly CI).

## 2026-12-04 — Audit S4: standing portfolios on a fresh root and in a no-cost test (#387, `fix/audit-s4-start-portfolios`)

- Scope: merge `da470bbc8` landed on `fb1d1c2e0`, candidate `6a19449d4` as merged (branch point `2cb67cb4f`). On a fresh root the Documents step shows no stale warning or failed-fetch line and makes no fetch request on open; in a no-cost test the index portfolios read "A no-cost test fetches no holdings." with no Fetch; the comparison note names only the optional columns the file lacks; `proof:connected` checks this page. Errors fixed: E-ST-01, E-ST-09c (E-ST-09b not reproduced; its test stays as a guard). Unused `ensureStandingPortfolios` export removed; the `/ensure` route is retired in the end batch (D196).
- Reviews: `mx-precise` PASS (S4.1 follow-up; S4.2-S4.3 scoped re-review no findings). Finish step 2 no High or Medium. Impeccable FIX (M1 evidence, M2 no-cost Fetch enabled), both fixed and re-checked. Pre-merge `mx-architect` on `b417e5d8f` PASS. `/code-review` no High or Medium, five Lows to the end batch; `/security-review` not run (no sensitive code).
- Ledger: S4.1 `agent=mx-feature fix-rounds=0 gates-first-pass=n`; S4.2 `agent=mx-feature fix-rounds=0 gates-first-pass=y`; S4.3 `agent=mx-feature fix-rounds=0 gates-first-pass=n`.
- Not verified: the server-side synthetic refusal path; the no-cost note under the paid-preview path; the cause of one `test:scripts` exit 1 that did not reproduce; Windows; `start/loading.test.tsx` (fails identically at `main`); the full web suite (weekly CI).

## 2026-12-04 — Audit S9: a synthetic run is never labelled Model provider (#389, `fix/audit-s9-run-kind`)

- Scope: merge `fb1d1c2e0` landed on `fa6fa6bed`, candidate `9eebb1410` as merged (branch point `2cb67cb4f`). A run with no provider call reads "Synthetic test" on the Library index and module rows, the workbook Snapshot "Run kind" cell and Sources row, and the delivered limitation words; real runs read "Model provider" as before. One rule, `library_index.synthetic_run`; a missing or unreadable log is never synthetic and is logged; nothing recorded is rewritten. Errors fixed: E-DL-08, E-DL-08b.
- Reviews: S9.1 `mx-precise` and `mx-adversary`, two fix rounds, re-reviewed; S9.4 `mx-precise` PASS, `mx-adversary` H1 (resumed runs) fixed in #393. Finish step 2 no High or Medium. Browser MATCH. Pre-merge `mx-architect` on `20ec2b841` PASS. `/code-review` one Medium (real call log over 1000 lines refused), fixed in S9.7 `9eebb1410`, Opus re-review PASS; `/security-review` no High or Medium, two Lows to the end batch.
- Ledger: S9.1 `agent=mx-feature fix-rounds=2 gates-first-pass=n`; S9.2 `agent=mx-scaffold fix-rounds=0 gates-first-pass=y`; S9.3 `agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; S9.4 `agent=mx-feature fix-rounds=0 gates-first-pass=n`; S9.7 `agent=mx-feature fix-rounds=0 gates-first-pass=n`.
- Not verified: a very large real call log (parsed in full per Library build; 64 MiB file limit applies); resumed runs (#393); the server-mode report chip (parked Info); Windows; the full Python suite (weekly CI).

## 2026-12-02 — `/dev` hosts xloop as a stage (`claude/dev-xloop-stage`)

- Scope: docs only. `AGENTS.md` one line (200/200); dev-coordinator spec contract item 5 (`xloop: yes/no` on the card) and `### xloop stage` (plan review by the two non-host vendors in place of `/advisor`, code inspection by Claude or Codex before the integrated review, ledger reviewer attempts within the worker ceiling, card routes only, separate CLI launch accepted per run, excluded from reviewer-route experiments). `.claude/commands/dev.md` and `.agents/skills/dev/SKILL.md` restate none of these rules and are unchanged. D13: xloop names no Fable medium route; Claude calls use the card's `mx-*` routing.
- Gates: `tests/test_repo_rules.py` 33 passed; both `CLAUDE.md` drift checks 0. One `mx-feature` docs review PASS (`0H/0M/3L`, Lows parked: mixed-vendor build inspector, explicit no-change sentence, approval scope of a consolidated plan). Ledger: `agent=coordinator(docs) fix-rounds=0 gates-first-pass=y`.
- Not verified: xloop itself (not installed); `tools/dev_ledger.py` accepting a CLI-launched reviewer attempt from `codex exec` or `agy -p`.

## 2026-12-03 — CP-4 refuses a threshold number split by a space, mark or invisible character (#347, `fix/cp4-split-threshold`)

- Scope: V4-Q-04 follow-up after owner D80. `_SPLIT` in `parse_threshold` and `_schedule_issues` refuses five split forms (`4 . 50x`, `4·50 to 1·00`, `5<ZWSP>.0x`, a split numerator or denominator) with reason `split` instead of reading 50 or 0.0; ordinary grid rows, list numbering and sentence ends read as on main. Low batch `bed454097`: ordinary joins read again, quarter and fiscal-year apostrophes read, `4'50x` and similar refused; forms that could be a split decimal (`2. 10 to 1`, `Year 1•5x`) refused by design; `4 .50 to 1.00`, `4-50x`, `4 · 50x` and similar still read, as refusing them would refuse ordinary rows.
- Candidate re-verified against `main` `5f604d249` (with #344 and #345) through merge `b248fcb07`; `fa282d2b4` calls main's renamed `sentence_context`; one test variant dropped as main now reads it (D105). Answer keys `rv_q04_grid_rows.py` and `p4_v4q04_residual_misread.py` exit 0; three CP-4 test files 294 passed; `-k "cp4 or covenant or legal or threshold or headroom"` 680 passed; quality gate 0.
- Reviews: tests first (27, then 12 for the Low batch, failed on unmodified code); `mx-precise` PASS after one Medium per task, each fixed in one round; `confidence-review`; `/sweep refactoring discover changed-update` no defect; pre-merge `mx-architect` (Fable 5.2, fallback review) PASS.
- Ledger: `cp4-split-threshold task 1: agent=mx-feature fix-rounds=2 gates-first-pass=y`; `cp4-split-threshold task 2 (Low batch): agent=mx-feature fix-rounds=1 gates-first-pass=y`.
- F2 (PR manager and `mx-adversary`, Medium): after the main merge the sentence-wide split check read text with invisible characters removed, so a whole-sentence quote with a tail `threshold_text` was accepted (`5<ZWSP>.0x` text `.0x` read 0.0). `9f72938a6` also checks the raw quote, as before the merge. Third round: `mx-autonomous` plan, fresh `mx-feature`; tests first (5 refused, 5 ordinary rows still read); PR manager probe rows 1-5 refused; six CP-4 files 321 passed, `-k` selection 690 passed, gate 0; scoped `mx-adversary` PASS (0 wrong figures in 155,960 swept rows; 8,500 ordinary variants differ from the pre-merge head on none). New refusals accepted by the coordinator (D111, fail closed): a quote holding `1.<ZWSP>50`, a mark right after a digit, and an invisible character in place of the space between two numbers in a grid cell (`Q4'25<ZWSP>5.00x`). Ledger: `cp4-split-threshold task 1 F2 (third round): agent=mx-autonomous,mx-feature fix-rounds=3 gates-first-pass=n`.
- Parked: two pre-existing sweep Lows; the still-read split forms above; F1 control characters (any Cc, alone or mixed with a format character, e.g. `4<ZWSP><DEL>.50x` reads 0.50); F3 and F4 (lookalike marks, spaced commas). Owner list (pre-existing): F5 `.50x` cut to `50x` reads 50 on main; unassigned invisible code points (U+2065, U+FFF0–FFF8, U+E0000 block) are not treated as invisible.
- Not verified: the full suite (weekly CI); real issuer quotes; analyst-visible headroom in a browser; `adversarial-reviewer` personas (not callable from the agent); `/security-review` (not run by the session).

## 2026-12-03 — Swarm loop sweep: #339–#345 land through one merge of #345 (`claude/sweep-integration`)

- Scope: area PRs #339 owners, #340 delivery, #341 research, #342 signal, #343 devtools and #344 engine; #345 merges their fixed heads with 13 integration items and an 11-commit Low batch. Candidate `852c399f2`, base `origin/main` `86ac2e524`. Owner rulings: D93 (#339–#344 land through one merge of #345), D94 (the sweep coordinator writes this entry). The PR manager merges on the owner's word.
- Pre-merge `mx-architect` `adversarial-reviewer` (Opus 5.5 xhigh, Fable limit): #339–#343 PASS, Lows and Infos parked. #344 FAIL (H1, M2): V4-Q-04 removal cherry-picked as `da62425b2` (D77), V4-Q-01 `73da104f5`, V4-R-22 CP-4 screen reverted to main's `defd0d581` (owner D78); `mx-precise` PASS twice. #343 T1-Q01 `dev_ledger charge-held` exit (owner D79, `ce9bc0c0f`, `314d6556b`): `mx-adversary` round 1 one Medium, fixed; round 2 PASS. #345 one Medium (V4-Q-04): owner D80 keeps the removal; main's split-threshold misread is a separate follow-up (#347, recheck after this merge). `/code-review` on all seven PRs: no important finding. `/security-review`: none.
- Gates on `852c399f2`: quality gate code and imports exit 0; the 6 reviewer probes exit 0; 2,032 sweep, dev and CP-4 tests pass. PR manager: CI run 47117473252 green; browser tests 15 pass, 2 fail (GBP/CHF, the same on main, D86).
- Ledger #339 owners (48): `Q-01 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-12 agent=mx-feature fix-rounds=3 gates-first-pass=y`; `Q-16a agent=mx-feature fix-rounds=2 gates-first-pass=y`; `R-03 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `R-01 agent=mx-scaffold fix-rounds=2 gates-first-pass=y`; `R-05 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `R-10 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `O-01 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `P03-R-001 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P03-R-006 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P03-R-009 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P03-R-018 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P03-R-003 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P03-R-004 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P03-R-005 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P03-R-012 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P03-R-011 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P03-R-017 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P03-R-016 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P03-R-019 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q25 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `Q17 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `Q18 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `Q19 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `Q21 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `Q33 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q20 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q02 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q28 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `Q22 agent=mx-scaffold fix-rounds=0 gates-first-pass=y`; `Q23 agent=mx-scaffold fix-rounds=0 gates-first-pass=y`; `Q24 agent=mx-scaffold fix-rounds=0 gates-first-pass=y`; `Q02-residue agent=mx-feature fix-rounds=0 gates-first-pass=n`; `F34 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `F35 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `F37 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `G39 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `G40 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P05-Q19 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P05-Q20 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P05-Q21 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `P05-Q24 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P05-Q12 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P05-Q28 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `P05-R01 agent=mx-scaffold fix-rounds=2 gates-first-pass=y`; `P05-R02 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `P05-R03 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P05-R04 agent=mx-feature fix-rounds=1 gates-first-pass=n`.
- Ledger #340 delivery (38): `P09-Q03 agent=mx-scaffold,mx-feature fix-rounds=2 gates-first-pass=y`; `P09-Q14 agent=mx-scaffold,mx-feature fix-rounds=2 gates-first-pass=y`; `P09-Q13 agent=mx-feature,mx-scaffold fix-rounds=2 gates-first-pass=n`; `P09-Q15 agent=mx-scaffold fix-rounds=1 gates-first-pass=n`; `P09-Q18 agent=mx-scaffold fix-rounds=1 gates-first-pass=n`; `P09-R01 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-R03 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R04 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R05 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R07 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R08 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R09 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R11 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-R12 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-R16 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-R19 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R21 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R22 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R06 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R17 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R14 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-R15 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-O01 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-O02 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-O03 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-O04 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-01 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q-05 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-06 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-07 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-08 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q-10 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-22 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q-24 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q-25 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-30 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `R-05 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `O-02 agent=mx-feature fix-rounds=1 gates-first-pass=y`.
- Ledger #341 research (24): `P13-Q02 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q05 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q06 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q07 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q08 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q10 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q11 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q12 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q14 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q23 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q24 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P13-Q25 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q26 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-R01 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-R03 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-R09 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-R04 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P13-R05 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P13-R06 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P13-R07 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P13-R18 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P13-R19 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P13-R17 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-R11 agent=mx-feature fix-rounds=1 gates-first-pass=n`.
- Ledger #342 signal (18): `Q-002 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-029 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `R-001 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `R-006 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `R-008 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `R-004 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `R-009 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `R-010 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `R-011 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q22 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q11 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q30 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q31 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `Q33 agent=mx-scaffold fix-rounds=2 gates-first-pass=n`; `Q35 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `Q36 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q37 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `Q39 agent=mx-feature fix-rounds=1 gates-first-pass=y`.
- Ledger #343 devtools (13): `T1-Q01 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `T1-Q02 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `T1-Q03 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `T1-Q04 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `T1-Q26 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `T1-Q27 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `T1-Q28 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `T1-Q29 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `T1-Q30 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `T1-Q35 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `T1-Q36 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `T1-Q37 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `T1-Q01 pre-merge agent=mx-feature fix-rounds=2 gates-first-pass=n`.
- Ledger #344 engine (57): `V2-Q01 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V2-Q20 agent=mx-scaffold fix-rounds=1 gates-first-pass=n`; `V2-Q09 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V2-R27 agent=mx-scaffold fix-rounds=1 gates-first-pass=n`; `V2-O01 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V2-O02 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V2-O03 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V2-O08 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V2-O09 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V2-O10 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V2-O11 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V4-Q-01 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V4-Q-02 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V4-Q-04 agent=mx-feature,mx-autonomous fix-rounds=3 gates-first-pass=y`; `V4-Q-05 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V4-Q-12 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V4-Q-15 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V4-Q-17 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V4-Q-18 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V4-Q-19 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V4-Q-22 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V4-R-05 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V4-R-07 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V4-R-21 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V4-R-26 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V4-R-22 agent=mx-feature,mx-autonomous fix-rounds=3 gates-first-pass=y`; `V4-R-25 agent=mx-feature,mx-autonomous fix-rounds=3 gates-first-pass=y`; `V4-R-27 agent=mx-feature,mx-autonomous fix-rounds=3 gates-first-pass=y`; `V4-O-01 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V5-Q09 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q10 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q11 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q12 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q13 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q14 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q17 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q18 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q19 agent=mx-feature,mx-scaffold fix-rounds=2 gates-first-pass=y`; `V5-Q20 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q21 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q22 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V5-R09 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-R01 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V5-R02 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `V5-R03 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-R04 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q01 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-R05 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-R07 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-R08 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-O01 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-O03 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-O04 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V5-O05 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V4-Q-04 pre-merge agent=cherry-pick fix-rounds=0 gates-first-pass=y`; `V4-Q-01 pre-merge agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V4-R-22 pre-merge revert (D78) agent=mx-feature fix-rounds=0 gates-first-pass=y`.
- Ledger #345 integration (13): `V4-Q-04-out agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P04-Q04-Q05 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P09-Q04 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P10-R-11 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `P16-Q29 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `T1-Q38 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `T1-Q41 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `T1-Q42 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V2-Q36 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `V2-R22 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V5-Q04 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P04-Q29 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `P04-Q27 agent=mx-feature fix-rounds=3 gates-first-pass=n`.
- Ledger Low batch (`35629eecc`..`ab9640816`): `LOW-1 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-3 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `LOW-4 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `LOW-5 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-6 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-7 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-8 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-9 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-10 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `LOW-11 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-12 agent=mx-feature fix-rounds=0 gates-first-pass=y`. LOW-2 skipped: folding cp8 `_invisible` and `_without_cf` into `screen_texts` would edit a P04 answer-key test.
- Pre-merge fixes after the PR manager's review (owner D98, D99, D100, D102), on `claude/sweep-integration`:
  - D98 V2-Q01 `dc3893809`: `FY2025/26 - 12M`, `FY2025/26 - 12 months`, `2025-26 / 52 weeks` and `FY2025/26 / 4Q` read 2026 again, as on main; `_TWO_YEARS` now refuses only a directly attached continuation. Test red then green; PR manager probe `fy_probe.py` 1 -> 0; `mx-precise` PASS (one Low parked). Ledger: `V2-Q01 pre-merge (D98) agent=mx-feature fix-rounds=1 gates-first-pass=y`.
  - D99 T1-Q01 `996897f57`: a provider cost reported after `charge-held` raises the booked cost and, for a settled or accepted attempt, its settled total (D100); a settlement at or below an owner charge is treated as settled and the gateway returns the response. Round 3 from an `mx-autonomous` root-cause plan; `mx-adversary` FAIL (M1: accepted attempts not raised); round 4 allowed by the owner (D102); scoped `mx-adversary` re-review PASS (two-thread race, all orderings converge, 5 mutants caught). PR manager probe `p1_charge_held_inflight_overrun.py` 1 -> 0; 283 tests in 22 T1/dev files pass; gate 0. Ledger: `T1-Q01 pre-merge (D99) agent=mx-autonomous,mx-feature fix-rounds=4 gates-first-pass=n`.
- Fix rounds: T1-Q01 reached 4 rounds in all (pre-merge D79 two, D99 two), a process breach the owner allowed (D102). No other line is above 3.
- Display fidelity on the candidate:
  - Candidate: `claude/sweep-integration` at `852c399f2` (holds #339–#344 heads 314d6556b, defd0d581 and the area PRs); base `origin/main` 86ac2e524.
  - Browser proof: `npm --prefix web run proof:connected` exit 0, Google Chrome and Microsoft Edge both pass
    (Northbridge synthetic run, all five views, Forecast run charts against their owning module and Evidence link;
    screenshots in `proof-artifacts/`). A first run lost Chrome to the 15 s service-start timeout; the re-run passed.
  - P10 R-05 and R-11 (carrying values): scratch copy of the retained TDG run (`final-workflow/runs/cpos-tdg-model-001`,
    read only; owner D87), CP-1 register cell `carrying 8,642` changed to `carrying 8,64,2`, forecast binding updated in the
    copy, `derived.debt_register` set to T4.18, delivery re-run at no cost (`python -m deploy_workflow.handoff_delivery`).
    Base copy: Model FY2024 senior secured debt 20,020 and leverage 4.80x; library `secured_debt` 20,020 (they agree).
    Broken copy: both Model cells a GAP, inspector "Missing — A required secured row has no carrying value"; library
    `secured_debt` None (no multiple drawn). Model page browsed at 1280 px in the in-app browser.
  - Impeccable critique (dual agent) of the Model gap state and the proof's Forecast and Evidence screenshots: 21/40.
    Detector: gap and base pages identical at 1280x800 and 1440x900 (36 and 45 findings, all pre-existing); report
    source scan clean. No regression attributable to the change. Pre-existing design findings (gap spelling, unstable
    G ids, reason does not name the row) are parked by the owner (2026-12-03).
  - Not verified in a browser: P09 Q13 and Q15, P10 Q-25 and Q-30 row triggers (the proof covers those pages only on
    ordinary inputs), P16 Q11 (Signal digest rail mark), V4-Q-15 (duplicate facility names), V2-Q09 (pro forma
    stand-in gap), V5 R04 ("-0" text); fast tests and probes are their evidence. The TDG library page itself (the run is a
    retained replay, which the library does not list).
- Parked for the post-phase batch: pre-merge Lows and Infos; D98 Low (`FY2025-26-12M`, `2025/26/4Q`, `FY2025/26-4Q` read 2025, as since the original V2-Q01 change); D99 Lows (`record_overrun` can raise a provider-settled row, unreachable from the gateway; an attempt reconciled before a late cost keeps its old reconciliation; a lower late cost is dropped without a record; the gateway's "reservation retained" warning is wrong for a charged request); no migration for ledgers that already hold a charged-then-overrun row; the Impeccable pre-existing findings (a defect gap drawn like a not-in-period gap, the reason does not name the row, four spellings of a missing value, unstable G ids, ungrouped Evidence lists); `charge-held` charges an in-flight request; an overrun reported after a charge is recorded but `settle` does not enforce it; the `q36r2_rule` compare C exits 1 by design after LOW-8; duplicate keys in the unmetered dispatch policy.
- Not verified: slow, live and Windows tests (weekly and CI); a gitleaks run on the integration branch (not recorded); the browser rows listed above.

## 2026-12-03 — D23: a money Trend filter over a negative or zero prior (`bd1fd3b0d`)

Owner D23: fixed in its own PR after the final PR (#336 merged as `da51b5054`). Base `6801897bc` (in `main`). Coverage's Trend filter
dropped an issuer whose money prior is zero or negative (no change text over a non-positive base), while the saved screen's service
kept it. Answer key first, by a separate author: six `c-trend-money-*` cases in `tests/fixtures/coverage/membership.cases.json`
(`51da9b9f1`; better, worse, zero base, no change, QoQ, a negative control): Python 39 passed; the page failed five. Fix
(`bd1fd3b0d`): one prior-finding helper `onlyEarlier` serves `deltaOf` and the filter, which now reads the trend word; the Δ cell
still shows `–` there (coordinator ruling D23-a). Gates: vitest on Coverage, `Coverage*` and `directionRule.answerKey` (59 files,
981 tests) 0; tsc, unused 0; duplication 3.00 %; pytest membership cases 39 passed. Browser (headless Chromium 1440, reply patched to
FY2023 -10, FY2024 5 for EBITDA adjusted): "YoY better" lists the issuer, "worse" none. Advisor: go with changes, applied. Review:
`mx-precise` PASS.

- D23 T0 key: agent=mx-feature fix-rounds=0 gates-first-pass=n/a. D23 T1: agent=mx-feature fix-rounds=0 gates-first-pass=n.
- Not verified: a live desk book with a negative money prior; the browser check on the base revision (the key shows the failure).

## 2026-12-03 — Design grill R8: PR #336 reviews and the two `/code-review` nits (`cd0656f33`)

`design/base` `74e7ebb22` → `cd0656f33`. PR #336 (`design/base` → `main`) opened. `/code-review high` (GitHub refuses the PR diff over
300 files, so the checked-out head was reviewed, the code changed after the area reviews read): two nits, no High or Medium.
`/security-review` (`mx-adversary` on the server-side diff; web unsafe-sink grep): no findings. The owner asked for both nits applied:
a refused admin action no longer drops a market re-read that started while it was pending (the re-read fence rises only when the
action's own reply was applied; test first, `0c525a0c4`, fix `bfe47c107`); `limitationParts` is the one reader of a Limitations
passage's tables and written text for the module page's span and its tile (`cd0656f33`, no render change).
Gates on `cd0656f33`: eslint and prettier on the changed files, tsc, unused 0; duplication 3.00 % (exit 0); vitest on
`src/pages/connected` (621 files, 7,968 tests) 0. Review: `mx-feature` scoped PASS.

- R8-fix: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Not verified: the new test's failure on the base source was observed by the fixer, not rerun by the coordinator; no browser run.

## 2026-12-03 — Design grill R6b: O-23, briefs and landing log removed; work-PC pack moved (`eb04d742d`)

`design/base` `515dcb155` → `eb04d742d`, docs only. O-23 (owner, 2026-12-01): `docs/superpowers/design-grill/briefs/` (8 files) and
`landings.md` removed (2,817 lines; in git history at `515dcb155`); D36 (owner, 2026-12-03): `briefs/WP-work-pc.md` moved to
`docs/work-pc/design-grill-pack.md`, its stage 0 BICS list now pointing at `src/deploy_workflow/bics_sectors.py`. `DESIGN.md`, `01`,
`02` and `03` repoint each mention to the new path or add "removed by O-23; in git history at `515dcb155`"; no ruling changed.
Checks: relative links in the changed files resolve; repo rules 33 passed. Review: `mx-feature` NOT PASS (one Medium, `03-plan.md:105`
had no history pointer), fixed in `eb04d742d`, scoped re-review PASS.

- R6b: agent=mx-scaffold fix-rounds=1 gates-first-pass=y.
- Not verified: links inside `docs/sweeps/**` and `docs/audit/**` (historical records, excluded by the brief).

## 2026-12-03 — Design grill end-of-run R7: pre-merge review and its two fixes (`fceb29933`)

`design/base` `5b172e2d3` → `fceb29933`. R6c gates on `5b172e2d3`: quality gate `--base 930f56724` code, security and imports 0; gitleaks
0; repo rules 0; web gates 0 (935 files, 13,020 tests); audit, unused, duplication, build, `test:scripts` 0; `test:file:gates` 0 on rerun
(its first separate run's log stopped mid-run with no failure line; it passed inside the web gates of the same run); Fallow 0;
`proof:connected` 2/2; `react_performance` 0; `checks.yml` run 47020694260 success.
R7, `mx-architect` (Fable 5.2) running `adversarial-reviewer` on the PR diff at `5b172e2d3` in two passes, each NOT PASS with one Medium
and no High (coordinator rulings R7a M1, R7b F1, D55):
(a) an empty row inside an RV-book issuer table stopped `rv_book._body` with no note, so a desk spacer row unmatched every issuer below it
while the book read fresh; the stop is kept and the tab notes "rows below empty line N not read" (`fca20100f` test, `738cda537` fix).
Re-review: fixed (reviewer probes p1, p2, p5 exit 0). L1 (OpenFIGI groups Borrower Names exactly) was not landed: its fix made
`figi_current` never read a two-case borrower's FIGI current (probe p6), worse than the Low; L1, p6 and the Infos go to the owner list.
(b) Overview's "N limitations" (the run's rows) and Evidence › What's missing (every handoff's rows, since R4) disagreed whenever CP-8 ran
(18 against 19); What's missing now lists the run's rows, module page headers keep their own handoff's rows (R4 attribution key amended,
`3c90123b3`, `35069655f`). Library change badges use the reader's notation (`–0.95x YoY`; Low, rode with it). Re-review: PASS (probes B1 and B3, the blocked-module,
non-selected alternate and CP-8 variants, exit 1 on base and 0 on the fix); its process Low, the fix commit `f83034e04` raising the
attribution key's count to 2 without a key-amendment commit, ruled on record (2 is §1.9.9's count and matches Overview).
Gates on `fceb29933`: lint, format, typecheck, unused, Fallow 0; vitest on report, libraryTable, Library and ReportLibrary (401 files,
4,445 tests) 0; duplication 3.00 % (gate 3 %, exit 0, no headroom); quality gate `--base 930f56724` code, security and imports 0;
gitleaks 0; pytest on `rv_book`, `rv_matching`, market desk, `openfigi_check`, `coverage_market` and repo rules (244 tests) 0.

- R7-fix-1: agent=mx-feature fix-rounds=0 gates-first-pass=n. R7-fix-2: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Not verified: the real desk book's layout (spacer rows, text-typed numbers); F1's blocked-module and non-selected alternate variants
  beyond the reviewer's reading; the What's missing change by a render; the full web suite and the weekly Python suite on `fceb29933`.

## 2026-12-03 — Design grill end-of-run R5: Impeccable critique and its fixes (`131a4a7f0`)

`design/base` `26cfb4fd5` → `131a4a7f0`. Candidate served on a copy of the live-desk test data (one synthetic issuer run, the test RV
book); 26 pages (Library, Coverage, Settings › market file, the report's Overview, Changes, Modules, Forecast, Evidence, Deliverables and
all 17 module pages) rendered by `check-render.cjs` at 1440 in Light, Dark and Dim: one failure, CP-1C's last axis tick outside its figure.
Impeccable critique, dual-agent (A design review, B detector; `mx-precise`): 24/40, snapshot
`.impeccable/critique/2026-12-03T02-02-52Z__web-src-pages-connected-connectedapp-tsx.md` (local; the folder is gitignored). Fixed now (coordinator rulings R5, R5a, R5b):
Dim amount scale monotonic (`#634c1a` → `#876724`, adjacent steps ≥ 1.10:1, step 1 1.33:1 from the card, text floor 4.5:1 kept) and the
legend "Amount due: stronger colour is larger"; EBITDA break points draw first and last ticks always and the middle ones only in a ≥ 42rem
container; peer range end ticks anchored start and end; CP-4 connector words no longer amber; Coverage's default list drops the four
Δ YoY credit columns (15 → 11, kept in the chooser; key amended in those entries only); C1-014 awaits the report title (CI 47014630348's one
failure, a passive-effect race; rerun green). Not fixed: the Issuers card height (the frozen `BentoCard` has no class passthrough) and the
critique's design-direction items: owner list in the final PR.
Gates on `131a4a7f0`: lint, format, typecheck, unused, duplication (2.98 %), Fallow 0; vitest on report, Coverage, styles and
`report.auditFollowups` (439 files, 5,242 tests) 0; build 0; render check of Overview, CP-1C, CP-2A, CP-4 and Coverage at 1440 and 1024
in three themes 0 (on the coordinator's preview server; the fixers' own server starts were refused because they set `HOME`). Full suite:
`weekly-tests.yml` run 47006579664 on `d8ed474b7` success. Review: `mx-precise` PASS on both branches (Lows: no test pins CP-4's three
roles; "fifteen defaults" wording left in test comments and `coverage/model.ts:365`).

- R5-fix-a: agent=mx-feature fix-rounds=0 gates-first-pass=y. R5-fix-b: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Not verified: the middle break-point ticks above 42rem by a render; CP-4's colours by a render; pages at 1280; live interaction (focus,
  hover, the trace drawer) beyond what the render check measures.

## 2026-12-03 — Design grill end-of-run R2 to R4: area reviews, sweep discover, three fixes (`b3141ddce`)

`design/base` `d8ed474b7` → `b3141ddce`. R1: whole-branch quality gate `--base 930f56724` 0 findings (110 files, 27,190 lines), security 0,
imports 0. R2: seven read-only area reviews (`mx-precise`, confidence-review and rewrite-tournament judgement) on `d8ed474b7`, each doubt
probed on an exported tree; one High and two Mediums, the rest Low or Info (owner list in the final PR). R3: `/sweep refactoring discover
changed-update`, register `docs/sweeps/refactoring/runs/2026-12-03/register.md` (20 rows). R4, each test first and replayed from an
isolated worktree: SW-01 High, a FIGI flagged on two RV-book rows gave two OpenFIGI rows one key and react-aria's duplicate-key error
blanked the app (`MarketFileSettings.tsx`: rows keyed by FIGI, tab and line; an action's reply held over a later re-read, SW-04);
SW-02 Medium, Library Next event sorted the written date text, so "2026-Q3" sorted after "2026-12-01" (sorted by the Calendar's start
`nextEvent.from`; Sector L1 sort orders the groups, SW-05; structure-only key amendment, three whole-object expectations gain `from`);
SW-03 Medium, a module page no longer counted the limitations its own handoff writes (a saved output, a blocked module, CP-8):
`readGaps({ownLimitations})` reads the entry's own passage as `runLimitations` parses it, "On this page" lists Limitations only when
the tile draws (SW-06), and Evidence draws each limitation under the handoff that wrote it (review F1, fix round 1). Landing fix:
the market file page's test helpers shared in `MarketFileSettings.support.tsx` (duplication 3.02 % → 2.98 %). A stray CPU-load probe
from E9 (six `yes` processes, load 314) was stopped; `start/loading.test.tsx` failed under it and passes after.
Gates on `094e6d09c`: quality gate `--base d8ed474b7` 0 and `--base 930f56724` 0; gitleaks 0; repo rules 0; web gates: lint, format,
typecheck, vitest (934 files, 13,014 tests), audit, unused 0, duplication 1 (3.02 %, fixed by the landing fix); build, test:scripts,
test:file:gates 0; Fallow 0; `proof:connected` 2/2. On `b3141ddce`: lint, format, typecheck, duplication (2.98 %, 929 clones), unused, Fallow, the five MarketFileSettings vitest files and gitleaks `d8ed474b7..HEAD` all 0.
Reviews: R4-admin `mx-precise` PASS (Info: a failed action's in-flight poll is dropped, one poll behind); R4-library `mx-precise` PASS
(Low: `from` optional with a text fallback that can cycle on mixed rows; no producer omits it); R4-report `mx-precise` F1 Medium, fixed,
scoped re-review PASS (Low: same text in a saved and the used output of one module shown once in Evidence); R4-dup `mx-feature` PASS (helpers byte-identical, no test body changed).

- R4-admin: agent=mx-feature fix-rounds=0 gates-first-pass=y. R4-library: agent=mx-feature fix-rounds=0 gates-first-pass=y.
  R4-report: agent=mx-feature fix-rounds=1 gates-first-pass=y. R4-dup: agent=mx-scaffold fix-rounds=0 gates-first-pass=y.
- Not verified: the pages in a browser (R5 next); the cause of the `ConnectedApp` CI timeouts (SW-17).

## 2026-12-03 — Design grill end batch E6, E8, E9: docs pass, two test-timing fixes (`1c2e511a5`)

`design/base` `c5396e305` → `1c2e511a5`, six commits. E6 (docs, `01`, `02`, `03` and the redo spec; drafted by mx-architect, applied by
mx-feature because the architect had no Edit tool): C-R13's "proposed" markers outside §1.9 removed and the built values recorded (O-19
closed), a table of 55 built colour tokens in three themes checked row by row against `theme.css`, S2-Q1's Net leverage tile, C-S3-6's §5 row;
D-1b, C-R14, C-R15, C-R17, C-R18 confirmed; E6c fixed the review's three text Lows. Owner items left as written: cp4's amber connector role,
Overview's "Undrawn facilities" tile, §1.7.2's zero-change arrow, the `DESIGN.md` direction rows. E8: `FilterChips.test.tsx` waits for the
dialog to close after Escape (three tests; was a click before the modal unmounted, and two fixed 50 ms sleeps): 25/30 → 30/30 alone. E9 (D27):
Coverage K4-12 split into one test per card state, every check kept (structure-only key amendment), after CI 47001645895 timed it out twice
in web shard 2 (5,418 and 5,683 ms; E4's split put `ConnectedApp.options` and `.leaving` in that shard, test time 417 s → 658 s); not
reproduced locally (1.07 s under load). Gates on `1c2e511a5`: repo rules 0; quality gate `--base c5396e305` 0; gitleaks 0; `tsc` 0; eslint and
prettier on the two test files 0; Coverage vitest (58 files, 871 tests) 0 three times; unused, duplication, Fallow 0. Reviews: E6 and E8
mx-feature PASS (Lows fixed in E6c); E9 mx-feature PASS (Info: the per-card tests no longer check one card while another's Detailed state shows).

- E6: agent=mx-architect then mx-feature fix-rounds=0 gates-first-pass=n/a. E8: agent=mx-feature fix-rounds=0 gates-first-pass=n. E9: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Not verified: docs not rendered.
- CI: run 47004851959 on `6ffd37866`, all 16 jobs success (web shard 2 included).

## 2026-12-03 — Design grill end batch E1 to E7: the open Lows, the ConnectedApp test split, the synthetic-run driver (`91947a667`)

`design/base` `2f7c42813` → `91947a667`, 31 commits replayed from `design/ei-e1`, `-e2`, `-e3a`, `-e3b`, `-e5`, `-e4` and `-e7` (agents in
harness-made isolated worktrees, D25); no conflict; every file equals its branch. E1: the admin flag row's trace control is the kit's inline
toggle (`aria-expanded`, no `aria-haspopup`) and holds the 32 px row (40 px before, measured at 1440). E2: `library_rv` keeps one failure
streak per store (market and Signal), `sector_rv_refresh.py` gives a fixed clause and logs the error, CP-1B records the G-28 pin, the uid-0
cleanup test simulates the failure. E3a: the count-clause capital check in a `replace` callback (no `(?-i` modifier); `sectorStated` shared;
`CatalogueRun.sector` optional; an empty `regionLabel` already drew no attribute (test only); `FigureMark.tsx` no longer exists. E3b: the
shell writes the title in a layout effect, the report's reset runs in a layout cleanup, so neither overwrites the other (three red-first tests).
E4: `ConnectedApp.test.tsx` split by describe into five files and one support file, 232 names and bodies unchanged; 29 s for all eleven
`ConnectedApp.*` files in parallel against 96 s for the old file; the CI timeouts and the late "More context" heading did not reproduce
under load (3 runs), so their cause is not known. E5: `drive-synthetic-run.cjs` launches through `test-browser.cjs` (Playwright from `web/`,
`CHROMIUM_PATH`). E7 (landing fix): `sectorStated` in its own module, so Fallow no longer pairs the two `Row` exports.
Gates on `93adb965b`: 30 affected Python test files 3,475 passed, 1 skipped; `test_react_performance.py` 0; quality gate `--base 2f7c42813` 0,
security 0, imports 0; `lint-imports` 0; gitleaks 0; repo rules 0; compare_1_9 0; web gates 0 (929 files, 12,997 tests); audit, unused,
duplication, build, test:scripts, test:file:gates 0; `proof:connected` 0; Fallow 1 (the `Row` pair), then on `91947a667`: Fallow 0, quality gate 0,
unused, duplication, build 0, coverage/libraryTable/libraryRows vitest 1,435 passed twice and once 1 failed (below). Render: the new driver ran
the synthetic run without `NODE_PATH`; `/`, the report Overview and the `/coverage` fixture with `--stress` in light, dark and dim at 1440/1280/1024, 0;
K1-B 0, K4-B 0; K-N-B 0 on `91947a667` (a first run on `93adb965b` never reached its viewers, a scratch script's PATH).
Reviews: E1, E3a, E3b mx-precise PASS (Lows: E3b's report-to-help title, fixed in `59ab6c439`; E3a's first red test failed for a URL error, its
final form is red for the cause); E2 mx-precise one Medium (the market streak kept through a Signal failure), fixed, re-review PASS; E4 and E5
mx-feature PASS; E7 mx-feature PASS.

- E1: agent=mx-feature fix-rounds=0 gates-first-pass=y. E2: agent=mx-feature fix-rounds=1 gates-first-pass=n. E3a: agent=mx-feature fix-rounds=0 gates-first-pass=n. E3b: agent=mx-feature fix-rounds=0 gates-first-pass=y. E4: agent=mx-feature fix-rounds=0 gates-first-pass=n. E5: agent=mx-scaffold fix-rounds=0 gates-first-pass=n. E7: agent=mx-scaffold fix-rounds=0 gates-first-pass=n (the pre-existing flake below).
- Pre-existing flake: `coverage/FilterChips.test.tsx` "S6-C9a: a saved spread range keeps its bounds read-only" (two "Dismiss" popovers open, "Remove filter 3Y spread" not found): 10/12 alone at `2f7c42813`, 12/12 at `91947a667`; fixed separately.
- Not verified: the cause of the CI `ConnectedApp` timeouts; E1's row in dark and dim; the end-of-run reviews.
- CI: run 47001645895 on `c5396e305`, 14 of 16 jobs success; web shard 2 failed twice on K4-12 (E9 above).

## 2026-12-02 — Design grill L-S6c2: the RV book on Coverage, sector levels in screens (`387278202`)

`design/base` `548c62acb` → `387278202`. S6's 79 commits (`38e20394a`..`a5d9010a2`; S6's ready line named the last 42 and left out the
37 key and reader commits before them, which the tree comparison caught). One conflict, `membership.cases.json` (base's T15 cases
and S6's l to v both kept, 32, equal to S6's tip); the tree equals S6's tip apart from L-S5c's files. Coverage: L1/L2, Δ 1M and YTM columns
(fifteen defaults), the Sector averages and Index statistics cards, "RV book · read", desk states and stale marks, the Sector chip (L1,
L2, run sector), the disabled 3Y spread range (C-S4-T5b-L3), no inferred currency (C3-Q2), "Unclassified" in the Sector cell (C3-Q1).
Screens (C9s): `filters.sectorL1` and `sectorL2` in the validator and evaluator, matched members re-checked on their known inputs (S6r2-Q2),
the Admin desk mark on a pre-C9s screen (S6r2-Q1), no silent first read on a sector-only screen. No answer key shares a commit with product code
(one key and fixture rename for Fallow, `c27563e95`); the C9-K and C12-K corrections follow §3.5 rule 2, §3.6 rule 5, G-5 and the stored record's shape. Gates on
`387278202`: 67 affected Python test files 1,657 passed, 1 skipped (APFS); `test_react_performance.py` 0; quality gate `--base 548c62acb` 0, security 0, imports 0;
`lint-imports` 0; gitleaks 0; repo rules 0; compare_1_9 0; web gates 0 (920 files, 12,985 tests); audit, unused, duplication, build, test:scripts,
test:file:gates 0; Fallow 0; `proof:connected` 0 (Chrome and Edge). Render: `/coverage` on the fixture with `--stress` in light, dark and dim at 1440/1280/1024, 0;
K1-B 0, K4-B 0, K-N-B 0 live on two loopback viewers with synthetic RV books (items 1 to 9, the last-good-read state included; a first
K-N-B run never reached its viewers, a scratch script's PATH, and was re-run).
Reviews (S6): C9s mx-precise, mx-invariants and mx-adversary PASS; C6 to C11 and C9 mx-precise PASS/PASS; C12 audit mx-precise; no open High or Medium.

- S6-C6: agent=mx-feature fix-rounds=3 gates-first-pass=n (round 3: mx-autonomous plan, then a fresh mx-feature). S6-C7: agent=mx-feature fix-rounds=1 gates-first-pass=n/a. S6-C8: agent=mx-feature fix-rounds=1 gates-first-pass=n/a. S6-C9a: agent=mx-scaffold fix-rounds=1 gates-first-pass=n. S6-C9s: agent=mx-feature fix-rounds=1 gates-first-pass=n/a. S6-C9: agent=mx-feature fix-rounds=0 gates-first-pass=n. S6-C10: agent=mx-feature fix-rounds=1 gates-first-pass=n. S6-C11: agent=mx-feature fix-rounds=0 gates-first-pass=y. S6-C4 (reader): no ledger line or review verdict recorded by the stopped session (its review L1 is fixed in `1d18cc2d0`).
- Known limits (final PR): `casefold()` against `toLowerCase()`; rule 9's silence on mixed sector and rating screens (S6r2-Q3); a pre-C9s screen's first re-save raises its revision and drops its baseline once; no currency inferred.
- Not verified: `/security-review` and the whole-branch review (once, at the end of the run); Impeccable, confidence-review, rewrite-tournament and sweep (end of run); a real RV book.
- CI: run 46987345894 on `b83c2f0d8`, all 16 jobs success.
