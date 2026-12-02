# Verification record

Keep one running record here. A pass applies only to the stated scope. Earlier verification of the
engine is in [EricMG13/final-workflow](https://github.com/EricMG13/final-workflow)'s
`VERIFICATION.md`, which also keeps the retained runs this copy leaves out.

## 2026-12-01 — Workflow actions pinned to commit SHAs (`claude/jovial-lamarr-13c634`)

Config and test only; no provider ran; USD 0. Every `uses:` in `.github/workflows/*.yml` (15 lines in three files) now names the commit its major tag pointed to on 2026-12-01, with the exact release as a trailing comment (checkout v4.4.0, setup-uv v5.4.2, setup-node v4.4.0, upload-artifact v4.6.2, setup-python v5.6.0), because tags can be force-pushed (the March 2026 `trivy-action` compromise). `tests/test_repo_rules.py::test_workflow_actions_are_pinned_to_a_commit` failed first with 15 offenders, then passed; `tests/test_repo_rules.py` 32 passed and `quality_gate.py --checks code` exit 0. Review: `mx-feature` config review PASS (`H=0/M=0`; SHAs re-resolved with `gh api`). The security gates (bandit, pip-audit, npm audit) follow in a stacked PR.

- T1 SHA pins and repo-rules guard: agent=mx-scaffold fix-rounds=0 gates-first-pass=n (first `--checks code` run flagged `ruff format` on the new test).
- Not verified: Actions running the pinned SHAs (this PR's checks are the evidence); actions pinned transitively inside these actions; flow-style or quoted `uses:` values; that each version comment names the release of its SHA (checked by hand for these five, not by the rule).

## 2026-12-01 — Security gates: bandit, pip-audit, npm audit (`claude/security-gates-t2`, stacked on the SHA-pin PR)

Offline gate logic plus live advisory reads; no issuer provider ran; USD 0. `uv run python tools/quality_gate.py --checks security` (new; `all` still means `code` and `imports`) runs bandit 1.9.4 over the tracked Python of `src`, `react_frontend`, `apps` and `tools` with a scan floor and a committed count baseline (`tools/bandit-baseline.json`, findings and `nosec` may only fall), `pip-audit --strict` over the hashed `uv export` (markers stripped, floor against the export, packaged-runtime `PINS` checked against it) and `npm audit --omit=dev` against `web/package-lock.json`. At the gate's first commit it exits 1 with exactly the 7 `pypdf 6.21.2` CVEs (CVE-2026-119203 to -119209); the second commit bumps pypdf to 6.21.4 (both pins) and it exits 0. Decision record: `docs/rulings/2026-12-01-security-gates.md`. Over the 800-line cap (about 1,391 changed lines excluding `uv.lock`); the owner waived the cap for this PR (2026-12-02). `confidence-review` done (one Low parked: a malformed npm `dependencies` shape raises `AttributeError`, exit 1, fail closed); sweep discover done (6 rows, no new defect; register in the scratch folder); rewrite-tournament: skipped by the owner (2026-12-02, in chat).

- T2 gate, baseline, docs, pypdf bump: agent=mx-feature fix-rounds=4 gates-first-pass=n (round 1: whole-list argv answer key plus Lows; round 2: three Mediums from `mx-adversary` — npm floor counted the root project, a bandit plugin could drop a test silently, packaged-runtime pins unaudited; round 3, from an `mx-autonomous` plan: the round-2 npm floor equation wrongly failed optional and peer dependencies, and npm offline mode skipped the audit; round 4, owner-authorised in chat 2026-12-02 after the cap of three: a committed `.npmrc` with `package-lock=false` made npm audit skip the lockfile, fixed with `--package-lock=true`). Fix-rounds above 3 go to the owner; the owner authorised the fourth.
- Reviews: `mx-precise` spec FAIL (1M) then scoped re-review PASS; `mx-adversary` FAIL (3M) then scoped re-review FAIL (1 new M, the npm floor equation, plus npm offline mode) then fixed in round 3, whose scoped re-check passed N1 and P1 and found one more Medium (`package-lock=false`), fixed in round 4 (`c59bfd74d`, scoped re-review PASS); `/code-review` on the PR: 4 nits and 2 pre-existing items, none High or Medium; `mx-architect` pre-merge review (Opus xhigh, Fable limited) PASS, H=0/M=0, 4 Lows parked (bandit stderr on a SyntaxWarning, "may only fall" wording, `permissions:` block, ledger text).
- Not verified: the `security` job on GitHub Actions; live advisory results change over time; mutation testing of the gate code; Windows and Linux paths for `-P` and the bandit `--help` parse; the pip-audit floor compares with `uv export`, not `uv.lock`, and a stub registry that answers `{}` passes (both listed in docs/QUALITY-GATE.md).

## 2026-12-02 — CI fast tests as six shards (PR #314)

Fast tests run as six crc32(nodeid) shards plus the aggregate "fast tests and page logic" check: 5m20s, against 16–23 min before. 15605 tests = 15601 + 4 new shard tests, with none skipped, moved or deleted. Exposed and fixed a test-isolation leak in tests/test_react_coverage.py. The newest-run key now follows R15-10 (PR manager's ruling after an independent review found an earlier attempt key-fitted).

- ci-fast-tests shards (checks.yml, tests/conftest.py, tests/test_ci_shards.py, QUALITY-GATE.md): agent=mx-feature fix-rounds=1 gates-first-pass=n (inner-pytest re-sharding found in CI; fixed by popping the shard variables).
- test_react_coverage isolation and R15-10 key: agent=mx-feature fix-rounds=1 gates-first-pass=y.

## 2026-12-02 — Redo batch: dead Coverage data exports (`claude/batch-dead-exports`)

Offline on main `4b1c2c2e7`, then main `fabff669a` and `931c3c9ac` merged; no provider ran; USD 0. Part of the redo plan's post-merge Low/Info batch (owner, 2026-12-02: "Checkpoint done, start"), split into its own PR for the 800-line cap.

- L-f dead coverageData exports, `coverage/shared.ts`, and the Fallow guard re-pointed at `coverage/model.ts` (ruling L-f-1): agent=mx-scaffold fix-rounds=0 gates-first-pass=n (the unused-code check failed first on the orphaned `shared.ts`, ruled).
- Review: mx-precise PASS (no production importer of any deleted symbol; live-function assertions kept; Fallow 3.51.0 list and dead-code exit 0). Gates: unused, lint, typecheck, format, duplication, build, 6,510 connected Vitest, quality gate exit 0. Dead-code removal has no failing test; the probe and knip are its evidence.

## 2026-12-02 — Deferred #298 findings fixed on main (`claude/deferred-298-fixes`)

Owner: "fix earlier PRs". The lead coordinator's overlap ruling left the limitation Lead lines, the empty Refinancing grid, notes under charts, Overview tiles and Downside notation, and Overview FCF / debt to design-grill S1–S3. The owner left the net leverage label thinning to the redesign. `_PAST_RATING` was closed as no defect: `register_table` already strips `*` and backticks, and the rest of the difference is ruled (2026-12-01 three-state rule). Ruling: `docs/rulings/2026-12-01-forecast-grid-default-view.md`. Frozen helpers untouched.

- T1 Forecast grid opens on the calculated model when nothing was written; the pick is dropped on a case or run change: agent=mx-feature fix-rounds=1 gates-first-pass=y (mx-precise M1, stale pick on A→B→A; re-review PASS).
- T4 Calendar unplaced dates, funding-gap horizon and figure, rating as-of tooltip in §1.1/§1.2 notation (written 120.5 kept in the trace drawer, probe exit 0): agent=mx-feature fix-rounds=0 gates-first-pass=y.
- #306 GBP currency-proof browser tests follow compact money and the redesign layout (CP-3C gap reason asserted in its trace drawer; bite checks fail as expected): agent=mx-feature fix-rounds=0 gates-first-pass=y. This line is owed from #306's merge (4b3f0e9f1).

## 2026-12-01 — Redo R16 Coverage page ledger (`claude/redo-r16-coverage-page`)

Synthetic and offline on R17 `5379378fc` (main merged); no issuer provider ran; USD 0. One PR for the slice although it is over the 800-line cap (owner, 2026-12-01: "One"). Reviews ran on Opus in place of Fable (owner, 2026-11-26). Merge after R17. Fix rounds are counted per review stage; R16 had two stages of three rounds each, both third rounds run from an mx-autonomous root-cause plan (raised to the owner).

- R16a build and task-review stage (grid, panel, Scatter, Trend, computed marks, modal drawer below 1440): agent=mx-feature fix-rounds=3 gates-first-pass=n (unused exports failed first).
- R16b design critique and pre-merge stage (clipping, focus under the pinned column and header, 3Y DM market group over every matched instrument, viewport-bounded scroll box, scroll arithmetic in place of scroll padding): agent=mx-feature fix-rounds=3 gates-first-pass=n (lint failed first on new tests).
- R16c code-review fixes (owner, R16-45: panel stays open under filters, unreadable market time drawn as written, legend bands as the tint, Issuer column kept): agent=mx-feature fix-rounds=1 gates-first-pass=n (lint failed first on a new test). The sticky grid box was tried and reverted (the header probe still failed); it stays parked with R16-44. Scoped review PASS; real-browser filter-focus probe exits 0.
- R17 merges (cases j and k, main): agent=mx-scaffold and coordinator fix-rounds=0 gates-first-pass=y.
- Reviews: mx-precise per task, mx-adversary on computed figures, branch-level confidence review, rewrite tournament and sweep discovery, pre-merge mx-architect on Opus (NOT PASS, fixed), Impeccable critique 25 → 28 → 29 → 33/40, final scoped re-review PASS with Lows parked (header can pass under the top bar when the page scrolls, R16-44).
- Browser (Chromium, disposable fixture copy with the M3 synthetic market file): 48 graded probes exit 0; unmodified check-render at 1440, 1280 and 1024, panel open and closed. Gates at the merged head: lint, types, unused, format, duplication, build, script tests, 6,522 connected Vitest, quality gate and offline `proof:connected` all exit 0. Full pytest and CI were not run at this head.

## 2026-12-01 — Redo R17 saved screens, notifications, Signal linking and News ledger (`claude/redo-r17-screens`)

Synthetic and offline on R15 `b26142f69` (main `c21970951`); no issuer provider ran; USD 0. One PR for the slice although it is over the 800-line cap (owner, 2026-12-01: "One"). Reviews ran on Opus in place of Fable (owner, 2026-11-26). Merge after R15; `/coverage?issuer=` links land on the default issuer until R16 merges.

- R17a saved screens store, membership, evaluator and notifications: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- R17b News join, Signal issuer links, notification drawer, Library bridge: agent=mx-feature fix-rounds=1 gates-first-pass=not recorded.
- R15 integration and its Lows (News identity read inside the fail-open): agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Parity round (one shared membership case file run by pytest and the page, direction table by module): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Pre-merge fixes (only an Admin sets a Library link, a CIK conflict blocks name and ticker links, range units): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Design round (bell count, one issuers list, link choices with pathway and date, notification links, following a notification marks it read): agent=mx-feature fix-rounds=2 gates-first-pass=y.
- Main merge and one leading plus read as the same figure in screens (case k): agent=mx-feature fix-rounds=0 gates-first-pass=n (the quality gate first failed on the new test's format).
- Reviews: mx-precise per task, mx-adversary on per-account data and on the Admin-only link, branch-level confidence review, rewrite tournament and sweep discovery, pre-merge `opus55-reviewer` (NOT PASS, fixed, security re-review PASS), Impeccable critique and re-critique, scoped reviews PASS after the design round and after the main merge.
- Browser (Chromium, disposable fixture copy): following a notification posts one read mark and the bell drops by one; Settings Library select text, Unlink focus and Open in Library checked. Gates at the head: quality gate, 145 targeted pytest, 1,400 Signal and shell Vitest, pinned Fallow pass. Full pytest, full Vitest and CI were not run at this head.

## 2026-12-01 — Redo R15 Coverage data service ledger (`claude/redo-r15-coverage-service`)

Synthetic and offline at `556b69196` (main `c21970951`); no issuer provider ran; USD 0. One PR for the slice although it is over the 800-line cap (owner, 2026-12-01: "One"). Reviews ran on Opus in place of Fable (owner, 2026-11-26).

- T1a period groups and typed-table reading: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- T1b market reading, composite rating, nearest peers: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- T1c run-start rating source and the older CP-1C peer register form: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- T2 typed reply and exact decimal maths in TypeScript: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Seniority group, watch and market-error types: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Pre-merge fixes (CP-2 level direction by module, exact fit coefficients, StoreError fail-open): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Fallow duplicate export and format: agent=mx-scaffold fix-rounds=0 gates-first-pass=n.
- Main merge, `Lead:` lines kept out of drawn passages, one leading plus read as the same figure: agent=mx-feature fix-rounds=0 gates-first-pass=n (the quality gate first failed on the new test's line width).
- Reviews: mx-precise per task, mx-adversary on T1a, T1b and T2, branch-level confidence review, rewrite tournament and sweep discovery, pre-merge `opus55-reviewer` (NOT PASS, fixed, then PASS), scoped re-reviews PASS after the Fallow fix and after the main merge.
- Gates at `556b69196`: quality gate, 365 targeted pytest, 357 Coverage Vitest, web lint, types, format, Knip, duplication, build and pinned Fallow pass. Full pytest, full Vitest, browser checks (the page is R16) and CI were not run at this head.

## 2026-12-01 — CP-8 history stack ledger (PRs #300–#303, integrated on `claude/cp8-history-wiring`)

Owner (2026-12-01): merge #300–#303; size over cap approved; confidence-review, rewrite-tournament,
sweep, the separate /code-review and the Impeccable critique waived for this stack only. Integrated
with main c21970951 (merge commit; `.importlinter` keeps `owners.cpos_history` and
`owners.cpos_security_tables`). Rulings: `docs/rulings/2026-12-01-cp8-trajectory-lead-exemption.md`;
the frozen key `tests/test_cp8_history_launch_publish.py` had its inputs (not outcomes) updated to
main's format (diff against 28a851ef0 kept for the reviewer).

- S1 (PR #300): agent=mx-feature fix-rounds=2+root-cause gates-first-pass=y.
- S2 (PR #301): agent=mx-feature fix-rounds=2+root-cause+owner-extra gates-first-pass=n.
- U (PR #302): agent=mx-feature fix-rounds=0 gates-first-pass=n.
- S3 (PR #303): agent=mx-feature fix-rounds=1 gates-first-pass=n.
- Browser and Impeccable check (2026-12-01, `main` edde38199, no-cost synthetic runs on a patched throwaway launcher copy, desktop 1440x900, one issuer; owner asked for it after the waiver): the Changes page draws Run trajectory with 3 rows; the review sheet reads "Compared with 3 earlier runs"; no console error or failed request on the Changes page. Detector: 0 findings on 3 sources; 1 `side-tab` on the Contrary evidence tile (not this stack's). Design review 17/36 scored: 2 P1 (what moved is not stated; a measure with no value looks like an error), 3 P2 (run date read as a trend, orange limitation glyph repeated, the review-sheet row near-duplicates "Changes"), all parked for the end batch. Not verified: real issuer data, other viewports, screen reader, the overflow state live.
- Integration (main merge, `_WORDED_AMOUNT`, trajectory Lead rule): agent=mx-feature fix-rounds=2 gates-first-pass=n (Opus re-review: worded-figure regression and prompt/checker Lead conflict, then an unchecked Lead line; PASS at 7b8ad1bc9; Lows L1 section-keyed Lead exemption and L2 three-capital currency code parked for the end batch).

## 2026-12-01 — Redo batch 1 ledger (PR #298, lands #280–#297)

Owner: "Yes, land as one batch". Reviews ran on Opus (`opus55-reviewer`) in place of Fable (owner, 2026-11-26). Waived for this PR only (owner, 2026-12-01): confidence-review, rewrite-tournament, sweep discovery and /code-review. Builders of the original slices were OpenChamber sessions; the lines below are the review-fix tasks dispatched for this batch.

- R10 Fundamental credit review fixes (ranking, outlook horizons, credit effect): agent=mx-feature fix-rounds=1 gates-first-pass=n (hosted check then failed on a focus-test race, fixed by mx-feature).
- R08 Overview review fixes and lead-less prose ruling: agent=mx-feature fix-rounds=2 gates-first-pass=y.
- R07 CI failures and acceptance fixes (CP-2G ratios, signed headroom): agent=mx-feature fix-rounds=2 gates-first-pass=y.
- R06 `Lead:` lines kept out of the workbook and other readers: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Batch integration and its gates (D-49 Records placement, connected proof, Fallow): agent=mx-feature fix-rounds=1 gates-first-pass=n.
- Area review fixes, notation (Downside distances, FY26E, yields, short snapshot, rates money): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Area review fixes, data (capital totals, repayments, gap severity, records): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Rating register status (three-state ruling, owner approved): agent=mx-feature, then mx-autonomous plan and mx-feature fix-rounds=3 gates-first-pass=n.
- Browser-check fixes (Debt maturing rows, lead-less module call open, map fit): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Browser checks: 354 views (Chrome, Edge; 1024/1280/1440) on the retained TransDigm (outdated) and synthetic Northbridge, and 168 views on a fresh no-cost proof run. Deferred for the later batch (owner, "Log them later"): see PR #298 "Deferred findings".

## 2026-12-01 — Redo batch 1 review fixes

- Synthetic and offline, on `claude/redo-batch-1` at `076c8df1a` (main `ac55f5e18`): merges of `bf4375c37` and `48b185deb`, with no textual conflict. USD 0; no issuer providers ran.
- Three fix sets: stated CP-2G Coverage net leverage and interest cover must equal the publisher's calculation of the same inputs; a tightest test headroom copy is accepted with or without a leading plus (a minus must match); R06 `Lead:` lines stay out of Forecast limitations, the assumption register text and Credit Snapshot prose and debt-basis notes.
- Combined proof handoffs: 83 `Lead:` lines, none left by the Python skip, the web paragraph reader or the Forecast limitations (one-off probes, not committed).
- Quality gate against `origin/main`, import contracts, repo rules, the targeted Python files (`slow` included, `live` and `browser` left out, known failures deselected; one retained-folder test skipped), web lint, types, format, Knip, build, file gates, pinned Fallow, 4,350 forecast and report Vitest tests and the connected proof in Chrome and Edge pass. The last three cover the open items in the integration entry below. Full pytest, full Vitest and CI were not run at this head.
- Redo batch 1 notation fixes, 7f6862ce1: fidelity by hand-derived unit tests and the synthetic connected proof (Chrome and Edge); CP-2E also on the retained TransDigm FY2024 handoffs (outdated evidence); no paid run.

## 2026-12-01 — Redo batch 1 review fixes (lost or wrong data)
- Business & governance: a twelve-month capital total is a stated gap when an event that is or may be in the window is not in it; repayments are not financing. Rating register (`docs/rulings/2026-12-01-unsettled-rating-status.md`, owner approved): a status starting with a past word is past (the pattern of the store's `_PAST_RATING`, unchanged); one naming a past action elsewhere stays in its agency column marked "Not read as current"; any other is current. Evidence gaps: a written severity that no rule names, or none, counts as Minor (spec 3.2(2)).
- Scope: offline jsdom with hand-written synthetic examples and the reviewer's probes. No retained issuer handoff, browser or Impeccable check.

## 2026-12-01 — Redo batch 1 integration

- `claude/redo-batch-1` merges the heads of the Redo branches for PRs #280–#297 on main `ac55f5e18` with merge commits. The web test (`leads/written.test.tsx`, "draws its own module's other charts") and knip (`OtherCharts` had no caller) failures first found on it are fixed in `8de7853a9` and `919f26c51`. At that point the connected browser proof did not pass (stale Downside assertions, which also fail in PR #284's own CI).
- Offline on the combined tree: the Python files touched by or covering the changed source passed in 12 chunks (markers `live`, `browser` and `slow` left out, known failures deselected). Full Vitest: 11,065 passed, 23 failed; 22 timed out under host load and their three files passed alone, leaving the `written.test.tsx` failure.
- 2026-12-01 lead-less prose ruling, 5f1ba54e4: fidelity checked with hand-written synthetic examples only (jsdom); no retained issuer handoff and no browser.

## 2026-12-01 — Redo R12 · Committee decision (#296)
- From the PR body; not re-run for this entry. Scope: candidate `ce0237260` on `5a984129d`. Lint, types, formatting, Knip and build exited 0. In Vitest `src/pages/connected/report` the only failures were two that also fail on the base.
- 12 offline views (Chrome and Edge, 1024, 1280 and 1440 px, TransDigm and Northbridge) had no page errors. Navigation order, trace dialogs opening Evidence lines 94, 174, 130 and 122, focus return and no overflow passed.
- Not verified: confidence-review, rewrite-tournament, an Impeccable or visual look and the full web suite. The combined M2 checkpoint and the owner's merge approval were pending.

## 2026-12-01 — Redo R12 · Short snapshot (#297)
- From the PR body; not re-run for this entry. Scope: candidate `a9a86e913` on `ce0237260`. Lint, types, formatting, Knip and build exited 0; Vitest `report/leads` passed 1,592 tests in 93 files. The `report` folder also had two failures present on `5a984129d`.
- 12 offline views (Chrome and Edge, 1024, 1280 and 1440 px, positive and missing synthetic fixtures) checked the 7 figures, 7 trace lines, table toggle, Change screen and gap state, with a hand-computed `+14.3% YoY` change. No retained issuer handoff is stated.
- Not verified: the fallback when `changeText` returns null, non-money change forms, confidence-review, rewrite-tournament and an Impeccable critique. The combined M2 checkpoint and the owner's merge approval were pending.

## 2026-12-01 — Redo R13 · Evidence
- N-109. Clean tested code `a28cb7de40e6dc7284e53c80de34d3c7cec2b65c` on `513601859e3b5bfa85bcd7e3f32aee5b8b8f7c32`. 341 targeted tests, build, types, scoped lint and formatting, Knip, and quality gate passed. Independent review verified separation of incomparable fiscal and calendar periods and the ordering of authored dates.
- Eighteen offline Chrome and Edge views checked retained TransDigm, saved synthetic Northbridge and separate typed R07 at 1024, 1280 and 1440 px. The 4.88x CP-1 trace opens line 379 with focus restored, typed gaps use their exact published rows, Audit starts closed, and all timeline markers clear labels by 12 px in the retained fixture. No viewport overflow.
- Impeccable detector and rendered review passed. Eight Kit captures exactly matched the retained reference. Confidence and rewrite review retained authored periods and counts. A legacy Records-navigation assertion also fails on the parent. No issuer providers ran. Recheck integrated M2 and obtain the owner’s merge approval.

## 2026-12-01 — Redo R12 · Evidence validation
- N-112. Initial runtime `4bdd178f35ce0e10250a6a01c75a7b94ec2c9a17` passed 205 focused tests. Reconciled runtime `b337855effe392f76fd033cd52d7dc7cd5b44c6f` on Market #293 `4e504de924bd8098f9e720177522c66f5df1ac09` passed 160 focused tests, production build and 12 offline Chrome and Edge views at 1024, 1280 and 1440 px.
- TransDigm kept 1/1/1, the blocked decision and its exact CP-5 line 155, three open exceptions, four preserved dispositions and CP5-001's original action. Northbridge kept the unavailable clearance, exact gap and traced 0/0/1. A mixed duplicate remains uncertainty. Remediation overflow went from 61 px to zero at 1024 in both browsers.
- Sol re-review, Impeccable detector and rendered review passed. All eight Kit captures matched on repeat. The first run had 8- and 44-pixel differences in two Edge captures. The supplemental audit flags complexity and one styling finding for pre-merge disposition. No issuer providers ran. Combined M2 and owner merge approval remain pending.

## 2026-12-01 — Redo R12 · Market-implied risk
- N-108. Clean tested code `100121127155a3e9449451be9a5e8f4bf85e3510` on `d0d9a55b83bfcc8d61f80f97138a1c56ec406d2c`. Target `58c4212b4f41ba864380b59fb8323da2f5953728` adds only the Security verification record. 175 targeted tests, build, types, scoped lint and formatting, Knip, quality gate, and scoped Sol review passed.
- Twelve offline Chrome and Edge views checked TransDigm and separate typed synthetic R07 at 1024, 1280 and 1440 px. The 7.0100% and 8.9000% quotes kept exact trace values. The EUR bid and unsupported estimates kept their written gaps. Regressions cover conflicting pricing versus citation-only variation. Default text used 92.6–95.4% of the available row width with no overflow.
- Impeccable detector and rendered review passed. Eight Kit captures exactly matched the retained reference. Confidence and rewrite review kept the specific quote qualifiers, original table and trace. No issuer providers ran. Recheck on the reconciled M2 candidate and obtain the owner’s merge approval.

## 2026-12-01 — Redo R11 Forward credit model

- N-72 verified `1cdd53745` on `60d311e9b` with 601 focused tests, a production build, and 60 Chrome and Edge checks at 1024, 1280 and 1440 px. Coverage includes both declared reports, synthetic saved and written outputs, and standalone Forecast regression.
- Verified saved-output ownership, exact written figures and zero, cash years and scenarios, stress thresholds, trace focus and the 1024 px grid. Impeccable review found no new issue. Eight Kit captures matched the approved baseline. USD 0.

## 2026-12-01 — Redo R11 Forecast and Downside

- Redo N-64 through N-70 record the case control, assumptions, lender grid, written forecast, cash waterfall, stress thresholds and Downside layout. Reference `52d599558` on `c3fb7f669` passed 511 tests and 12 paired Chrome and Edge checks. Its 12 broader test failures reproduced on the base. Eight Kit captures match. USD 0.
- Forecast keeps written and calculated figures on their own bases. Downside and What breaks share compatible thresholds. The combined M2 owner review remains pending.

## 2026-12-01 — Redo R10 Fundamental credit

- Fixed ranked findings, transmission and outlook slots from tested `370d6e6ed` on `19c34c417`. The retained TransDigm and synthetic Northbridge reports passed source, keyboard and layout checks in Chrome and Edge. The eight captures match the approved Kit. Redo N-63. USD 0.

## 2026-12-01 — Redo R10

- N-76 verified Business & governance revenue mix at `5055770ce` on `b9698b811`. 96 tests and 12 offline Chrome and Edge checks covered reconciled segments, estimated end markets, YoY, written gaps and source focus. Eight Kit captures matched. USD 0. Corporate structure, capital allocation and operating-model work remains open.
- N-77 verified Capital allocation at `712e36a4f` on `d2df20412`. 100 tests and 12 offline browser checks covered the 24-month axis, exact LTM source totals, missing values, October events beyond the September cutoff, and narrow-card layout. Eight Kit captures matched. USD 0.
- N-78 verified the fixed Business & governance layout at `a30a1b8ec` on `9171b4faf`. 193 targeted tests and 12 offline Chrome and Edge views covered debt attribution, both credit lanes and exact source rows, revenue and capital regressions, gaps, focus restoration and layout. All eight Kit captures matched the reuse baseline. USD 0. Recheck the reconciled candidate before merge.
- N-79 verified the Research questions template at `d0b292ed0` on `9272b9cfd`. 191 focused tests and 14 offline Chrome and Edge views covered the retained synthesis, catalyst gaps and dates, exact traces, and a labelled synthetic answer join. Eight Kit captures matched the reuse baseline. USD 0. Recheck on the reconciled PR target.
- N-80 verified the fixed Liquidity layout at `788e270be` on `f0eeb02a6`. 213 focused tests and 26 offline Chrome and Edge views checked exact bridge amounts, non-overlapping axis labels, written runway limits, typed zero versus gap, dates, sources, and Research regressions. Eight Kit captures matched. USD 0. Recheck the reconciled PR candidate before merge.
- N-81 verified Rates, FX & hedging at `affe0dd2d` on `aa2a0090e`. 245 focused tests and 12 offline Chrome and Edge views checked rounded figures and exact traces, comparable shocks, zero versus gap, FX geography versus currency exposure, and hedge terms and dates. Eight Kit captures matched. USD 0. Target reconciliation remains pending.
- N-82 verified Ratings & triggers at `62770e778` on `dd2cd4659`. 279 focused tests and 12 offline Chrome and Edge views checked agency columns, facility-only and historical ratings, shared-unit ladders, missing triggers, stated notches, dates and exact source rows. Eight Kit captures matched. USD 0. Target reconciliation remains pending.
- N-84 verified Source readiness at `129f6df3f` on `42d06691a`. 1,631 focused tests and 12 offline Chrome and Edge views checked the fixed slots, historical overall and area scopes, conditional and inapplicable states, exact conflict and date traces, keyboard focus and missing values. Eight Kit captures matched the reuse baseline. USD 0. Recheck on the integrated M2 candidate before merge.
- N-86 verified Legal & covenants at `c4fc76305` on `217da92a0`. 1,632 focused tests and 18 offline Chrome and Edge views checked the single x scale, independent reported and tested ratios, typed and older basket amounts and gaps, exact sources, fixed slots and no viewport overflow. Eight Kit captures matched the reuse baseline. USD 0. Recheck on the integrated M2 candidate.
- N-88 verified Refinancing & LME at `51e35789d` on `86c89cfc6`. 1,633 focused tests and 18 offline Chrome and Edge views checked original maturity and committed-resource amounts, gaps and grouped periods, explicit typed path coordinates, legacy direction, exact traces, fixed slots and no viewport overflow. Eight Kit captures matched the reuse baseline. USD 0. Recheck on the integrated M2 candidate.
- N-90 verified Recovery & fulcrum at `bf3856b23` on `71877d122`. 1,643 focused tests and 12 offline Chrome and Edge views checked exact class allocations, the scenario-bound fulcrum, zero and gaps, raw rows and focus, gated TransDigm, fixed slots and no viewport overflow. Eight Kit captures matched the reuse baseline. USD 0. Recheck on the integrated M2 candidate.
- N-101 verified Security selection at `d0d9a55b8` on `513601859`. 1,643 focused tests and 18 offline Chrome and Edge views covered bound reference instruments, signed deltas and scatter, split legacy fields, exact traces, fixed slots and no overflow. On Kit repeat seven captures matched exactly and the Edge 1024 flow differed by 44 pixels. The unchanged base also varied on repeat. Integrated M2 recheck remains pending.

## 2026-12-01 — Redo R07 typed handoffs

- Sources from tested `2f2e14152` on `5ade4134f`, integrated with the R06 candidate.
- Retained and synthetic browser proof covers published forecast rows, legal and credit registers, typed gaps, case identity and exact source traces. The Redo run records the scoped proof and the two browser walkthroughs at N-46 and N-47. USD 0.

## 2026-12-01 — Authored leads in ordinary report paragraphs

- PR #277 head `22dd09c5f` on base `6e3d952d7`, fixed code `b13038a8e`. 85 focused tests passed with a clean typecheck. Chrome and Edge on the exact build showed both the authored 5.0x lead and body in Records at 1024, 1280 and 1440 px.
- Both browsers also passed the existing typed and retained disclosure, Evidence-link and focus checks at those widths. The rendered review confirmed the authored claim reads before its body, with the single trace control beside it.

## 2026-12-01 — WPC-01 Bloomberg status and Windows PDF bounds

- Tested against GitHub main `91e52d37a4075a8802e0e20a4bfa3bd7b67639a0`, with candidate source SHA-256
  `4415347e8305358f64696197a75b9dece180c93050673503201552f064984bd9`. Active workspace files match the candidate.
- Bound the Coverage check to the launch configuration. macOS Chrome 158 and Edge 158 passed all four status scenarios,
  empty-root access, constant figures, no command execution or external request, and keyboard focus after the response.
  Both also passed the full synthetic connected proof. Evidence is in the local WPC-01 run directory.
- 198 Python and 46 frontend tests passed. Build, changed-file ESLint, formatting, import and quality gates passed.
  Windows-targeted mypy passed. The two native Windows kernel cases skipped on macOS. No live provider or Bloomberg ran.
- Confidence review fixed fresh-root access and keyboard focus, and checked denial before parsing and status/data separation.
  Rewrite review retained kernel job enforcement over sampling and a GET status endpoint over using run context or invoking the runner.
- The owner waived Impeccable. Windows service-account and licensed refresh evidence are pending the work-PC instructions.
- PR integration rechecked on main `68443530b02868565e05f7e929f5ec2c20e0df59`, candidate source SHA-256
  `ec58e64a7e300cebd97a46ab8bee9ae4f0e11291567c0ade481cf03682709d99`. The fix files were carried byte for byte.
  Quality, import and Win32 type checks, focused lint and formatting, and Fallow passed. 256 Python and 87 frontend
  tests passed, with two expected Windows skips. macOS Chrome and Edge each passed all four Bloomberg states
  and the synthetic intake-to-published-report workflow on the integrated build.
  The separately checksummed source handoff records the earlier tested base and remains local.

## 2026-12-01 — Fallow scans Coverage and checks report links

- Base `91e52d37a4075a8802e0e20a4bfa3bd7b67639a0`, confirmed twice against GitHub main. Tested implementation diff blob `128cb38831181a2d0e880dcebd3355794e953ef3`, browser source SHA-256 `8a161b093fe0e8151d5a19703299b0a26881c3df5e2d2226c0ec868342cc4adf`.
- Fallow 3.51.0 listed all 52 tracked Coverage TypeScript files and CI dead-code passed with zero findings. Removing the override yielded zero of 52 and failed the file-list guard. A separate probe confirmed that genuinely unused type and value exports still fail. The expanded, unfiltered comparison went from one duplicate export to zero, with 19 clone groups in each. The changed audit inherited its complexity and clone findings and warned about the `jscpd` exception, verified against its direct CI invocation.
- Quality gate and five Python import contracts passed. Web build, scoped ESLint, Prettier, knip, jscpd (2.89%) and 293 targeted Vitest tests passed. Confidence review checked imports and cycles, missing Coverage paths, the exception's scope and URL encoding with independently specified empty, ordinary and reserved-character folders.
- Offline Chrome and Edge proof followed a Coverage matrix link to the published Financial foundation page and checked the candidate bundle manifest (2/2, `run-JQa4QK`). Owner skipped Impeccable.

## 2026-11-30 — Signal issuer-match check (offline)

- Base `06802c658`; tested code `2ec7a68ef`. 567 targeted Python tests with the React
  snapshot reader enabled; 117 targeted Vitest tests; build and changed-code gate passed.
- Chrome 158 at 1024, 1280 and 1440 px: synthetic Copilot-shaped replies kept the issuer
  link, marked only doubtful matches, and showed 2 of 5 checked in Settings. Impeccable
  in-session assessment: the restrained text badge is distinct from the link, the count
  sits with issuer metadata, and neither view overflowed. Independent review is pending.
- Not verified: live Copilot quality or billing, rollout, and the separate reader/screening trials.

## 2026-11-30 — SEC filings fetched at run start (Phases A and B)

- Scope: base `origin/main` `98050ac99` (rebased from `aac499bc2`; one conflict, the imports and a neighbouring test in `EvidenceSources`, where main added a truncated, copyable SHA-256: both kept, and the fetched file's SHA-256 now uses the same control); ruling `docs/rulings/2026-11-30-public-filings-at-run-start.md`, spec `docs/superpowers/specs/2026-11-30-public-filings-at-run-start.md`. Delivered as nine stacked branches, each at most 800 changed lines without `tests/fixtures` and each passing its own gates: `feat/sec-filings-1-ruling` (181), `-2-search` (779), `-3-filings` (654, debt marks folded in from B1), `-4-fetch` (649), `-5-origins` (394), `-6-web-model` (539), `-7-web-hook` (513), `-8-web-panel` (778), `-9-web-start` (with this entry). The last one's tree is the reviewed tree (`feat/public-source-fetch` at `ef079b106`) on this base, plus a corrected module docstring, the panel's test harness moved to `publicFilingsTesting.tsx` with six of its twelve tests moved to `PublicFilings.state.test.tsx` (bodies unchanged) and that SHA-256 control. Offline only: no SEC request and no provider call was made.
- Built: `run_start.public_sources` (search, filings by the as-of date with the ruled default selection, a filing's documents with EX-99.1 releases and EX-4/EX-10 debt exhibits, one document fetched through `submissions.add_file`), its routes, the live-only desk in `react_frontend`, `signal.fetch.fetch_document` taking a declared contact, `public_origin` records kept at Submit, copied on resume and carry, and drawn on Evidence; the Documents-step panel, the review's "Fetched from the SEC" list, and the Legal & covenants fix naming the panel.
- Answer keys: retained Caesars Entertainment SEC responses from `EricMG13/SECData@30f8f968` (`tests/fixtures/sec-edgar/README.md`); the 10-K index with EX-4/EX-10 rows is derived from a retained page. Default selections as of 2026-11-30, 2026-03-11 and 2026-02-16, later-filing counts, stored names and origins are written by hand.
- Review: three independent reviews (security, web task, whole-branch adversarial) found no High and ten Medium findings, all fixed with a causal test first and re-reviewed as fixed: an origin attached to an uploaded `.jsonl` alias (now only the launcher's pinned name, with the fetched hash checked); quadratic index-page parsing (now `html.parser`, linear by the reviewer's probe); a summary allowed with a filing filed after the as-of date (now refused, rule 5); Evidence without the fetched file's SHA-256; an older 10-K anchoring the default selection when the latest one's document was not a plain name (rule 6); route-level summary, Submit, carry and resume untested (now tested, five reviewer mutations each fail a test); fetched files lost from the page's list or from Continue after an upload was removed, an Add that did not run reported as done, a lost draft (in a step or at Submit) not saying to add the filings again, an old as-of listing still offered, and a listing left stuck. Lows fixed: three SEC requests at once per desk, a 64 MB cache, exact document addresses, item codes, one match per registrant, a locked Signal store said, focus and names on the panel's controls. `rewrite-tournament` (roles run in turn, inline) on `_IndexTable` with `_index_rows` and on `evidence.fetched_origins`: the incumbents hold (each branch is load-bearing: nested tables, the first documents table only, orphan cells; the speed and memory rewrites gain nothing measurable under the 2 MB index cap).
- Gates on the last branch: `tools/quality_gate.py` 0 findings (16 files, 2,922 lines in scope); `lint-imports` 5 kept; pytest 1,882 passed across 31 affected suites (the SEC tests are split into lookups, fetch, desk and origins modules, 63 tests); web `lint`, `format:check`, `typecheck`, `unused`, `duplication` (2.89%), `test:scripts` (84/84), `test:file:gates`, full Vitest (711 files, 10,788 tests), `build`, `proof:connected` (Chrome 158.0.8127.88 and Edge 158.0.4370.45, 2/2); gitleaks 8.30.1 over the tracked files and the nine commits, no leaks (a test's filing-number and document-name pairs had matched the generic key rule through "accession"; the names are now constants). Each earlier branch: the backend ones `tools/quality_gate.py` 0 findings, `lint-imports` 5 kept and their affected suites (447, 513, 846 and 1,882 passed); the web ones `typecheck`, `lint`, `format:check`, `unused`, `duplication` and the Start and report folders' Vitest (4,104, 4,108 and 4,114 passed).
- Browser on the last branch (Playwright in Chrome 158 at 1280 × 900, live application with its SEC desk wired to a fake SEC serving the fixtures; journey scripts outside the repository): Enter in the search found CZR without sending the step; as of 2026-03-11 the 10-K of 2026-02-17 was the only suggestion, ticked; its documents marked EX-4.1 and EX-10.1 as debt documents; Add said "2 documents added." with focus and listed both stored names; an upload added and removed left both and Continue enabled; an as-of date of 2026-02-16 named both as filed after it; Change issuer cleared the result line; the review listed both under "Fetched from the SEC". Evidence (read-only preview of a fixture run with a kept origin): the Sources row showed SEC EDGAR, the filing, its date, the fetch time, the fetched file's SHA-256 (computed independently, with its Copy control) and the SEC link. No console errors beyond Chrome's own `/favicon.ico` request. Impeccable (the Start run surface brief and the cognitive-load checklist on those states): the panel's Add is secondary so Continue stays the step's one primary action, and the fetched file's SHA-256 takes the row's own truncated, copyable form; no other item failed. Live SEC, a second pass (2026-11-30, owner-requested, real www.sec.gov and data.sec.gov, the contact from `DEPLOY_WORKFLOW_SEC_USER_AGENT` in a throwaway store, no model call): `search`, `filings_of`, `documents` and `fetch_into` on Caesars (CIK 0001590895) returned the 2026-10-27 10-Q and results 8-K first, the 10-K of 2026-02-17 with 16 documents, and stored the EX-99.1 release and EX-4.1 under bare names with matching origin hashes; steps ran 0.9 to 1.2 s apart; the launcher read the release as an earnings release and EX-4.1 and EX-10.28 as unrecognised. The same flow in Chrome on the live app (search, list, EX-4.1 ticked, Add 8 selections) said "8 documents added." with no console errors. Finding: EX-10.28 is a put-call right agreement, so the badge now says "Agreement exhibit", not "Debt document". Not exercised live: a real credit agreement exhibit, and Evidence drawing a real origin.
- Not verified: the SEC's real response headers; how the launcher's `guess_kind` reads a real credit agreement or indenture fetched as an exhibit (the live test fetched a description of securities and a put-call agreement, both unrecognised, correctly); the summary refusal driven from the browser (route-tested only); Windows file names; the trace drawer (no origin drawn there). Open Lows: the three-request limit is shared by every analyst on the desk; a 404 for a missing earlier run resets the draft without saying to add the filings again; Evidence's HTML branch relies on the launcher refusing an upload named like a converted filing.

## 2026-11-30 — Final audit sweep

- Base `7ec20130b432394e216e0f86f97cf44c09cf5da9` and tested code `a1faf4d3eb329bdc8779ea091fbca284f4def185` on `codex/final-audit-sweep-2026-11-30`. The final code tree equals the Stage 2 seal. Four selected refactoring rows closed. The Coverage trial was reverted because protected matched latency could not be verified.
- Offline gates passed with 14,422 Python tests across bounded shards and one historical skip, 10,636 Vitest tests across 696 files and 98.42% merged line coverage, 84 Node script tests, five import contracts, zero changed-code findings and both Gitleaks scans clean.
- Presentation fidelity covered synthetic Forecast Path, Cash and Breaks at 1024 × 900 and 1440 × 900. The candidate preserved width floors, fractional rounding, fallback and positive-width retention. The FY2026E table showed 1.23x, 1.80x and 500. Independent Impeccable review checked chart/table switching and the source drawer. The paired detector replay found identical results on distinct clean served builds. Chrome and Edge passed the offline connected journey, with zero non-loopback page requests.
- Independent whole-branch review was CLEAN (H0/M0/L0). Private browser artifacts are `run-cY9IFx` and `run-h9ln2t`. [Sweep evidence and limits](docs/sweeps/final-audit-sweep/runs/2026-11-30/report.md).

## 2026-11-30 — Integration of four Gemini worktrees

- Approved base `7ec20130b432394e216e0f86f97cf44c09cf5da9`, tested implementation
  `8b362a89c14c3bb578ada413b3fae4e9219a8622`, tree `5368afde438e8a1e8042e76d0942bd87166396a1`.
  Reviewed initial tips were Clean-sheet `ab58847ea`, Library refinement `015049f4d`, Tier-1 scope
  `ac6d023ae` and CP-3/CP-3D `4f3a74d41`. Independent review matched the integrated files to
  their reviewed contributing tips and confirmed the expected changed paths.
- Clean-sheet preserves current account controls and offline Signal behavior. Focused synthetic
  checks cover report navigation and trace, charts and narrow-width geometry, and the Portfolio
  join. Independent review reproduced an incompatible percentage and ambiguous period accepted
  as leverage. The repair excludes these figures, retains true zero, and shows the selected
  period. Library refinement retains Compact and document scroll. Separate synthetic fidelity
  checks preserved FY2029, EUR 1,250.75m, the caveat and exact source locator, and left zero and
  negative leverage movement neutral. V-06 passed 289 frontend and 35 Python checks.
- Tier-1 synthetic checks cover 15 scoped modules, CP-L10's credit-screening scope, routing
  exclusions and blocked modules. A suffixed ID and a nested heading inside a fenced example
  falsely satisfied register presence during review. The repaired matcher rejected both.
  All 160 method hashes matched. The scheduler published the retained synthetic CP-DR response
  byte for byte with TDR.1 and TDR.3.
- CP-3D synthetic examples checked labelled mid, the selected benchmark, distinct spread
  measures, break-even inputs and unavailable yields. An unavailable selected Bund leaves the
  rates unchecked while the agreed T3E.2 UST spread still reads +200 bps. CP-3 verification
  rejected a false fulcrum shift and a stated EV of 60 against 600. It preserves `600m EUR`
  as distinct from USD 600m and checks the amount and direction independently. At USD 450m EV,
  the waterfall pays USD 20m costs, USD 300m to Term Loan B, USD 130m to Senior Notes and
  zero to equity. Synthetic Evidence records preserved the stated units and response hashes.
- The integrated offline checks passed 482 Python and 330 frontend tests, the changed-code
  gate with zero findings, static and connected production builds, Fallow with zero findings,
  and a history scan with zero leaks. The wayfinding suite passed all 11 cases when rerun
  separately after one parallel timeout. Confidence review, comparison of repair designs and
  native independent retests are recorded in the shared development run. Requested route
  was Codex Astra medium. Resolved route was independently unavailable. Paid provider calls
  were zero.
- The managed runtime denied the local listener. GitHub Actions tested the exact integrated
  tree on pull request #228 against the approved base. Run `46400879290` passed the full hosted
  checks, including the connected workflow in Chrome 158.0.8127.36 and Edge 158.0.4370.33.
  Both runs passed 10,701 web tests.
- Focused run `46402431822` served clean tree `8dc689b5a73ee0cda0a214baa9a0c74d07887816`
  on merge test commit `1dbaeb9f3f7a83110743145714387dbefc59dc84`. Its four additional
  files contain only synthetic browser proof code. Both browsers passed at 1280px and 390px
  for Calendar, CP-1, Forecast and Portfolio charts. The proof also checked the RV Book,
  the FY2027 source trace, a Library–Signal–issuer report round trip and disabled sign-in.
  Synthetic CP-3 and CP-3D records retained 65% Senior Notes recovery at USD 450m EV and a
  6.00% yield with +200 bps to the selected benchmark. No external requests reached the app.
- Independent rendered review found that a 0.04% Portfolio weight displayed as 0.0% and
  that adjacent longer labels could overlap. The repair keeps true zero distinct
  and sizes each slot for the longest label. The revised Clean-sheet tip is `89f17a79a`
  and the replayed Library tip is `550cd8e82`. Both browsers passed focused run `46407768616`
  on clean merge-test `32cab90fc1004e45e21e156ed7612c69ca19358e`, tree `de5498d9a5364a68949eafd27a6b64f7a99560ac`.
  Both 1280px and 390px captures record 7.27px clearance between adjacent 0.012345% labels.
  The chart scrolls in its frame. The document retains the viewport width.
- Independent reviewers used candidate-bound rendered captures. Browser job `141810439889`
  retained archive `15373387195` and file digests. The hosted case was synthetic.
  Impeccable reported zero findings across 16 rendered chart fragments. The review used
  captured markup and screenshots. Local permission rules prevented a live detector overlay.
  Owner merge approval is pending.

## 2026-11-30 — Administration addendum to PR 226

- Starting PR head `18b364b52`, target base `7ec20130b`. Local Chrome with stand-in identities exercised re-enable, fresh sign-in with the original role, analyst-name validation and the saved name in issuer run setup. Read-only and local device roles were checked against the screen controls and service permissions.
- Two pending proposals remained actionable with 201 approved sources. Resolving both yielded zero. Service failure showed the count as unavailable. The UI distinguishes the monthly Signal AI cap from the issuer’s per-run spending cap. Confidence review reproduced and repaired a stale pending count after Back navigation.
- Independent review reproduced two stale decisions in the pending queue. A second Admin could overwrite a completed decision, and a removed proposal’s identifier could be assigned to a new source. The repair binds each decision to the reviewed version of a still-pending proposal.
- Desktop and portrait fidelity checks covered the Administration links, account directory, name dialog and pending proposals. The narrow directory repeats the account name alongside its actions. The private D-06 ledger retains the browser captures and final candidate identity. The scope is offline and stand-in Microsoft sign-in.

## 2026-11-30 — Connected app access and Help

- Base `7ec20130b`. Eleven local browser journeys exercised first-visit registration guidance, account-menu promotion from Reader to Analyst, Analyst summary and spending cap, local Admin access to Signal Accounts, unsigned workspace settings, and Help in both app shells. A synthetic preview issuer supported opening its source drawer, Evidence page and Deliverables. No paid run or office tenant was used.
- Presentation fidelity was checked in Chrome 158 at desktop and phone widths, using the actual routes, account endpoint and Signal controls. Review corrected an approval message that promised to enable a separately blocked Submit, qualified the notification instructions for signed-in profiles and reduced wrapping in the narrow header. Direct and trailing-slash routes, refresh, keyboard navigation and unavailable preview links are covered.
- Focused frontend and HTTP tests, TypeScript, changed-file ESLint and Prettier, and the Python changed-code gate passed. The access-help coordinator ledger retains candidate-specific proof, browser captures and review disposition.

## 2026-11-30 — Local backlog reconciliation on `7ec20130b`

- Rechecked the two failing weekly-suite files from `71e13372`. A clean archive of `7ec20130b` passed all 58 focused cases on Ubuntu 24.04 x86-64 under emulation with Python 3.13.15, uv 0.12.5 and locked dev/work-pc dependencies. This covers standing portfolios and the two audit-manifest failures.
- Five GBP/CHF synthetic issuer cases passed in Chrome against the clean build of the same revision. Checks covered amounts, missing exchange rates, limitations and evidence placement. The office proxy, hosted Signal log, Sector RV refresh, reader hold, Copilot adapter and pricing regressions passed 334 focused cases.
- The local historical Sector RV fixture, README and tests matched the retained RV-01 copies byte for byte. Both replay tests passed. RV-11 keeps those files local. Licensed workbook refresh, real tenant access and paid runs remain deployment checks.

## 2026-11-30 — Connected launcher UX and submission eligibility

- Scope: D-01, branch `codex/launcher-ux`, base `7ec20130b`. Connected Documents, Purpose, review, synthetic registration and launch-guide caps. Desktop 1440 × 900 and mobile 390 × 844 in macOS Chrome 158.0.8127.88.
- Fidelity: character-by-character analyst names retain their space. Issuer fields precede the keyboard-operated optional portfolios disclosure. Comparison status is visible when folded and a refused comparison field can take focus inside it. Offline preparation, limit decisions and approval work with an empty seat catalogue. The review identifies the outstanding paid service requirement and explains preflight and draft loss.
- Public and private reviews distinguish Copilot model input from external research. Removing the research module retains the model disclosure. A fixture seat reached the USD 30 confirmation and Cancel returned to the review with zero paid submit requests.
- No-cost Chrome journeys use fresh local Northbridge proof roots. Lite remains reviewable and leaves the run registry empty. Full and the documented Structural priority Custom case reach finished Activity and the published report using canned model replies. Server checks on sealed inputs cover direct submission as well as the browser controls.
- The render review identified an ambiguous compact cap beside no-cost Submit. The compact synthetic summary now labels that figure as the paid-run cap. Purpose cards keep the module count and eligibility as separate labels. The launcher scope has targeted name, portfolio, seat, disclosure and synthetic admission tests. The changed-code quality gate passed. Exact tested candidate, browser evidence and independent critique disposition are recorded with the PR and coordinator run `launcher-ux-1130`. Verification uses offline or synthetic cases and includes no paid provider execution.

## 2026-11-29 — Weaker Modules PR 2: CP-DR Valuation Peer Pack (`TDR.6`/`TDR.7`) & `CP-1C` Dual-EV / Comparability Guards

- Base `origin/main` (`b7148c7b0`), branch `feat/weaker-modules-pr2-valuation` (ledger run `weaker-modules-pr1a-2026-11-29-r2`: `task-2-1` and `task-2-2` settled & accepted; `docs/reuse/selected-methods/`, `src/deploy_workflow/method_scripts_cp3_ev.py` [deferred to PR 3 Task 3.2], `src/deploy_workflow/research/peers.py`, `src/deploy_workflow/owners/cp1c.py`, `web_allowlist.json`, `pyproject.toml`, `uv.lock`, and `web/` untouched).
- **Task 2.1 (`weblookup.py`, `cpos_launch_prompts.py`, `cpos_launch.py`):**
  - Expanded `_TDR6_ROW` from 5 to 9 operands (`revenue`, `ebitda`, `debt`, `interest`, `ffo`, `cash`, `market_cap`, `enterprise_value`, `ev_ebitda`) with explicit `_GAP_VALUE` handling (never coerced to `0`) and numeric-boundary quote checks.
  - Added linear-time `TDR.7` precedent/completed M&A row detection and validation (`_Handoff._scan_rows`, `_unwrap_line`, `_next_tdr7_scope`, `_tdr7_row_issues`, `_tdr7_tier_issues`, `_tdr7_figure_issues`, `_figure_in_quote`, `_tdr7_none_placeholder`) covering fences, HTML comments, `<!-- table-id: ... -->` / descriptive heading / `txn_id` headers, unfetched URLs, 1-hop `TDR.2` citations, post-cutoff (`later-event`) rejection, weakest-link `trust_tier` verification against `Retained.trust_tier` (`tier1_primary`/`tier2_open`, no gap bypass), verbatim quotes, and multiple-stem unit guards.
  - Extended pre-`METHOD_MARK` `PEER_PACK_BLOCK` (+475 chars) and `PEER_READER_BLOCK` (+42 chars) with the 4 valuation operands and `TDR.7` schema while preserving all existing assertions; added `CPDR_PRIVATE_PEERS_BLOCK` wired when `peer_pack and case_kind == "private"` so private runs automatically include precedent-M&A discovery alongside public peers.
- **Task 2.2 (`method_scripts_cp1c.py`):**
  - Scoped `_series`, `T4.6`, and `T4.10` by benchmark register (`T4.8` Public Trading vs `T4.9` Precedent M&A), normalized `EV/Rev` & `TV/Rev` shorthands, em/en-dash pool labels (`—`/`–`), and `T4.9` `TV/*` ↔ `EV/*` aliases, filtered `units` via `_is_missing` (so private-borrower `Not calculable`/`Not applicable` rows do not poison `T4.6` units), resolved single usable tables when a counterpart is empty/`none`, and refused blended or unlabelled pooled `T4.6`/`T4.10` rows (`contradicted`) without breaking single-table handoffs.
  - Added pure component cross-checks (`ev_identity_outcome` for `EV = market_cap + debt - cash` and `ev_multiple_outcome` for `EV / EBITDA` with exact 4-corner rounding slack and `Not Calculable` for non-positive EBITDA) across `T4.8`/`T4.9`, `T4.3`–`T4.5`, and `upstream["CP-DR"]` `TDR.6` (strict currency & scale compatibility, embedded-unit conflict guard, unit-suffixed header matching, missing figures never coerced to `0`).
  - Enforced comparability contradictions (`T4.2` incl. 6-column canonical, `T4.5`, `T4.8`, `T4.9`, plus `TDR.5` and cross-table borrower fallback) refusing unqualified `Comparable` on IFRS 16 vs US GAAP, Adjusted vs Reported EBITDA (guarding `IFRS 16 Adjusted EBITDA`, `Adjusted EBITDA (IFRS 16)`, `AP\d+ (...)` labels, `Adj Int Coverage`, `as reported`, `Non-U.S. GAAP`, `Non-IFRS`/`Pre-IFRS 16`), and >6-calendar-month peer lag vs `CP-1` LTM/historical `Period` end (`_cp1_period_end` verified on real `CP-1` `### T4.2` fixtures, skipping forecast rows); enforced deal-scoped Tier-2 disclosure for press-reported/`tier2_open` `T4.9` deals. Extended `CP1C_NOTE` (+341 chars) and updated `INSTRUCTION_BUDGET["lite_credit_assessment"]` by exact `+858` chars (`687_407` → `688_265`; all 10 other ceilings unchanged).
- **Verification Scope (offline gates + authorized single-module live trial):**
  - Post-rebase gates: `uv run python tools/quality_gate.py --base origin/main` → exit 0 (`0 finding(s)`); `uv run lint-imports` → exit 0 (`5 kept, 0 broken`); `bash tools/gitleaks_tracked.sh` & `BASE=main bash tools/gitleaks_pr_history.sh` → exit 0 (`no leaks found`); targeted pytest + Hypothesis property tests (`test_cpdr_peer_pack_valuation.py`, `test_method_scripts_cp1c.py`, `test_method_scripts_rest.py`, `test_method_scripts.py`, `test_cpos_register_scope.py`, `test_web_lookup_tools.py`, `test_cpdr_two_pass.py`, `test_repo_rules.py`, `test_quality_gate.py`, `test_cpos_launch.py`) → exit 0.
  - Mutation testing (`mutmut 3.8.1` offline in `/tmp`, `--max-children 4`): `weblookup.py` `TDR.7` functions `163/207` killed (78.7%, `_figure_in_quote` 30/32); `method_scripts_cp1c.py` core functions `198/260` killed (76.2%, `_lags_over_six_months` 23/25 = 92%, `_benchmark_source` 24/25 = 96%, `_accounting_basis` 31/33 = 94%).
  - Authorized single-module live trial (temp bundles under `/tmp/cos-live-single-modules-pr2/`, total USD 2.35 / USD 20 cap, GPT `sol-medium`): `CP-1C` (`dual-ev-cp1c`, USD 0.27) accepted on Write 1 with 9/9 `T4.6` dual-EV checks and 8/8 `T4.8` EV/multiple checks verifying `agreed` after the em-dash/`_is_missing` fixes; private `CP-DR` (`private-cpdr`, USD 0.68) fetched live SEC filings with zero private leaks and self-repaired 2 `TDR.7` quote issues on Write 2 (`0` issues).
  - Reviews & tournaments: Task 2.1 & 2.2 `mx-precise` PASS (`0H/0M/0L/0I`); post-edit `rewrite-tournament` (S1 kept incumbent; S2 adopted Challenger A); branch `confidence-review` (11 PR 2 defects fixed); whole-branch `mx-architect` `adversarial-reviewer` scoped re-review **PASS (`0H/0M/0L/0I`)**; live-found `_base_metric`/`_is_missing` fixes scoped `mx-precise` **PASS (`0H/0M/0L/0I`)**.
- Not verified: full weekly pytest suite and deselected `runs_end_to_end` / `CPOS_RETAINED_DIRECT_RUN` tests; `CP-3` `method_scripts_cp3_ev.py` dual-EV `T4.10` consumption (PR 3 Task 3.2); live Claude `opus-medium` runs (`ANTHROPIC_API_KEY` returned HTTP 401 `invalid x-api-key`) and full end-to-end Copilot runs (post-PR-4b Ruling R3).

## 2026-11-29 — Phase 5C-2: Frontend clone (`purposeReport.tsx`) & batched verified Low cleanup

- Base `origin/main` (`91c3d1f9f`), branch `fix/phase-5c2-frontend-clone-and-lows` (offline only; `682 <= 800` changed lines across 24 files, `0` added suppressions; `react_frontend/preview.py` Teams env stripping deferred per `D-03`/`R15`).
- **Changes:** Extracted `sectionParagraphs` + `ProseLines` in `purposeReport.tsx` (eliminating `dup:1fec19a7` & `dup:13e52166`); fixed duplicate prose React `key`s (`purposeReport.tsx`, `IssuerFrontPage.tsx`); fixed `useResource.ts` stale `value`/`error`/`unreachable` on `load` switch & `retry()` with opt-in `keepPreviousValue` used by `StartRun.tsx:279` (`{ keepPreviousValue: signIn }`); guarded `blob:null/...` & nested `blob:` URLs in `offline-network.mjs`; synced `StartRun.tsx` `filesRef` across `addFiles`/`discardDocument`; fixed `react_frontend/portfolio.py:_for_run` run-key match; hardened `tools/work_pc_delta.py` (symlink skip, atomic `write_pack` staging + `manifest.json` replace, missing manifest `parser.error()`); switched `Refinancing.tsx` to `unitNamer(units)`; filtered `DECISION_MODULES` in `Coverage.tsx`; annotated 6 safe `[no-trigger]` `ponytail:` markers with `trigger:` conditions.
- **Gates, browser proof & reviews:** `uv run python tools/quality_gate.py --base origin/main` (`0` findings); `uv run lint-imports` (`4 kept, 0 broken`); `uv run pytest` (`52 + 280` passed); `web` `lint` (`0` warnings), `format:check`, `typecheck`, `unused`, `duplication` (`3.00%`), `build`, `test:scripts` (`84/84`), `test:file:gates`, `fallow dead-code` (`0` issues), `proof:connected` (`2/2` Chrome `158.0.8127.88` & Edge `158.0.4370.45`), Vitest (`11` suites / `175` passed); live headless Google Chrome verification on `127.0.0.1:18797` verified `DECISION_MODULES` exclusion, `Refinancing` `unitNamer` disambiguation (`USD millions` vs `US$m`), and `/start` load (`0` page/API errors; screenshot `browser_evidence/slice-5c2-refinancing.png`); `gitleaks` (`0` leaks); `mx-precise` Fix Round 1 (`useResource` `keepPreviousValue` for `StartRun.auth.test.tsx`) → scoped `mx-precise` PASS (`0` findings); fresh whole-branch `mx-architect` PASS (`0H/0M/3L/5I`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=n`.
- Not verified: Impeccable visual critique skipped per owner session ruling (`2026-11-29T13:41:48Z`); `browser` subagent `chrome_devtools` MCP `DevToolsActivePort` unavailable (live Google Chrome Playwright + `proof:connected` used instead); `copilot_adapter.py:705` and `owner_workflow.py:1266` `ponytail:` markers skipped to avoid legacy complexity scope; `react_frontend/preview.py` Teams env deferred per `D-03`; full weekly pytest/Vitest suites and Windows filesystem semantics for `work_pc_delta.py`.

## 2026-11-29 — Phase 5C-1: `M-04` `context_cites` unification into `deploy_vii`

- Base `origin/main` (`91c3d1f9f`), branch `refactor/phase-5c1-context-cites-unification` (offline only; `792 <= 800` raw diff lines / `602` `-B -M`, `0` added suppressions).
- **Changes:** Moved `src/deploy_workflow/context_cites.py` → `src/deploy_vii/context_cites.py` (generalized `_Walk`/`_members`/`value_offsets` with `arrays: Collection[str] = CITED_ARRAYS`), left zero-suppression `sys.modules` alias with explicit `__all__` at `src/deploy_workflow/context_cites.py`, deduplicated `src/deploy_vii/cp3_relative_value.py` against `deploy_vii.context` & `deploy_vii.context_cites` (`-127` lines deleted), and added parity/refusal tests in `tests/test_context_cites.py`.
- **Gates & reviews:** `uv run lint-imports` (`4 kept, 0 broken`, `engine-imports-nothing-above` KEPT); `uv run python tools/quality_gate.py --base origin/main` (`0` findings); `uv run mypy` (`6` source files incl. `cp1c`/`cp2h`/`cp3d`, `0` errors); `uv run pytest` (`64 + 163 + 77` passed); `gitleaks git --staged` (`0` leaks); `mx-precise` Fix Round 1 compacted `tests/test_context_cites.py` (`134` lines) → scoped `mx-precise` PASS (`0H/0M/0L/0I`); fresh whole-branch `mx-architect` PASS (`0H/0M/3L/4I`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=n`.
- Not verified: full weekly pytest suite (`@pytest.mark.live`/`@pytest.mark.browser`), real deeply-nested `RecursionError` without monkeypatch, and `web/` gates.

## 2026-11-29 — Phase 5B-2: Option A R17 publisher consolidation part 2 (fold `update_library.py`, drop `issuer-library` workspace pkg)

- Base `0106a5b80` (stacked on Slice `5B-1`, base `origin/main` `91c3d1f9f`), branch `refactor/phase-5b2-drop-issuer-library-pkg` (offline only; `28` files, `143+ / 768-` non-move lines with `update_library.py` detected as rename, `0` added suppressions).
- **Changes:** Moved `apps/issuer-library/update_library.py` → `src/deploy_workflow/update_library.py` (`ROOT = HERE.parents[1]`, `PACKAGED = not (ROOT / "pyproject.toml").is_file()`), left thin CLI shim at `apps/issuer-library/update_library.py` preserving `Smoke-test.ps1:13` and `cpos_launch._library_command`, deleted `apps/issuer-library/pyproject.toml` and `apps/issuer-library/credit_os/*.py` (keeping `SOURCE.md`), dropped `"issuer-library"`, `[tool.uv.workspace]`, and `[tool.uv.sources]` from `pyproject.toml`, refreshed `uv.lock` offline (`uv sync --locked --offline` removed `issuer-library`), updated `.importlinter` (dropped `credit_os` root/forbidden, registered `update_library` in Layer 3) and `tests/test_quality_gate.py`, updated `cpos_launch.py`, `react_frontend/preview.py` (typed import, removed dynamic `_LibraryPublisher`/`cast`), `tools/stress_test.py`, `apps/issuer-library/packaging/runtime.py` (`_purge_stale_credit_os`), 9 test files, `tests/test_issuer_library_packaging.py`, and `tests/test_credit_os_store.py`.
- **Gates & reviews:** `uv lock --check` (`Resolved 47 packages`); `uv run lint-imports` (`4 kept, 0 broken`); `uv run python tools/quality_gate.py --base 0106a5b80` (`0` findings); `uv run mypy` (`6` source files, `0` errors); `uv run pytest` across 22 affected suites (`2,047 + 371` passed, `1` skipped `CPOS_RETAINED_DIRECT_RUN`); `gitleaks git --staged` (`0` leaks); `mx-precise` PASS (`0H/0M/0L/3I`); `confidence-review` & post-edit `rewrite-tournament` completed; fresh whole-branch `mx-architect` `adversarial-reviewer` PASS (`0H/0M/2L/3I`). Ledger: `agent=mx-feature model=flash fix-rounds=0 gates-first-pass=n`.
- Not verified: full weekly pytest suite (`@pytest.mark.live`/`@pytest.mark.browser`, `tests/test_cpos_launch.py:4257`), real Windows target-host execution of `Smoke-test.ps1` / embeddable `python313._pth` / NTFS junctions, and `tools/stress_test.py` live execution.

## 2026-11-29 — Phase 5B-1: Option A R17 publisher consolidation part 1 (move `credit_os/*` into `deploy_workflow`)

- Base `origin/main` (`91c3d1f9f`), branch `refactor/phase-5b1-consolidate-credit-os` (offline only; move-only waiver for 6 relocated `credit_os` files detected as `R`/`C` by `git diff -B -M`, `125` non-move insertions, net `-2` suppressions; `pyproject.toml`, `uv.lock`, `apps/issuer-library/pyproject.toml`, `apps/issuer-library/packaging/runtime.py` untouched until `5B-2`).
- **Changes:** Moved `apps/issuer-library/credit_os/{source,evidence,handoff_fields,cashflow,store}.py` and `catalog.json` into `src/deploy_workflow/credit_os/` (updating `store.REPO = HERE.parents[2]`, identical for both repo checkout and Windows `engine/src/deploy_workflow/credit_os/store.py` bundle), left zero-suppression 6-line `sys.modules` transitional aliases in `apps/issuer-library/credit_os/*.py`, registered `credit_os` in `.importlinter` Layer 3, removed `# type: ignore[import-untyped, unused-ignore]` in `react_frontend/coverage.py` and unused `# noqa: F401` in `tests/test_cp2_scorecard.py`, updated all production/tool/script consumers (`credit_snapshot_workbook.py`, `react_frontend/{coverage,library_cards,run_metadata}.py`, `update_library.py`, `build_fixtures.py`, `stress_test.py`) and 19 test files (including `tests/test_cpos_register_scope.py:323-327`), and added causal checkout/bundle/alias-identity tests in `tests/test_credit_os_store.py`.
- **Gates & reviews:** `uv run lint-imports` (`4 kept, 0 broken`); `uv run python tools/quality_gate.py --base origin/main` (`0` findings, `260` lines in scope); `uv run mypy` (`19` files, `0` errors); `uv run pytest` across 26 affected suites (`1,865 + 94` passed); `prettier --check` on `web/src/pages/connected/report/leads/fixtures/*.json` (`0` diffs); `gitleaks git --staged` (`0` leaks); `mx-precise` PASS (`0H/0M/1L/1I`, `I001` fixed); fresh `mx-architect` caught probe-regenerated fixture JSONs (High), reverted and verified via scoped `mx-architect` re-review PASS (`0H/0M/0L`). Ledger: `agent=mx-feature model=flash fix-rounds=0 gates-first-pass=n`.
- Not verified: full weekly pytest suite (`@pytest.mark.live`/`@pytest.mark.browser`), Windows target-host `Smoke-test.ps1` execution (simulated via `runtime.bundle()` + `python -I`), and `pyproject.toml`/`uv.lock` workspace drop (Slice `5B-2`).

## 2026-11-29 — Phase 5A: `.importlinter` zero-ignore & `react_frontend` contract (`M-24`)

- Base `origin/main` (`91c3d1f9f`), branch `refactor/phase-5a-importlinter-zero-ignore` (offline only; `517` changed lines `<= 800`, `0` added suppressions).
- **Changes:** Extracted Layer-5 `src/deploy_workflow/handoff_contract.py` (`HEADINGS`, `HandoffTask`, `_checked_handoff`, `_proceed`, `_unheard`, `request_fingerprint`) and `src/deploy_workflow/method_specs.py` (`ROOT`, `METHOD_MARK`, `_RULE_OPENS`, `without_notes`, `method_sections`, `_method_file`, `method_heading`, `method_text`, `_sections`, `_scoped_sections`), lowered `owners.cpos_launch_methods` to Layer 5 (staying in `owners-listed`), preserved backwards-compatible re-exports & monkeypatch hooks (`cpos_launch.method_text` -> `_sections_fn=method_sections`), removed all 3 `ignore_imports` from `.importlinter`, added `react_frontend` + `core-never-imports-react-frontend` forbidden contract, and updated `tests/test_quality_gate.py` (`_tree` copies `react_frontend/`, `_layer_members`, causal zero-ignore & reverse-import tests) and `tests/test_library_index.py:452,461,471`.
- **Gates & reviews:** `uv run lint-imports --no-cache` (`5 kept, 0 broken`, `0` ignored imports, `363` files / `1,956` deps); `uv run python tools/quality_gate.py --base origin/main` (`0` findings); `uv run pytest` across 17 affected suites (`1,675 + 130 + 324` passed, `1` skipped `CPOS_RETAINED_DIRECT_RUN`); `gitleaks` (`0` leaks); `mx-precise` PASS (`0H/0M/2L/2I`, 2 Low import-hygiene items fixed); `confidence-review` & post-edit `rewrite-tournament` completed; fresh whole-branch `mx-architect` `adversarial-reviewer` PASS (`0H/0M/3L/1I`). Ledger: `agent=mx-feature model=flash fix-rounds=0 gates-first-pass=n`.
- Not verified: full weekly pytest suite (`@pytest.mark.live`/`@pytest.mark.browser`, `tests/test_cpos_launch.py:4257`), real Windows host `Smoke-test.ps1` execution (simulated via `python -I` layout probe), and synthetic `credit_os -> react_frontend` mutation inside `_tree()` (deferred to `5B` consolidation).

## 2026-11-29 — Phase 4C-2 relocate retired `web/fixtures/signal.json` out of static fixtures (`D-02`)

- Base Slice `4C-1` (`b7e94e957`), branch `chore/phase-4c2-delete-static-signal-fixture` (offline only, zero paid calls; pure 100% rename + test-only import updates).
- Changes: `git mv web/fixtures/signal.json web/test-fixtures/signal-scenes.json` (removing `signal.json` from `web/fixtures/` while keeping `web/scripts/duplication.mjs` untouched and preserving all 69 Signal test files / 1,296 tests), updated all 34 test-only imports under `web/src/pages/signal/`, and applied minor cleanup in `route-table.ts`, `Shell.tsx`, and `signal/test-helpers.tsx`.
- Automated gates: `npm --prefix web run lint`, `format:check`, `typecheck`, `unused` (`knip`), `duplication` (`3.00%`, `scripts/duplication.mjs` untouched), `audit` (0 vulns), `build` (`0` `signal-scenes`/`test-fixtures`/`signal.json` references in `web/dist/`), `test:scripts` (84/84), `CI=1 npm --prefix web run test:file:gates`, `npm --prefix web test` (`692/692` files, `10,549/10,549` tests; `97%` stmts / `98.41%` lines), `fallow@3.8.1 dead-code` (`0` issues), `tools/quality_gate.py --base b7e94e957` (`0` findings), `uv run lint-imports` (`4 kept, 0 broken`), `gitleaks_tracked.sh` (`no leaks`), and `tests/test_package_react_windows.py` + `tests/test_repo_rules.py` + `tests/test_signal_digest_snapshot.py` (`53 passed`) exited 0; `0` added suppressions.
- Reviews: `mx-precise` **PASS** (`0H/0M/0L/3I`) → fresh whole-branch `mx-architect` `adversarial-reviewer` **PASS** (`0H/0M/4L/3I`). Ledger: `agent=mx-feature model=flash fix-rounds=0 gates-first-pass=y` (escalated from `mx-scaffold` after `jscpd` gate caught `web/src` placement).
- Not verified: `npm --prefix web run proof:connected` (verified on parent `4C-1` `b7e94e957`); full Windows ZIP emission via `tools/package_react_windows.py`; full Python suite outside the 4 targeted suites.

## 2026-11-29 — Phase 4C-1 retire static `#/signal` mount (`D-02`, narrow amendment to `R10`)

- Base `origin/main` (`91c3d1f9f`), branch `refactor/phase-4c1-detach-static-signal` (offline only, zero paid calls; recorded `docs/rulings/2026-11-28-retire-static-signal-mount.md` with no `lifts:`/`configs:` — paid-run pause untouched).
- Changes: moved `SIGNAL` out of static `Shell.tsx` `ITEMS` into connected-only `SIGNAL` beside `COVERAGE`; removed `"signal"` from `SLICE_KEYS` (`data.ts`, retaining optional `LibraryData.signal` for `SignalLive`), `routeTable` (`route-table.ts`), `BARE_GROUP` (`App.tsx`), `GROUPS` (`fixture-data.mjs`), and unused `readSlice` re-export (`signal/routes.tsx`); kept all 56 shared Signal components intact; decoupled Signal component tests from static `<App>` (`SignalTestHost` in `signal/test-helpers.tsx`) and migrated `live/{group-settings,own-comments}.test.tsx` off `web/fixtures/signal.json`.
- Automated gates: `eslint --max-warnings=0`, `prettier --check`, `tsc --noEmit`, `npm audit` (0 vulns), `knip`, `jscpd` (2.64%), `build` (`0` `SignalPage`/`signalRoutes` occurrences in static `web/dist/assets/*.js`; `connected-assets/SignalLive-*.js` clean), `test:scripts` (84/84), `test:file:gates` (`open-from-disk.mjs` Chrome checks on `library`/`model`/`run`), `proof:connected` (2/2 Chrome & Edge), `fallow@3.8.1 dead-code` (0 issues), `tests/test_repo_rules.py` (19/19), and `80` Vitest suites (`1,503` tests) + `ConnectedApp.test.tsx`/`profile-refresh.test.tsx` (`229` tests) exited 0; `421` changed lines (`<= 800`), `0` added suppressions.
- Real-browser proof (`browser` `flash`, `1440×900`): verified static `http://127.0.0.1:18795/` rail lists only `Library`/`Model`/`Run` and `#/signal` + `#/signal/main/feed/for-you` render `"Page not found"` (`0` console/page/network errors), while connected `http://127.0.0.1:18796/signal` renders `Library`/`Coverage`/`Run activity`/`Signal` and the Signal UI cleanly (`0` console/page/network errors).
- Reviews: `mx-precise` **PASS** (`0H/0M/0L/1I`) → `confidence-review` & `rewrite-tournament` clean → fresh whole-branch `mx-architect` `adversarial-reviewer` **PASS** (`0H/0M/4L/4I`). Ledger: `agent=mx-feature model=flash fix-rounds=0 gates-first-pass=y`.
- Not verified: Impeccable visual critique (skipped per owner session ruling 2026-11-29); full unfiltered `npm --prefix web run test` coverage aggregation; full Python suite outside `test_repo_rules.py` and `test_signal_ai_gate.py`/`test_signal_ai_ruling.py`.

## 2026-11-29 — Phase 4B Signal live frontend (`M-40`, `local: true` Entra-free UI, and offline XML upload UI)

- Base `origin/main` (`239de051f`), branch `fix/phase-4b-signal-live-frontend` (offline only, zero paid calls; pre-flight confirmed PR #193 `b7278a89a` already resolved `H-11` and `M-38`; `web/connected.html` CSP `img-src 'self'` untouched).
- Changes: fixed `SettingsPage.tsx` concurrent group visibility race (`M-40`) via functional updater + per-group `visibleSeq` ref and tightened anonymous Digests gating; added strict `local: true` Entra-free work-PC rendering in `AccountControl.tsx` and `AccountsSection.tsx` (`/auth/me`-first, positive safe-integer `id`, zero `/auth/accounts` calls); added offline RSS/Atom XML upload UI in `SourcesSection.tsx`, `actions.ts`, `writes.ts`, and `live/service.ts` (`IMPORT_MAX_BYTES = 2 MiB`, synchronous `importingRef` guard, approved non-market sources only); preloaded lazy `SignalLive` in `profile-refresh.test.tsx`.
- Automated gates: `eslint --max-warnings=0`, `prettier --check`, `tsc --noEmit`, `npm audit` (0 vulns), `knip`, `jscpd` (3.00%), `build`, `test:scripts` (84/84), `test:file:gates`, `proof:connected` (2/2 Chrome & Edge), `fallow@3.8.1 dead-code` (0 issues), `profile-refresh.test.tsx` (3/3), `start/loading.test.tsx`, `CustomRun.test.tsx` (34/34), `ConnectedApp.test.tsx` (228/228), and all affected Signal/auth Vitest suites (216/216) exited 0; `0` net added suppressions, `761` changed lines (`<= 800`).
- Live browser proof (`browser` `flash`, `1440×900`, Slice `4B` `web/dist` on Slice `4A` `4c3831d0e` `--local-user "Eric Green"` runtime at `http://127.0.0.1:18794/signal`): passed all 6 checks (`AccountControl` local mode, `AccountsSection` Entra-free card with `0` `/auth/accounts` calls, `HY Desk` toggled to `Members only`, `Credit Wire` same-origin PNG logo under strict CSP `img-src 'self'`, `Import feed` absent on Proposed/Market rows, end-to-end `sample-feed.xml` upload -> `200` + `"Imported 1 new (0 folded)."` + imported story rendered in Latest feed; `0` console/page/CSP errors, `0` failed requests `>= 400`).
- Reviews: `mx-precise` **PASS** (`0H/0M/0L/3I`), `mx-adversary` FAIL (`1M` `profile-refresh.test.tsx` cold lazy timeout, `3L`, `2I`) → `mx-feature` Fix Round 1 → scoped `mx-adversary` re-review **PASS** (`0H/0M/0L/1I`) → `confidence-review` & `rewrite-tournament` clean → fresh whole-branch `mx-architect` `adversarial-reviewer` **PASS** (`0H/0M/0L/4I`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=n`.
- Not verified: Impeccable visual critique (skipped per owner session ruling 2026-11-29); single-pass parallel `CI=1 npm --prefix web run gates` (4 unrelated files hit Vitest worker-contention timeouts under host load 58–185 and passed serially); live external fetches or paid LLM runs.

## 2026-11-29 — Phase 4A offline local work-PC Signal mode, offline XML import, and `M-39` port consistency (`D-01`, `H-10`, `M-39`)

- Base `origin/main` (`239de051f`), branch `feat/phase-4a-offline-signal-backend` (offline only, zero paid calls; pre-flight confirmed PR #193 `b7278a89a` already resolved `H-11` and `M-38`).
- Changes: recorded `docs/rulings/2026-11-28-offline-local-work-pc-signal.md` (no `lifts:`/`configs:`; paid-run pause preserved); added `accounts.store.{validate_local_name,ensure_local_admin}` and loopback-only `--local-user`/`--accounts-dir` in `react_frontend/{__init__,__main__}.py` (refusing Entra/HTTPS/sign-in/preview/inside-root, `"local": True` in `/auth/me`); added atomic `signal.ingest.import_feed_bytes`, `signal import` CLI (`regular_open`, `O_NOFOLLOW`), and `POST /signal/api/sources/<id>/import` (`IMPORT_MAX_BODY = 2 MiB`, `_writer` auth before body read); enforced non-443 port and ASCII whitespace/control rejection across `fetch.{_locate,check_form,_redirect_url}` and `cli.py`; added deterministic `hypothesis` property tests (`tests/test_signal_properties.py`).
- Automated gates: `uv run pytest tests/test_signal_*.py tests/test_accounts_*.py tests/test_auth_*.py tests/test_react_frontend_signal.py tests/test_reference_fetch.py tests/test_repo_rules.py -q` (`2,611 passed`), `uv run lint-imports` (`4 kept, 0 broken`, `accounts` independent of `signal`), `uv run python tools/quality_gate.py --base origin/main` (`0 findings`), `gitleaks_tracked.sh` (`no leaks`), `0` net added suppressions, `790` changed lines (`<= 800`), all `12/12` reviewer probes exit `0`.
- Reviews: `mx-precise` **PASS** (`0H/0M/3L/2I`), `mx-invariants` FAIL (`1M` non-atomic import TOCTOU) & `mx-adversary` FAIL (`1M` whitespace/control in `_locate`/`_redirect_url`, `1L` `what` label) → `mx-feature` Fix Round 1 → scoped `mx-invariants` & `mx-adversary` re-reviews **PASS** (`0H/0M/0L`) → `confidence-review` & `rewrite-tournament` clean → fresh whole-branch `mx-architect` `adversarial-reviewer` **PASS** (`0H/0M/3L`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=y`.
- Not verified: live network fetches or paid LLM/AI calls (`CREDIT_OS_SIGNAL_AI=1`); Windows `regular_open`/ACL paths on macOS; web frontend build and live browser proof (Slice `4B`); full weekly pytest suite.

## 2026-11-29 — Phase 3C StartRun Basic-vs-Advanced visibility and Review edit parity (`M-22`)

- Base `origin/main` (`71e13372e`), branch `fix/phase-3c-startrun-basic-advanced` (offline only, zero paid calls; revised coordinator ruling preserved standing `context/1` contract and all 19 `.golden` snapshots while enforcing exact 1:1 visibility and Review edit-control parity).
- Changes: shared non-default/pinned predicates (`hasNonDefaultValuation`, `hasModuleOptions`, `hasPinnedAssumptions`, `shownAssumptionPins`) across `ContextStep.tsx`, `AssumptionFields.tsx`, `contextSummary.ts`, `valuation.ts`, `assumptions.ts`, `intake.ts`, `StartRun.tsx`, and `ReviewSheet.tsx`, plus `Review.edited` flags, `carriedAssumptionPins` (preserving uncheck UX without unmounting), and `StartRun.basicAdvanced.test.tsx`.
- Automated gates: `CI=1 npm --prefix web run gates` exit 0 (`691` test files / `10,522` Vitest tests, `eslint --max-warnings=0`, `prettier`, `tsc --noEmit`, `npm audit` 0 vulns, `knip`, `jscpd` 2.96%, `build`, `84/84` script tests, `test:file:gates`); `npm --prefix web run proof:connected` exit 0 (2/2 Chrome & Edge); `0` `.golden` rewrites, `0` net added suppressions.
- Real-browser proof + Impeccable critique (`browser` `flash`, `1440×900`, `http://127.0.0.1:18792/start` via `proof.serve`): verified plain Basic baseline (hidden in `More context`, exact 5 `Edit` controls in Review) and `Advanced`→`Basic` carried `Valuation and peers` + `Scenario assumptions` with `"Edit valuation and peers"` and `"Edit scenario assumptions"` deep-linking back (`0` console errors, `0` React warnings, `0` failed requests across 13 HTTP 200 responses, `0` markdown leaks).
- Reviews: `mx-precise` R1 FAIL (`2M`, `1L`) → `mx-feature` Fix Round 1 → `mx-precise` R1 Re-Review **PASS** (`0H/0M/0L`) → `confidence-review` & `rewrite-tournament` clean → fresh whole-branch `mx-architect` `adversarial-reviewer` **PASS** (`0H/0M/2L/3I`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=y`.
- Not verified: live paid LLM runs; full weekly Python pytest suite; cross-browser Safari/Firefox (covered Chrome & Edge only).

## 2026-11-29 — Phase 3 Slice 3A-2 (Auth Passcode Session Rotation, Unconfigured `serve(sign_in=True)` Guard, Coverage `_blocked` & `_stated_gaps`)

- Base `origin/main` (`71e13372e`), branch `fix/phase-3a2-auth-cards-coverage` (findings `M-33`, `M-29`, `M-30`).
- Scope: `sessions.py` + `registration.py` + `auth_routes.py` (atomic `redeem_passcode_and_rotate` under single `write_transaction`, old `token_hash` deleted + fresh 12h token minted + rotated `Set-Cookie` on `200`, unchanged session/no cookie on `401`/`403`/`429`, updated raw-HTTP auth & HTTPS `__Host-` proxy tests to verify rotation & old-token revocation), `react_frontend/__init__.py` (guard `serve(..., sign_in=True)` with `auth_config is None` before `signal_host.running` while keeping gate-only `make_server` tests valid), `library_cards.py` (`_blocked` checks `state.declared == "Blocked"` / `state.established is False` before `Bottom line`; `_candidate` `state=None`-safe), `coverage.py` (anchored possessive ReDoS-safe `_NO_GAP`, multi-line/`Basis:` `_is_no_gap_text`, placeholder/source-column `_is_no_gap_row`).
- Gates: `uv run python tools/quality_gate.py --base origin/main` exit 0 (`0` findings), `uv run lint-imports` exit 0 (`4 kept`), `256 passed` across 13 auth/coverage/cards/publication suites, `19 passed` in `test_repo_rules.py`, all 3 adversary probes exit 0 (8-thread DB & 6-thread HTTP rotation race, zero `SignalHost.recover`/`Loop.run_once` before `ValueError`, `< 0.4 ms` ReDoS), `0` net added suppressions, `<= 800` changed lines.
- Reviews & Ledger: `mx-precise` PASS (`H=0/M=0/L=0`), `mx-adversary` Round 1 FAIL (`2M/1L`) → `mx-feature` Fix Round 1 → `mx-adversary` Round 1 Re-Review PASS (`H=0/M=0/L=0`), `confidence-review` & `rewrite-tournament` clean, fresh whole-branch `mx-architect` `adversarial-reviewer` PASS (`H=0/M=0`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=y`.
- Not verified: Full weekly pytest suite, live browser Entra OIDC UI flow, frontend (`web/`) suites (no web files touched), GitNexus (index-only failed on invalid UTF-8 at 85%).

## 2026-11-29 — Phase 3 Slice 3A-1 (Library Publication, `sha256` Default, HTTP Deadlines/Per-IP & IPv6)

- Base `origin/main` (`71e13372e`), branch `fix/phase-3a1-server-library-network` (findings `M-15`, `M-16`, `M-17`, `M-19`; `M-18` verified already resolved on `origin/main` via `_fetch_key`, `285 passed`).
- Scope: `update_library.py` (`lstat`/junction-safe `remove_folder` propagating errors, POSIX `O_NOFOLLOW` lock, `target.is_junction()` refusal, `_check_contained_path` across `cp8_verdicts`/`handoff_zip`/`checked_bytes`, exception-safe staging cleanup), `credit_os/source.py` + `store.py` (`sha256(..., follow=False)` default, `ELOOP -> UnreadableFile`, symlink-safe `source_location`/`model_sources`), `http_base.py` + `run_start/service.py` (`per_address_limit` `16` HTTP / `None` HTTPS proxy, synchronized `connection_deadline` `2 * SOCKET_TIMEOUT`, IPv6 `AF_INET6` instance binding + RFC 5952 bracketed `hosts()` + `wildcard("[::]")`).
- Gates: `uv run python tools/quality_gate.py --base origin/main` exit 0 (`0` findings), `uv run lint-imports` exit 0 (`4 kept`), `596 passed` across `test_{update_library,credit_os_store,http_base,run_start_service}.py`, `700 passed` with `test_{credit_os_catalogue,react_publication,publication_reuse}.py`, `19 passed` in `test_repo_rules.py`, all 5 adversary probes exit 0, `0` net added suppressions, `<= 800` changed lines.
- Reviews & Ledger: `mx-precise` PASS (`H=0/M=0`), `mx-adversary` Round 1 FAIL (`3M/3L`) → `mx-feature` Fix Round 1 → `mx-adversary` Round 1 Re-Review PASS (`H=0/M=0/L=0`), `confidence-review` & `rewrite-tournament` clean, fresh whole-branch `mx-architect` `adversarial-reviewer` PASS (`H=0/M=0`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=y`.
- Not verified: Windows NTFS directory junctions / `O_TEMPORARY` publication lock (verified on macOS/POSIX); 120s real-clock deadline wait; full weekly pytest suite; GitNexus (index-only failed on invalid UTF-8 at 85%).

## 2026-11-29 — Phase 3 Slice 3B (Coverage Analytics A–F Frontend Fixes & Live Browser Proof)

- Base `origin/main` (`71e13372e`), branch `fix/phase-3b-coverage-frontend` (findings `M-28`, `M-31`, `M-34`, `M-35`, `M-36`, `M-37`, render-phase `setOpen(null)`; `MONITOR_GROUPS`/`CheckMark` dead exports verified already un-exported on `origin/main`).
- Scope: `coverageData.ts` (`commonPeriod` excludes duplicate-period `rows.length > 1` runs), `coverage/shared.tsx` + `Find.tsx` + `publishedReport.ts` (`prose()` trims & filters `methodNote`, `FindView` renders `IN_EVIDENCE` for non-empty referenced `impact` and routes `confidence` through `prose()`, `REGISTER_CODE_IN_TEXT` adds `[Cc]alculations? [KR]\d+`), `Monitor.tsx` (chronological period union ahead of unrecognized labels like `"Thereafter"`, `defaultPeriod` from first populated measure preferring CP-1 before `debt-maturing`, 2-tier sort keeping excluded `out` rows below cohort `members`), `Patterns.tsx` (sign-aware & negative-multiple-safe Y-axis labels, `Median (computed)` row when `levelMedian || differenceMedian` with current + prior trace links, `"Two measures"` drops `computed`), `Coverage.tsx` (extracted `selectShown()` + handler `closeIfHidden()` eliminating render-phase `setOpen(null)` with 0 ESLint suppressions).
- Gates & Fidelity Scope: `CI=1 npm --prefix web run gates` exit 0 (`690` files / `10,529` Vitest tests, `eslint --max-warnings=0`, `prettier`, `tsc --noEmit`, `knip`, `jscpd` `2.96%`, `audit` 0 vulns, `build`, `84/84` scripts, `test:file:gates`), `npm --prefix web run proof:connected` exit 0 (`2/2` Chrome & Edge), `fallow dead-code` 0 issues, `gitleaks_tracked.sh` 0 leaks, `19 passed` in `test_repo_rules.py`, `0` net added suppressions, `<= 800` changed lines.
- Real-Browser & Impeccable Proof (`browser` `flash` on live `http://127.0.0.1:18791/coverage` at `1440×900`, 4 synthetic issuers + CP-3C `debt-maturing` `FY2025`/`FY2026`/`Thereafter`): verified Monitor default `FY2024`, option order `["FY2023","FY2024","FY2025","FY2026","Thereafter"]`, Cash descending cohort-above-`other unit` sort, Patterns `Median (computed)` with 3 current/2 paired & `"Two measures"` without `computed`, Find `IN_EVIDENCE` impact/confidence/methodNote redaction, Rank `M-28` repeated-row exclusion, Modules drawer close on filter (`0` console errors, `0` React warnings, `0` failed requests across 15 HTTP 200 responses); Impeccable critique confirmed clean typography/contrast/zero markdown leaks (pre-existing Monitor fold density & Patterns heat-grid overflow noted out of slice scope).
- Reviews & Ledger: `mx-precise` PASS (`H=0/M=0/L=0`), `confidence-review` & `rewrite-tournament` clean, fresh `mx-architect` Round 1 FAIL (`1M` `Monitor.tsx` CP-3C `debt-maturing` default period / `2L`) → `mx-feature` Fix Round 1 → `mx-architect` Round 1 Re-Review PASS (`H=0/M=0/L=0`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=y`.
- Not verified: Full weekly Python pytest suite (only `test_react_coverage.py`, `test_react_library_cards.py`, `test_repo_rules.py` ran; 0 Python source files changed); GitNexus (index-only failed on invalid UTF-8 at 85%).

## 2026-11-28 — Section-review remediation Slice 2A (`H-06`, `H-07`, `H-08`, `M-25`, `M-26`)

- Base `origin/main` (`71e13372e`), branch `fix/phase-2a-ci-oracles-knip`; offline CI/test verification (`USD 0.00` paid calls; `375 <= 800` changed lines, `0` net added suppressions).
- Repaired `tests/model/test_gate.py` (independent 6-key `KEY_ENV_NAMES` assertion outside `os_trap`) and removed it from `tests/known-failures.txt` (updating line 4's missing-ruling note); replaced the manual file allowlist in `.github/workflows/checks.yml` with `-m "not live and not browser and not slow" $deselect tests proof/test_launcher.py` plus `fetch-depth: 0` on `fast-tests`; registered `slow` in `pyproject.toml` for the 4 workbook-heavy `test_credit_snapshot*.py` files and 8 `genuine_*` tests in `test_financial_workflow.py`; added `fetch-depth: 0` to `weekly-tests.yml` and targeted `'EricMG13/credit-os2'` in `work-pc-pack.yml`; repaired the 2 silently rotted omitted suites (`Box.origin_scheme` in `test_run_start_standing_portfolios.py`, `msal`/`fast-check` usage entries in `requirements_table.py` + `test_final_audit_tools.py`); replaced circular production-helper oracles in `test_downside_follows_forward_model.py` and `test_financial_workflow.py` with independent pure-Decimal/literal and raw-register oracles.
- Gates & reviews: `probe_checks_fast_tests_shallow_checkout.py` exit `0`, `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), `2,850` passed across all 59 previously-omitted test files (`-m "not live and not browser and not slow"`), `320` passed across targeted suites, `25` passed in `test_gate.py`, `24` passed in `test_financial_workflow.py`, `confidence-review` clean (`rewrite-tournament` exempt for test/CI/config changes), `mx-precise` PASS (`H=0, M=0` after 1 fix round), and fresh whole-branch `mx-architect` adversarial review PASS (`H=0, M=0, L=4, I=3`).
- Not verified: live GitHub Actions runner execution, full single-command run of all ~13,838 tests, remaining `@pytest.mark.slow`/`live`/`browser` tests, and the 2 remaining `known-failures.txt` entries whose ruling files do not exist in this repo.

## 2026-11-28 — Section-review remediation Slice 1C-1 (`H-02`, `M-05`, `M-07`)

- Base `origin/main` (`71e13372e`), branch `fix/phase-1c1-cpos-locking`; synthetic/unit offline proof (`USD 0.00` paid calls; `385 <= 800` changed lines, `0` net added suppressions).
- Acquired `_single_writer(directory)` at entry of `cpos.run_live_handoffs` (before `module_width`, `recorded_web_lookup`, `HandoffExecutor`, `run_handoffs(..., _locked=True)`, `"stopped"` logging, and `_release`), inside `HandoffExecutor.__init__` (releasing on exit; adding `_locked: bool = False` for external lock holders in `__init__` and `_enter`), and in `cpos_launch.prepare` (single `context`/`directory` resolution via `_target_directory`, immediate lock on existing directories, deferred `_lock_for_write` on fresh directories so refusals write nothing); made `Budget._make_dirs` race-safe with `exist_ok=True` while preserving `FileExistsError` on non-directories and parent fsyncs.
- Gates & reviews: `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), targeted `test_cpos_parallel.py`, `test_cpos_launch.py`, `test_handoff_loop.py`, `test_budget.py`, `test_repo_rules.py` passed, `confidence-review` & post-edit `rewrite-tournament` (Incumbent held), `mx-precise` PASS (`H=0, M=0`), `mx-invariants` PASS (`H=0, M=0`), `mx-adversary` PASS (`H=0, M=0`), and fresh whole-branch `mx-architect` adversarial review PASS (`H=0, M=0, L=1, I=2` on `1C-1`).
- Not verified: full weekly `pytest` suite, skipped `CPOS_RETAINED_DIRECT_RUN` test (`test_cpos_launch.py:4257`), Windows `msvcrt` `.run.lock` path, multi-process OS-level contention across separate processes, and live provider execution.

## 2026-11-28 — Section-review remediation Slice 2B (`M-23`, `M-27`)

- Base `origin/main` (`71e13372e`), branch `fix/phase-2b-gate-and-packager`; synthetic/unit offline proof (`USD 0.00` paid calls; `783 <= 800` changed lines, `0` net added suppressions).
- Hardened `tools/quality_gate.py` (`resolve_base` merge-base diffing, `_parse_error` UTF-8-sig/BOM/`SyntaxError` handling failing closed on unmodified `[syntax]` crashes and unkept parse errors, `FILE_LEVEL_CODES` row-1 retention on owned paths, `git diff -a -U0` for NUL-byte `.py` files, exact old-to-new hunk anchor mapping for deleted/replaced decorators without downstream overreach, non-blank `MOVED_RUN = 3`, and UTF-8-safe `_run` decoding); hardened `tools/package_react_windows.py` & `Run-React-Proof.cmd` (deduplicated `CP1_ANSWER_KEY`, case-insensitive & Windows-hazard path/collision checks preserving `.env.example`, symlinked `web/dist` and reserved bundle path guards, `connected.html` verification preserving CRLF in `Run-React-Proof.cmd`, and `ZipFile.testzip()` before `.zip.sha256`).
- Gates & reviews: all 7 `probe_2b_*.py` probes exit `0`, `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), `81` passed across `test_quality_gate.py`, `test_package_react_windows.py`, `test_repo_rules.py`, `confidence-review` & post-edit `rewrite-tournament` (Incumbents held), `mx-precise` PASS (`H=0, M=0`), `mx-adversary` Round-3 PASS (`H=0, M=0, L=0, I=2`), and fresh whole-branch `mx-architect` adversarial review PASS (`H=0, M=0, L=0, I=3`).
- Not verified: Windows host `cmd.exe` execution of `Run-React-Proof.cmd`, live `npm ci`/`npm run build` inside `package_react_windows.package()`, and full weekly `pytest` suite (`tests/test_final_audit_tools.py` has 2 pre-existing `origin/main` `KeyError: 'msal'` failures resolved in disjoint Slice 2A).

## 2026-11-28 — Section-review remediation Slice 1C-2 (`M-06`)

- Base `origin/main` (`71e13372e`), branch `fix/phase-1c2-copilot-close`; synthetic/unit offline proof (`USD 0.00` paid calls; `504 <= 800` changed lines, `0` net added suppressions).
- Synchronized `CopilotAdapter` `complete()`, `drain_compactions()`, and `release()` under `self._lock` and serialized `close()` under outer `self._close_lock` with `_stopping` / `_close_notes`; tracked in-flight `_exchanges` and mutable `call.sent` across `_exchange` -> `_run_exchange` so pre-send close/timeout settles `not_sent` (`PRE_SEND_FAILURE`, `spent == 0`) while post-send cancellation preserves `sent_unknown` (`ADAPTER_CLOSED`); added `_run_on_loop` timeout handshake, upfront `_exchanges` cancellation in `_shutdown`, bounded `_cancel_pending` fallback on `_shutdown` timeout, and `_drain_stopped_loop` before `loop.close()` (eliminating hung `complete()` calls, `Event loop is closed` callback errors, unawaited coroutine warnings, and `Task was destroyed` warnings).
- Gates & reviews: `probe_1c_round{1,2,3}.py` all exit `0` (zero warnings), `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), `test_copilot_adapter.py` + `test_repo_rules.py` passed, `confidence-review` & post-edit `rewrite-tournament` (Incumbent held), `mx-precise` + `mx-invariants` + `mx-adversary` PASS (`H=0, M=0`), and fresh whole-branch `mx-architect` Round-3 adversarial review PASS (`H=0, M=0, L=1, I=1` on `1C-2`).
- Not verified: full weekly `pytest` suite, live GitHub Copilot SDK/CLI subprocess teardown (`USD 0.00` spend), and real OS thread exhaustion.

## 2026-11-28 — Section-review remediation Slice 1B-2 (`H-04`, `M-08`, `M-09`, `M-10`, `M-32`)

- Base `origin/main` (`92f408a2e`), branch `fix/phase-1b2-delivery-cp8-rec`; synthetic/unit offline proof (`USD 0.00` paid calls; `506 <= 800` changed lines, `0` added suppressions).
- Unified `changes_check` prefix/suffix currency, sign, bracket and uppercase-scale parsing (`_prefix_pattern`, `_figure_context`, ISO `_CODES` whitelist, bounded in-place lookback) so signed/bracketed currency differences catch K8 without non-currency acronym regressions; updated `markdown_delivery` (`currency` fallback to `money`, trailing `Basis:` extraction to `Fact.basis` with verbatim `raw_lines` citations), `handoff_delivery` (`hide_comments(..., strip_inline=True)` outside inline code/fences while `credit_snapshot.py` opts out via `strip_inline=False`, verbatim `Citation.quote` across `mapped_module` and `model_handoff_delivery._literal_tables`), `prose_checks.figure_issues` (`_visible` HTML-comment stripping outside findings), `changes._BRACKETED` (`(12.3%)`, `(4.5x)`), and `recommendation.valuation` (6-decimal `ROUND_HALF_UP` before `band()`, keeping `band()` and `Valuation.difference_bp` exact).
- Gates & reviews: `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), `probe_1b2_round{1,2,3}.py` all exit `0`, `2,591` passed across 19 targeted delivery/changes/prose/recommendation/snapshot/repo-rules suites, `confidence-review` & post-edit `rewrite-tournament` (Incumbent held), `mx-precise` PASS (`H=0, M=0`), `mx-adversary` PASS after Round-3 `mx-autonomous` → fresh `mx-feature` (`H=0, M=0, L=0, I=2`), and fresh whole-branch `mx-architect` adversarial review PASS (`H=0, M=0, L=0, I=3`).
- Not verified: full weekly `pytest` suite, `mutmut` mutation testing, GitNexus index refresh, and live/browser runs (backend-only slice).

## 2026-11-28 — Section-review remediation Slice 1B-1 (`H-03`, `H-05`, `M-11`, `M-12`, `M-13`)

- Base `origin/main` (`959b3232c`), branch `fix/phase-1b1-doc-extraction`; synthetic/unit offline proof (`USD 0.00` paid calls; `799 <= 800` changed lines, `0` added suppressions, `-1` removed `# noqa: BLE001`).
- Fixed `pdf_headers` per-column durations (`3M`/`12M`/`Year`) and BS flow-duration residue; `statement_compose` contract validation before `_checks`/OCR gate, `_validate_options` runtime `TypeError` checks, and zero-declared-column `_checks`; `docx_text` `ZIP_STORED`/`ZIP_DEFLATED`-only pre-open check and bounded 64 KiB chunk reads; `inline_xbrl` valueless HTML5 attribute `ValueError` handling; `portfolio_workbook` explicit corrupt `.xlsx` reporting across `_XLSX_ERRORS` (incl. `ZIP_BZIP2`/`ZIP_LZMA`) without touching `deploy_vii`.
- Gates & reviews: `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), `probe_1b1_round1.py` exit `0`, `1,313+` targeted extraction/compose/workbook/launch + `274` workflow/cp1_check + `19` repo-rules tests passed, `confidence-review` & post-edit `rewrite-tournament` (Incumbent held), `mx-precise` + `mx-adversary` PASS (`H=0, M=0` after 1 fix round), and fresh whole-branch `mx-architect` adversarial review PASS (`H=0, M=0, L=0, I=3`).
- Not verified: full weekly `pytest` suite, `CPOS_RETAINED_DIRECT_RUN` skipped test (`test_cpos_launch.py:4229`), `LargeZipFile` >4 GiB live archive, GitNexus index refresh, and live/browser runs.

## 2026-11-28 — Section-review remediation Slice 1A (`H-01`, `M-01`, `M-02`, `M-03`)

- Base `origin/main` (`959b3232c`), branch `fix/phase-1a-engine-fidelity`; synthetic/unit offline proof (`USD 0.00` paid calls; `792 <= 800` changed lines, `0` added suppressions).
- Fixed sparse financing/add-back `not_applicable` vs `absent` (`NOT_SOURCED`) vs `missing`/`conflicting` (`NOT_STATED`) across `deploy_vii` adapter, kernel `registers`/`history`/`statements`, `canonical_kpis`, reconciliations, and `model_readiness`, preserving Deploy VI's `PARTLY_STATED` LTM rule for absent interims; fixed corrupt `.xlsx` fail-closed parity in `portfolio_export._WORKBOOK_ERRORS`, `_same_cell` operator/strictness, `_price_consistent` exact `half_unit` corner bounds, and explicit-zero NAV/price validation in `summary_findings`.
- Gates & reviews: `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), causal probes (`probe_m01_bad_comment.py`, `probe_h01_ltm_not_applicable.py` exit `0`), `1,147+` targeted engine/export/model tests + `test_repo_rules.py` passed, `confidence-review` & post-edit `rewrite-tournament` (Incumbent held on `_resolved`, `_price_consistent`), `mx-precise` + `mx-invariants` PASS (`H=0, M=0` after 1 fix round), and fresh whole-branch `mx-architect` adversarial review PASS (`H=0, M=0, L=1, I=3`).
- Not verified: full weekly `pytest` suite, slow `genuine_*` cases in `tests/test_financial_workflow.py` (no `work/qualified-cp1-v4` archive in worktree), GitNexus incremental re-index (`Invalid UTF-8` Kuzu FTS error), mutation testing, and live/browser runs.

## 2026-11-30 — Coverage, Signal and Library desktop critique fixes

Chrome exercised the synthetic 8777 preview at 1024×900 and 1440×900 on branch `feat/clean-sheet-all-screens`, base `2947dde308cfe5031249837906d3d6723f73207c`. The active entry and all 32 served bundles matched the manifest for source fingerprint `d5b4c3e17f0ee51457277b21e1eacb68ca68e040ae2327edbea4f9afc35b5173`.

- Coverage kept FY2024 when moving from Monitor to Rank and back. Packaging selected Corvane with populated issuer detail, and an empty cohort showed no active issuer. The comparison table started at 550 and 532 px and fitted both widths. Calculations, period-specific units and trace links used the existing data path.
- Signal kept the filtered feed, original URL, scroll offset and exact comment control through opening Corvane’s four-comment thread and pressing Escape. A direct thread address still closed to its group. The second headline appeared at 672 and 646 px. Source status opened the delivered failures for Northgate Ratings and Market backdrop. The dated metrics, expanded report links and raw market diagnostics remained available.
- Library kept Atlas’s 15 October standard assessment and 12 November latest report distinct and linked to the correct editions. The reported sector labels selected Tessaly and Birch independently. The four area links fitted one line at both widths and the colour key was available beside the filters.
- Confidence review and post-edit rewrite review checked the Monitor selection/disclosure path and Signal thread origin. Keeping the feed mounted preserves its search, revealed stories and focus without serializing them. Deferred rendering of Monitor detail avoids computing hidden cohort histories. Keyboard interaction, direct links, empty results, period changes and missing data were checked against the desktop fixture and focused tests.
- Production build, TypeScript, changed-file ESLint, Prettier and 291 focused frontend tests passed. The repository Python gate reported the same 12 findings recorded before this change. Its HEAD comparison had zero changed Python lines. No provider run was involved.

## 2026-11-30 — Desktop polish for the synthetic demo on port 8777

Browser evidence covers the working tree of `feat/clean-sheet-all-screens`, based on `2947dde308cfe5031249837906d3d6723f73207c`. The served source fingerprint was `a00d2607fe545eacba359b6ac9aeefa4bfae50301a934120cc5537c97d4cd7aa`. All 32 served JS and CSS files matched the build manifest.

- Chrome rendered 46 demo routes and states at 1024, 1280 and 1440 px. All 138 had headings and fit the viewport. The Patterns grid previously extended to 1502 px at 1024. The corrected grid accommodates its chart at each desktop width. Coverage filter disclosure accepted Enter, retained the sector selection when collapsed and returned focusable controls when reopened.
- Rendered review covered the shared header, issuer report, Coverage summaries, Signal composer and sign-in/operations surfaces. The disclosure brings Monitor figures into the first viewport. The selected view, date, units, limitations and evidence controls remain legible.
- The separate local demo adapter now serves the synthetic intake template, distinct running and capped records, and issuer-specific report inputs. The Atlas deep report showed 3.55x for FY2025 and Tessaly showed 3.40x for Q3 2026. Other catalogue fixtures retained their own periods and values. An unknown report or run ID returned 404. Browser checks covered intake display and run status, without submitting an analysis.
- Frontend build, targeted ESLint, Prettier and 79 focused tests passed. The default Python gate reported 12 findings in pre-existing branch changes compared with origin/main. The check against this worktree's base found zero Python changes in scope. The demo adapter lives outside the repository.

## 2026-11-29 — Weaker Modules PR 1 (PR 1a + PR 1b): CP-DR host search, 2-pass loop, leak blocker, open fetch, subprocess PDF & Start Run disclosure

- Base `71e13372e`, branch `feat/weaker-modules-upgrade`, ledger run `weaker-modules-pr1a-2026-11-29-r2` (`task-1a-1`, `task-1a-2`, `task-1b-1`, `task-1b-2` all settled & accepted; offline only — USD 0 provider spend; `pyproject.toml`, `uv.lock`, `web/package.json`, `web/package-lock.json`, `docs/reuse/selected-methods/`, `web_allowlist.json`, and `tests/test_update_library.py` untouched).
- **Ruling R1:** Recorded `docs/rulings/2026-11-29-cpdr-host-web-search-and-pdf.md` (no `lifts:` or `configs:` line; preserves live-provider pause across all 10 `CONFIG_MODELS`), spec `docs/superpowers/specs/2026-11-29-weaker-modules-upgrade.md`, and plan `docs/superpowers/plans/2026-11-29-weaker-modules-upgrade.md`.
- **PR 1a (`2bc285b5d` — Task 1a.1 & Task 1a.2):**
  - Host-controlled stdlib Brave (`GET`) + Tavily (`POST` via `webfetch.post_json`, zero redirects) search client (`websearch.py`, `MAX_SEARCHES = 16`, `search_api_unconfigured` fallback), `CREDIT_OS_SEARCH_API_KEY` redaction (`redact.py`), `sec_efts_search` (`efts.sec.gov`), injectable read-only `signal_search` on `Runtime` (fail-closed UTC cutoff, `MAX_SIGNAL_SCAN = 500`), hardened `neutralise`, and universal pre-flight `check_outgoing_query` gating all 6 outbound tools with redacted `web_query_blocked` events, CSV adjacent-column splitting, numeric issuer-name allowance, `context`/`context.json` exclusion, and converted `.html.jsonl`/`.htm.jsonl`/`.docx.jsonl` stopword/stem handling.
  - Reviewed 32-domain `web_denylist.json` (zero overlap with `web_allowlist.json`), URL provenance (`discovered_urls`), Tier-1 vs Tier-2 redirect-hop denylist & public-domain checks (`host_denied`, explicit `:0` port refusal), `Retained.trust_tier` (`tier1_primary`/`tier2_open`), and isolated subprocess `pypdf` extractor (`pdf_extract.py`, `PYTHONSAFEPATH=1`, `stderr=DEVNULL`, POSIX `RLIMIT_CPU`/`RLIMIT_FSIZE`/best-effort `RLIMIT_AS` + per-page `ru_maxrss`, `≤ 5 MB`, `≤ 150` pages, `≤ 2M` chars, atomic `{sha256}.pdf.txt` sidecar, zero in-process `pypdf` import).
- **PR 1b (Task 1b.1 & Task 1b.2):**
  - Added `research/plan.py` (`ResearchPlan` Pydantic schema, `DepthTracker` with atomic `research_plan.json`/`depth_state.json`, `snapshot()`/`restore()` rollback on `read_cap`, `_step_visible_line` H1/H2/fence/comment masking, 1 dedicated `DEPTH_PUSHBACK` slot outside `MAX_WRITES = 3`).
  - Wired distinct Copilot `host_web_search` in `handoff.py`/`cpos.py`/`cpos_launch.py` (strictly separate from legacy OpenAI `hosted_search` so `_unfetched` fetch-before-cite holds and Copilot incurs USD 0 OpenAI search holds), enforced `read_cap` on `_READ_CAPPED_TOOLS`, enabled Ruling R1 `web_lookup_offered("default", "CP-DR", "private") == True`, settled started-folder `recorded_web_lookup` before `CPDR_TWO_PASS_BLOCK` on default relaunch, injected read-only `?mode=ro` + `PRAGMA query_only = ON` SQLite `make_signal_story_search` via `--signal-root` (`inbox/runs.py` → `cpos_launch.py` → `cpos.py`, UTC `date()`/`datetime()` ordering, missing-table-only LIKE fallback), and hardened `_normalise_leak_text` to a fixed point verified over all `0x110000` Unicode code points (`M*`/`C*` strip + `NFKC` + `.casefold()`).
  - Updated Start Run disclosure in `run_start/submissions.py` (`copilot_search` + typed `HostSearchSummary`, zero secret/raw-provider/module-code leakage), `web/src/pages/connected/api.ts`, and `web/src/pages/connected/start/ReviewSheet.tsx` (`LeavesTheBuilding`: `StatusBadge`, `Leaves this host`, `Stays local` with private pre-flight blocking & local Signal read-only note, full legacy/gap fallback compatibility).
- **Verification & Fidelity Scope (offline candidate build, zero paid calls):**
  - `uv run python tools/quality_gate.py --base 71e13372e` → exit 0 (`0 finding(s) in 20 changed file(s), 9275 line(s) in scope`; `lint-imports` 4/4 contracts kept); `bash tools/gitleaks_tracked.sh` & per-file `gitleaks` on new files → exit 0 (`no leaks found`); agent drift `diff -rq -x 'cavecrew-*' ~/.gemini/config/agents .agents/agents` → exit 0.
  - Targeted Python suites (`972` passed across `test_cpdr_two_pass.py`, `test_cpdr_websearch.py`, `test_cpdr_open_fetch_pdf.py`, `test_web_lookup_tools.py`, `test_weblookup.py`, `test_handoff_loop.py`, `test_handoff_read_cap.py`, `test_run_start_submissions.py`, `test_repo_rules.py`, `test_quality_gate.py`; `93` passed in `test_cpos_launch.py` filtered; `1,786` passed, `1` skipped in broader `mx-precise` suite; `84` passed in `test_run_start_service.py`/`test_run_start_prior.py`).
  - Frontend gates: `npm --prefix web run typecheck`, `lint`, `format:check`, `unused` (`knip`), `duplication` (`jscpd`), `build`, `test:file:gates`, `fallow dead-code --root web --no-cache` (0 issues), and Vitest (`253` passed across `ReviewSheet*.test.tsx`, `ReviewStep.test.tsx`, `ConnectedApp.test.tsx`; `622` passed across all 45 `start/` test files).
  - Live Chrome acceptance proof & Impeccable critique (offline candidate build via `proof/serve.py` at `1280×900` with Brave Search configured, zero external network calls): verified Start Run → Review and start `"What leaves the building"` for both **Public filer** and **Private** issuer cases (`Brave Search + SEC EDGAR` badge, `Leaves this host`, `Stays local` public vs private pre-flight blocking copy, `0` stale `Yahoo Finance`/`OpenAI`/`CP-DR`/secret strings, `0` console errors, `0` failed network requests across 36 requests, `0` layout overflow).
  - Mutation testing (`mutmut 3.8.1` offline in `/tmp`): `handoff.py` leak blocker `129/135` (95.6%, 100% non-equivalent killed); `pdf_extract.py` validators `78/85` (91.8%); `research/plan.py` `376/527` (71.3%, `0` survivors on `_question_covered`).
  - Reviews & tournaments: `mx-advisor` plan critique (8H/5M/1L all accepted in Rev 2); PR 1a `mx-precise` + `mx-adversary` + `confidence-review` + `rewrite-tournament` + `mx-architect` **PASS (`0H/0M/0L/0I`)**; Task 1b.1 `mx-precise` **PASS**, `mx-invariants` **PASS**, `mx-adversary` M2-R2/M5-R2 resolved & exotic inline-backtick comment span `M2-R4` parked by owner ruling (2026-11-29); Task 1b.2 `mx-precise` **PASS (`0H/0M/0L/0I`)**; PR 1b `confidence-review` **PASS (`0` defects)**; PR 1b `rewrite-tournament` applied Challenger A on `research/plan.py` (kept incumbent on `cpos.py`); whole-branch combined PR 1 `mx-architect` `adversarial-reviewer` caught M-1 (`context`/`.html.jsonl` filename false-positive) + Low prompt wording, fixed with TDD (`/tmp/probe_pr1_arch_filename_blocker.py` exit 0), and scoped re-review **PASS (`0H/0M/0L/1I`)**.
- Not verified: live HTTPS/API calls to Brave, Tavily, SEC EDGAR, external PDF hosts, or live Copilot CLI model turns (`--live`, deferred to post-PR-4b Ruling R3); Linux kernel `RLIMIT_AS` enforcement (macOS XNU skips `RLIMIT_AS` below dyld cache; `RLIMIT_CPU`/`RLIMIT_FSIZE`/per-page `ru_maxrss` verified); Windows subprocess limits; full weekly pytest/Vitest suites; rebase/merge onto newer `origin/main` PRs #191–#193 (`239de051f`, touching `inbox/runs.py`, `run_start/submissions.py`, `VERIFICATION.md`, and `tests/test_update_library.py`).

## 2026-11-29 — Work-PC PDF/OCR stack (`pypdfium2`), Priority 1 PDF speedups, stdlib `.pptx`, and OCR benchmark

- Base `origin/main` (`239de051f`), branch `local_ocr_performance` (temporary `direct-http-testing` opt-in fully reverted before PR — zero diff on `adapter.py`, `copilot_adapter.py`, `cpos.py`, `test_adapter.py`; `docs/work-pc/WORK-PC-INIT-PROMPT.md` and `docs/audit/**` untouched).
- **Decision record & work-PC setup:** Recorded `docs/rulings/2026-11-29-work-pc-pdf-stack.md` and `docs/work-pc/WORK-PC-PDF-OCR.md` (linked from `docs/work-pc/README.md`). Pinned `pypdfium2==5.15.2` (BSD-3-Clause / Apache-2.0, zero transitive Python deps) under `[project.optional-dependencies] work-pc` in `pyproject.toml` and `uv.lock` (`uv sync --locked --extra work-pc`); core `[project] dependencies` and `apps/issuer-library/packaging/runtime.py` `PINS` remain unchanged.
- **Production PDF/OCR stack (`src/deploy_vii/pdf_text.py`, `preparation.py`, `handoff.py`):** Added single-pass `pdf_page_text` + `_has_form_xobject` and `pdf_cover_pages` (`cover_only` in `read_documents`), thread-safe `_PDFIUM_LOCK`-serialized `pypdfium2` extraction with automatic `pypdf` fallback, fail-closed encryption checks (`FPDF_GetSecurityHandlerRevision != -1`, `err_code in (4, 5)`, `is_encrypted`, `raise_pypdf_error`), strict byte/page/char/stream caps (`MAX_PDF_BYTES=50 MiB`, `MAX_PDF_PAGES=2,000`, `MAX_PDF_TEXT_CHARS=25,000,000`, `MAX_TABLE_COLS=64`, `MAX_TABLE_CELLS=20,000`), incremental-budget `lines_to_markdown`, shared `has_usable_page_text` parity across `pypdfium2`, `pypdf`, `preparation.pdf_page_text`, and `_read_pypdf_cover`, page-preserving `filter_relevant_pages`, and non-mutating `ocr_numeric_warnings` appended in `_Ocr.page()` (`section-sign-currency`, `colon-in-number`, `dot-thousands-currency`).
- **Stdlib `.pptx` & web UI (`src/deploy_workflow/pptx_text.py`, `cpos_launch.py`, `run_expectations.py`, `web/`):** Added streaming stdlib ZIP/XML `.pptx` extractor (OPC whitelist, bounded charts, 1-page-per-slide `MAX_SLIDE_CHARS=32,000`, `.importlinter` wired) and connected web support in `intake.ts`, `plain.ts`, `Calendar.tsx`, and `forecastData.ts` (`pptx?`/`jsonl?` in `FILE_NAME`).
- **Offline & authorized live benchmark evidence (`tools/ocr_benchmark*.py`, retained in scratch):** Offline root-cause fixes (`pdfplumber` `x_tolerance=1.5`, Docling `do_ocr=False` + compact Markdown tables, dot-leader table retention, Unicode dash/quote scoring). Real-PDF production `handoff._pages` with `pypdfium2==5.15.2`: TDG 10-K (160p) `0.311s`, Caesars 10-K (195p) `0.664s` (`23.6×` faster than `pypdf`, `100/100` golden recall, `83/83` negative-sign preservation, `read_documents == prepare` parity `True`). Authorized live OpenAI `sol-medium` 3-arm TDG benchmark (`CP-0..CP-1D`, `--web-lookup off`; scope caveat: `context.json` `"cutoff": "2024-09-30"` segregated the 2024-11-07 10-K as post-cutoff across all 3 arms): `pypdf-baseline` `$3.52` / `48.1m` (`14/30` golden), `pypdfium2-md` `$2.92` (`-17.1%`) / `31.9m` (`-33.6%`, `13/30`), `ocr-relevant-text` `$2.64` (`-24.9%`) / `33.2m` (`-30.9%`, `19/30`), zero CP-1 check issues across all 3 arms. No further paid calls after user confirmation.
- **Gates, browser proof & reviews (candidate `8ea2e194c`):**
  - `uv lock --check` → exit 0; `uv run python tools/quality_gate.py --base origin/main` → exit 0 (`0 finding(s) in 15 changed file(s), 9776 line(s) in scope`, `0` suppressions); `quality_gate.py --checks imports` → exit 0; `gitleaks_tracked.sh` & `BASE=main gitleaks_pr_history.sh` → exit 0 (`no leaks found`).
  - Targeted Python tests: `1,273 passed, 1 skipped` (`test_pdf_text.py`, `test_pdf_reading_order_fallback.py`, `test_pdf_form_text.py`, `test_pdf_fast_detect.py`, `test_react_sources.py`, `test_ocr_benchmark.py`, `test_cpos_launch.py`, `test_repo_rules.py`); simulated non-`work-pc` fallback (`sys.modules['pypdfium2'] = None`): `146 passed, 1 skipped` (only `test_extract_pdf_pages_with_real_pypdfium2_table_cover_and_form` skipped via `pytest.importorskip`); `checks.yml` & `weekly-tests.yml` updated to `uv sync --locked --group dev --extra work-pc`.
  - Web & live browser proof: `eslint`, `prettier`, `tsc --noEmit`, `knip`, `fallow@3.8.1` (`0 issues`), `duplication` (`<= 3.0%` after deduplicating `console.warn` spy in `plain.test.ts`), `npm audit --omit=dev` (`0`), `vitest` (`691` files / `10,541` tests, `97.01%` stmts), `test:scripts` (`84/84`), `build`, `test:file:gates`, and live `npm --prefix web run proof:connected` in Google Chrome `158.0.8127.88` and Microsoft Edge `158.0.4370.45` (`2/2 pass`) all exited 0.
  - Reviews: `mx-advisor` plan critique (4 findings applied), `mx-precise` PASS on Tasks A & B, `mx-adversary` security audit PASS (`H=0/M=0`), branch `confidence-review` & post-edit `rewrite-tournament` (incumbent held), whole-branch `mx-architect` `adversarial-reviewer` (M1/M2/L1/L2 fixed across 2 rounds with TDD & probes exiting 0; final scoped re-review **PASS `H=0/M=0/L=0/I=1`**).
- Not verified: Windows work-PC native runtime (`pypdfium2==5.15.2` Windows wheel, Tesseract 5.5.0, Poppler); full weekly Python suite and `@pytest.mark.live`/`@pytest.mark.browser` tests; `tests/test_cpos_launch.py:4257` (`CPOS_RETAINED_DIRECT_RUN` unset); live Chrome rendering of a `.pptx` upload beyond Vitest/jsdom and `proof:connected` synthetic workflow; standalone `bandit`/`pip-audit` CLIs locally; GitHub Actions runner execution prior to PR push.

## 2026-11-28 — Institutional voice, prose/fidelity checks, calc verifier, and host-session provenance

- Base `origin/main` (`959b3232c`), branch `swarm_tone_analysis_reports` (owner approval 2026-11-28, items 1–4; offline only — no paid provider calls, no swarm run, `docs/reuse/selected-methods/` untouched).
- **Slice 1 (ruling + `prose_checks.py`):** Recorded `docs/rulings/2026-11-28-institutional-voice-and-prose-checks.md` (cross-referenced from `2026-11-11-reader-and-issuer-report.md`). Extended Check 8 (eighth-point 3-decimal coupons `6.375%` only with `%`, `mm` currency scale, enumerated operational units), Fidelity Check (scale-equivalent shorthand `$29.5bn` against held millions/table headers and coarser 1-decimal display rounding in reader passages only; `key_figures_issues` stays exact; non-zero never rounds to zero; non-value columns & years/dates/refs excluded from scale inference; unary minus before currency handled in `_is_amount_alone`), and Check 11 (bans legacy textbook headings `Porter's Five Forces`, `PEST`/`PESTEL`/`PESTLE`, `SWOT`, `Overall credit view` under `## Findings`).
- **Slice 2 (pre-`METHOD_MARK` prompts):** Updated `PROSE_PASSAGES`, `_VOICE_HEAD`, `CP0_BLOCK`, and `CP6A_BLOCK` and added `CP2_PROSE_SCOPE_BLOCK` (folds Steps 5A–5B substance into `Key findings`, `Business and operating leverage`, `T2.10`; bans 5A–5C/Step 13 headings) and `CP3_DESK_VIEW_BLOCK` (Conditional Desk View) strictly before `METHOD_MARK`. Recomputed `CP4_DEEP_EXECUTED_SHA256_AT_39F1803` and updated 3 exceeded `INSTRUCTION_BUDGET` ceilings (`earnings_update`, `lite_credit_assessment`, `short_snapshot`) to exact measured totals.
- **Slice 3A (`calc_checks.py` + `.importlinter`):** Added pure stdlib (`ast` + `Decimal`, zero `eval()`) `## Calculations` arithmetic verifier in `.importlinter` layer 5 wired into `cpos_launch.checker()`. Validated read-only across all 8 in-repo fixtures (0 issues) and 752 real swarm handoffs (0 crashes, 0 false positives on descriptive/chained rows, real sum/rounding/zero-truncation errors caught).
- **Slice 3B (host-session provenance):** Exposed fail-closed `run_execution_mode` in `library_index.py`, propagated `executionMode="host-session"` only for host-session runs in `update_library.py` (keeping `/connected/library` and live/synthetic snapshots byte-identical), and rendered `"Host session · no independent QA"` in `FactChips` (`ReportLibrary.tsx`) and printed purpose report `qualifiers` (`export/reportExport.tsx`) using `DESIGN.md` warning tokens (`#9A3412` on `#FFF7ED` / `#FED7AA`).
- **Verification & Fidelity Scope (offline candidate build, zero paid calls):**
  - `uv run python tools/quality_gate.py --base origin/main` → exit 0 (`0 findings`, import contracts clean).
  - Targeted Python suites: `test_prose_checks.py`, `test_citation_chips_and_fidelity.py`, `test_calc_checks.py` (539 passed after confidence-review fixes), `test_cpos_launch.py` (1,126 passed, 1 skipped), `test_cpos_register_scope.py`, `test_quality_gate.py`, `test_library_index.py`, `test_methodology_selection.py`, `test_repo_rules.py`, `test_cp2_scorecard.py`, `test_react_publication.py`, `test_react_frontend.py`, `test_react_performance.py`, `test_react_runtime_identity.py` (all exit 0).
  - Web gates: `eslint --max-warnings=0`, `prettier --check`, `tsc --noEmit`, `knip`, `duplication`, `npm run build`, `node --test "scripts/*.test.mjs"` (84/84), Vitest (6 files, 171 passed), `fallow@3.8.1 dead-code --root web --no-cache` (0 issues).
  - Real-browser proof (candidate build on isolated `/tmp/cos-host-proof` fixture with `host-session-run` + `live-control-run`): `browser` subagent verified visible warning chip on `#overview` and `#deliverables` and absence on `live-control-run` across `1440×900`, `1280×800`, `1024×768` (0 console/network errors); `docs/design/preview/check-render.cjs --widths 1440,1280,1024` exited 0 (`9/9 ok`, `no failures`); visual inspection & Impeccable critique clean.
  - Reviews: `mx-advisor` plan critique (4H/4M/2L all ruled), per-slice `mx-precise` reviews (all PASS `H=0/M=0/L=0`), branch `confidence-review` (3 confirmed edge bugs patched with TDD), post-edit `rewrite-tournament` (incumbent held), whole-branch `mx-architect` `adversarial-reviewer` (initial `H=0/M=2/L=4/I=2`: ReDoS, unary-sign double-negation, `_is_note_on` minus-currency, and `DecimalException` comments fixed with TDD; scoped re-review **PASS `H=0/M=0/L=0/I=0`**).
- Not verified: live paid LLM runs or EDGAR swarm pass against the updated prompts (explicitly excluded); `test_credit_screening_pathway.py` pre-existing byte-pin drift on `origin/main`; full weekly pytest/Vitest suites; standalone `complexipy` CLI (not installed; McCabe `C901 <= 15` checked via `tools/quality_gate.py`); cross-checking `completion["module_execution"]` against `live/calls.jsonl`.

## 2026-11-28 — Outstanding slices integration (D-06, D-07, D-08, D-09, D-09a, D-150-CI)

- PR #150 (`2fd2b9a3`) and PR #184 (`fa3301cb2`, Gemini settings, static frontend retirement, React
  Fallow cleanup) passed 4/4 GitHub CI checks and merged into `main`.
- Office HTTPS proxy (`e0df02b1` / D-06), hosted Signal logging (`7e79650c`), reporting-currency
  Chrome proof (`0a540159`, adapted after static frontend retirement), Copilot Opus `2.39`
  bytes/token + reader overrun recording (`c596d2f2` / D-08 & D-09a Option 1 keeping `1x` holds),
  per-run Sector RV Bloomberg refresh adapter (`08e23c23` / D-07), and docs reconciliation
  (`fdb7f382`) integrated cleanly on `main` (`f42427ae`, after #186).
- Combined verification (zero paid calls): `tools/quality_gate.py` 0 findings, `gitleaks_tracked.sh`
  0 leaks, 2,471+ targeted pytest passed (incl. 5/5 Chrome GBP/CHF proofs, 19/19 repo rules, 36/36
  Sector RV refresh), `web` lint/format/typecheck/unused/duplication/build and 84/84 script tests
  passed, and live Run Start browser verification confirmed non-blocking `run:sector-rv-pending-refresh`.

## 2026-11-28 — Fallow duplicate exports after PR #150, and a correction to the entry below

- PR #150 added two exports whose names other files also export, so `fallow dead-code --root web`
  reported two duplicate pairs on main `549fa926`. Renamed `changes/model.ts` `stated` to
  `statedReason` and `moduleRecordsModel.ts` `statedGap` to `statedGapLabel`, with their callers
  and tests; behaviour and the `pathway` argument are unchanged. Fallow reports 0 issues.
- Correction to the PR #184 entry below: its figures were measured on `06e1c997`, before main
  (PR #150) was merged in. On the merged code, `test:file:gates` was killed at its 300 s limit on
  macOS after `/signal/main/settings/digests` (it is not in PR CI); Vitest under full parallel
  load passed 688 of 690 files, the two timeouts being in files the PR did not change. The
  post-merge review found the passport test importing the deleted browser module (fixed in
  `fa3301cb`) and this record's early claims.

## 2026-11-28 — Gemini settings, static frontend retirement, and React Fallow cleanup

- Base `origin/main` (`06e1c997`), branch `gemini_model_settings`.
- Added Gemini/Antigravity project settings (`GEMINI.md`, `.agents/agents/mx-*.md` synced with `~/.gemini/config/agents/`, `.agents/hooks.json` + `.agents/hooks/lint_edited.py` with fail-closed validation and external-symlink rejection, `client="gemini"` in `tools/dev_ledger.py`, updated `AGENTS.md` and `docs/superpowers/specs/2026-11-27-dev-coordinator.md`), verified by `tests/test_gemini_hooks.py` (22 passed, added to PR CI `fast-tests`), `tests/test_dev_ledger.py`, `tests/test_repo_rules.py`, and `diff -rq -x 'cavecrew-*' ~/.gemini/config/agents .agents/agents`.
- Retired the outdated static issuer-library frontend (`apps/issuer-library/credit_os/web/`, 27 orphaned `tests/browser_cdp_*` / `tests/browser_probe_*` scripts, and static-only Node/browser tests and CI entries), extracted shared headless Chrome helpers (`tests/browser_helper.py`), and preserved all active Python publication/packaging/React runtime paths (`test_model_shell_browser.py` 10 passed in Chrome, `test_issuer_library_packaging.py`, `test_package_react_windows.py`, 1,717+ targeted Python tests + `test_cpos_launch.py` 1,123 passed).
- Resolved all 16 `fallow dead-code --root web` findings (plus `MONITOR_GROUPS` for `knip`) with zero inline suppressions: `fallow dead-code --root web` reports 0 issues, `knip` 0 issues, ESLint/Prettier/tsc/duplication/build passed, Vitest `594/594` files (`9,877/9,877` tests), `test:scripts` `82/82`, `test:file:gates` passed.
- Clean-tree live browser proof (`CREDIT_OS_REQUIRE_CLEAN_SOURCE=1 npm --prefix web run proof:connected` and `CREDIT_OS2_DASHBOARD_PROOF=proof-artifacts/dev-dashboard node web/scripts/dev-dashboard-proof.mjs`) runs against the clean committed candidate `HEAD` in Google Chrome `158.0.8127.88` and Microsoft Edge `158.0.4370.45`, binding `source_commit`/`gitCommit` to the exact tested commit SHA in gitignored `proof-artifacts/`.
- Quality gate (`tools/quality_gate.py --base origin/main`): 0 findings across all changed Python files; `gitleaks` passed (`no leaks found`); independent `mx-precise` review + re-review passed (0 open High/Medium/Low).
- Not verified: `tests/test_reporting_currency_proof.py` fails on a pre-existing `origin/main` CP-1 fixture check (`T4.18 Asset type must appear in exactly one column.`); live Antigravity runtime hook firing; Windows packaging execution on Windows; full weekly pytest suite.

## 2026-11-27 — Signal reservation and paid write follow-up

- Independent review of `016302d3` found a stale worker could reserve after its claim had been
  recovered and a paid write fault could allow a manual retry before the next slot. Both new
  cases failed first with two SQLite connections and fake models. The repair checks ownership in
  the transaction that reserves the call and records paid storage faults at the planned story
  mark. 163 targeted tests passed, including the request handler and recovery tests. No live call.
- Review of `9a2078f2` found that an unsettled call or an unwritten failure receipt could still
  release a manual slot early. The two follow-up regressions failed first with synthetic model
  replies and SQLite faults. The repair keeps unsettled calls held and applies the post-call
  storage recovery to failure receipts. The fallback records the original trigger and planned
  story scope. 165 targeted tests passed, including the loopback request and hosted Signal paths.
- Exact-candidate review of `891e0403` found an unsettled call could still allow another digest
  call in the same pass past the per-pass limit, and CI reported two `Coverage.detail.test.tsx`
  failures after `main` made Monitor the default Coverage view. `ai_digest.Writer.draft` now stops
  further calls for the pass on `SettlementFault` (146 targeted Signal and repo-rules tests plus
  the changed-code quality gate passed), and `Coverage.detail.test.tsx` selects `?view=matrix`
  (eslint, prettier, tsc, and 35 Coverage tests passed). No live call.
- Adversarial audit of `fdd43c3c` found `ai_call.charge` did not catch `BudgetError` from
  `exact_sum`, non-SQLite post-reserve exceptions in `ai_call._settle` bypassed `SettlementFault`,
  `Coverage.detail.test.tsx` used substring focus assertions, the claim-retention test probed at
  `CALL_BOUND` rather than past it, and unrecordable post-claim failures landed in `left_due`
  instead of `held`. All five were fixed test-first, re-verified by scoped adversarial review
  (0 findings, 573 Signal pytest tests, 36 Coverage Vitest tests, quality gate 0 findings), and
  re-proved in real Chrome and Edge (`proof:connected`). No live call.

## 2026-11-27 — Sectioned review integration against main

- Combined draft `686d9837` with main `06e1c997`. Resolved twelve conflict paths. Kept main's
  Foundation comparison rules, Colour legends and Signal claim ownership, and the draft's evidence
  filtering, pathway labels and digest failure isolation.
- Owner decisions D-04 and D-05. Refuse new manual requests during a digest claim. A failed write
  advances the story mark only through the planned scope. The 113 ownership, recovery, concurrent
  SQLite and digest scope tests passed. The browser web changes passed TypeScript and 487 focused
  tests covering Foundation and Signal forms. This evidence uses fixtures. It records no paid run.

## 2026-11-27 — Outstanding-work baseline

- On main `06e1c997`, all 190 CP-2 scorecard tests and the reported Signal run-once regression
  passed. The former is covered by the heading-plus-tag test merged in #122. Signal used pinned web
  dependencies and the signed-in loopback test app.
- The five synthetic GBP/CHF reporting-currency cases stopped during CP-1 acceptance because T4.18
  lacked the required Asset type column. Browser assertions remain pending. All three inherited
  nightly failures reproduced. Two pin missing rulings and one pins the former three-key contract.
- Draft #150 at `686d9837` had four green checks. The merge trial against `06e1c997` found twelve
  conflicts. These results establish baseline scope only.

## 2026-11-26 — CP-3C currency and earnings-delta fidelity (PR #114)

- H3 synthetic CP-3C proof. A EUR due amount against a USD funding table withholds the maturity total
  check and explains the required conversion. The control for a foreign instrument beyond the horizon passes.
- H6 synthetic earnings-delta DOM proof. The lead displayed `+50 bps`, `+100 basis points` and
  `+0.5 percentage points` for the three handoff examples. PR #114 retained the fail-first probes and
  used jsdom for the render. Scope was fixture-only with no browser, provider or retained issuer run.

## 2026-11-27 — Coordinator activity timeline

Live Chrome and Edge exercised rejection, same-attempt recovery, refresh and retained drafts.
The coordinating Codex chat received the native review. Claude start/stop used fixtures because Claude Code was signed out.

## 2026-11-27 — Development coordinator and dashboard

- Real Chrome and Edge on the local dashboard verified the run selector, ranked decisions,
  decision details, reply drafting and copying, worker status, and unchanged ledger state.
  Impeccable review of desktop and mobile led to a hidden-until-focused skip link and tighter
  mobile worker columns. Fixture runs and worker decisions were synthetic.
- Retained native Codex observation verified Astra medium through the ChatGPT subscription.
  An isolated worker wrote the exact fixture and was accepted with zero reserved units.
- A disposable GitHub target blocked stale, failed and wrongly attributed proof and allowed
  the repaired tested tree. Claude subscription dispatch and production merge rules need
  separate qualification. See the development coordinator rollout plan for the pilot scope.
- The review repairs cover stale approvals, mismatched task and candidate evidence, canary
  rollback, worker deadlines, and preservation of explicitly revalidated work.
- The Windows ZIP retains the independent build manifest and hashes the same archived sources
  when packaged and extracted on different hosts.

## 2026-11-27 — Foundation and Signal integration

- Ported the focused follow-up from `ecc60c58` onto `cb0a438f`. Foundation kept only the data and chart changes needed for like-for-like comparisons and the previously approved Segments and Periods cases.
- Foundation and Modules used older TransDigm CP-1 data and synthetic cases for units, zero and gaps, and like-for-like comparisons. PR review added cases for equivalent, opposing and unrecognized swap scopes, source locators in Evidence, and comparable segment sales alongside mixed EBITDA.
- Signal used synthetic DOM tests for draft ownership across Settings tabs. Two SQLite connections checked late results, recurring recovery after restart or a busy write, queued requests, and reservation ordering when a model call starts after the digest claim.
- Not verified: live issuer or provider execution and the weekly full Python suite.

## 2026-11-27 — Event timeline interaction fidelity

The synthetic EventLane suite passed all 45 tests, including a marker click that focuses its row
and hover in both directions. The change only shares the four event handlers for enter, leave,
focus and blur. The marker and row still receive their own activation callbacks.

## 2026-11-27 — Sign-in parked Low and Info batch (after slice 6)

- Scope: 19 of the 29 parked sign-in Low/Info rows still open on `main` at `f300698c`, gathered
  from the slice 1 to 6 reviews and `docs/TODO.md` item 24. Accounts: a joiner-only name is no
  name (sign-in refused, not a 500); the reserved display name ignores case and joiners;
  `open_db(create=False)` never creates a folder or `accounts.db` (read-write URI open); NFC
  before analyst-name derivation; `--accounts-dir` also after the group; one CLI helper.
  Gate: no request re-creates a deleted store (the gate and all six `auth_routes` openers; 500,
  start-up still creates); a quoted or escaped session cookie is no session; the start-up
  inside-root check survives a vanishing path and stops if the shared folder goes; one public
  denial text and role set. Run start: a signed Submit with no summary says so; a digest-less
  signed summary shows the approval error first.
- Left out, with reasons in the plan: the folder named in the missing-store message, grapheme-safe
  cuts, the gate's clock, two structural rows for the next phase sweep, in-flight demotion (plan
  ruling), older builds reading `account_id`, and the owner rows (TODO 15, 23, 25, store
  ancestors, standing portfolios, duplicate analyst names, lockout window, scrypt under the lock).
- Tests: test-first per row; simulations are labelled (a case-variant spelling on Linux CI, a
  concurrent delete, Linux `listxattr`); the 403-close and start-up-order tests characterise
  existing behaviour. The digest-less summary message's component test is its fidelity check
  (scope: the signed Review step's error text).
- Checked on macOS: the accounts, auth, React, run-start, inbox and Signal suites, 3,335 passed;
  the one failure, `test_signal_settings.py::test_run_once_now_with_stories_in_scope_writes_no_issue_and_says_why`,
  fails identically on unchanged `main` (owner). The quality gate, import contracts and the web
  lint, format, typecheck, unused, duplication and build steps exited 0.
- Reviews: plan critique (Opus 5.5 xhigh, Fable limited) 3 High and 8 Medium, applied to the
  briefs; three task reviews passed; confidence review and rewrite tournament (one CLI helper
  merged); security review 1 Medium (a test failing on Linux CI) and pre-merge review 1 Medium (a
  test plugin replacing a shared fixture in the weekly run), both fixed and re-reviewed with
  their probes exiting 0. Two fix rounds.
- Not verified: Windows (`as_uri()` read-write open), a real Linux run (simulated), the weekly
  full suite, and the Signal settings failure's cause.

## 2026-11-26 — Sectioned code review of the app (branch `claude/compassionate-cori-rjp34q`), integrated

- Scope: offline only; no provider call, no paid run. Eleven path-disjoint sections of non-test app code, each in its own cloud sub-session; reviewers Sonnet (medium effort) running the `code-review` skill at xhigh on standing code with per-file coverage; fixes by `mx-feature` with a failing test first, `mx-adversary` on money, ordering and security fixes, two counted rounds, then `mx-autonomous` and a fresh `mx-feature`. A branch may not carry a regression against base `030805f` introduced by its own fixes. Plan critique by `mx-advisor`; findings needing a ruling are held for the owner.
- S05 (owners cp3-cpos, `030805f..0a08c46`, merged `c2b4a03`): fixed attemptless late-compaction double disclosure, reader parse before paid calls, empty period chart tables, comma grouping (`1,5` read as 15), gapped optional rows read as zero in statement identities (High), T4.18 faults, the forecast row reader and dated part-year flow bases. Retired-route findings (page_unit, cpdr, cpl10, cp3c, cp3d, cp4c native owner checks; `OwnerWorkflow(` built nowhere in `src/`) recorded, not fixed. Scope: deterministic unit tests on synthetic handoffs; coordinator re-ran the 714 targeted tests and the gate on the merged tree; no presentation change.
- S06 (signal, inbox, research, run_start, prompts, tools, react_frontend; `030805f..2967ade`, merged `0634e91`): 38 High/Medium fixed with fail-first tests, among them paid-call ordering in Signal digests (no double payment left on the tested paths), fence look-alike detection, the scheduler and run records, feed DTD checks and web-lookup row, charset and fetch-key handling; `mx-adversary` audited the money, ordering and security fixes; two regressions its own fixes caused were repaired to base behaviour. Open for the owner: a second paid digest call on a busy stale-claim settle (C5-T1), an older source id at a shared address (C9-T1), contrary limitations in the dossier (C10-F3), two findings in text sent to models. Coordinator re-ran on the merged tree: signal 1,881 (with `CI=true`), inbox and run start 884, react and launcher 476, research/prompts/tools 1,013 passed; gate 0. Fidelity (synthetic fixtures): the Activity module list for a queued custom run, Coverage's unreadable CP-2H row and the Teams "Run started" file count match their inputs.
- S10 (web connected: top level, start, visuals, coverage, library rows, export; `030805f..f953cc5`, merged `eb84325`): 41 High/Medium fixed, among them Back during an in-flight submit, focus routing, raw handoff reasons and citations drawn on the Forecast page (now drawn exactly or as "Amount recorded in model evidence."), purpose-report passages dropped without a withheld count, and period brackets kept in prose. Two existing assertions changed with the coordinator's approval, both now disclosing a passage base dropped silently. A lane-fitting regression was reverted to base. Open for the owner: lane label overlap and some citation shapes (Q7), the Portfolio Decision export (Q10), gap and chart/table disclosure (Q11). Coordinator re-ran on the merged tree: tsc, eslint and prettier on the changed files, knip, vitest connected 1,336 + top level 1,076 + ConnectedApp 228 + report 2,831, all passed. Fidelity, fixtures only: schedule amounts drawn exactly or as the evidence sentence; withheld counts match the unprinted fixture passages; no real issuer run or browser render.
- S03 (workflow core, `src/deploy_workflow/*.py`, 14 chunks, `030805f..e5d94b9`, merged `76d21d5`): 6 High and about 110 Medium fixed test-first, among them the delivery boundary, Credit Snapshot workbook cells and units, the EV copy-check scale, the bridge closing gap, method checks, CP-8 figure checks, reference portfolios, source-text extraction and control characters in request log lines; each fix replayed against base on test inputs and `tests/fixtures`. One conflict with `main` (`credit_snapshot._source_rows`) resolved keeping both sides. Fidelity: workbook cells compared with the literal handoff text and model JSON (kind, text, unit, number format) for the changed readers; issuer-library pages not re-rendered. Scope: synthetic and fixture inputs, no live run.
- S02 (engine input and model layer, `0634e917..74abe13`, merged after `main` `9b4fbe7` at `a9481bd`): money fixes (Anthropic usage merge, connect failures booked as not sent, the ruled 1 byte per token for anthropic and openrouter, Copilot partial or unavailable credits booked unknown, atomic budget markers), key redaction after escapes and in bad arguments, the handoff web row and workbook comment sheets, and the portfolio-export checker; two of its fixes regressed and were reverted to base, leaving two checker defects open for the owner. Coordinator re-ran on the merged tree: its 13 new test files and `test_changes` 812, `tests/model` 943, and the 59 files that use the changed modules 6,915 passed. Fidelity, fixture only: the trace drawer's passport kind word, Evidence text and TEST DATA banner match each fixture fact's citations and run kind.
- S09 (web report pages: Forecast, Overview, Changes, Modules, Evidence and the other analysis pages; `8cf9087..bceef8d`, merged after `07a69a0`): 4 High and about 50 Medium fixed test-first, among them source references kept off reader pages, figures, separators and qualifications drawn exactly, missing versus zero, pathway names, and search and trace reading hidden sections; one existing assertion changed with the coordinator's ruling (bridge amounts drawn without forced decimals). Open for the owner: gap phrases drawn as the evidence sentence, a dropped `restated` qualification, stress-chart parsing (Q18), a lead sentence above a gap table (Q20), the trace drawer on hidden lines and the portfolio-basis failure wording (coordinator fixes queued). One merge conflict with `main`'s report repair (`moduleFrameModel.proseSection`) resolved keeping both parameters. Coordinator re-ran on the merged tree: vitest report 3,098, ReportContent 52, ReportLibrary 103, visuals 480, export 116, libraryRows 36 passed; eslint, prettier and tsc clean. Fidelity: drawn values against synthetic handoff fixtures in 49 new tests (jsdom, no browser or real run).
- Codex refresh merged main `4f9689bd` and kept both verification records. On the merged tree: 645 targeted offline account, auth, Run Start, inbox and repo-rules tests passed, as did the Python gate and Node 24.16.0 typecheck. Seventeen Node tests checked sign-in and the queued report fixes against synthetic inputs, including hidden trace content, portfolio-basis errors and pathway-specific wording.
- S01 (engine core, `f3e13da..a49ef2ab`): preserved the Claude closures, reviewed the 52 other top-level Python files whole, and repaired the active PDF fallback for alphabetic agreement text. The 150 merged-tree tests and quality gate passed. Scope: synthetic PDF pages and report fixtures, including retained layout, original periods, table limitations, and trace lines. Unresolved historical chunk labels, retired-route findings and Q21 remain recorded in the review.
- S12 (accounts delta, `07a69a04..9f9ec894`): reviewed the original and newer main hunks, applied the existing Analyst/Admin policy to standing portfolio mutations, and made disable revoke current sessions atomically while retaining recorded sign-in timestamps. The independent static audit, merged-tree gate and 325 offline account, role and Run Start tests passed. Scope: SQLite lifecycle and test application paths, with no presentation change or production Entra proof.
- First-exchange hold (`bc74cdfc`): preflight prices the assembled initial CP-0 request from pinned inputs. Independent rate arithmetic and BASE/candidate request digests matched on the checked offline routes. The money audit and 251 merged-tree handoff/launch checks passed, as did the quality gate. Scope: synthetic inputs, with no paid call. Later-module sizing and unusual environment-specific redaction expansion remain subject to the actual pre-send reserve.
- S04 (CP-1/CP-2 owners, `07a69a04..da8ea88b`): reviewed the full allowlist, refused repayments above known opening debt and updated the owner-approved scale fixture to repay exactly USD 590m. The companion acceptance fix records the forecast refusal while the rest of the report still publishes. Independent audit and 326 merged-tree tests passed, plus the quality gate. Scope: deterministic synthetic CP-1/CP-2G outputs, T2H.6, and the report and completion event, with retired owner issues held.
- S07 (library/tooling, `07a69a04..9cc8fffa`): recovered legacy holds and downloads, serialized the publication scan and install, localized malformed input issues, and repaired selected-revision packaging and proof navigation. The merged-tree gate, 211 Python tests, 578 Node library/resolver tests, production build and 79 script tests passed on Node 24.16.0. Scope: synthetic publication with actual macOS process contention and rollback, plus jsdom proof navigation. Native Windows concurrency and surviving BASE malformed nested-pack cases remain open.
- S11 (shared web, `1925062c..10e6d9ac`): reviewed the full shared, Model, Run and Signal scope, preserved drafts across queued or stale writes, scoped digest read marks to the displayed issue, and matched chart legends and bridge labels to their data. The two owner-approved test updates cover paused digest reads and Portfolio Fit gap titles. Node 24.16.0 merged-tree checks passed (809 Model, 1,252 Signal and 298 Run tests, TypeScript and imports). Scope: synthetic DOM and checked-in fixtures, no browser or live service proof.
- S08 report leads (`1925062c..a0b28bdb`) preserve stated units, periods, figures, qualifiers, gaps and source handling. Fidelity checks used retained fixtures and synthetic DOM cases. The staged lead and caller run passed 1,450 tests. The final bridge wording passed 57 focused tests on the merge and independent React rendering, with only authored amounts shown.
- S08 Foundation passed 1,358 section tests and 3,149 merged report and reader tests on Node 24.16.0. The two owner-approved assertions check FY2023 segment values alongside explicit FY2024 gaps and the retained Interest cover period row. Fidelity checks matched the older TransDigm FY2023/FY2024 CP-1 handoff and synthetic gap, unit and comparison cases. The merged build, all 79 script tests, the quality gate and four import contracts passed.
- Final branch review corrected CP-3 unit selection and locked Signal form inputs while a write is pending. The independent CP-3 audit checked 29 scenarios and the merged rerun passed 575 tests. Signal passed 214 focused tests and independent cancellation and stale-response checks. Scope was offline with synthetic handoffs and service responses.
- The fast CI job selects all 77 review-added Python test files. The offline selection passed 10,601 tests, plus six new CP-3 cases, after shorter macOS temporary paths resolved five environment errors. The merged quality gate, four import contracts and 577 library tests passed. Shared ForecastBreaks fixtures preserved the tested inputs and assertions, and the web duplication check passed at 2.97%.
- Node 24.16.0 passed lint, formatting, types, unused and duplicate checks, both production builds and all 79 script tests. Before the Foundation merge, the eight bounded web batches passed all 10,046 tests in 657 files. Merged V8 line coverage was 98.36% against the existing 80% threshold.
- Not verified: native Windows, real browser and live/provider execution, the weekly full Python suite, and a full web-suite rerun after the Foundation merge.

## 2026-11-26 — Main-based TransDigm preview repairs

- Local repairs build on GitHub main `f3e13da2`. The historical 2024-09-30 Deep retry has 18 accepted handoffs. Evidence validation and Committee are outstanding. The first attempt has one accepted handoff. The 19 individual HTTP downloads and both ZIP archives match retained response bytes.
- Desktop browser fidelity covered all 18 module screens and the report tabs. Eight screens display the previously hidden findings and limitations with their source controls. The FY2024 and FY2023 cash charts show USD 1,880m and USD 1,236m after capex. Downside retains the exact threshold fractions and USD −86.4844m deep-case cash flow. The earnings bridge adds USD 21m and USD 52m to USD 3,813m and retains each excluded amount separately.
- Restored calculation drawers preserve the operands and limitations in CP-2G C06/C07, CP-2H C03 and CP-3C C04. Forecast uses the existing calculator on the pinned CP-1 and CP-2G bytes. The test replay shows FY2027 base net leverage of 4.19x alongside 4.17x in the handoff. The USD 487m receivables balance is carried by the calculator instead of repaid at expiry. This is a partial, unpublished test preview.
- History lists the 18-module retry ahead of the one-module attempt using the exact UTC receipt timestamps. Changes shows the stored first-run reason. Deliverables reports the partial run and shows no available artifacts.
- Confidence review and rewrite tournament covered exact register headers and units, missing versus zero, run identity and timestamp ordering, and digest-checked downloads. The repairs reuse the normal download publisher. Targeted checks passed 981 frontend tests and 29 Python tests. The Python quality gate reported zero findings.

## 2026-11-26 — Sign-in slice 6, run preparation and submission by profile

- Slice 6 is stacked on draft #133 at `ee4f5e9b`. With sign-in on, a Reader opens Start a run
  read-only and gets a fixed 403 on the 12 preparation and submission method/path pairs before any
  body, file or scheduler work. An Analyst or Admin prepares and submits.
- The analyst name comes from the account (given name and family initial, `Eric G`) or an Admin
  override (`POST /auth/accounts/{id}/analyst-name`, `accounts analyst-name`), never from the
  request. A name that cannot be derived refuses summary and Submit with `an Admin must set your
  analyst name`. Account-store migration 2 adds the override; migration 1 is unchanged.
- A signed-in summary binds the account and name into the issued approval, checked under the
  submission lock before sealing and again when the record is built. The accepted record stores
  `account_id`, which the activity script, connected projections and Teams cards leave out.
  Sign-in-off behaviour, the approval digest and the caps are unchanged.
- macOS runs on `c4dcc67c`: 1,260 Python tests (auth, accounts, run start, inbox, repo rules),
  4,958 connected web tests, the quality gate with zero findings, four import contracts, web lint,
  format, typecheck, unused code, duplication and build, all exit 0. Three legacy off-mode stress
  tests start six to eight threads and stay unedited (owner).
- On a local merge with `main` at `f3e13da2` (no conflicts), a signed Analyst's Custom CP-4 +
  CP-4D request was accepted at USD 9 with the CP-4B dependency and `Eric G`, and 376 run-start
  and Custom tests passed.
- Desktop fidelity used the built app, a real account store outside `--root` and the pinned MSAL
  loopback provider, in Chromium at 1024, 1280 and 1440 px. Reader saw guidance only and made no
  intake request. The Analyst had no name field, reviewed as `Eric G` and queued one run with that
  name and account. The unnameable Writer was refused, then queued as `Eric MG` after a real Admin
  override. No layout, console or HTTP findings; 399 requests, all loopback; no credential value in
  421 app log lines. The harness peaked at 11 threads against a bound of 16 for this browser proof
  only (owner, 2026-11-26).
- Reviews: task and ordering reviews with fixes (Codex session); confidence review; rewrite
  tournament kept `issued_approval` and the `StartRun` view; changed-update sweep found no defect
  and sends two structural rows (`StartRun.tsx`, `submissions.py` length) to the next phase sweep;
  `mx-adversary` passed with 1 Low and 4 Info; the pre-merge adversarial review passed on Opus 5.5
  (Fable limited) with 3 Low and 3 Info. Lows and Infos are parked for the batch after this slice.
- Not verified: draft CI, native Windows, real Entra and work-PC deployment.

## 2026-11-26 — Sign-in slice 5, browser Admin actions

- Slice 5 is stacked on draft #131 at `7fd98c58`. The new routes cover source approval and pause,
  thread, comment and group moderation, account disable and profile changes. Signal uses its
  existing request-start authorization and moderation operations. The account mutations re-read
  the enabled Admin inside the same write lock as the last-Admin guard, write and summary read.
- Reader and Analyst can inspect the signed-in Sources and Accounts views. Analyst still has the
  source proposal action. Account rows expose the safe summary and `Last recorded sign-in` from
  the newest retained `sessions.created_at`. The internal `sessions.last_used_at` also represents
  sign-in time under write-free lookup. The old Signal name editor and write are retired. The
  existing CLI retains moderation actions and authority over the AI cap.
- The real concurrent disable and demotion tests each leave one enabled Admin and deny the stale
  actor. A forced SQLite summary failure returned 500 and rolled back the write. All five Signal
  routes deny a later request after demotion and disable without changing Signal rows. The local
  MSAL credential-log test exercised passcode promotion and Admin mutation with positive access
  logging and no passcode, session or Entra credential values in the captured log.
- Browser regressions cover denial, cascade confirmation, role changes and snapshot compatibility.
  An ordinary authenticated 401 clears the held snapshot immediately. A successful passcode
  promotion queues one snapshot read on the same page. The Accounts table updates its cached
  rows across a role change and its named scroller owns the keyboard-accessible overflow.
- Targeted macOS runs passed 289 Signal and application tests, 134 account tests after the guard
  rewrite, 398 Signal web tests and 158 focused browser tests after the profile refresh fix.
  The Python gate reported zero findings and all four import contracts passed. Web lint,
  formatting, type checking, unused code and duplication checks passed.
- Precise, ordering, defensive and architecture reviews passed. GPT handled the advisor and
  architecture reviews with the owner's approval after Opus 5.5 xhigh OAuth expired. The
  confidence review and changed-update sweep closed the stale controls and layout issues. The
  rewrite tournament kept the live reducer and made the account guard's existing count explicit.
- Desktop fidelity used the built app, separate local accounts and Signal stores, and the pinned
  MSAL loopback provider. Chromium captured Sources and Accounts for Reader, Analyst and Admin at
  1024, 1280 and 1440 px. The 1024 Accounts region scrolled 124 px by keyboard to expose every
  profile trigger. The long display name, sign-in label, account profiles and blue focus treatments
  were inspected. Reader and Analyst controls matched their permissions.
- The browser promoted a Reader to Admin in the same document, changed an Analyst profile, and
  verified the deliberate last-Admin 409. It approved source 6, removed comment 4, removed thread 2
  and cascaded the remaining threads with group 1. Independent SQLite queries confirmed each
  change. The removal text accurately applies to both author and Admin actions. Browser traffic
  stayed on loopback. The expected 409 produced Chromium's resource notice.
- Not verified: draft CI, native Windows, real Entra and work-PC deployment.

## 2026-11-26 — Sign-in slice 4, Signal account identity and store upgrade

- Scope is slice 4, stacked on draft #129 at `d778e9ab` and earlier slices. Signal uses the
  application gate's Account and maps Reader, Analyst and Admin to reader, writer and owner.
  The typed cookie and `signal users add` are retired. Signed-in `POST /api/me` returns 405
  with `Allow: GET` and no cookie. All 40 formerly named routes return `401 sign in first` when
  sign-in is off, including with the retired cookie. The unsigned status and snapshot responses
  remain available. The forbidden import contract covers accounts depending on Signal.
- Signal schema v9 preserves scripts 1–8. An existing v8 store gets a verified standalone
  `signal.db.before-accounts` under the write lock. An older admitted store reaches v8 first.
  After the durable copy, children are removed before parents and version 9 is marked in that
  transaction. A fresh store gets no copy. Tests exercised overlapping openers, committed WAL
  data, invalid and stale copies, actual partial `backup()` failure, and retry after verified
  publication with the same bytes, device and inode. Earlier scripts and the v8 hash match.
- Independent before, after and backup queries verified the exact retention set, including AI
  ledger, settings, filing and market data, and `before accounts` on retained creator fields.
  The owner's approved exception removes a logo row only with its deleted news-kind proposal.
  That row remains in the verified backup. A retained foreign-key reference aborts the upgrade.
- Three broad macOS groups passed 2,459 offline tests. After the final backup comparison
  refinement, 55 focused migration, store and digest tests passed. A full loopback MSAL flow
  exercised Signal and passcode promotion, with positive log controls and no credential values
  in captured logs. The existing deny-by-default, 64 KiB body, short body, origin and visibility
  controls passed. The changed-code gate and all four import contracts passed.
- Confidence review, post-edit rewrite tournament and changed-update sweep ran. The digest
  verifies actual SQLite row IDs and metadata. Task, ordering and defensive security reviews
  passed. GPT handled advisor and pre-merge architecture after the Opus 5.5 xhigh OAuth expired,
  with owner approval. The pre-merge review confirmed the existing Unicode cleaner regressions.
- Not verified: native Windows, real Entra and HTTPS deployment, and final GitHub checks on the
  draft. This draft changes no pages. The old Signal name dialog is removed in slice 5. Live use
  depends on the work-PC sign-in rollout.

## 2026-11-26 — Sign-in slice 3, offline Entra flow and registration

- Scope: slice 3 and TODO item 22, stacked on #119 at `de2a5543` and #108. The owner authorized
  proceeding while both remain drafts and excluded work-PC and Windows validation. The ordinary
  HTTP launcher refuses paired Entra settings before the store or Scheduler starts. Without the
  settings it prints the sign-in-off notice to stderr and still reports the address on stdout.
  An explicit constructor provider runs the actual configured routes in the offline proof. A
  dedicated deployment hostname and HTTPS remain rollout work. [RFC 6265 §8.5](https://www.rfc-editor.org/rfc/rfc6265.html#section-8.5)
- Shared HTTP logs omit request queries, including in access, parser and service-error paths.
  MSAL 1.39.0 completed the public-client PKCE flow through the injected loopback transport. It
  accepted both the independently verified signed control and the altered-signature token with the
  same claims. The test provider checks declared request values at authorization and at token
  exchange. The real application drops the MSAL token-cache event. DEBUG captures and database
  checks covered submitted passcodes, session values, authorization codes, PKCE verifiers and the
  issued ID, access and refresh tokens. [Dependency record](docs/rulings/2026-11-26-sign-in-msal-pin.md)
- The configured handler opens exact method and path pairs. The matrix covered 468 paths and seven
  methods in eight shards of 819 app requests, half signed out and half signed in. It retains the
  original gate-only cases. Two callbacks racing on the same flow produced one session. Other tests
  covered wrong state, replay, tenant, issuer, audience and nonce refusal, first-sign-in Reader,
  disabled account refusal, Admin passcode and lockout, and sign-out. The store remained outside
  `--root`. Tests stayed within six threads and 1,000 sequential connections each.
- Local macOS: 597 targeted Python tests, changed-code quality gate and three import
  contracts passed. The MSAL query-mode warning remains visible. Confidence review, the post-edit
  rewrite tournament and changed-update sweep ran. Per-task precise, order, defensive security and
  pre-merge reviews passed. The owner approved GPT for advisor and architect after the Opus 5.5
  xhigh attempt hit expired Claude authentication.
- Desktop fidelity: lint, format, typecheck, unused-code, duplication, 18 focused web tests and the
  production web build passed. Chromium rendered the actual sign-in and connected account pages
  through the configured app at 1024, 1280 and 1440 px. A local HTTP driver finished the real
  loopback callback and imported its returned session cookie. The browser showed the actual fixed
  400 callback alert, Reader, Admin after passcode and the signed-out page. The sign-in view loaded
  three initial resources. All 40 browser requests stayed on loopback.
- GitHub's first run passed Python, import and leak checks. Its theme test found two inline hex
  literals. The account trigger now uses the existing focus token, and the standalone test checks
  the equivalent RGB color within the focus rule. All 32 targeted web tests and the web gates
  passed. A fresh Chromium run confirmed the same focus color and completed all 40 requests on
  loopback. The GPT task and architecture closure reviews passed.
- Not verified: real Entra, browser navigation through Microsoft, live TLS rollout and native
  Windows (TODO item 15), all excluded by the owner. The browser proof used the integrated local
  provider. The full weekly suite and draft CI are separate from these local checks.

## 2026-11-26 — Credit Snapshot workbook: four sheets, download endpoint, fidelity check (PR #124)

- Scope: offline only. No provider call, no paid run, no Excel and no LibreOffice (owner: "no libra office should be required"). Evidence: a synthetic every-module run, a synthetic run with no scorecard and the one retained real CP-1 handoff (TransDigm, as of 2024-09-30, outdated; CP-1 blocks only). The CP-1A, CP-1B, CP-1C, CP-1D, CP-2 and CP-DR shapes are synthetic. Rulings: `docs/rulings/2026-11-25-deliverables-and-recommendations.md`, section "Credit Snapshot workbook".
- Built: `GET /connected/deliverables/<folder>/credit-snapshot.xlsx` writes one workbook (Snapshot, Inputs, Matrix, Sources) from a finished run's verified handoffs and pinned context; `credit_snapshot_workbook.py` is the one workbook writer (`tests/test_repo_rules.py`). Copied figures keep their digits; a missing value is a gap in words, never zero; every non-empty reader cell has one Sources row, and source references, file names, hashes and module ids appear on Sources only. The proposed recommendation is live Excel arithmetic over module-written scores and analyst cells, labelled proposed until confirmed. FIGI and Bloomberg ID are copied from a supplied RV worksheet on an exact maturity and asset-type join; no Bloomberg formula is written (`docs/TODO.md` item 14, work PC only).
- Presentation change and its fidelity check: `tests/test_credit_snapshot_fidelity.py` re-reads the saved file against a frozen answer key written apart from the reader (`tests/fixtures/credit_snapshot/`, `tests/credit_snapshot_case.py`) on the three cases. Formulas checked by exact text and by hand evaluation against `recommendation.py`; mutation testing (mutmut 3.8.1) on the figure path, every survivor killed or justified as equivalent.
- Coordinator's own check, PR head `02e05049` merged onto `main` `36c39519`: the fidelity, workbook, formulas, recommendation and repo-rules tests 602 passed; the every-module and TransDigm workbooks, built and reopened with openpyxl, hold exactly the four sheets, live formulas on the reader sheets and the formulas listed as text on Sources.
- Reviews: task reviews with fix rounds (Task 3b's third through an `mx-autonomous` plan); confidence review 2 Medium fixed; rewrite tournament six simplifications, output identical over 61,755 cells; sweep one defect fixed, structural rows to the next phase sweep; pre-merge review on Opus while Fable is rate-limited (owner: "Use Opus meanwhile"), 6 Medium, then 2, fixed, then pass. 18 Lows parked for the end batch.
- Not verified: Excel's own evaluation and rendering on Windows and Mac (hand-check steps in the PR body); a real run with a scorecard; real handoffs other than CP-1; an RV worksheet with real Bloomberg cached values; reading CP-1's `Asset type` (follow-up); the realised and unrealised split until CP-1D carries the Add-Back IDs; the weekly full suite.

## 2026-11-26 — Custom selection with whole modules: run type, handoff rules, estimate and cap, CP-8 base, run start picker (PR #121)

- Scope: offline only. No provider call and no paid run; no real custom run exists. Rulings: `docs/rulings/2026-11-26-custom-routing.md` (owner: "Yes, whole modules first", "Approve the cap").
- Built: pathway `custom` ("Custom selection") at the Advanced level, GPT only; the analyst's whole modules completed by the registry with a reason per added module; the Deep block list, a module with no block reading "No report section of its own"; cap = min(USD 50, ceiling(sum of per-module estimates + the USD 7.17 hold)); CP-8 compares only with an earlier custom run of the same issuer and completed modules; three Advanced presets as starting selections.
- Presentation change and its fidelity check: the custom selection page's picker, presets, running sum, hold and cap equal the hand-worked `answer-key-caps.md` for three presets at three efforts (rows without CP-8); the summary's server estimate replaces the page's; the web copy is pinned by `tests/test_custom_selection_web.py`. Scope: jsdom only, no rendered browser page.
- Other pathways: requests byte for byte against `main` `3cfcc52f` (170 prepare and 40 service cases); a custom run's instructions equal Deep's apart from pathway lines.
- Coordinator's own check at `7647979c`: the estimate code and its answer key read as ruled (Governance and ESG at fast effort 1.92 + 7.17 → USD 10); the custom, pathway and repo-rules tests 328 passed. The label commit `0e8e4aaa` was read.
- Reviews: plan critique and pre-merge review on Opus while Fable is rate-limited (owner: "Use Opus meanwhile"); task reviews with fix rounds; confidence review and rewrite tournament found no confirmed defect; sweep 2 Low fixed, 9 structural rows to the next phase sweep; pre-merge pass with 3 Low and 3 Info.
- Not verified: any real custom run; whether a run completes within its cap; the USD 50 ceiling binding on a real selection; a rendered page; Windows; parallel width above 1.

## 2026-11-26 — Money units drawn as currency symbols ($m, £m, €m) (branch `claude/module-currency-labels-34fdbf`)

- Scope: presentation only, web reader (`docs/rulings/2026-11-26-money-unit-symbols.md`). No handoff, prompt, method, check, stored value or Python output changed; no provider call. Owner: all reader pages and the printed purpose reports; the Model page keeps `US$m`.
- Built: `moneyUnits.ts` draws a money unit as its en-US `Intl` symbol (`$m`, `£m`, `€m`, `CA$m`, `¥m`; `CHFm` where none) and figures as `$1,250m`, `−$25m`, `CHF 300m`; Unit columns, unit fields, basis lines, chart Table views, captions and Coverage labels convert where drawn. Stored and matching values, Evidence's Unit cells and source text, the trace drawer and module prose keep the written unit.
- Fidelity check: answer keys `moneyUnits.cases.json` and `signal.cases.json` (coordinator-written); a Modules-page test on the retained CP-1 TransDigm fixture and a replay test over eight retained handoffs find no `USD millions` or `US$m` outside module prose; an Evidence test keeps the raw cells. Rendered check on the synthetic run (`check-render.cjs`, 1440/1280/1024, Overview, Modules, Forecast, Changes, Coverage): 15 of 15 pass; page text shows no raw unit except module-written Forecast wording ("Stressed FCF (USD millions)"). Chromium and Node give the same symbols for 18 currencies.
- Reviews: advisor (Opus 5.5 xhigh, Fable exhausted) 2 High, 5 Medium ruled into the plan; task reviews pass (task B: 1 Medium fixed); confidence review and rewrite tournament (one shared helper adopted); sweep discover 4 Lows, fixed in one batch; pre-merge review (mx-architect on Opus 5.5 xhigh) 1 Medium (chart Table views) fixed and re-reviewed, Lows taken.
- Gates: CI `checks` run 45760301029 on `0580f154` (web: lint, format, types, unused, duplication, tests with coverage, build, scripts; fast tests; changed code; gitleaks) pass on attempt 2; attempt 1 failed one test this branch does not touch (`runLayout.test.tsx` tab title, read before its effect runs; passes 3 of 3 locally). Locally: `npm audit --omit=dev` exit 0; the browser file check passed 2 of 3 runs (the first failed in `checkRoutes`).
- Not verified: Safari and Firefox symbol output (their Playwright builds are not installed); printed purpose reports in a real print dialog; a real non-USD run; the merge with `main` at `932e252c` (only this file conflicted).

## 2026-11-26 — Offline replay: open items from the entry below resolved (branch `claude/replay-open-items`)

- Scope: branch cut from `main` at `5e4f9aee` (PR 97 merged). Same real TDG Deep replay `20261125-162721-01` (USD 0, no provider call), viewed from the same copy of its root. No paid run; the build ran no provider.
- Earnings label: the cash flow history says "EBITDA", not "Adj EBITDA" (`cashflow.py` labels and notes); the web readers accept both forms, so libraries published before this still read. `NET_LEVERAGE` is defined once.
- Forward credit model downside (the handoff item, ruled by the coordinator: the tables and the machine block must describe one case): the launcher now recomputes the downside from the machine block and refuses a handoff whose stated downside net leverage differs from it, with a repair request naming the two ways to agree (a pre-shock downside interest rate, or no shock and full downside drivers); the instruction says the same. Tested on the real handoff: it is refused as written (7.39x stated, 6.81x / 6.29x / 5.82x computed) and both repairs pass. The check fails open, logged, where either side cannot be read.
- Reader: the Forward credit model lead draws the upside case; Validation no longer reports an unread contradictions list where the module wrote a map, fills "Affects" and states its clearance note; Forecast states the module's case rationale, a stated zero funding gap as stated, and "no quarter column that can be read"; Ratings keeps the note under its register and states its notice once; Market-implied risk says "Not drawn." with the module's reason; a cell holding both a reference and a limitation keeps the limitation; "Stated, not drawn" replaces "No figure" for the stated FCF / debt fractions.
- Evidence and trace: "Escalation consequence" columns are shown (seen on the real page: Downside, handoff line 214); "Downstream module affected" only where every cell is within this analysis; a Basis line after a list covers the items before it; the Forecast gap horizon is read from the Years column; Evidence links name the table. Chips (Python): a row's own source id, web keys, an n–n page range as one page, upstream chips in reader words, and list-form `## Sources` read into the inventory (this run: issuer-page chips 0 before, 1,524 computed after); a heading and its table-id tag count as one register.
- Signal accent (left unchecked on PR 97): the hosted Signal pages use the theme's tokens and are already blue; no change.
- Whole-branch adversarial review (independent, on the diff): 0 High, 2 Medium, both fixed with the reviewer's probes run: the downside repair request could not converge (its remedies are now ones that pass both checks, tested), and the chips fix had no effect on the real run because its inventory was empty (list-form sources are now read). Three Lows taken. The fixes had no second review.
- Final state: rendered check 75 of 75 at 1440, 1280 and 1024 on the final build; tsc, build, eslint, prettier, knip, duplication exit 0; web tests 8,963 of 8,965 in a loaded run, the two that failed (`ReportLibrary.design` filter, `case-choice` S5-010) pass alone (26 of 26); CI's Python set 2,267 pass and 1 fails (`test_actual_adapter_classification…`, the macOS temp-root limit, as before); launcher tests 1,094 pass, 1 skipped; quality gate 0 findings.
- Open: five modules' bottom-line paragraphs carry no Basis of their own (handoff content; not invented here); 191 chips cite a page without a source key and the peer module's web key is not in the inventory (55 chips, labelled); `ForecastRecord.tsx` still keys only "Adj EBITDA"; the model's block is named "Downside shock" where the reader says "Downside case"; the committee challenge ledger's presentation; four review Lows.
- Not verified: the replay copy's published library was not regenerated, so the chip fixes, the "EBITDA" label and the reworded quarter-column message are proved by tests on the real handoffs, not seen on the replay pages; that a module follows the new downside instruction (needs a paid run); no confidence-review or rewrite-tournament of the diff; trace drawers beyond the cases above; widths below 1024; any run but this replay.

## 2026-11-26 — Recommendation calculation: best result across instruments; Unrated against "and below" (PR #100, merged as `bf06af10`)

- Scope: synthetic and deterministic only; `src/deploy_workflow/recommendation.py` and its tests. No caller exists yet, no real constraints or holdings file, no real run.
- Rulings applied (owner, 2026-11-25, `docs/rulings/2026-11-25-deliverables-and-recommendations.md`, "Two rulings after PR 2"): a portfolio's recommendation is the best result across every eligible instrument, each held to 3 on its own limit breach, naming the instrument it rests on; an Unrated instrument against a rating limit worded "and below" that does not name Unrated is "not read". Tie key (coordinator): not capped before capped, then the better Valuation, then the instrument's name.
- Coordinator's own check against merged `main`: a clean B loan (Valuation 2) and a CCC second lien (Valuation 1) against a breached CCC limit read Modest OW resting on the B loan in both list orders; for an Unrated instrument, "Max CCC and below", "Max CCC & below" and "Max B and lower" read not read, "Max CCC and below incl. Unrated & Other" reads breached, "Max BB and above" does not apply: pass.
- Gates at `bdb12fb2`, reported by the PR's controller: `tools/quality_gate.py`, `lint-imports`, `tests/test_recommendation.py` with `tests/test_quality_gate.py` and `tests/test_repo_rules.py` (392 tests): exit 0. The PR 2 reviewers' probes `adv_tie_order`, `wb_two_instruments`, `rr4_ampersand_rating` failed before and pass after. Mutation at `60639e74`: 1,024 mutants, 994 killed, 30 survivors, none in the changed functions. CI on the PR head: four checks passed.
- Reviews: task review approved, calculation audit nothing at Medium or above, pre-merge review pass; no fix round. Low findings closed in two small commits.
- Consequence to know: an Unrated instrument against a breached "CCC and below" limit is not capped (the limit is shown as not read), so it can be the portfolio's result ahead of a rated instrument held to 3.
- Not verified: mutation after the last, test-only commit; any real file or caller; Unrated wordings outside the closed word lists (they stay not read). Predates this change: "Max CCC and below, unrated excluded" reads breached for an Unrated instrument.

## 2026-12-01 — Redo report header and pinned Changes

- Main base `6e3d952d71914d8c3102d63231730f9fdf847eb1`. Tested local code revisions are switcher
  `a5e7a321bc72b1bcd738d6e4c6235dd36c288b29`, trajectory `51ac446c428ab6196f9a1dc698c671948444f19c`
  and header `8841e7d83102f82969ef67a9e9dcc72a9a332214` on stack base `d9b0be1c4`.
- Six browser checks opened the current report’s pinned pair with the exact CP-8 verdict. Python
  checks covered older and /4 packs, cross-pathway authorization and custom scope. N-54 records
  131 Python and 573 web passes. N-55 records 96 Python and 217 web passes and twelve browser checks
  on two synthetic publications for chronology, overflow, units, missing versus zero, and source focus.
- N-57 records 263 web tests and 36 Chrome/Edge header views at 1024, 1280 and 1440 px across Overview,
  Evidence and Deliverables. The Northbridge fixture shows `As of 31 Mar 2025`, TransDigm shows
  `As of 30 Sep 2024`, and both raw responses retain their written dates. Print-format tests passed.
- Confidence and rewrite review kept the checks at the scoped publication, reused the existing date
  formatter and retained the prior design. Quality, lint, typecheck and build passed. Impeccable
  source checks returned no findings, and assembled captures were reviewed. Metered spend was USD 0.

## 2026-12-01 — Redo R09 · Financial foundation

- N-61 and N-62 hold the fixed Financial foundation, Earnings changes, Earnings quality and Peer benchmark checks. Reference `7b28a3b86` on `c79c8e4ca` passed 752 tests, 48 Chrome and Edge views and eight Kit matches. The panes retained source units, periods, zero and gaps. USD 0.

- Integrated with R05 `759bf763d` at `1c3200608`. 711 focused tests and 48 Chrome and Edge views passed. The test-only follow-up checked fixed Findings, evidence links, structured units and gauge bands. All 136 module tests passed.
- Integrated candidate `2f92c170a0fbe34bb22e7c24a50ff14e02bffd9e` on main `76e7c0878192cf1686eba7da42242bb01651df71`; merged as `1a34b7f2abfb837b347fae587336f79b855a5ec6`. Hosted quality, 14,903 fast tests, connected application checks and gitleaks passed.
- The final candidate passed 38 focused tests, a production build, the scoped quality gate, and 48 Chrome and Edge module views. The renders covered exact units, reported versus adjusted leverage, source focus, missing margins and peer-range gaps.
- Two rotated seven-sample comparisons used the same pinned TransDigm publication. Route medians were 293.9→278.8 ms and 302.1→291.4 ms; source-pane medians 39.6→40.5 ms and 48.4→36.2 ms. The retained sweep baseline was 234.5/244.2 ms for the route and 33.4/34.9 ms for the pane; the gap was already present on the immediate base. Evidence addresses matched.

## 2026-12-01 — Redo R14 market settings

- R14 verifies CSV and XLSX reads, hourly replacement, retained history and the admin boundary. The original candidate `a71ab10e7` on `f5c99d442` passed 36 Python tests, 12 web tests and six offline Chrome and Edge views. N-51 records the scoped proof. Native Windows paths were outside the run. USD 0.

## 2026-12-01 — Redo batch 1 layout and call fixes

- Fidelity, scoped to the Forecast "Debt maturing" figure, the Fundamental credit transmission map, the Downside stress flow and each module's opening Bottom line paragraph, on the TransDigm and Northbridge retained runs (served copies only). A Playwright probe (Chrome and Edge, 1024, 1280 and 1440 px) asserts every SVG text, node box and tile text lies inside its visible container with no hidden scroll, and that the cut-off figures and node names recorded by the m2 check are drawn. On `e7161a96f` it failed 20 of 36 views; on the fix it passed 36 of 36. Screenshots were read. The Impeccable detector reported no findings on the three changed files. Lead-less opening calls are drawn open (ruling item 5, a controller application of the owner's ruling). Not exercised: Safari, runs other than these two, widths other than the three. USD 0.

## 2026-12-01 — Agent routing sync

- Syncs the owner's 2026-12-01 routing rules into the repo copies (`mx-architect` Fable high is the only Fable agent, for the pre-merge review and development documents; `mx-advisor` Opus 5.5 high; ledger lines at merge) and makes `tools/dev_ledger.py` accept Fable only at high (Astra stays medium). Gates: 56 tests in `test_dev_ledger`, `test_dev_dispatch` and `test_repo_rules` passed; ruff, format, `quality_gate.py --checks code` and the agent drift check exit 0. Reviews & Ledger: `mx-feature` docs review (1M: `valid_route` rejected Fable at high) → `mx-scaffold` test-first fix plus the owner's high-only correction → `mx-precise` PASS (`H=0/M=0`); CI's mypy `no-any-return` was fixed with a one-line `str` annotation. Ledger: `agent=mx-scaffold fix-rounds=0 gates-first-pass=n`. USD 0. Not verified: `test_gemini_hooks.py::test_hook_ignores_eslint_ignored_web_file` needs `web/node_modules`, absent in the fresh worktree; no live Fable dispatch exercised the route check.
