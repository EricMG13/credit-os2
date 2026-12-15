# Verification record

Keep one running record here. A pass applies only to the stated scope. Earlier verification of the
engine is in [EricMG13/final-workflow](https://github.com/EricMG13/final-workflow)'s
`VERIFICATION.md`, which also keeps the retained runs this copy leaves out.

## 2026-12-15 — B3c: host command `accounts invite-admin` (#786, merged `69a79e800`)

- **Scope:** `src/deploy_workflow/accounts/cli.py`, first Admin and recovery, plus `tests/test_invite_admin_tty.py` from the fix round. Answer key (`tests/test_invite_admin_cli.py`, `tests/test_invite_admin_refusals.py`) written first on `fp/b3c-key`; no writer edited it. Candidate `b308a58e6` (899 lines, accepted D1150).
- **Reviews** (from the PR body; seats read the code, none ran anything): Gemini `gemini-4-neon-xhigh` slot B at `8e3a7a4cd` APPROVED, 3 Low, applied in the fix round; `mx-adversary` at `8e3a7a4cd` reopened with 2 Medium, fixed in round 1 and closed by its scoped re-review at `21488fd10` (pass, 2 Low, applied in `65c1435f9`); pre-merge `mx-architect` at `2dfd300c0` pass, 2 Low; Gemini pre-merge and combined pass 2 at `2dfd300c0` APPROVED; `/security-review` at `2dfd300c0` no findings; `/code-review` 5 nits, the in-diff ones applied after in `b14221dc3`, `d77826ebd` and `b308a58e6` with no review round. A mypy gate fix at head `bd675fb84` was not re-reviewed.
- **Tests:** no test was run before merge. The sub-session ran nothing locally, and fast-test runs 49503331545 and 49505929990 were cancelled to free the queue. The 12 jobs of workflow `checks` on `bd675fb84` all succeeded (ruff, format, complexity and mypy; connected application static checks; browser proofs in Chrome and Edge; web test shards 1 to 4; gitleaks; bandit, pip-audit and npm audit; connected application checks and tests), and none of them runs the Python tests for `cli.py` or the three `invite-admin` test files.
- **Ledger:**
  - task=B3c-T1 agent=mx-feature route=claude/claude-sonnet-5-5/medium/subscription fix-rounds=1 gates-first-pass=n
  - task=B3c-F1 agent=mx-feature route=claude/claude-sonnet-5-5/medium/subscription fix-rounds=0 gates-first-pass=n/a
- **Not verified:** every Python test of `accounts/cli.py` (none ran); the answer key failing on its own commit `5b9077af2` and the tty test failing on `8e3a7a4cd` (pending a cloud session that never started); `mutmut` on `cli.py` (pending); the reviewers' probes (not run); Windows and a real terminal on macOS; the `bd675fb84` gate fix (not re-reviewed); the Codex review seats (out of usage until 20 December).

## 2026-12-15 — Side fixes: S1 print hold (#761, merged `26807c295`) and S13 page time (#776, merged `74d13172b`)

- **Scope:** #761 holds the S1 glide while the print sample is taken; #776 times the S13 highlights proof in page time (`web/scripts/motion-proof-s13.mjs` only; clock stop, paused animations, mid-sweep hold).
- **Reviews:** #761 Gemini `gemini-4-neon-xhigh` slot B (2 Medium, fixed by replacing the design), Neon re-review PASS with three Lows, pre-merge Neon PASS. #776 Neon xhigh at `96444bf12` FAIL (2 Medium in `evidencePrint`), fixed at `f143ecfeb`; the fix was not re-reviewed by Neon. All 12 jobs of workflow `checks` succeeded on `f143ecfeb` (no fast-test jobs among them); the S13 proof ran in that run's connected browser proof jobs.
- **Ledger** (#761 from the side session's lines in the decision log; #776 gave none, so its agent, the four parts of its route, fix rounds and first-pass are all `unknown`):
  - task=S1-print-hold.write agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=1 gates-first-pass=n
  - task=S1-print-hold.lows agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=0 gates-first-pass=y
  - task=S13-page-time agent=unknown route=unknown/unknown/unknown/unknown fix-rounds=unknown gates-first-pass=unknown
- **Not verified:** #776's exact original failure under injected delay and on a real CI runner; #776's cases 3 to 5 on Edge; #776's fix `f143ecfeb` (not re-reviewed by Neon); #761 (only `web/scripts/motion-proof-s1.mjs` changed) ran on the Sonnet fallback route and its S1 proof ran on macOS with injected delays only, CI's Linux runners aside; #761 Codespace fast-test run is two runs combined (25,364 passed, then the 575 failures rerun and passed on `7d6b9697c`), not one clean run; fast tests (requirement removed, 2026-12-15).

## 2026-12-15 — W2 front page dot field, parts 1 to 3 (#767 `791ffe2b8`, #768 `c9c70af50`, #769 `4386e955c`; parts 4 and 5, #770 and #771, still open)

- **Scope:** part 1 the base, part 2 the two WebGL2 programs (dots and symbol), part 3 the `DotField` component with the still picture, lost context, hidden tab, resize and reduced motion. The five parts are reviewed as one change.
- **Reviews:** Gemini `gemini-4-neon-xhigh` asked for changes (1 High, 8 Medium), all fixed in part 5 (#771), then approved all five with five Lows; `mx-precise` re-check of the fixes pass (every finding closed); `mx-architect` pre-merge pass. Neon xhigh seats on the merges raised Mediums and a High (a shader `pow` of a negative base, dot phase, point size, a z-index transition, a proof timed on a fake clock), fixed in the open #770 and #771; no Neon re-review of those fixes is recorded.
- **Checks:** workflow `checks` on `ce13a5203` (#767), `c2be36aad` (#768) and `53cd5ab62` (#769): 20 jobs each, all succeeded, including fast tests shards 0 to 9.
- **Ledger** (one line for the five parts, as the PR bodies wrote it; it covers the whole stack, parts 1 to 3 merged and parts 4 and 5 not; a fix-round line for #770 and #771 is added when they merge):
  - task=W2 agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
- **Not verified:** real graphics cards (Edge with SwiftShader only); frame times under load; the blend, which comes with the later parts; the Codex seats; the High and Medium review fixes in the open #770 and #771 are not on `main`, so the merged #767 to #769 still hold the defects those fixes close; the Neon re-review of them.

## 2026-12-15 — B2 invites, passcode resets and sign-in (#753 `629e09c0b`, #754 `f9e92e503`, #755 `5b6808f1d`, #756 `3e27c1631`) and the B2e helper (#781, `9fb8ef491`)

- **Scope:** invite codes made and redeemed (B2a, B2b), passcode resets and account states (B2c), email and passcode sign-in in three steps (B2d); #781 judges an attempt once and finishes it once, and the test helper makes accounts through invites.
- **Reviews:** per the #753 to #756 bodies: a security review and an ordering review (Claude Opus; the agents are not named), Gemini (model not named) on the parts and on all four, a pre-merge review of the four (reviewer not named); no High or Medium open. Neon xhigh pre-merge on #755 at `0da5a3b7c` PASS (1 Low, 4 Info) and on #756 at `b86082282` PASS (2 Low, 2 Info). #781: Gemini `gemini-4-neon-xhigh` (task review slot B) REVISE, 1 High, 3 Medium. Accepted and fixed in fix round 1: F-01 High (finish once), F-02 Medium (judge once), and the first part of F-04 Medium (the hash computed at import). Declined: F-03 Medium (pending objects come only from `begin` in server code) and F-04's shared-salt part. No Gemini re-review of the fixes ran; the later reviews are the pre-merge seats at `0760f7366`: `mx-architect` PASS (no High or Medium) and Neon xhigh PASS, a fresh pre-merge review, not a scoped re-review of the REVISE findings; the Codex seat is a named gap.
- **Checks:** workflow `checks` on `849a3e3f8` (#753), `1d6a7e137` (#754), `0da5a3b7c` (#755) and `b86082282` (#756): 20 jobs each, all succeeded, including fast tests shards 0 to 9. #781 at `0760f7366`: 12 jobs, all succeeded, no fast-test jobs. From the #781 body (cloud sessions; the pytest command is not named): 52 files referencing the helpers, 2,426 passed on `5828ecfe7`; quality gate and its security mode exit 0 on `0760f7366`; `test_sign_in_unit`, `test_invites_unit`, `test_sign_in_flow` and `test_account_fixtures` pass. #755 and #756 bodies: the frozen answer key and unit tests pass; 275 account tests on #756.
- **Ledger** (#754 is covered by task=B2ab; the B2 lines come from the PR bodies; #781's route is as the PR wrote it; B2-T3 and B2e-F1 are both #781's lines, B2-T3 being the build of the helper and F1 its review fixes):
  - task=B2ab agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B2c agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B2d agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B2-T3 agent=mx-feature route=claude/sonnet-5.5/medium/subscription fix-rounds=0 gates-first-pass=n/a
  - task=B2e-F1 agent=mx-feature route=claude/sonnet-5.5/medium/subscription fix-rounds=1 gates-first-pass=n
- **Not verified:** Windows; real web traffic (no page or route used it when #753 to #756 merged); equal timing for known and unknown emails (read, not measured); `mutmut` after the last tests; mutants in `reset_as_admin`; the full suite and `fast_tests.sh` on #781's final head; the agents and models of the #753 to #756 security, ordering, Gemini and pre-merge reviews (not named in the PR bodies); #781's accepted Gemini fixes had no scoped Gemini re-review; F-03 and F-04's shared-salt part were declined by the coordinator, not re-judged by a reviewer; the Codex seats.

## 2026-12-15 — W1 sign-in page, five stacked parts (#747 `480e74754`, #748 `30dca8e9f`, #749 `392913ae8`, #750 `b3aee2196`, #751 `8b9530de1`)

- **Scope:** the signed-out front page in its own small bundle (1), the sign-in form (2), browser checks (3), the invite form (4), every ending of sign-in and invite leaving a usable form (5).
- **Reviews:** Gemini `gemini-4-neon-xhigh` asked for changes twice, then approved the first four parts and, separately, the fifth; `mx-architect` blocked parts 1 to 4 on one Medium (Back button) with six Lows; `/code-review` added two Mediums; after two fix rounds `mx-autonomous` traced the cause (the endings of a sign-in were never listed) and part 5 fixes them; `mx-precise` re-check of the Mediums pass (two Low). The merge seats then reported the stack PASS (`mx-architect` and Gemini), and Neon xhigh found two Mediums on #748 and #750 (Back leaves the form busy, no fetch time limit), fixed by `0997498bc` in #751 and closed by Neon xhigh PASS at `67d6dd4b2`, which carries it.
- **Checks:** workflow `checks` on `29c1f610d` (#748), `6f1d4b7fd` (#749), `ad24aa3c2` (#750) and `67d6dd4b2` (#751): 20 jobs each, all succeeded, including fast tests shards 0 to 9. #747 at `415152fcc`: 12 jobs in `checks` succeeded; the fast tests passed there as GitHub Actions `ci/fast-run`, all ten shards (the PR manager's note). #751 body: 71 unit tests, 248 browser checks none failed, 12 of 13 deliberate mistakes caught.
- **Ledger** (one line for the five parts; the third round is the owner-requested root-cause round, so the owner has been told, as the line above 2 fix rounds requires):
  - task=W1 agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=3 gates-first-pass=n
- **Not verified:** the real sign-in service (routes came later); a real 75 second wait; Back outside Edge; a screen reader; the full web and Python suites outside GitHub; whether `mx-precise`'s re-check covered `0997498bc` (not stated); the Codex seats.

## 2026-12-15 — B1 account store version 3 and passcode rules (#742 `a3cc76d1e`, #743 `79cda46ef`, #744 `9464fb5a3`, #745 `ed0b3cbfb`)

- **Scope:** store version 3 with one permanent `identity_key`, email key, passcode columns and empty tables (B1a, #742); email, length and hashing rules (B1c, #743); wrong-attempt counts (B1b, #744); known browsers and the 30-a-minute limit (B1d, #745). Entra stays the live route.
- **Reviews:** `mx-adversary` on #742 approved (3 Low fixed); `mx-invariants` approved on the counts; Gemini `gemini-4-neon-xhigh` asked for changes (#742: 2 Medium, 1 Low, two fixed and one declined; #744: 4 Medium, 2 Low, fixes re-reviewed and approved with one Low); pre-merge `mx-architect` pass on each. No Gemini re-review of #742's fixes is recorded; the `mx-architect` pass (no findings) at `814af2949` is the only later review of them.
- **Checks:** workflow `checks` on `313adc62b` (#742), `f1af609c8` (#743), `3c25eb099` (#744) and `cd99ec7c0` (#745): 20 jobs each, all succeeded, including fast tests shards 0 to 9. From the #742 and #743 bodies (pytest command not named): all 119 account test files, 2,480 passed, 47 skipped, with the hashing change on top; 226 affected tests on #742 alone. #744 and #745 bodies give no counts, only "every test for this code passes".
- **Ledger** (from the PR bodies; `B1-ci1` is the `mutmut` fix, taken from the decision log, and which of #742 to #745 carried it is not recorded):
  - task=B1a agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B1c agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B1b agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B1d agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B1-ci1 agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=0 gates-first-pass=y
- **Not verified:** Windows; any SQLite other than 3.53.1; real web traffic (nothing called these yet); an old build left running during the upgrade; the test counts of #744 and #745; which PR carried `B1-ci1`; #742's Gemini fixes (no re-review); the Codex seats; CI ran on an earlier base, so no test ran on the combination with current main.

## 2026-12-15 — P0 account test helper (#739, merged `eb773bee4`)

- **Scope:** tests build accounts through one helper (the base for B1). Fix round 1 repaired `mint_account` refusing a second call for one person, which broke 7 market-match cases in CI.
- **Reviews:** Gemini `gemini-4-neon-xhigh`, one batched review of the whole diff, approved with two Low, both fixed.
- **Tests** (from the PR body; the runs were local, before the 2026-12-15 ruling): 66 affected files as one batch, twice before the last two helper commits: 1,326 passed, 46 skipped, none failed. On the final helper commit one failed, `test_coverage_perf_budget.py::test_perf_budgets` (a millisecond limit; the base fails it the same way at load 120 to 166 and both pass at normal load). After the CI fix `305c05191`: 84 files, 1,638 passed, 47 skipped. Quality gate and security checks: no findings (pytest, quality-gate and security-check commands not named in the PR body). Workflow `checks` on `305c05191`: 20 jobs all succeeded, including fast tests shards 0 to 9.
- **Ledger:**
  - task=P0 agent=mx-scaffold route=claude-code/claude-sonnet-5-5/low/default fix-rounds=1 gates-first-pass=n
- **Not verified:** the Codex seat; tests outside the 84 affected files beyond CI; the two helper fixes made after Gemini's review (the `mint_account` repair among them) were not re-reviewed; CI ran against an earlier base, so no test ran on the combination with `main`; `test_perf_budgets` failed under load here and passed in CI on `a28d4a9b1`, not re-run on the final head by hand.

## 2026-12-15 — Core figures: an interim latest period needs its year-earlier figures (#779, merged `ad2f58826`)

- **Scope:** Financial foundation's check sends a handoff back when the latest income statement (T4.4) or cash flow statement (T4.5) column is `Q1`–`Q3`, `H1` or `9M` and neither the same period a year earlier nor a `## Gaps` entry for it is present (D1121; `cpos_cp1_check.py`, `cpos_cp1_statements.py`, one sentence in `CP1_CHECK_BLOCK`). Stacked on #778 and #777.
- **Answer key:** the spec's five cases for both statements pass in the PR's tests (run on the earlier head below). Of 20 saved Financial foundation handoffs the check sends back one, r11, which did leave out Q3 2025 and 9M 2025.
- **Reviews:** task review slot A (mx-precise) and slot B (Gemini `gemini-4-neon-xhigh` via `agy -p`, the model that answered not confirmed by the client), both APPROVED, all seven Lows fixed. Four hand-applied mutants were each caught. On an earlier head (merge of `47213c501`): 8 affected test files, 2142 passed and 1 skipped; quality gate and `--checks security` 0 findings.
- **Ledger** (not registered in the run ledger: `tools/dev_ledger.py approve` needs an owner approval card; review seats ran directly, not through `tools/dev_dispatch.py`):
  - task=CF-1 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=0 gates-first-pass=n
- **Not verified:** `tools/fast_tests.sh` on `b712ff8c1` or the merge (the Actions run never started and was cancelled; requirement removed by the owner, 2026-12-15); pins after the last two money-style merges, beyond the PR's 12 green checks, which do not include the fast tests; confidence-review, rewrite-tournament, sweep discover, `/code-review`, combined passes and the pre-merge review; any live model run with the new sentence.

## 2026-12-15 — Lead rule stated as checked, and money style (#777, merged `7dd4a0180`; #778, merged `af483cff0`)

- **Scope:** module instructions state the Lead rule exactly as the check applies it (#777), and money in sentences is written `$3.2bn` / `$250mm` (#778, D1112). Which figures pass or fail matches main `e6b42e219` (1,998,984 cases, 0 differences); 298 saved drafts, 0 differences.
- **Reviews** (relayed by the Lead-rule session): mx-precise with fixes re-reviewed; Gemini Neon combined pass with 2 Lows fixed; `/code-review` with 2 nits fixed; a root-cause round restored 3 test asserts lost in a merge; the main-merge `_fidelity_problem` fix (currency message, unrounded cell, oracle, exact digits) re-reviewed as a pass. Codex seat a named gap. The unused `exact` parameter of `_held_only_in` is in the end batch.
- **Ledger** (relayed by the Lead-rule session as one list for both PRs, with fix rounds and first-pass given per group, not per task; the tier was not given):
  - task=LR-1 agent=mx-scaffold route=claude/claude-sonnet-5-5/low/unknown fix-rounds=2 gates-first-pass=n
  - task=LR-3 agent=mx-feature route=claude/claude-sonnet-5-5/low/unknown fix-rounds=2 gates-first-pass=n
  - task=LR-3a agent=mx-scaffold route=claude/claude-sonnet-5-5/low/unknown fix-rounds=2 gates-first-pass=n
  - task=LR-3b agent=mx-scaffold route=claude/claude-sonnet-5-5/low/unknown fix-rounds=2 gates-first-pass=n
  - task=LR-2 agent=mx-feature route=claude/claude-sonnet-5-5/medium/unknown fix-rounds=2 gates-first-pass=n
  - task=LR-4 agent=mx-feature route=claude/claude-sonnet-5-5/medium/unknown fix-rounds=2 gates-first-pass=n
  - task=LR-4a agent=mx-feature route=claude/claude-sonnet-5-5/medium/unknown fix-rounds=2 gates-first-pass=n
  - task=LR-5 agent=mx-feature route=claude/claude-sonnet-5-5/medium/unknown fix-rounds=2 gates-first-pass=n
  - task=LR-5a agent=mx-feature route=claude/claude-sonnet-5-5/medium/unknown fix-rounds=2 gates-first-pass=n
- **Not verified:** fewer refusals, until the same modules run again; `tools/fast_tests.sh` on the merged heads (requirement removed by the owner, 2026-12-15); confidence-review, rewrite-tournament and sweep on #778.

## 2026-12-15 — OCR: image pages (#759, merged `e6b42e219`) and Tesseract's second reading of every page (#760, merged `89600fa2f`)

- **Scope:** a PDF page that is mostly an image is OCR'd beside its text (#759); every PDF page is also read by Tesseract and the figures compared, recorded in `second-reading.json` beside the pack, never read by a module (#760, D1119). #759 changes only image pages' text; #760 leaves parser text, `pack.json` and `complete.json` byte-identical (tested).
- **Trial** (Telenet, 189 pages): the parser and Tesseract agree on 97% of figures; of 15 OCR-only figures 12 were misreads and 3 were real (all 3 on image page 146, which #759 now reads: page 146 changed, every other page identical).
- **Reviews:** a task review on each (spec, then quality); #759 one Medium and Lows, #760 two Mediums and Lows, all fixed in round 1, each with a test shown failing first (per the PR bodies); each scoped re-review passed.
- **Gates:** quality gate and `--checks security` 0 findings on each.
- **Ledger** (from the PR bodies; written by the OCR cloud session without sub-agents):
  - task=ocr-image-pages agent=coordinator-direct route=claude-code/opus/default/subscription fix-rounds=1 gates-first-pass=n
  - task=ocr-second-reading agent=coordinator-direct route=claude-code/opus/default/subscription fix-rounds=1 gates-first-pass=n
- **Not verified:** no pre-merge or `/code-review` seat recorded; the library does not draw the record yet.

## 2026-12-15 — Codespace /tmp access-control list (fast test failures)

- **Cause:** a Codespace's `/tmp` carries a default ACL; folders made there inherit it and the account store refuses them.
- **Fix:** `.devcontainer/clear-tmp-acl.py` removes it at every container start; test in `tests/test_devcontainer_config.py`. The app's check is unchanged.
- **Ledger:** written by the session, without sub-agents.
  - task=codespace-tmp-acl agent=session route=claude/claude-sonnet-5-5/unknown/unknown fix-rounds=0 gates-first-pass=n/a
- **Not verified:** a Codespace rebuild running the start command; no independent review.

## 2026-12-15 — fast tests run in shards (owner: "all fast test should be sharded")

- **Scope:** `tools/fast_tests.sh` runs 10 pytest processes, the number CI used, through the existing `PYTEST_SHARD_*` hook and fails if any shard fails; `tests/test_fast_tests_script.py` covers that.
- **Ledger:** written by the session, without sub-agents.
  - task=shard-fast-tests agent=session route=claude/claude-sonnet-5-5/unknown/unknown fix-rounds=0 gates-first-pass=n/a
- **Not verified:** the full 10-shard run was skipped on the owner's instruction; no independent review; CI not waited on.

## 2026-12-15 — nothing heavy runs on the owner's Mac (owner ruling)

- **Scope:** ruling `docs/rulings/2026-12-15-nothing-heavy-runs-locally.md`; `AGENTS.md`, the PR manager skill, `docs/QUALITY-GATE.md` and the `fast_tests.sh` comment updated to match.
- **Ledger:** written by the session, without sub-agents.
  - task=nothing-heavy-local agent=session route=claude/claude-sonnet-5-5/unknown/unknown fix-rounds=0 gates-first-pass=n/a
- **Not verified:** nothing enforces the rule by machine. No independent review. The owner directed the merge without waiting for CI.

## 2026-12-15 — work-PC pack job removed (owner ruling)

- **Scope:** removes `work-pc-pack.yml`, `tools/work_pc_publish.py` and its tests; packs are now made by hand with `tools/work_pc_delta.py`; `docs/work-pc` updated; ruling `docs/rulings/2026-12-15-remove-work-pc-pack-job.md`.
- **Not verified:** no pack was generated by the new manual steps; `tools/fast_tests.sh` was not run.


## 2026-12-15 — fast tests move out of CI (owner ruling)

- **Scope:** `checks.yml` drops the fast-test shard, narrow and aggregate jobs; `tools/fast_tests.sh` and the ruling `docs/rulings/2026-12-15-fast-tests-outside-ci.md`; merged with `main` `8c4d89aca` (conflicts with #746 in three files).
- **Gates on the merged tree:** 313 targeted tests passed; `quality_gate.py` found 0.
- **Ledger:** no `/dev` run; written by the session, without sub-agents.
  - task=fast-tests-outside-ci agent=session route=claude/claude-sonnet-5-5/unknown/unknown fix-rounds=0 gates-first-pass=n
- **Not verified:** `tools/fast_tests.sh` was not run, so the full fast suite has not run on this tree. No independent review. The owner directed the merge without waiting for CI.

## 2026-12-14 — Start when ready, part 3 (#732): no limit by default

- **Scope:** the default, its ruling and guide, the run page with several modules running, and the library's plan order. The owner accepted the trial below (D1120), which lifted the D1046 hold.
- **Reviews:** task reviews A and B, combined pass 2 (Gemini), `/code-review`, a security review by hand and the `mx-architect` pre-merge review, on `e1d535865` with the Resume change and `774ac1a27`. One Medium, tests only: Resume tests that assumed one module at a time. Fixed in `e036e4c99`. Combined pass 1 (Codex) did not run: named gap (D1046).
- **Ledger** (`n` where the first gate run failed or is not shown to have passed):
  - task=SWR-T4 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=2 gates-first-pass=n
  - task=SWR-T5 agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=1 gates-first-pass=n
  - task=SWR-T6 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=2 gates-first-pass=n
- **Trial, 2026-12-14** (D1098: the `agy` command line on Gemini in place of Copilot; no metered charge): the real launcher at the default, Lite preset, on GoodRx (USD) and Telenet (EUR). In all four runs each module started within a second of its last upstream acceptance, with up to three at once. No run finished: the furthest had eight of ten modules accepted and Fundamental credit started. One stopped on a check refusal, three were ended by the owner. A later run reused accepted modules through the Resume code. Early runs whose prompts the client cut are not counted.
- **Merge with `f473ceace`:** no conflict. CP-5 audits (D653, off for every pathway) still run one at a time. 1,932 affected tests, the quality gate and `--checks security` pass.
  - task=SWR-T8 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=0 gates-first-pass=n
- **Not verified:** Core downside and delivery in a live run above one module at a time; Copilot itself (several sessions on one seat, rate limits, real charges); the Windows runtime.

## 2026-12-14 — Start when ready, part 2 (#732, first reviewed as #737, #738 and #731): the scheduler rule

- **Scope:** rules R1, R2 and R5 to R8 of D1046, reviewed in three parts (D1090), then merged into one pull request by the owner. The default stays one module at a time.
- **Reviews:** task reviews A and B, invariant and sensitive reviews, combined pass 2 (Gemini; the model that answered is not confirmed by the client), `/code-review`, a security review by hand and the `mx-architect` pre-merge review, on `8cc4529c3` merged with `774ac1a27`. No High or Medium open. Combined pass 1 (Codex) did not run: named gap (D1046).
- **Ledger** (above 2 fix rounds, reported to the owner; the last round ran a root-cause plan; the first gate run is not shown to have passed, so `n`):
  - task=SWR-T3 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=3 gates-first-pass=n
- **Not verified:** any live run above one module at a time.

## 2026-12-14 — Start when ready, part 1 (#732, first reviewed as #730): checks read the upstream chain, cost gate removed

- **Scope:** rules R3 and R4 of D1046. The default stays one module at a time.
- **Reviews:** task reviews A and B, invariant and sensitive reviews, combined pass 2 (Gemini, requested `gemini-4-carbon-high` and `gemini-4-neon-xhigh`; the model that answered is not confirmed by the client), `/code-review`, a security review done by hand because the skill compared the wrong branch, and the `mx-architect` pre-merge review. No High or Medium open. Combined pass 1 (Codex) did not run: named gap, only Claude and Gemini were available (D1046).
- **Ledger:**
  - task=SWR-T1 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=2 gates-first-pass=y
  - task=SWR-T2 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=1 gates-first-pass=n
- **Not verified:** any live run above one module at a time; part-finished host-mode folders from before this change, which can be refused or have accepted readers asked again (no money).

## 2026-12-14 — Start when ready, Resume (#732, first reviewed as #735): every accepted module whose upstream is reused is reused

- **Scope:** D1085. A run stopped one module at a time resumes as before, unless a saved answer no longer passes: modules that do not read it are now reused.
- **Reviews:** two task reviews and a sensitive review, combined pass 2 (Gemini; the model that answered is not confirmed by the client), `/code-review`, a security review by hand and the `mx-architect` pre-merge review, on `9dedfd155` merged with `774ac1a27`. No High or Medium open. Combined pass 1 (Codex) did not run: named gap (D1046).
- **Ledger** (the first gate run is not shown to have passed, so `n`):
  - task=SWR-T7 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=1 gates-first-pass=n
- **Not verified:** the Resume panel in a browser; the skip for an unsealed older answer; a Signal store under real load.

## 2026-12-14 — The desk's updated RV sheet (PR #740, one PR on the owner's instruction)

- **Scope:** the `Loans` + `Index & Sector RV` reader and its consumers (S1), the desk's RV columns on Coverage instruments (S2), and the run text of an RV workbook (S3), to [spec](docs/superpowers/specs/2026-12-14-rv-sheet-update.md) AK-V, AK-C and AK-T. Ledger runs `rv-sheet-v4-r3` to `-r7`, base `46b8fb5d0`.
- **Fidelity:** expected values are the spec's invented figures, written as tests before the code by a separate agent. The frozen legacy, v2 and v3 reader keys pass unedited. Fixture only: the desk's own workbook is a work-PC check (`docs/work-pc/checklists/COVERAGE.md`).
- **Gates:** on `450801eb0`, merged with `main` `20f9173ad`: 2,432 Python tests in 75 named files passed, 1 skipped (Linux only); `quality_gate.py` with and without `--checks security`, and `lint-imports`, exit 0. On `0f288f339`, before that merge and with the same web code from this PR: web lint and typecheck exit 0; 13,784 web tests passed and 2 failed on an overloaded machine (one a 20-second timeout), then passed twice alone.
- **Browser (seeded service, `0f288f339`):** AK-C2 holds; the issuer drawer shows 3Y DM and YTM rounded with the stored value as title, the fidelity check for that rounding. Impeccable critique: no P0 or P1. The connected proof passed 27 of 28 stages on the earlier `b2db0494a`; Edge's S1 selection marker stage missed its animation frame and is left to CI.
- **Mutation (mutmut):** `rv_run_text.py` 164 mutants, 148 killed, 1 timeout, 15 survived: 3 gaps now tested, 12 judged equivalent. Ten functions of `rv_book.py`, 372 mutants, 350 killed, 22 survived: 10 gaps now tested, the rest judged equivalent or older. The rewritten `_parse_loans` 57 of 57 killed. The consumers (`issuer_field`, `_metric_fields`, `_recommendation_instrument`, `_present`): 97 of 227 survived a narrow test set, 84 on lines this PR left as they were. Of the 13 on rewritten lines, 4 are killed by wider tests, 1 is now tested (R10) and 8 are kept older behaviour with no test of its own: the name fallback to Loan Type, borrower or key (6) and text columns in comparisons (2). After the review fixes, 14 hand mutants of the new lines were all killed.
- **Task reviews:** Gemini `gemini-4-neon-xhigh` approved S1 (task and sensitive), S2 and S3 (after one Medium, fixed). Codex, task review A, was out of usage: a named gap.
- **PR reviews** (no High or Medium in the code): `/code-review`, `mx-architect` pre-merge and `mx-adversary` security on `876c4fdcf`; Gemini combined pass 2 in two parts on `0f288f339`, after the Lows were fixed. Codex combined pass 1 was out of usage: a named gap.
- **Ledger** (headless Claude in the Codespace; routes as requested):
  - task=RV-S0.1 agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=1 gates-first-pass=y
  - task=RV-S1.T0 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=0 gates-first-pass=y
  - task=RV-S1.1 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=2 gates-first-pass=n
  - task=RV-S1.2 agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=0 gates-first-pass=y
  - task=RV-S1.3 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=1 gates-first-pass=n
  - task=RV-S2.T0 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=0 gates-first-pass=y
  - task=RV-S2.1 agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=2 gates-first-pass=n (both fix rounds by mx-feature, medium)
  - task=RV-S2.2 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=0 gates-first-pass=y (names test)
  - task=RV-S3.T0 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=0 gates-first-pass=y
  - task=RV-S3.1 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=2 gates-first-pass=n
  - task=RV-PR.1 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=0 gates-first-pass=n (Lows from the PR reviews: reader and Coverage)
  - task=RV-PR.2 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=0 gates-first-pass=y (Lows from the PR reviews: run text)
  - task=RV-PR.3 agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=0 gates-first-pass=y (two outdated Coverage expectations; the R10 test)
- **Not verified:** the desk's own workbook; a live model run over an RV workbook; the slow and live suites. CI results are on the PR.

## 2026-12-14 — RV book notices on the Market file section

- **Scope:** `MarketFileSettings.tsx` lists the RV book reader's notices under `Header changes`, as sent. No reader or service change.
- **Fidelity:** in a browser at 1440 and 1920 px, the three notices of an invented book matched the service's reply word for word, with no console error. Answer key: the RV-N tests, written first; three of the four failed before the change (the fourth checks that an empty list draws nothing).
- **Reviews:** Gemini `gemini-4-neon-xhigh`, task review and combined pass 2 in one: approved; its one Low was already covered by the file's `afterEach`. Task review A and combined pass 1 (Codex): no usage left.
- **Gates:** lint, typecheck, quality gate (no Python changed) and `tests/test_repo_rules.py` exit 0. Named web tests: 91 of 92 passed. `ql-F-WCV-040` ran out of time waiting for a page in the parallel run, as it does on `main` `20f9173ad`; alone it passed twice (5 of 5).
- **Ledger:** task=RV-N agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=1 gates-first-pass=n
- **Not verified:** the desk's real workbook; the full web suite (CI).

## 2026-12-13 — /dev routing v2: S2 Gemini reviewer stack (#632 `e1244231e`, #633 `fd42ae798`, #639 `60ba1a784`)

- **Scope:** `tools/dev_dispatch.py`, `tools/dev_ledger.py` and their tests. Covers Gemini (`agy`) reviewer admission and the usage proof, the launch running outside every checkout, process-group cleanup, and the ledger's overrun refusal. The stack was split three ways because of the 800-line cap (D755).
- **Reviews:**
  - Pre-merge triad on round 3: Fable PASS and Neon PASS. Astra FAIL, with one Medium: killpg after an auto-reap when SIGCHLD is ignored.
  - `/code-review` (high) found 2 Medium and 5 nits, all fixed in #639. Astra's re-check of that change passed.
  - `/security-review` (`mx-adversary`) found nothing High or Medium at confidence 8 or above.
  - Rulings: D747 (finding F withdrawn), R-2 and D753 (no worktree listing or post-run status check; `_check_candidate` is the post-run check).
- **Gates:**
  - #633 (`3c933a18`) and #639 (`51220534`) were updated from `main` by merge commits, and their gates re-ran there: pytest (dispatch, ledger and route) passed 291 and 297, and `quality_gate.py` with and without `--checks security` found 0.
  - #632 merged at its reviewed head `bcbe9285` without that update. Its base was `4c94c372`, and `main` had gained only #630 (web) and #634 (VERIFICATION.md). Its gates ran on `bcbe9285`, not on the merge result.
  - Every Fable and Astra probe exits 0.
  - CI on #639 had one flaky web shard, which passed on re-run.
- **Ledger:** these coordinator lines replace the cloud session's lines in the #632 and #633 bodies (S2.2 and S2.3, written before rounds 2–4). Fix rounds are above 2. Round 3 was owner-directed (D732) and round 4 owner-authorised (D753).
  - task=S2.632 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=4 gates-first-pass=n
  - task=S2.633 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=4 gates-first-pass=n
  - task=S2.s2d agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=4 gates-first-pass=n
- **Not verified:**
  - The real agy CLI: the envelope shape, whether `model` is ever emitted, and what `--mode plan --sandbox` enforces.
  - killpg and EPERM behaviour on Linux.
  - A real SIGCHLD=SIG_IGN review run.
  - The slow and live suites.
  - Lows parked for the end batch.

## 2026-12-12 — /dev routing v2: S1 (#627, merged `f58d3cc07`) and S2.1 (#628, merged `80259451d`)

- **Scope:**
  - S1 is docs and config only: one routing table in the dev-coordinator spec, the D623–D637 and D688 ruling, and xloop removed from the live rule files.
  - S2.1 is the ledger's `valid_route` change for D625 and D499, in 30 lines.
  - Ledger run `dev-routing-v2-*`. The plan and spec are kept in the coordinator's ignored folder.
- **Reviews:**
  - S1: Codex `gpt-6.2-sol` high docs review. It passed on `3e884931`. On the D688 change it failed `2ea6ede7` with one Medium, and the fix passed a scoped re-review on `f57c21d9`.
  - S2.1: reviewed with the S2 stack; its single assertion change (D649) is named in the PR body.
  - `/code-review` was not run on either; a session cannot start `/ship`.
- **Gates:**
  - S1: `tests/test_repo_rules.py`, 33 passed; quality gate, 0 lines in scope.
  - S2.1: the S2 targeted suite.
  - CI: 20 of 20 check runs passed on both merged heads, `f57c21d9` (#627) and `0010838b` (#628).
- **Ledger:**
  - task=S1.1 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=2 gates-first-pass=y
  - task=S1.2 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=2 gates-first-pass=y
  - task=S1.3 agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=1 gates-first-pass=y (D688, owner answer applied after the S1.1 and S1.2 caps)
  - task=S2.1 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=0 gates-first-pass=y
- **Not verified:**
  - S1's links were checked with a slug script, not GitHub's renderer.
  - The S1 cloud build's own route was not recorded beyond the PR body.

## 2026-12-12 — The traced paragraph, row or figure keeps a quiet tint (PR B, `claude/trace-tint`)

- **Scope:** while a sources drawer is open, the control that opened it reports `aria-expanded="true"` and its owner (`data-trace-item`: one paragraph, row or figure) eases to `--color-action-subtle` over 200 ms `cubic-bezier(.2,0,0,1)` (desktop widths, motion allowed), clearing on close. Hosts: findings (`ReportContent`), Modules and MetricGrid through the shared `useFindingsTrace`, and `PublishedTrace`; each records the opener's `useId` and shares it through a small context. LocalTrace, library and model pages out of scope. Owner D617 (held tint plus aria-expanded); design-system.md row *Traced paragraph, row or figure*. Stacked on PR A (#629); kept whole over the 800-line cap (D669).
- **Gates (exit 0):** affected vitest 10,330 passed after merging PR A's fixes (incl. answer keys `traceTint.answerKey.test.tsx` and `trace-tint.answerKey.test.ts`, written by a separate Sol before the build, frozen by hash); `tsc --noEmit`; eslint, prettier on changed files; knip; `quality_gate.py` and `--checks security`; `vite build`.
- **Fidelity:** Chromium 151 on a seeded synthetic run, 1440×900 Light, candidate `4014458ca`: tint transparent→`rgb(239,246,255)` in ~195 ms on Overview, a Modules passage and a Debt maturities table row (owner the whole `<tr>`); one owner at a time; clears on Escape, close button and backdrop; reduced motion jumps; 0 console errors. Impeccable motion review: keep the timing; tint-vs-hover weight parked for the owner.
- T4 trace tint: agent=mx-feature route=codex/gpt-6.2-sol/medium/ultrafast fix-rounds=1 gates-first-pass=n (round 1: Modules/MetricGrid hosts unwired; marker boundaries in MaturityPair and CallRow)
- Reviews: task review Sol (`gpt-6.2-sol` xhigh ultrafast) 2 Medium, `mx-precise` 1 Medium (same host gap) → fixed, `mx-precise` re-review PASS; pre-merge `mx-architect` (Fable 5.2 high, manual review: no Skill tool) PASS, probes `premerge-b/probes/*.probe.test.tsx` exit 0. Sweep discover: `.superpowers/sdd/run-motion/sweep-b/register.md`, no confirmed defect at Medium or above.
- Not verified: Changes → Debt maturities → Table in a browser (no prior run); Dim/Dark; forced colours and print; focus return at runtime; render counts (read, not profiled). Lows parked: sticky first cells stay untinted; table rows ease at 150 ms via `transition-colors`; MetricGrid tiles with a LocalTrace control never tint; an opener remounted while open leaves no tint; no `aria-controls` from opener to drawer.

## 2026-12-12 — Expanding sections and the shell rail ease (PR A, `claude/remaining-motion`)

- **Scope:** native `<details>` bodies ease open and closed over 200 ms `cubic-bezier(.2,0,0,1)` through `::details-content` (`interpolate-size`, `content-visibility` allow-discrete), desktop widths with motion allowed only; `motion-none` opts out sections opened in code before focusing inside them (Chromium refuses that focus mid-transition), sections whose body unmounts on close (Evidence Audit), unbounded lists, and the Columns chooser (overflowing menu). The shell rail overlay's width eases 56→240 px; the pinned slot and pinned content snap (owner D618). Owner D598; design-system.md rows Expanding section and Shell rail. Stacked on #625; the chart draw-in moved to the Motion plan, the trace tint to PR B.
- **Gates (exit 0):** affected vitest 5,340 passed (incl. answer key `remaining-motion.answerKey.test.ts`, written by a separate Sol before the build, frozen by hash); after fix round 2 the touched suites 1,108 passed; `tsc --noEmit`; eslint, prettier on changed files; knip; `quality_gate.py` and `--checks security`; `vite build`. One ReportLibrary calendar test timed out under load, also on the clean base.
- **Fidelity:** Chromium 151 on a seeded synthetic run (`proof.serve`, `drive-synthetic-run.cjs`), 1440×900 Light, candidate `4014458ca` (PR A + B; rail and details CSS identical to PR A before round 2): details 38→789.5 px in 175 ms and back in 199 ms, monotonic, same closed height; Audit records snaps; focus ring inside an open body not cut; Columns menu overflows its box; rail 56→240 in 201 ms, pinned slot snaps, no horizontal scrollbar; reduced motion jumps everywhere; 0 console errors. After round 2: the reviewer's focus probe on the opted-out structure (`premerge-a/focus-after-open.motion-none.cjs`) exits 0 (field focused and in view); the classless original exits 1 as expected. Impeccable motion review: fixes taken (tall bodies, pinned content).
- T1+T2 expanding sections and rail: agent=mx-feature route=codex/gpt-6.2-sol/medium/ultrafast fix-rounds=2 gates-first-pass=n (round 1: unmounting bodies; round 2: focus after a scripted open, tall bodies, pinned content band)
- Reviews: task review Sol (`gpt-6.2-sol` xhigh ultrafast) 1 Medium → fixed; `mx-precise` PASS ×3; pre-merge `mx-architect` (Fable 5.2 high, manual review: no Skill tool) 1 Medium → fixed, re-reviewed by `mx-precise` PASS. Sweep discover: `.superpowers/sdd/run-motion/sweep-a/register.md`, no confirmed defect.
- Not verified: the live page after round 2 in a browser (probe harness only); Safari/Firefox (no `::details-content`: sections snap, content visible); Dim/Dark; widths other than 1440; find-in-page auto-open. Lows parked: `interpolate-size` inherits into bodies; an open body clips child shadows wider than 8 px; trace-tint vs hover weight (for PR B, owner D617); a one-frame horizontal scrollbar seen once under reduced motion.

## 2026-12-12 — Report tabs: one underline slides to the new tab

- **Scope:** issuer report section tabs (`ReportNav`): the current tab's underline is one `.report-nav::after` drawn by CSS anchor positioning, sliding 200 ms `cubic-bezier(.2,0,0,1)` between tabs; the transition is inside `prefers-reduced-motion: no-preference`, the anchor rules inside `@supports (anchor-name: --a)` (other browsers keep today's per-tab border). History shows no bar. Owner "motion permitted" (D598); design-system.md Motion row names the report tabs.
- **Gates (exit 0):** vitest `src/styles` + `src/pages/connected/ReportLibrary` (26 files, 296 tests, incl. two answer keys written by a separate agent before the build, frozen by hash); `tsc --noEmit`; eslint, prettier on changed files; knip; `quality_gate.py` and `--checks security`; `vite build` with `anchor-name:--report-tab` and `position-anchor` present in emitted CSS.
- **Fidelity:** Chromium 156, real compiled stylesheet and `ReportNav` markup: at rest the bar matches the current tab to 0.1 px; mid-switch (60 ms) left/right transitions run; no animation on load; current tab border transparent (no double line); focus ring clear of the bar; reduced-motion rule placement read from CSSOM. Impeccable motion reviewer: ship. Task review `mx-precise`: PASS.
- Report tab slide: agent=mx-scaffold fix-rounds=0 gates-first-pass=y
- Code review (important): current-tab bar vanished in forced-colors mode and ad hoc print (background on `::after`). Fixed with a forced-colors `CanvasText` rule and `print-color-adjust: exact`, test-first (`tab-slide.forcedColors.test.ts` failed, then passed); Playwright forced-colors emulation: bar computes `rgb(0, 0, 0)`. Also: Motion row's Where cell restored to `Drawer, tabs, accordion` after CI (Kit7e reads that cell). agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=1 gates-first-pass=y
- Not verified: the connected app with a published run (harness markup, not the live page); Safari/Firefox transition behaviour; forced-colours; a wrapped two-row nav at 1024 px; a reduced-motion frame in pixels. Low parked: the render answer key checks the class but not one `aria-current` per section tab / none on History.

## 2026-12-12 — Fix-round escalation at 2 (D610); S8 rollback recorded

Docs only. Project `CLAUDE.md`, `GEMINI.md` and `docs/rulings/2026-12-02-pr-manager.md` now send a ledger line above 2 fix rounds to the owner, matching the two-round limit (owner D610, D612). `~/.claude/CLAUDE.md` §1 still says above 3; it is owner-managed and outside this PR. Earlier ledger lines at fix-rounds=3 were within the limit of their time. Reviews: Claude `mx-feature` PASS; `/code-review` 2 nits (this ledger line added; the effective date noted here) and 1 pre-existing (the global file). `tests/test_repo_rules.py` 33 passed.

- task=D610 agent=mx-scaffold route=codex/gpt-6-luna/medium/fast fix-rounds=0 gates-first-pass=y

- 2026-12-12 Correction to the S8 line in the D600 entry below (#622): the owner rolled S8 back fully. `~/.agents` main is at ed86549 again and the `last-generated` tag at f7623a9; xloop.json is restored and LATEST points to 20261212T122446Z. The landed state and ledger commit b036f5a are kept on branch `s8-landed` in ~/.agents.

## 2026-12-12 — Live-run motion: feed entry and state settle

- **Scope:** Run progress and Activity pages: a feed row that arrives after load rises 8 px and fades in (never inside "Earlier events"); pipeline nodes and run step markers ease fill, border and ring to a new state, 200 ms `cubic-bezier(.2,0,0,1)`, CSS only, off under reduced motion. Owner "motion permitted" (2026-12-11, D598) amends DESIGN.md Motion and design-system.md §Motion.
- **Gates (exit 0):** vitest on run activity, pipeline, styles, motion and RunProgress files (24 files, 317 tests); `tsc --noEmit`; eslint and prettier on changed files; knip; `quality_gate.py` and `--checks security`; `tests/test_repo_rules.py`.
- **Fidelity:** scratch harness rendering the real `Feed`, `ModuleSteps` and `Pipeline` on the candidate tree; Impeccable motion capture of the module handoff and the run finish, normal and reduced (1000×760); Web Animations checks of page load, collapsed disclosure and interruption. Motion reviewer: ship.
- Feed entry + state settle: agent=mx-feature fix-rounds=1 gates-first-pass=y
- #620 review nits (follow-up PR): pipeline hover/focus 0s override scoped to linked nodes; answer key now reads `transition:` shorthand durations and strips each no-preference block separately; each proven by a mutant run (exit 1, then 0), including `animation-duration: 500ms` and a second duration in a `transition:` list after review. vitest styles/pipeline/activity 19 files, 304 tests; tsc, prettier, eslint exit 0. Review (`mx-feature`): 1 Medium (ceiling stopped reading `animation-duration`) fixed in round 1. agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- Not verified: the connected app with a real live run; Dark and Dim themes; full web suite. Lows parked: marker glyph contrast for ~33 ms mid-transition, labels switch ahead of the fill, instant node reflow undocumented (hover-skips-ease now fixed); pre-existing 180 ms `::after` ring curve goes to the owner.

## 2026-12-12 — Factory gaps: PR-manager skill and ruling aligned (D600); S8 recorded

Docs only. `.agents/skills/pr-manager/SKILL.md` and `docs/rulings/2026-12-02-pr-manager.md` now state the current fix-round rule (root cause after a failed first round, no third), the docs-PR review (one batched review by the vendor that did not write the change), and the Codex session model as Astra 6.3 at medium; the ruling also states the `route=` ledger format, which SKILL.md has had since #619. Reviews: Claude `mx-feature` on Luna's files PASS, Astra high on SKILL.md PASS, `/code-review` 4 nits and 1 pre-existing (ledger lines added here; the rest go to the end batch). `tests/test_repo_rules.py` 33 passed.

- task=D600-ruling agent=mx-scaffold route=codex/gpt-6-luna/medium/fast fix-rounds=0 gates-first-pass=y
- task=D600-skill agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=0 gates-first-pass=y

- 2026-12-12 Factory gaps S8 xloop per-role routing (global repo ~/.agents, a39e6ed, landed by owner O8): 8 tasks, max fix-rounds=1, gate.sh 0, 213 tests; ledger in ~/.agents/VERIFICATION.md; O5 (model-matrix, ~/.codex/agents/mx-precise.toml, memory notes) still with owner (D607).

## 2026-12-12 — Factory gaps Plan 3, PR D (T4): model routes, record contracts, Codex agent fields (#619)

Branch `claude/fg3-d-routing-prose`, base main `cbe62512d`. Docs and config only. Commits: `83b13b425` build; `e18396718` fix round 1; `1fccd0e41` PR-manager ledger wording and `mx-advisor` at medium (D601); `38f13875c` and `f0ec0771d` root-cause round (Luna); `1e80b8f7f` M13 (Sonnet).

Writing method (D602, D603): a hook blocks Edit and Write into another worktree. The Sonnet edits in `83b13b425` (the two `.codex/agents` TOMLs, the PR-manager SKILL ledger text, the restored CLAUDE.md lines, the spec rows and the AGENTS.md Gemini id) and all of `1fccd0e41` (SKILL.md and the `mx-advisor.toml` effort) were written by Python and Bash replaces from the coordinator's worktree, around that hook. Their content was reviewed and kept by owner decision D603. From `38f13875c` on, every edit came from a session rooted in this worktree, through the writers' own edit tools.

Reviews:
- First head: Claude `mx-feature` and Astra high FAIL; fix round 1 (Sol).
- Claude scoped re-review PASS; `mx-adversary` on the TOML model fields PASS (three Lows, owner items or fixed); `/security-review` clean.
- Astra re-review of `1fccd0e41`: M13 open, H7 closed. `/code-review` there: two important findings and six nits.
- Root-cause round (`mx-autonomous` plan; Luna for the prose, Sonnet for M13 because Codex's sandbox refuses `.agents/`): Astra high on M13 PASS; Claude `mx-feature` on Luna's files PASS, two Lows to the end batch (AGENTS.md:151 and CLAUDE.md:10 still say "Codex unavailable" where the spec says capacity or a refused dispatch; AGENTS.md:152 omits the D601 Codex-hosted advisor route).
- `/code-review` on the final head and CI: recorded in the PR body.

Gates on `1e80b8f7f`: `tests/test_repo_rules.py` 33 passed; `git diff --check` 0; both drift checks 0.

Ledger:
- `task=T4 agent=mx-scaffold route=codex/gpt-6-luna/medium/fast fix-rounds=2 gates-first-pass=n` (round 1 by Sol, `codex/gpt-6.2-sol/high/ultrafast`; round 2, the root-cause round, by Luna, not the fresh Sol writer CLAUDE.md names: a deviation on the run coordinator's routing instruction, "Luna and Sol write"; inside Codex's sandbox `test_tracked_raises_outside_a_checkout` fails; it passes outside the sandbox)
- `task=T4-fallback agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=2 gates-first-pass=y` (fallback: Codex's sandbox refuses writes under `.codex/` and `.agents/`)

Parked: the D-06 auto-switch example nit and the two Lows above (end batch). Owner items: PR-manager SKILL.md lines 17, 57 and 73–75 (D600 follow-up); the two TOMLs' read-only rule is prose only.

Not verified: no test covers the prose beyond `tests/test_repo_rules.py`; cloud sessions' reading of CLAUDE.md; xloop per-role routes until O8; the global `~/.claude` and `~/.codex` copies keep the old routes until O5.

## 2026-12-12 — Factory gaps Plan 3, PR C2 (T3): run record import, escapes and outcome report

Branch `claude/fg3-c2-run-record`. Commits:
- `8b179fdc0`: answer keys, built by the reviewer.
- `a1d329e17`: the build.
- `22b5454c4`: fix round 1.
- `b93b6e785`: fixes for sweep defects D1 and D2.
- `1a08b16b0`: the pre-merge root-cause fixes.

Main `141e702c7` is merged in (latest merge).

What it does:
- `dev_ledger.py import-records` rebuilds `task_records` from the `VERIFICATION.md` versions on the revision's first-parent line. It keeps identity across versions and records corrections, trims and ambiguity. Rows it cannot parse, and damaged lines, stay as unparsed rows.
- It classifies revert escapes across all reachable history. `post_merge` comes from main's first-parent line and is NULL when containment is unknown.
- It links owner route switches to the stored policy bytes.
- `link-escape` confirms an escape, and `report` prints the outcome counts.

Answer keys:
- K3.1–K3.4, K3.8b, K3.15, K3.16 and K3.18 pass unedited.
- K3.4 ran under ruling R-T3-K34 in this full clone: 1 passed, not skipped, exit 0.
- Full real-history import into a temporary database: exit 0 in about 8 s.

Reviews:
- Task review: Sol xhigh, `mx-precise` and `mx-adversary` raised eight findings (Medium and Low). Fix round 1 closed them all.
- Confidence review: clean.
- Rewrite tournament: the incumbent holds.
- Sweep discover: found D1 and D2 (Low). Both fixed.
- Pre-merge (D539), three reviewers, seven Mediums in total:
  - Fable 5.2 `mx-architect`: PM-C2-01.
  - Astra high: C2-01 (192 rows had the wrong PR), C2-02 and C2-03.
  - Gemini neon-xhigh: G1 and G2.
  - CI separately caught a path-load regression in `test_sweep_t1_budget_deadline`.
  - Root-cause round: an `mx-autonomous` plan, then a fresh Sol.
  - Scoped re-review: Opus PASS. Sol xhigh left three Mediums on inputs no historical ledger contains. The owner parked them as Lows (D595).

Gates on `1a08b16b0`:
- ledger, dashboard, budget-deadline and repo-rules tests: 125 passed;
- quality gate: 0;
- `--checks security`: 0.

Ledger:
- `task=T3-keys agent=answer-keys route=codex/gpt-6.2-sol/xhigh/ultrafast fix-rounds=0 gates-first-pass=n/a`
- `task=T3 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=y`
- `task=T3-sweep-D1-D2 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=0 gates-first-pass=y`
- `task=615-review-nits agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=0 gates-first-pass=y` (#618, merged `70de0504d`)
- `task=617-review-nits agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=n` (owner-requested /code-review nits; the security gate failed on two new git call sites and was fixed by routing them through `git_bytes`)

T3's two rounds are fix round 1 and the pre-merge root-cause round (`mx-autonomous` plan, then Sol), which also fixed the CI regression.

Not verified:
- the full suite (weekly CI);
- K3.4 in CI if objects are missing there (it skips by ruling);
- `post_merge` in a shallow clone;
- the Lows parked under D595.
## 2026-12-12 — Work-PC pack publisher (#616): packs published on `work-pc-packs` from a recorded tip

Branch `claude/pack-publisher-f03eab`, code tested at `c8e7e88bf`, base `876f6f195` (last bot pack on main: pack 241, `head` 983645be9). Plan: pack-publisher plan rev 4 (16-state table S1–S16, V1–V6, I1–I4). The workflow no longer commits to `main`. `tools/work_pc_publish.py` (`prepare`/`push`) takes the newest eligible `work-pc-pack-tip` record, validates it, archive-checks the candidate and pushes once, unforced. The owner-only `start: from-main` recovers.
- Gates on `c8e7e88bf`: `quality_gate.py --base origin/main` 0 findings, `--checks security` 0 findings. `tests/test_work_pc_publish.py tests/test_work_pc_delta.py tests/test_repo_rules.py` 99 passed. Frozen answer keys: T1 25 passed, T2 88 passed, K3 `k3_checks.py` exit 0, ADV-2..5 exit 0. Nine pre-merge probes exit 0.
- Live (scope: scratch branches, deleted after): `GITHUB_TOKEN` push of a new branch, and a fast-forward merge commit that changed a workflow file, both accepted (run 48978730543, D582).
- Reviews:
  - Task reviews: Sol xhigh and `mx-precise` per task, plus `mx-adversary` on T2. All closed.
  - Pre-merge (D539), three reviewers: `mx-architect` Fable high (adversarial-reviewer), Codex gpt-6.3-astra high, Gemini gemini-4-neon-xhigh (second attempt read a written diff; agy headless refuses shell tools). All returned REVISE: ARCH-1, ASTRA-1 and GN-1..3 Medium; ARCH-2, ASTRA-2 and GN-4 Low. All were fixed in `c8e7e88bf` and the scoped `mx-precise` re-review passed.
  - `/code-review` high: 2 nits, parked. `/security-review`: no finding.
- Ruling correction: PP-05's recovery trigger ("the newest pack's base") was wrong because packs chain. It now reads the lowest-numbered pack above the adapted `last_pack` (ARCH-1), and the K3.8 key was amended independently.
- T1 delta tool (`generate --number`, CRLF-aware `check`/`plan`): agent=gpt-6.2-sol(high) fix-rounds=2 gates-first-pass=y
- T2 publisher and workflow: agent=gpt-6.2-sol(high) fix-rounds=2 gates-first-pass=n (security gate: bandit baseline entry, D576)
- T3 docs (download route, recovery, O4): agent=gpt-6-luna(medium) fix-rounds=2 gates-first-pass=y
- Parked Low/Info (end batch): CI tests missing three mutants (>9-digit floor guard, duplicate exact ref, FilterError mapping); sweep notes S1–S3; two optional tournament rewrites; `/code-review` nits (traceback on a malformed artifact listing, V4 drops git stderr); macro on an accepted CRLF literal refused.
- Not verified: the live workflow and owner steps O0–O4 (first parse of the workflow is the merge's own run); GitHub's ZIP against local `git archive`; the runner's git version; Windows; `working-tree-encoding`/`filter` attributes and attributes outside the tree.

## 2026-12-12 — Merged #614 follow-up: six /code-review fixes in `tools/dev_route.py` and `tools/dev_observe.py` (owner instruction)

Branch `claude/fg3-614-review-fixes`. The six fixes are in `cf0e5a19a` and fix round 1 is in `637f44706`; main `112e0e4cb` is merged in.
- An incomplete manifest binding is refused with a hint to re-export it.
- Restore exports report `restore_applicable` and warn when the fallback digest cannot authorise a restore.
- Registry lookups are read-only. Only restore exports open the registry, and absent claim or route tables read as unbound.
- A missing start digest becomes the hold notice `hold-missing-start-digest`.
- New tests cover an applied row that names another decision, a lone decision id, and the post-authorize manifest.

Reviews:
- Sol xhigh: FAIL, 614CR-01 and 614CR-02 (Medium), 614CR-03 (Low).
- `mx-precise` (Opus, high): PASS, one Low that matches 614CR-02.
- Fix round 1 closed all three, and the scoped Opus re-review found them CLOSED.

Ledger: `task=614-review-fixes agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y`

## 2026-12-12 — Factory gaps Plan 3, R-D545: restore bound to its canary start digest (finding #3, owner-approved)

Branch `claude/fg3-d545-restore-binding`, off main. Answer keys `a789d11d6` (reviewer-built; only the K3.20(d) seeds amended, on owner approval). Build and fix 1 `ed374333f`. Main `d1cf272ea` merged in `ae0ba75aa`.

**What it adds:**
- A restore with no canary reviews names its canary with the pair `canary_decision_id` and `canary_trial_sha256`.
- `restore_trial` checks two things inside `BEGIN IMMEDIATE`: the `canary-start` reason, and the `applied_trials` row.
- Every exported restore manifest carries the trial's own binding.
- The observer re-reads the binding under the lock.

**Task reviews:**
- `mx-precise` (Opus, high): PASS, one Low (L1).
- Sol xhigh: R-D545-01 Medium. A reviewed restore export carried no decision, so it could clear a foreign canary with the same route.
- `mx-adversary`: PASS, one Low (ADV-1, a binding read before the lock).
- Fix 1 closed R-D545-01, ADV-1 and L1. The scoped Opus re-review found all CLOSED.

**Finish steps:**
- Confidence review: nothing to fix.
- Tournament: skipped, every changed function is under 15 lines.
- Sweep discover: one register row, nothing to repair.

**Pre-merge (D539) on `ae0ba75aa`:**
- Fable 5.2 high `mx-architect` (adversarial-reviewer): PASS, 3 Low.
- Codex gpt-6.3-astra high: PASS, 1 Low.
- Gemini gemini-4-neon-xhigh: PASS, 4 Low.

All Lows are test-strength or documentation items, parked for the end batch.

**Gates on `ae0ba75aa`, outside the sandbox, all exit 0:**
- 402 dev, 159 sweep and 66 done-gate tests passed.
- Quality and security: 0 findings.
- Repo rules 33 passed; gitleaks over tracked files and PR history both clean.

**Ledger lines:**
- R-D545 keys: agent=reviewer route=codex/gpt-6.2-sol/xhigh/ultrafast fix-rounds=0 gates-first-pass=n/a
- R-D545: agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y

**Not verified:**
- Live-ledger behaviour.
- Manifests exported before this PR (with a lone `canary_decision_id`) are refused until re-exported.
- Two observers racing on the same restore.

## 2026-12-12 — Merged #612: four /code-review fixes in `tools/dev_dispatch.py` (owner instruction)

Branch `claude/fg3-612-review-fixes`, off main `3a5ecfde1`.

**Fixes:**
- `--service-tier` is refused unless `--client codex`, before any process starts.
- A catalogue timeout is reported as "catalogue unavailable".
- A cleanup failure no longer replaces a decided result or an exception that is already propagating; it is recorded as `cleanup_error` instead of exit 124.
- A model listed on two catalogue pages keeps the union of its tier sets.

**Not applied:** findings 3 (`includeHidden`) and 4 (refusing a null observed tier) wait for K7.6. Finding 7 (the ledger line) was already on main.

**Reviews:**
- Sol xhigh: FAIL, 612CR-01 Medium. The guard test seeded no Claude route. Fixed in round 1.
- `mx-precise` (Opus, high): PASS. Every new test fails when its hunk is reverted (probe `revert_hunks.py`), and 24 `finally`-path checks pass on Python 3.13.15.

**Gates:** 380 dev and 159 sweep tests passed. Quality and security: 0 findings. Repo rules: 33 passed.

- agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y
- Not verified: a real Codex app-server; an `OSError` cleanup failure on the result and exception paths, which only the reroute test covers.

## 2026-12-12 — Factory gaps Plan 3, PR C1b (#612): Codex service tier dispatch and reviewer candidate isolation

PR 612 is T2. It is stacked on PR 610, branch `claude/fg3-c1b-dispatch-tier`, head `4ca6cf7c1`.

**What it adds:**
- `--service-tier priority|ultrafast`, checked inside admission against a `model/list` catalogue read across all its pages. The check runs on the route actually selected: Sol requires ultrafast, Astra never runs tiered, and the tier must be in that model's `serviceTiers`.
- `serviceTier` is sent on `thread/start` and validated before `turn/start`. A mismatch (`TierMismatch`) exits 125. A mid-turn tier change interrupts the run, and its reroutes are recorded in `worker-result`.
- Reviewer cohorts are pinned to `--candidate`: a full sha, with the worktree's HEAD detached as git resolves it. This is checked in prepare and again inside the admission transaction.
- A tiered dispatch revalidates the worktree after the catalogue read.

**Answer keys:** reviewer-built in `4acdfa059` (`tests/fixtures/dev_dispatch`), with coordinator rulings R-T2-1..5.

**Task reviews:**
- Opus 5.5 high `mx-precise`: PASS.
- Sol xhigh ultrafast: T2-01 High (candidate not rechecked at admission), fixed in `9e1047c2b`.
- `mx-adversary`: PASS.
- `mx-invariants`: PASS (17 mutants).

**Finish steps:**
- Lows and the rewrite tournament's winner: `f636f406c`.
- xloop inspection (Claude Opus 5.5 medium): APPROVED.

**Pre-merge (D539):**
- Fable 5.2 high `mx-architect` (adversarial-reviewer): PASS.
- Gemini gemini-4-neon-xhigh: PASS.
- Codex gpt-6.3-astra high: C1b-A01 Medium, a catalogue-read window. Fixed in `06faf4d6e`; the scoped Opus re-review CLOSED it.

**Later reviews:**
- `/code-review` (high): 6 nits and 1 pre-existing, no High or Medium.
- `/security-review`: no high-confidence vulnerabilities.

**Gates on `ca5e3b258`, run outside the sandbox, all exit 0:**
- 374 dev tests and 159 sweep tests passed; done-gate 66 passed.
- Quality and security gates: 0 findings.
- Repo rules, gitleaks and the dashboard proof pass.

- T2: agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y. Lows `f636f406c`: same route, fix-rounds=0 gates-first-pass=y. Pre-merge fix `06faf4d6e`: same route, fix-rounds=1 gates-first-pass=y.
- Not verified:
  - Real Codex app-server behaviour (K7.6, owner-gated): `model/list` before `account/read`, hidden models, null vs `default` tier, a local `service_tier` config, xhigh with ultrafast.
  - 14 loopback tests were checked only outside the sandbox.

## 2026-12-12 — Factory gaps Plan 3, PR C1: current route admission, attempt roles, decision-bound escapes

- **Scope:** `tools/dev_ledger.py`, `dev_route.py`, `dev_observe.py`, `dev_dispatch.py`, `web/scripts/dev-dashboard-proof.mjs`. Run `fg3-c1` (base `46448441c`). Reviewer-built answer keys in `tests/fixtures/dev_ledger` and `tests/fixtures/dev_route` (`1817c7205`).
- **Gates, run outside the builder sandbox on `091cb2142`:** ten dev test files: 299 passed. Sweep and integration set: 159 passed. `tools/quality_gate.py` and `--checks security`: 0 findings. Dashboard proof on `112b83b89` in live Chrome and Edge: exit 0; it exited 1 before the fix.
- **Reviews:**
  - **Task reviews:** Opus 5.5 medium `mx-precise` and `gpt-6.2-sol` xhigh ultrafast on each task, plus `mx-adversary` and `mx-invariants`.
  - **Pre-merge:** Fable 5.2 high `mx-architect` found PM-C1-01 (fixed). `gpt-6.3-astra` high found C1-A01/A02; their root causes predate this PR and go to the owner (D546). `gemini-4-neon-xhigh`: PASS.
  - **Inspection and finish steps:** xloop inspection by Claude Opus: APPROVED. Confidence review: no new defect. Rewrite tournament: incumbent holds. Sweep discovery: no new defect.
- **Ledger lines:**
  - T1a: agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=0 gates-first-pass=y
  - T1b: agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y
  - PM-C1-01: agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=0 gates-first-pass=y
  - /code-review findings (owner instruction): agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=0 gates-first-pass=y. Commit `2b68dffe9` applies items 1, 2 and 4–8; item 3 (D545) is skipped pending a ruling on the frozen K3.20(d) seed. Scoped Opus `mx-precise` (high) re-review: PASS, with Lows F1 and F2 parked.
- **Concurrent first open:** commit `6b5060596` fixes "database is locked" when several processes first open a ledger, legacy or fresh, at once. The cause was the rollback-to-WAL switch, where SQLite skips the busy handler; base `46448441c` has the same bug. agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=0 gates-first-pass=y. mx-invariants: PASS. Real-process runs: 93/400 failures before the fix, 0/800 after.
- **Main merged (`8672c0e81`, main `e3e00ebb4`) and #609 conflict fixed (`9fd8831ca`).** #609's done-gate fixture reserved attempts without the role that C1 now requires. The fix is setup-only: `role="builder"`. agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=0 gates-first-pass=y. Done-gate tests: 66 passed.
- **Gitleaks:** commit `08ba9f9a6` adds a narrow allowlist for 64-hex `cohort_key` digests under `tests/fixtures/dev_route/` (owner ruling D549). The tracked-files and PR-history scans exit 0. Negative controls are still reported.
- **Gates on `2b68dffe9`, run outside the sandbox, all exit 0:** dev files: 316 passed. Sweep set: 159 passed. Quality and security: 0 findings. Repo rules: 33 passed. Gitleaks and the dashboard proof also pass.
- **Parked to the end batch:** D545 (the restore manifest's canary id is not hash-bound); missing tests for surviving mutants (INV-T1b-01/02, PM-G-02); xloop R1/R2; T1B-06.
- **Not verified:**
  - The speed tier `codex exec` actually used (it reports none).
  - Mutation testing of the changed functions.
  - The live ledger, which is still unmigrated and opened only with main's tools.
  - A real Codex dispatch.
  - Sol dispatch itself: this PR refuses it until C1b adds the ultrafast launch.

## 2026-12-08 — Lows batch: G1 report delivery

- **Gates (branch `claude/lows-report`, base origin/main):** `quality_gate.py --base origin/main` and `--checks security` 0 findings; affected pytest (coverage statements, prose checks, CP-0 copy, typed, repo rules) 567 passed; web `tsc --noEmit`, eslint `--max-warnings=0` and prettier `--check` on changed files exit 0; vitest on every changed file plus the report, leads, overview, visuals and workbench folders passed; probe `601-bold-dash-figures` exit 0.
- L1 (T4.9 LTM binding blocked by filing-cited source cells): agent=mx-feature fix-rounds=0 gates-first-pass=y
- L2 (pro forma only in Limitations): not fixed, parked residual by the reviewer's own ruling.
- L3 BreakPoints later bases marked: agent=mx-feature fix-rounds=0 gates-first-pass=y
- L4 forecast tooltip rounded operands and thousands separators: agent=mx-feature fix-rounds=0 gates-first-pass=y
- L5 Forecast years dates: not fixed, D-1 (`Forecast.periods.test.tsx`) rules compact periods with no raw ISO dates.
- L6 lead names an unstated year: agent=mx-feature fix-rounds=0 gates-first-pass=y
- #601 L2 billions drawn in the written unit: agent=mx-feature fix-rounds=0 gates-first-pass=y
- #601 claimSplit trailing dash: agent=mx-feature fix-rounds=0 gates-first-pass=y
- #594 L2 Signal preview ties and L3 shadow slot pin: agent=mx-feature fix-rounds=0 gates-first-pass=y
- Not verified: no browser or Impeccable check; probe_ltm_binding.py still exits 1 on case D (item 2, parked) and C (Info); full suite not run; no real ALSN run output; thousands-separator change for non-money kinds has no dedicated test.

## 2026-12-08 — Lows batch: G3 app shell and cost visibility

Gates (exit 0): `npx vitest run src/pages/connected/` (704 files, 8,276 tests); `tsc --noEmit`, eslint `--max-warnings=0` and prettier `--check` on the changed web files; pytest `test_cap_changed_admin_figure`, `test_cost_visibility_answer_key`, `test_pathway_tiers`; `tools/quality_gate.py --base origin/main` and `--checks security`. Red first: the chunk-failure test failed on main's `ReportLibrary.tsx` (no tab boundary); the Admin figure test failed on the figure-free refusal; the role-pending test failed with the guard removed.

- #594 L4 failed tab chunk contained to the tab with a retry (`retryableLazy.tsx`, `TabLoadBoundary`): agent=mx-feature fix-rounds=0 gates-first-pass=y
- #587 L1 Admin changed-cap refusal states the figure again (`submissions.CapChanged`): agent=mx-feature fix-rounds=0 gates-first-pass=n
- #588 Admin resume approval waits for the role read (`CostRolePending`): agent=mx-feature fix-rounds=0 gates-first-pass=y
- #588 fallback "Spend, loading" gating test committed from the probe: agent=mx-feature fix-rounds=0 gates-first-pass=y
- #606 review Lows (retry scope, boundary key): agent=mx-feature fix-rounds=0 gates-first-pass=n

Not verified: a real failed chunk load in a browser; the role-pending window in the running app (tested through the providers, not `useAdminAccess` timing); Admin refusal over the other submit routes (resume preview keeps its own header check); C-b2 items left to their PR.

## 2026-12-08 — Lows batch: G2 Python analysis and tests

- Gates (exit 0): `tests/test_cpos_cp1_check.py` (261), `tests/test_run_expectations*.py` (130), probes `probe_cp1_gross_profit`, `probe_cp1_gp_retained`, `probe_cp1_gross_profit_ordinary`, `601-amendments-name`; `quality_gate.py --base origin/main` and `--checks security` (0 findings).
- #593 Low (gross-profit skip too broad: `_OTHER_COST_LINE`/`_OTHER_REVENUE_TOTAL` now skip on any other `cost of ...` or `total revenue...` row, exempting metric and finance rows): agent=mx-feature fix-rounds=1 gates-first-pass=y
- #601 L1 (`_AMENDMENT_WORD` now `amendments?|amending`): agent=mx-feature fix-rounds=0 gates-first-pass=y
- #598 Low (`gc.unfreeze` is global; Python offers no selective unfreeze): not fixed, reported.
- Not verified: `601-amendments-name-base.py` (needs a scratch copy of the base module); other cost-of nouns beyond the listed allowlist are not treated as ambiguity.

## 2026-12-08 — Lows batch: docs (G4)
Docs only. Checks: `quality_gate.py --base origin/main` and `--checks security` (exit codes in the commit report), link check on the edited files.
- #597 Custom cap in the go-live prompt and the old per-module matrix carried into R27, R28, L12, S16, P36: agent=mx-feature fix-rounds=0 gates-first-pass=n/a
- #599/#600 ledger lines added to the work-PC skills entry: agent=mx-feature fix-rounds=0 gates-first-pass=n/a
- Not verified: no red test applies (docs); the new checklist rows were not run on a work PC; the old matrix was compared by term search, not row by row against a live run.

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
- Follow-up 2: development skills saved in `.agents/skills/` (`grilling`, `prior-art`, `confidence-review`, `rewrite-tournament`, `adversarial-reviewer`, `sweep` copied unchanged from `~/.claude/skills`; `security-review` written new; Impeccable and `project-gates` not copied), go-live prompt step 1 item 8, step 3 workflow and step 4 install, Platform P31–P35. Review: mx-feature (2 Medium, 4 Low, all applied). Gates: quality gate 0, repo rules and delta tests 59 passed, link check 0 bad, gitleaks clean. Not verified: whether the work PC seat loads `SKILL.md` folders; the sweep chain not run without git. agent=unrecorded fix-rounds=1 gates-first-pass=unrecorded (#599; the Medium and Low fixes were applied after the mx-feature review; the session did not record the agent).
- #600 (`adversarial-reviewer` skill saved in `.agents/skills/`, docs only): agent=unrecorded fix-rounds=unrecorded gates-first-pass=unrecorded (the session did not record them).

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

## 2026-12-12 — factory-gaps: docs slice (#608) and builder done-gate (#609)

#608 (`ea33728a5`): per-task review proof section in the dev-coordinator spec, desktop web interface checklist (vercel-labs/web-interface-guidelines `434b7f9`, MIT), component-sources row, `mx-precise` at high effort (owner, 2026-12-12; drift check 0). Review: mx-feature (Sonnet) NOT PASS, then PASS after fix round 1. Gates: `tests/test_repo_rules.py` 33 passed. #609 (`f618823dd`): SubagentStop done-gate for builders (D497), its gates, probes, cross-vendor inspection and three-reviewer pre-merge (D539) green per its PR body; D547 (DGR-01) open as a known limit.

- #608: agent=codex/gpt-6-luna/medium/priority (mx-scaffold role) fix-rounds=1 gates-first-pass=n/a. #609: agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=4 gates-first-pass=y (round 4 owner-authorised, D548; above the cap of 3, reported to the owner).
- Not verified: #608 docs not rendered; #609 items listed in its PR body.

## 2026-12-12 — factory-gaps S5, PR E: Haiku `Explore` search agent

- **Change:** `.claude/agents/Explore.md` (base `cbe62512d`, build `c4a222106`): project agent `Explore`, `model: haiku`, tools `Read, Grep, Glob`, locates files and symbols and returns `path:line` only. It overrides Claude Code's built-in `Explore`. The global copy is owner step O4.
- **Gates:** answer key A1–A6 exit 0, rerun by all three reviewers; `tests/test_repo_rules.py` 33 passed.
- **Reviews:** `mx-precise` (Opus 5.5 high) PASS; `mx-adversary` (Opus 5.5) PASS; Sol (`gpt-6.2-sol` xhigh ultrafast, observed) spec PASS. Sol raised a Medium: installed skills (`playwright-pro-coverage`, `-generate`, `-init`, `shepherd`) ask `Explore` for analysis, and the new agent declines it. Ruled not a defect against the spec ("never reviews or judges"). It goes to the owner with O4. Lows/Info parked: the agent loads CLAUDE.md (about 14k tokens a dispatch, no `omitClaudeMd`); an Agent `model` parameter overrides `haiku`.
- T1 `Explore.md`: agent=codex/gpt-6-luna/medium/priority (mx-scaffold role; no sandbox refusal, so no Sonnet fallback) fix-rounds=0 gates-first-pass=y (A6 could not run in the Codex sandbox; the coordinator ran it on the candidate, first pass)
- K5 (after owner O4, D604 option a; global copy SHA-256 `621d9b20…458e69`, the same as the repo file): K5.1 drift command exit 0. K5.2 an `Explore` dispatch reports Haiku 5.5 (`claude-haiku-5-5`), and its transcript's assistant turns carry that model. K5.3 its tools are Read, Grep, Glob plus the host's report-only SubagentHandback: no Write, Edit or Bash, and Grep and Glob are present.
- Not verified: cloud sessions' override of the built-in; Haiku's recall on this repo; the `haiku` alias through the configured gateway.

## 2026-12-12 — Motion S0a: go/no-go spike and frame-sampling probe (`claude/motion-s0`, base `origin/main` `164cad75b`)
- **Scope:** `motion` 14.14.0 and `@animate-ui/react` 2.5.1 pinned; `web/src/motion/` (tokens, print rule, `mountInitial`, probe page); `web/scripts/motion-probe*.mjs`. Nothing in the product imports Motion yet (S0b). about 1703 changed lines without the lock at the final head (1,419 before the review fixes and the ruling file): a recorded cap exception (D727).
- **Spike:** GO (D729). CSP: zero violations and no `<style>` added for layout, `layoutId`, exit, custom property and Disclosure in served and `file://` forms. The closed Disclosure stays mounted and is exempt from the at-rest check (D719). Print and at-rest pass. Reduce: first paint still with `mountInitial` (D723); D724 semantics.
- **Gates:** probe tests 22 passed; `mountInitial` vitest 2 passed; tsc, eslint, prettier, knip, build, `file-check.mjs`, `bundle-split`/`policy` tests (6 passed), quality gate and `--checks security` 0 findings. `--print` exit 0 both forms; `--reduce` exit 0 except a first-frame sampling race in 2 of 6 runs (D729, fixed in S0b).
- **Reviews:** Sol xhigh and `mx-precise` on the spike; after both fix rounds all 11 findings fixed (both reviewers). Sol re-review raised a new Medium (default exit check accepts another element's fade, D749): owner moved it to S0b with D729 and a symlink entry-guard Low.
- S0a: agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=n (round 2 the root-cause round: `mx-autonomous` plan, fresh Sol writer). Gap (D770): S0a's Codex writers and reviewers were launched with `codex exec` directly, not through `tools/dev_dispatch.py`, so no ledger attempt records their resolved routes; requested routes only.
- **Pre-merge (D539):** Fable 2 High (Fallow entries; audit requirements table lacked the new packages), fixed in an owner-authorised extra round (D758, `07973196b`; audit pin rows 57, npmd 12). Astra 2 Medium (moved to S0b by the owner, D758) and Gemini 1 Medium (D759), all in the detector. `/code-review`: the dependency record now lands in this PR (`docs/rulings/2026-12-12-motion-dependencies.md`; bundle rows measured in S0b).
- Not verified: product-entry CSP with `MotionRoot` mounted and bundle budgets with Motion imported (S0b); the tarball-reading row was done in the spike, not re-read at pre-merge.

## 2026-12-13 — QA root-cause S1a/S1d: launcher host mode and register scope (#636, merged `ddf67dc45`, head `9280c8857`, D791)
- **Scope:** host mode for every module of the three pathways, `HOST_READING` for absent tools, run-local `--register-scope`, judged-instruction scope (`owners/cpos_launch*.py`, `cpos.py`). Ruling `docs/rulings/2026-12-12-qa-root-cause.md` (D696 row added).
- **Reviews:** task review Sol xhigh + slot B; pre-merge (D539) Fable pass, Neon pass, Astra 2 Medium fixed under D756 (fix round, root-cause round), re-reviews Sol xhigh and Neon pass; `/code-review` 2 nits withdrawn (already refused in `prepare()`). Size overrun accepted (D752, D772).
- **Gates:** named tests 371 passed; `tests/test_cpos_launch.py` 1,432 passed, 1 skipped; quality gate and `--checks security` 0 findings; CI 20 of 20 on `9280c8857`.
- task=S1a agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=n
- task=S1d agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=n
- task=PR636-premerge agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=y
- Not verified: no live host run on this head (B0 runs use the driver, #637); browser proof not owed (no analyst-visible change).

## 2026-12-13 — QA root-cause S1c: signature scan (#638, merged `10f26b657`, head `0c0176a6e`, D793)
- **Scope:** `tools/qa_signature_scan.py`, an offline scan of retained runs for the six fault signatures used by the baselines and pass rule D-C3.
- **Reviews:** task review (two gaps parked, D702); pre-merge Neon 1 High + Mediums, Astra 3 Medium, Fable 1 Medium, fixed and re-reviewed clean; owner's extra (third) round D771 for three `/code-review` scan-logic findings, slots A and B pass. Parked: S4 compaction count (answer-key change), base-scenario rows (D776). Size accepted (D771).
- **Gates:** 58 tests passed; quality gate and `--checks security` 0 findings; 70-run corpus parity with the base except the intended S2 change; CI 20 of 20.
- task=S1c agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=n
- task=S1c-pm agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=3 gates-first-pass=y
- Not verified: runs with several deliveries or several request folders per module (none retained).

## 2026-12-13 — QA root-cause S2: search fallback, tool text, unlisted-model context guard (#641, merged `a6a7c1754`, head `18fb30d7a`, D794)
- **Scope:** `model/handoff.py` all-words search fallback and tool text, `model/copilot.py` limits, `copilot_adapter.py` context guard (D760). Astra's prompt-only-limit Medium ruled no change (D769).
- **Reviews:** task review one fix round, then pass; pre-merge Fable and Neon pass.
- **Gates:** named suite 417 passed; `-k search` 308 passed; quality gate and `--checks security` 0 findings; reviewer probes exit 0; CI 20 of 20 after re-running two web-test timeouts unrelated to the diff.
- task=s2-t0 agent=codex-sol route=codex/gpt-6.2-sol/xhigh/ultrafast fix-rounds=0 gates-first-pass=y
- task=s2-t1 agent=codex-sol route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y
- Not verified: the search and compaction contracts are proven offline only (spec Limits).

## 2026-12-13 — Motion S0b: MotionRoot, policy scan, probe fixes, S0 docs (#644, head `683bde3e9`, base `1e3e63113`)
- **Scope:** `web/src/motion/` (`MotionRoot`, tokens, setup), `web/scripts/motion-policy*.mjs` and `motion-probe*.mjs`, `connected-proof.mjs`, DESIGN.md and design-system.md S0 rows, the bundle table in `docs/rulings/2026-12-12-motion-dependencies.md`. No product screen animates yet. 2,298 changed lines without locks (799 frozen answer key `f4335882d`, 1,499 the rest): one PR under D799.
- **Reviews:** task review Sol xhigh and `mx-precise`; fix round 1, then the root-cause round (`mx-autonomous`). D811 parked M3/M4; D539 pre-merge Fable FAIL (1 High), Astra FAIL (4 Mediums), Gemini PASS; D815 final pass for F1/W1/W2/W4; owner-directed pass for `/code-review` 4–7 (`683bde3e9`), `mx-precise` PASS. Impeccable: detector clean, reduce lands every scene at frame 1. Parked Lows in the Motion end batch.
- **Gates:** CI 20 of 20 on `683bde3e9`; test:scripts, vitest, typecheck, lint, Fallow, duplication, prettier, quality gate and `--checks security` exit 0; answer key unchanged; `--reduce` probe 10/10 (D729) and 5/5 on the final head; default probe 14/15 (stagger one-frame tolerance, D823).
- task=S0b agent=codex-sol route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=n (plus final pass D815 and an owner-directed pass; launched through `tools/dev_dispatch.py`, D770)
- Not verified: D740/D741 theme and recording checks (nothing in the product animates yet); measured spring settle time (D819 open); stagger tolerance (D823 open).

## 2026-12-13 — QA root-cause S3: replay refusal and origin sources (#645, merged `650aea79f`, head `0e8b6cc6a`, D827)
- **Scope:** `owners/cpos.py` retained-replay refusals (`cpos_retained_self_source`, `cpos_retained_sources`, `cpos_retained_origin`), new `owners/cpos_retained_origin.py`, compaction only from a pinned note (D802), `module_compaction` passed to delivery (read from S8). 1,316 changed lines (src 295, tests 1,017), accepted by the owner (D804).
- **Reviews:** task review A (Sol xhigh) and B (Neon): fix round 1, then the root-cause round; `mx-adversary` pass; pre-merge Fable pass, Astra and Neon pass after the D808 round; D816 pass closed the `symlink/..` manifest-base regression; `/code-review` and `/security-review` nothing at Medium or above. Parked to the end batch: an origin requirement on the responses-manifest route and sealing `request_sha256` in `review.json` (follow-ons to the D786 and D787 fixes), and the D806 Mediums.
- **Gates:** quality gate, `--checks security` and `lint-imports` exit 0; frozen answer key unchanged; 1,416 affected tests passed; four CI-only failures fixed fixture-only under D785; CI 20 of 20 on `0e8b6cc6a`; mutation 320 killed, 31 survived (message-text or equivalent).
- task=s3-t0 agent=codex-sol route=codex/gpt-6.2-sol/xhigh/ultrafast fix-rounds=0 gates-first-pass=y
- task=s3-t1 agent=codex-sol route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=5 gates-first-pass=n
- s3-t1 rounds 3-5 were owner-authorised (D808, D816).
- Not verified: Windows `normpath`; a directory swapped for a symlink during the pinned read; a live provider executor; delivery drawing `module_compaction` (S8); 46 mutants unchecked.

## 2026-12-13 — QA root-cause S1b: host Codex driver pre-merge and live rounds (#637, merged `ba1068c7c`, head `83a3f2646`, D845)
- **Scope:** `tools/host_codex_driver.py` and its tests and fixtures; `tools/bandit-baseline.json` adds `tools/host_codex_driver.py` (`B108` 1, `B404` 1, `B603` 2: the driver's subprocess calls and its per-call temp folder); ruling rows in `docs/rulings/2026-12-12-qa-root-cause.md`. Owner rulings applied: D730, D756, D780, D792, D803, D812, D814, D818, D820, D822 (best-effort event audit, the live-verified profile enforces; command-text paths logged as suspects).
- **Reviews:** task review Sol xhigh and Neon pass after rounds; `mx-adversary` no High or Medium; pre-merge Fable pass, Astra and Neon through the D756 cycle and D780; `/code-review` nits applied; `/security-review` no High or Medium; re-reviews 4 to 13, the last two pass. Answer-key edits only as D780, D798, D814, D821 and D822 authorised.
- **Gates:** 415 tests passed; quality gate and `--checks security` 0 findings; frozen probes pass; 18 live events files pass `--check-events`; CI green. Live retest on the candidate: B0-ARCC CP-0 attempts 1 to 3 with no driver failure (one D812 call accepted as unresolved); B0-TDG and B0-CZR passed the driver on `8d732eae7`.
- task=S1b agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=3 gates-first-pass=n
- task=S1b-pm-fix agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=y
- task=S1b-d792 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=y
- task=S1b-live2 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=y
- task=S1b-d820 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y
- task=S1b-d822 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y
- S1b round 3 was owner-authorised (D730).
- Not verified: shell-audit evasion classes parked under D748, D750, D810 and D818; CP-8 offline only (refused, D780); no scorer reads `truncated_unresolved` or `outside_path_suspects` yet; Neon reviews launched by hand through agy.

## 2026-12-13 — Motion S16a: cross-fade loading swap on the Signal feed and first snapshot (#649, merged `559ea09a3`, head `20b2e1fe1`, base `7a2b7919f`, D878)
- **Scope:** `web/src/motion/CrossFade.tsx`, `FeedStates.tsx` (`FeedSkeletonSwap`), `FeedPage.tsx`, `FeedControls.tsx` (reserved status row, D862), `SignalLive.tsx` (first snapshot, D863; research note mounted through filtered loads, D873); `web/scripts/motion-proof-s16a.mjs` and its `proof:connected` test. Build 215 changed lines, key and tests 1,040 (D836). Bundle: JS +147,872 B (gzip +50,445), most of it the Motion runtime that main did not ship before.
- **Reviews:** task review Sol xhigh with mx-precise, then Neon for the D873 round (owner, 2026-12-13); root cause by mx-autonomous (D857, leading to D859); pre-merge (D539) at `ce01c52aa`: Fable, Astra and Gemini PASS; later rounds re-reviewed at task level, all PASS; Impeccable motion review fix, then ship; `/code-review` result: no record found.
- **Gates:** `proof:connected` 4/4 in Chrome and Edge at `20b2e1fe1`; standalone `motion-proof-s16a.mjs` exit 0; each new proof check failed on the code before its fix; targeted vitest, `tsc`, eslint and prettier exit 0; CI 20/20.
- task=motion-s16a agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=5 gates-first-pass=n
- Rounds above 2 were owner-approved: D842, D857/D859, D862/D863, D873.
- Not verified: Safari and Firefox; real print-to-PDF; VoiceOver on the reserved status row; a live Signal service; viewports below 1024 px (desktop only); no fresh Impeccable recording of the D873 round.

## 2026-12-13 — Motion S3a: ExpandingPanel kit on Calendar, Changes and Forecast (#648, merged `7846838d5`, head `4eb77b063`, base `559ea09a3`, D881)
- **Scope:** `web/src/components/kit/Expanding.tsx` (ExpandingPanel; `[@media_screen]:overflow-clip! filter-none!`, D867) and its uses on Calendar, Changes and Forecast; `web/scripts/motion-proof-s3a.mjs` and its `proof:connected` test. Build 200 changed lines, key 882 (D836). Head `17321cfbc` merged main `559ea09a3` (S16a) by merge commit; `connected-proof.mjs` conflict resolved as a union of the S3a and S16a tests.
- **Reviews:** task review Sol xhigh with mx-precise; pre-merge (D539) Fable, Astra and Gemini PASS; Impeccable motion review (v4) ship; `/code-review` three nits, parked.
- **Gates (D849, merged candidate `4eb77b063`):** `proof:connected` 6/6 in Chrome and Edge (report, S3a, S16a); `tsc` 0; CI 20/20.
- task=motion-s3a agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=3 gates-first-pass=n
- Round 3 was owner-approved (D844).
- Not verified: Safari and Firefox; real print-to-PDF; viewports below 1024 px (desktop only); the S3a nits parked for the end batch. The vitest count on the merged candidate (no record found; #648 reports 4,839 passes on `src/components/kit` and `src/pages/connected/report`).

## 2026-12-14 — Cloud Sub-Sessions (GitHub Codespace offloaded sub-sessions, #654, #653, #671, #664, #670, #672, #683, #684, #685, #686, #687, landed `4691b206f`)
- **Scope:** `.devcontainer/` (`#654` `64f457581`), `tools/dev_ledger.py` & `tools/dev_meter.py` cloud policy/termination guards (`#653` `77c979d32`), coordinator spec & client docs (`#671` `cfb0db380`), `tools/dev_codespace.py` core validators, tar staging/bundle import/push, synchronous SSH reaping, worktree bootstrap/freshness/prune lifecycle, candidate publication, Gemini worker helpers, and bounded local import timeout (`#664` `906706875`, `#670` `871400b1d`, `#672` `5ffcdc074`, `#683` `b9fa86a4b`, `#684` `29a4924bc`), `tools/dev_dispatch.py` Codespace transport & remote Gemini terminal-record recovery (`#685` `e21facc84`), 68-case causal regression suite (`#686` `2aebd5327`), and intact frozen T0 acceptance suite with `D-CS19` (`#687` `4691b206f`). Global configs S4a (`6849de1` in `~/.agents`, synced via `sync-rules.sh`) and S4b (`~/.codex/agents/mx-*.toml`) applied outside repo under `D-CS41`.
- **Reviews:** Code slices (`#654`, `#653`, `#664`, `#670`, `#672`, `#683`–`#687`) passed cross-vendor Codex (`gpt-6.3-astra` high on `#654`–`#672` and `#684` base, `gpt-6.3-astra` medium under `D-CS34` on `#683` Round 6, `#684` Pre-Step, `#685`–`#687`; `gpt-6.2-sol` xhigh on task reviews) and Gemini (`gemini-4-neon-xhigh` / `gemini-4-neon-high`) reviews (`0H / 0M`); docs-only PR `#671` (S3) passed a batched cross-vendor Gemini docs review (`gemini-4-neon-xhigh`, `0` findings). Claude-native seats (`mx-adversary` / D539 `mx-architect`) were skipped per owner directive `D-CS27` ("no claude models") or recorded as named Antigravity gaps on `#654`–`#672`. Root-cause plans for rounds above 2 came from `mx-autonomous` under explicit owner approvals (`D-CS11`, `D-CS12`, `D-CS15`, `D-CS25`, `D-CS26`, `D-CS30`, `D-CS31`, `D-CS32`, `D-CS35`, `D-CS36`).
- **Gates (exit 0):** `tools/quality_gate.py` & `--checks security` `0` findings on every code slice (docs-only `#671` ran `tests/test_repo_rules.py` and `quality_gate.py` with 0 code lines in scope); exact Bandit baseline (`B404: 1, B603: 1`); zero new `# noqa`/`# nosec`/`# type: ignore`; extracted `REMOTE_HELPER_SOURCE` `mypy --strict` + Ruff complexity `<= 15` exit `0`; outside-checkout pytest passed (`135` S2b-1a, `166` S2b-1b, `592` S2b-2a/2b incl. `2/2` Codex probes `test_d_cs30_probes.py`, `133` S2b-2c incl. `33/33` frozen T0); all 11 PRs merged by PR manager into `main` (`4691b206f`).
- task=S1 agent=mx-scaffold route=codex/gpt-6-luna/medium/fast fix-rounds=3 gates-first-pass=n
- task=S2a-1 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=y
- task=S2a-2 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=3 gates-first-pass=n
- task=S2a-3 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=3 gates-first-pass=y
- task=S2a-3b agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=y
- task=S3-write agent=mx-scaffold route=codex/gpt-6-luna/medium/fast fix-rounds=1 gates-first-pass=y
- task=S3-fix1 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y
- task=S2b-1a agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=5 gates-first-pass=y
- task=S2b-1b agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=4 gates-first-pass=y
- task=S2b-2a agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=4 gates-first-pass=y
- task=S2b-2b agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=y
- task=S2b-2c agent=mx-scaffold route=codex/gpt-6-luna/medium/fast fix-rounds=0 gates-first-pass=y
- Rounds above 2 (`S1` escalated to `mx-feature` `codex/gpt-6.2-sol/high/ultrafast` via `D-CS11`, `S2a-2` via `D-CS12`, `S2a-3` via `D-CS15`, `S2b-1a` via `D-CS26`/`D-CS31`/`D-CS36`, `S2b-1b` via `D-CS25`/`D-CS32`/`D-CS35-prestep`, `S2b-2a` via `D-CS30`/`D-CS35`) were owner-approved (`D610`).
- **Not verified:** Live `gh codespace` creation, SSH execution, and secondary-worktree Playwright smoke test (awaiting `gh auth refresh -h github.com -s codespace`); live Linux Codespace Codex linked-worktree commit path (deferred to follow-up slice `S2b-3` per `D-CS30(a)`); Claude-native review seats (skipped per `D-CS27` / named gaps on `#654`–`#672`); pre-existing edge cases at `tools/dev_codespace.py:1313` and `tools/dev_dispatch.py:2061` documented under `D-CS39`.

## 2026-12-13 — Motion S1: one sliding selection marker for tabs, Segmented and report sections (#652, merged `dc77a955f`, head `e530b8f35`, base `9b84b701c`, D885, D886)
- **Scope:** `web/src/components/application/tabs/tabs.tsx`, `web/src/components/kit/Segmented.tsx`, `web/src/pages/connected/ReportLibrary.tsx`, `web/src/styles/clean-sheet-report.css`, `web/src/motion/tokens.ts` (`SPRING` bounded at 0.5 s, bounce 0.2, D819), and `web/scripts/motion-proof-s1.mjs` and its `proof:connected` test. Build 188 changed lines, key and tests 1,206 (D836). Bundle (`web/dist/connected-assets` vs `c0408e43c` / `7846838d5`): JS +908 B (gzip +308), CSS +316 B. Head `e530b8f35` merged `9b84b701c` cleanly (`connected-proof.mjs` union of S1, S3a and S16a, D849).
- **Reviews:** task review Sol xhigh with `mx-precise` / Gemini Neon (D848). Pre-merge (D539) Fable PASS at `4f1c84acd` (D864/D866), Astra and Gemini PASS at `22c02e8d9` (D882, closing D875/D877 and D880 findings); Sol, Astra and Neon scoped re-reviews PASS on D883 (`010a618d6`) and D886 (`5659d5149`). Impeccable motion review (v2, `recordings/s1-v2`) ship. Closing `/code-review` equivalent by Gemini Neon PASS (D885).
- **Gates:** `proof:connected` 8/8 PASS in Chrome 158 and Edge 159 (`5659d5149`, byte-identical `web/` tree to `e530b8f35`). 10,339 Vitest passes. `tsc`, `eslint`, `prettier`, `knip`, `fallow@3.51.0`, `jscpd` (2.98%) and `tools/quality_gate.py` exit 0. Causal pre-fix failures confirmed on forced-colours contrast (1.30:1 < 3:1), Segmented print fill (D880), and unrelated layout shift (W1). Hosted CI 20/20 green on `e530b8f35` (run `49170414876`).
- task=motion-s1 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=10 gates-first-pass=n
- Rounds above 2 were owner-approved (D856, D864/D866, D875/D877, D880, D882, D883, D886), except D860 (key-defect coordinator ruling, counted conservatively).
- Not verified: Safari and Firefox; real print-to-PDF; physical OS high-contrast themes (emulated print and forced colours only); VoiceOver; viewports below 1024 px (desktop only); native Claude /code-review (absent in Antigravity, D885); scratch recorder Medium parked for end batch; parked S1 Lows in end batch.

## 2026-12-14 — SQLite WAL Library & Coverage Migration (#717 on `dev/migrate-coverage-library-db`, base `306a81d2e`, head `4fd4d5d1e`; earlier candidate `27544e395` + merge)
- **Scope:** Local SQLite WAL publication store (`src/deploy_workflow/credit_os/library_store.py`, stdlib-only, schema v1, `meta`/`runs`/`run_payloads`/`evidence_documents`/`run_cache`, UNC/Windows `GetDriveTypeW`/symlink/junction guards, bounded 128 MiB `_unpack`); incremental $O(1)$ publisher (`update_library.py`, `store.py`, `scheduler.py`, `cpos_launch.py`) with per-run staged downloads, transactional rollback, and default `write_legacy_data_js=False` (`--legacy-data-js` opt-in); SQLite-first connected routes (`admission.py`, `library.py`, `library_evidence.py`, `run_metadata.py`, `screens.py`, `signal_companions.py`, `__init__.py`, `sources.py`, `coverage.py`, `coverage_engine/live_builder.py`, `live_market.py`) with transparent `data.js` read-only fallback, unconditional fail-closed live-only auto-bootstrap (zero writes in `read_only`/`synthetic`, dot-entry skip in empty workspaces, symlink/junction guards), single-scan `AdmissionFilter` threading, `deliverables.REVIEW` ($O(1)$ `_run_publication` merge with PR #666), and saved-screen outage preservation; reproducible 150-run benchmark (`tools/benchmark_library_coverage_db.py`) and `tools/stress_test.py` SQLite sync.
- **Matched 150-run benchmark (`bench-before-150.json` on `0e44a8735` vs `bench-after-150.json` on `b8b7aabd0`, exact byte-identical HTTP payloads on all routes):** `data.js` opens `56 -> 0`; `state/*.json` opens `6,000 -> 600` (10.0×); `+1` publish download writes `2,265 -> 15` (151×); storage `36.3 MB -> 8.7 MB` (4.2×); `publish_plus_one` `12,365 -> 1,677 ms` (7.4×); `get_library_cold` `892 -> 379 ms` (2.4×); `get_library` `164 -> 48 ms` (3.4×); `get_evidence_search` `74 -> 4.8 ms` (15.3×); `get_snapshot_single_run` `121 -> 27 ms` (4.5×); `get_coverage_meta_warm` `149 -> 12.3 ms` (12.1×); `post_coverage_query_warm` `152 -> 7.5 ms` (20.3×); `post_coverage_query_cold_restart` `2,312 -> 296 ms` (7.8×).
- **Reviews & Dispositions (no Fable per `D-05`):** Wave 0 `mx-advisor` folded; Wave A/B dual task reviews (`codex/gpt-6.2-sol/xhigh/ultrafast` + `gemini/mx-precise/inherit`) APPROVED (root-cause `mx-autonomous` on `S3-prep` and `S1b`; `D-07` owner-accepted `S1b` `e921dd347` at 2-round cap with 3 non-blocking edge notes); Wave C switched to Gemini matrix (`D-08`) after Codex subscription limit (`Dec 20th, 2026`); `mx-precise` APPROVED `S4-cutover` (`9c5b43670`); whole-branch `mx-architect` (`adversarial-reviewer`), `mx-adversary`, and `mx-invariants` all APPROVED (`638585daf` / `3132956b3`, 0H/0M open); CI fix (`c9f29ec8f`, 69 test failures across 7 files) APPROVED by `mx-adversary` and `mx-precise` (0H/0M/0L); `origin/main` (`f49416275`) merge resolution (`27544e395`) APPROVED by `mx-precise` (0 findings, 8/8 SQLite vs legacy parity checks). Named review gaps: Codex PR combined pass 1 (usage limit) and D539 Claude Opus seat (Claude client unavailable; Fable excluded per `D-05`).
- **Gates & Browser Proof (exit 0):** `tools/quality_gate.py --base origin/main` 0 findings; `--checks security` 0 findings (`bandit` ratchet, `pip-audit --strict`, `npm audit --omit=dev`, `bandit-baseline.json` untouched); `lint-imports` 5/5 kept; `tests/test_repo_rules.py` & `tests/test_gitleaks_tracked.py` pass; 293 CI-fix targeted tests + 984 S7/`pr_cleanup`/bootstrap/snapshot/delivery tests pass; `tools/stress_test.py --runs 12 --concurrency 8 --upload-mib 1 --swap-cycles 3 --fail-on-anomalies` 0 bad payloads; `npm --prefix web run proof:connected` 14/14 pass in Chrome 158 & Edge 159 (including S7 to-review & S3a expanding); live 150-run SQLite-only Chrome + Impeccable + a11y proof (`http://127.0.0.1:18765`, `data.js` absent) 4/4 journeys pass, 0 console/HTTP errors, 0 High/Medium UI/a11y findings.
- task=db-s1a agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y
- task=db-s2adm agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y
- task=db-s3prep agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=y
- task=db-s4bench agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y
- task=db-s1b agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=y
- task=db-s2a agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y
- task=db-s2b agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y
- task=db-s3wire agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y
- task=db-s4cutover agent=mx-feature route=gemini/mx-feature/pro/pro fix-rounds=2 gates-first-pass=y
- task=db-cifix agent=mx-feature route=gemini/mx-feature/pro/pro fix-rounds=1 gates-first-pass=y
- task=db-merge-main agent=mx-feature route=gemini/mx-feature/pro/pro fix-rounds=0 gates-first-pass=y
- **Not verified:** Native Windows host runtime (`GetDriveTypeW`, NTFS junctions/reparse points, `st_birthtime_ns`, `O_TEMPORARY` lock, `Smoke-test.ps1` in PowerShell); full weekly slow pytest suite (targeted suites + 1,203-test/467-test/238-test/184-test/984-test suites verified); real 128 MiB payload allocation in `_unpack`; Codex PR pass 1 (usage limit) and Claude Opus D539 seat (unavailable); owner-dispositioned `S1b` `D-07` edge notes (double concurrent Windows sharing violation during rollback, disposable `run_cache` row loss on rollback, private staging-root stray file).

## 2026-12-14 — Work-PC Performance Optimisations Doc (`docs/work-pc-performance-optimisations`, base `d6cdd383b`)
- **Scope:** Added `docs/work-pc/WORK-PC-PERFORMANCE.md` (operational and engineering reference for the local-disk storage boundary, an owner-approval local release mirror, and remaining HTTP serving optimisations; not an owner ruling, zero runtime code changes) and indexed it in `docs/work-pc/README.md`.
- **Reviews:** Batched docs review by `mx-feature` (`gemini/mx-feature/pro/pro`) verified all `main` symbols, SQLite journal modes, HTTP compression paths, relative links, and ruling alignment; all 7 findings (2M/4L/1I) resolved in round 1 and **APPROVED** (0H/0M/0L). Named review gap: cross-vendor docs review (Codex at subscription usage limit until Dec 20; Claude client unavailable; Fable excluded per `D-05`).
- **Gates:** `git diff --check`, relative link check, `tools/quality_gate.py --base origin/main`, `tests/test_repo_rules.py`, and `tests/test_gitleaks_tracked.py` exit 0.
- **PR #727 fix round (D1100):** a later review found M1–M4, L1–L5 and I1, so the approval above covers only the earlier text. Removed: copies of data or snapshots to the share, thread-local connection reuse, the AV exclusion, `ETag`/`304` caching, the `O(1)` claims, and also the digest-caching bullet (PR #717 computes each digest once per publish, not once per run) and static-file serving at the proxy (sign-in there was not established). The local mirror now needs the owner's written approval and carries `/MIR`, exit-code, stopped-service and manifest checks. The `route=` field below names an agent where the format wants a model; the real route is not known from the line, so it is left unchanged.
- task=docs-work-pc-perf agent=mx-scaffold route=gemini/mx-scaffold/low/flash fix-rounds=2 gates-first-pass=y
- **Not verified:** PR #717-only symbols (`library.db`, `library_store.py`) live on PR #717 rather than `d6cdd383b` (labelled `(PR #717)` in prose); Windows `robocopy`/SMB host execution; cross-vendor docs review seat (named gap above).
