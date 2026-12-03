# P04-owners-cp2gh-cp8 — section report

- Section: `P04-owners-cp2gh-cp8`
- Base: `930f567249b07567f03f48ef0c69762736ffe98c`
- Branch: `claude/swarm-p04` (cloud accepted the brief's name)
- Recorded start (UTC): 2026-12-02T20:13:08Z
- Owned: `src/deploy_workflow/owners/cp2g.py`, `cp2h.py`, `cp8.py`
- Own tests: `tests/test_cpos_forecast_debt_repayment_limit.py`
- Importer tests: `tests/test_cpos_facilities.py`, `tests/test_cpos_periods.py`, `tests/test_negative_cash_not_calculable.py`, `tests/test_owner_display_precision.py`

## Environment notes

- The container's uv was 0.11.32; the repo pins uv 0.12.5. Installed uv 0.12.5 with pip into the container (tool only; no project dependency, pin or lock change). `uv sync --locked --group dev --extra work-pc` then succeeded; `npm --prefix web ci` succeeded.

## Baseline (untouched base, tree 930f567)

| Command | Exit | Result |
|---|---|---|
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_cpos_forecast_debt_repayment_limit.py tests/test_cpos_facilities.py tests/test_cpos_periods.py tests/test_negative_cash_not_calculable.py tests/test_owner_display_precision.py` | 0 | 297 passed in 10.34 s |
| `uv run python tools/quality_gate.py --checks code --base 930f567249b07567f03f48ef0c69762736ffe98c` | 0 | 0 findings, 0 changed files |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |

Baseline reds: none.

## Kinds

The three kinds ran in order, each on the tree the one before it left: quality ended Blocked (round cap), refactoring ended Blocked (round cap), and optimization ended Clean.

### Quality — Blocked (round cap)

Kind start `faca283e7` (answer key frozen there); kind end `f666d6d44`. Rounds: 4 of 4 (Q-R1 to Q-R4, `rounds.md`). Round 4 still returned 4 new valid findings, so the find loop stopped at the round cap; the validated High and Medium rows were fixed and regressed, and the kind is Blocked (round cap). Three Medium test-gap rows, Q22–Q24, were first held back by the 800-line cap. They were fixed on 2026-12-03 after the owner raised the per-kind cap to 1,200 (see Decision D-SIZE below).

Counts (validator rulings, not "found"):
- valid: 23 (7 + 9 + 3 + 4 new per round); valid High/Medium: 12 (High: Q17, Q19, Q20, Q21, Q25, Q33; Medium: Q02, Q18, Q22, Q23, Q24, Q28).
- new: 23. fixed: 12 (Q02, Q17, Q18, Q19, Q20, Q21, Q22, Q23, Q24, Q25, Q28, Q33). Every valid High and Medium row is fixed.
- Blocked (PR size): 0. The three rows earlier held back for size (Q22, Q23, Q24) are fixed in 4b66fb370, cd99e0bd6 and 83b98b19b. Each test file is identical to its reviewed `deferred/*.py.txt`, and each kills its probe's mutant (rerun by the controller). mx-precise gave PASS; its Low on Q23 (a missing opening debt is not pinned) stays open.
- open Low/Info (not fixed: the round cap fixes only High and Medium): 11 (Q01, Q06, Q07, Q08, Q11, Q14, Q16, Q26, Q30, Q31, Q32).
- decisions: 4 (Q03, Q15, Q27, Q29). Cross-section: 2 (Q04, Q05). Invalid: Q09, Q10, Q12, Q13 plus R01, R03, R04, R06, R15, U02, U03 and the multiple-rounding part of T04.

Fixes: two change product behaviour, the rest add tests that kill surviving mutants.
- Q25 (cp2g): T2H.5 accessible liquidity, T2H.6 net leverage and liquidity headroom are published as missing, "Not calculable: cash is negative before funding", in a forecast year whose closing cash is negative. This follows `docs/rulings/2026-11-13-negative-cash-not-calculable.md` items 1, 3 and 4. Break tests (item 3) keep their computed values.
- Q28 (cp2h): a trigger threshold has at most 6 integer digits. An oversized threshold is now a SourceIssue, not an uncaught decimal error.
- Q02 (cp8): the prohibited-conclusion guard also checks a copy of the text with whitespace collapsed and invisible characters removed. Wording and issue count are unchanged.

Gates on kind end, with exit codes:
- section tests plus the sweep and CP-module batches: 664 passed, exit 0;
- `quality_gate.py --checks code --base 930f567`: 0 findings in 12 files and 954 lines, exit 0;
- `--checks imports --base 930f567`: 0 findings, exit 0;
- size check: 795 of 800, exit 0 (at kind end, under the old cap).

After the cap release (2026-12-03, tip 83b98b19b), exit codes:
- section tests: 428 passed, exit 0;
- second CP batch: 286 passed, exit 0;
- `quality_gate.py --checks code --base 930f567`: 0 findings in 20 files and 1,513 lines, exit 0;
- imports: 0 findings;
- security: 0 findings;
- `test_repo_rules.py`: 33 passed;
- the protected-file diff is empty.

Decision D-SIZE (reversible, recorded here because the register is at its 40-row cap): which lines count toward the 1,200 cap?
- The quality kind's own lines are 795 + 108 = 903, which is within 1,200. This is the measure used.
- The brief's literal `faca283e7...HEAD` now also counts the refactoring and optimization commits stacked on top: 1,279 changed lines, over 1,200.
- If the coordinator means the literal reading, Q22–Q24 are ready to revert (three single-file commits).

Every Q-row probe was rerun:
- Q25 probes: exit 0.
- Q02 probe: exit 0.
- Q28 probe: exit 1, but only at the pinned SourceIssue path, which the validator ruled invalid.
- Mutation probes: rerun by each reviewer, all killed.

Reviews:
- Q25: mx-precise PASS. mx-adversary raised no High/Medium; Lows L1-L3 are left open (tests do not pin that other cells are unchanged, the downside rows, or the missing-cash cells).
- Q28: mx-precise PASS and mx-adversary PASS. Low left open: the test does not pin the 6/7-digit boundary. Info left open: metric-side quantize and the 28-digit `+0`.
- Q02: mx-precise PASS. mx-adversary reopened it on a Medium (non-Cf invisible characters), and the round-1 fix is in `1adda0dd9`. Scoped re-review: mx-precise PASS (85 invisible-character cases refused with one issue each; no new false positive; Lows open: "Cf" wording in docstring/comments and `_without_cf` name are stale, no Cc case in the test).
- Q20: mx-precise reopened it on a surviving migration-view mutant, and the round-1 fix is in `80739236b`. Scoped re-review: mx-precise PASS (11/11 mutants killed, including the surviving migration-view mutant).
- Q33: reopened, round-1 fix, re-review PASS (8/8 mutants killed).
- Q17: PASS (10/10 killed).
- Q18, Q19, Q21: PASS.

Decisions for the owner. Each is recorded, and the reversible default applied is "unchanged":
- Q03: are buyer, seller, sell-off and buyback prohibited conclusions in CP-8?
- Q15: should a displayed 2-dp tie for the tightest trigger year be broken by the exact value?
- Q27: is "(2.10x)" an accounting negative?
- Q29: should a tab-separated or single-space-separated last register row end the block or count as a breach?
- Q25 confirmation: CP-2H net-leverage triggers now read not calculable for negative-cash years (ruling item 4), while CP-2G break tests keep the computed value (item 3).

Cross-section:
- Q04 and Q05: whitespace and format-character bypass of the shared prohibited-phrase guard in `src/deploy_vii/business_context.py` and `prose.py`, which is outside P04. When that shared normaliser lands, cp8's local `_without_cf` should fold into it.

Evidence gaps:
- No browser or Impeccable check: P04 owns no rendered surface. The fix changes which T2H.5/T2H.6 cells are missing, and the issuer library draws them, but no browser run was made.
- No fidelity check was recorded in VERIFICATION.md (the coordinator writes it).

Ledger lines:
- Q25 agent=mx-feature fix-rounds=0 gates-first-pass=y
- Q17 agent=mx-feature fix-rounds=0 gates-first-pass=n
- Q18 agent=mx-feature fix-rounds=0 gates-first-pass=n
- Q19 agent=mx-feature fix-rounds=0 gates-first-pass=n
- Q21 agent=mx-feature fix-rounds=0 gates-first-pass=n
- Q33 agent=mx-feature fix-rounds=1 gates-first-pass=n
- Q20 agent=mx-feature fix-rounds=1 gates-first-pass=y
- Q02 agent=mx-feature fix-rounds=1 gates-first-pass=n
- Q28 agent=mx-feature fix-rounds=0 gates-first-pass=y
- Q22 agent=mx-scaffold fix-rounds=0 gates-first-pass=y
- Q23 agent=mx-scaffold fix-rounds=0 gates-first-pass=y
- Q24 agent=mx-scaffold fix-rounds=0 gates-first-pass=y

Plain summary: the quality pass fixed 9 of the 12 validated High and Medium problems. The main product fix is that CP-2G no longer publishes net leverage and accessible liquidity for a year whose cash is negative. The CP-8 language guard can no longer be bypassed with spacing or invisible characters, and CP-2H refuses an oversized threshold cleanly. The other six fixes add tests for calculations that previously had none. Three more test gaps have their tests written but held back by the size cap. Eleven low-severity items and four owner decisions remain.


### Refactoring: Blocked (round cap)

The kind started at `f666d6d44` and ended with code `ff84b3a06` (records follow to `5302c7b26`). It ran 4 of 4 rounds, all logged in `rounds.md`:
- R-R1: Ledger reconciliation, Defects, Duplicated truth, Complexity.
- R-R2: Dead and unreachable code, Boundaries.
- R-RC (confirm): Defects, Duplicated truth, Complexity.
- R-R4 (final confirm): Dead and unreachable code, Boundaries.

All six lenses ran, and no lens repeated in consecutive rounds. R-R2 returned no new valid row, but each confirm round did (R-RC: F37; R-R4: F38). The kind therefore stops at the round cap. Refactoring raised no High or Medium row.

Before and after measurements (OWNED files):

| Tool | Before (f666d6d44) | After (ff84b3a06) |
|---|---|---|
| `node web/node_modules/jscpd/run-jscpd.js --threshold 3 --format python <owned>` | 11 clones, 114 lines (1.30%) | 10 clones, 106 lines (1.21%) |
| `uv run ruff check --config tools/ruff-gate.toml <owned>` | 46 (32 E501, 13 PLR0913, 1 PLR0911) | 44 (32 E501, 12 PLR0913, 0 PLR0911) |
| `uv run python tools/quality_gate.py --checks imports --base 930f567` | 0 | 0 |

Of the ruff-gate drop, only PLR0911 is fixed (F35). The PLR0913 on `_gap_row` already existed; it was suppressed with a documented `# noqa` when F34 touched the line. The signature is unchanged.

Counts (validator rulings):
- Valid: 4 rows (F34, F35, F37, F38), plus RR1, which was folded into Q02 as residue of its fix.
- New: 4 (R-R1 2, R-R2 0, R-RC 1, R-R4 1).
- Fixed: 3 (F34, F35, F37), plus the Q02 residue.
- Open: F38 (Low; found in round 4 of 4, and the cap fixes High and Medium only).
- Decision: F36.
- Cross-section: 4 (RX1, RX2, RB1, RB2).
- Invalid: 2 (RR4, R4b).

Fixes. All are behaviour-preserving, and each was pinned by a test that passed before the change and was then shown to kill named mutants:
- **Q02 residue** (`276217e3f`): the cp8 docstring and comments now say "invisible character", not "Cf"; one Cc test case added.
- **F34** (`cf92cb271`): one `_GAP_FIELDS` tuple feeds the extra_gaps validator, the T7.8 extra rows and `_gap_row`. Validation and rendering can no longer cover different fields.
- **F35** (`3773ac744`, `ff84b3a06`): `_observation` delegates its ordered refusals to `_observation_refusal`, with the same order and text.
- **F37** (`e86c3154c`): `THESIS_OPTIONAL` is derived from the Thesis model, so the absence-needs-search rule cannot silently fail open when a field is added.

Reviews:
- F34, F35 and the residue: mx-precise PASS. Its differential test found 0 mismatches over 1,600 inputs (1,000 `_observation`, 300 validator, 300 T7.8).
- mx-adversary (the CP-8 checker is a trust boundary) raised no High or Medium. Its differential runs found 0 differences: about 64,000 `validate_ledger`, 6,000 T7.8 seam and 600 end-to-end `decision_ledger`.
  - Lows left open: the observation tests do not pin the as_of-before-value order or the `_norm` quote.
  - Info left open: nothing pins `_GAP_FIELDS` against `ExtraGap.model_fields`.
- F37 and the F35 extra case: mx-precise PASS.
  - Low: the `is ThesisField` filter would drop a future field typed `ThesisField | None`. The old literal had the same gap for new fields.
  - Low: the rc-dup probe now passes trivially. The behavioural test is the real check.

Gates on the kind end, with exit codes:
- section, sweep and CP-module tests: 682 passed, exit 0;
- `quality_gate.py --checks code --base 930f567`: 0 findings across 15 files and 1,292 lines, exit 0;
- `--checks imports`: exit 0;
- kind size: 274 of 800, exit 0.

Probes:
- exit 0: r1-defects-without-cf-docstring, r1-dup-cp8-gap-fields, r1-complexity-cp8-observation-returns, rc-dup-thesis-optional (trivially, as noted above);
- exit 1, open, decision or cross-section: r1-dup-run-text-issues, r1-defects-negative-cash-duplicate, r2-bound-*, r2-dead-*, r4-dead-fy-alias;
- exit 1, invalid: r1-complexity-cp2g-t2h7-branches, r4-dead-validate-entrypoints.

Decision for the owner:
- **F36:** should the cp2g and cp2h compose-result dataclasses keep their write-only fields (the "Public API" shape the module docstrings attribute to the owner leases; `BreakRow` is named in answer-key row F13)? The reversible default applied is to keep them.

Cross-section items, each repaired outside P04:
- RX1, RB1: `_run_text_issues` and `_RUN_TEXT` are copied in cp2g, cp2h and cp4c. cpos_forecast, cpos_periods and cpos_facilities reach into 21 cp2g private symbols.
- RX2: cpos_forecast `NEGATIVE_CASH` copies cp2g `NC_NEGATIVE_CASH`. The repair is `NEGATIVE_CASH = cp2g.NC_NEGATIVE_CASH` in cpos_forecast.
- RB2: cp8 imports `_with_rules` and `_FORBIDDEN_TEXT` from deploy_vii. The public names belong in deploy_vii.

Ledger lines:
- Q02-residue agent=mx-feature fix-rounds=0 gates-first-pass=n
- F34 agent=mx-feature fix-rounds=0 gates-first-pass=n
- F35 agent=mx-feature fix-rounds=0 gates-first-pass=n
- F37 agent=mx-feature fix-rounds=0 gates-first-pass=n

Plain summary: the refactoring pass found that P04's three modules were already in reasonable structural shape. No earlier ledger item was still open on them. It fixed three small structural risks in CP-8, all without changing a figure or message:
- the gap fields were listed in three places;
- one check had too many exit points;
- the optional thesis fields were written out by hand.

Several issues reach into other sections' files and are handed to them. One question about keeping unused result fields goes to the owner.

### Optimization: Clean

The kind started at `209aedcf8`, the final refactored tree (code `ff84b3a06`). Code ended at `3c807d87e`; records follow it.

Rounds:
- O-R1: test critical path, offline latency, memory and deterministic work counts. Finders ran one at a time and each one measured.
- O-RC: confirm round, which found G40.
- O-RC2: confirm round 2, which found 0 new valid rows.

The kind is Clean because O-RC2 found nothing new after the G40 fix. The register row cap (40 of 40) was reached at G40. It stopped no work, since O-RC2 had nothing to register.

All four lenses ran in O-R1, so the confirm rounds necessarily re-ran them. They re-measured the changed path and the protected dimensions; they did not open a new lens.

Measurement method (CONTRACT §5):
- Timed figures: 1 warm-up, then K=5 fresh processes; median and IQR (P75-P25).
- Deterministic counts: two identical runs.
- Floors: timed >= 10% (>= 15% for the CI path) AND >= 2 x max IQR; work count >= 15%; Confidence >= 2 and score >= 2.0.

Baselines (final refactored tree):

| Dimension | Workload | Baseline |
|---|---|---|
| Test critical path | section batch (682 tests), K=5 wall | median 17.61 s, IQR 0.62 s; OWNED code < 1% (launcher/handoff and cpos_forecast/cpos_periods dominate) |
| Offline latency | CP-2G fixture `tests/fixtures/tdg_sol_high_2026_11_13`, 4 forecasts + test_breaks (o2-latency-harness.probe 1000) | median 178.5 us, IQR 6.1 per case |
| Memory | same fixture (o3-memory-fixture.probe) | peak 61,156 B, retained 54,204 B |
| Work counts | cp8 `_Checker._text` x100 on the longest clean fixture paragraph (5,448 chars) (o4-work-text.probe) | is_blank 950,900; normalise 200; search 300 |
| Latency | same, timed (o4-work-time.probe) | long text 4,626.9 us, IQR 204.4; 200 chars 145.8 us, IQR 1.6 |

Accepted and fixed:

| Row | Change | Before | After | Score | Commit |
|---|---|---|---|---|---|
| G39 | cp8 `_without_cf` tests `is_blank` once per distinct character (str.translate), not once per character | is_blank 950,900; 4,626.9 us | 10,900 (-98.85%); 2,476 us (-46%, IQR 204) | I5 x C3 / R5 = 3.0 | 9f6e529c6 |
| G40 | cp8 `_Checker._text` reads a text once when it holds no invisible character (the two joins are identical then) | normalise 200, search 300, is_blank 10,900; 2,505 us (IQR 128.5) | 100, 200, 5,500; 1,435 us (IQR 61) (-43%) | I5 x C3 / R5 = 3.0 | 3c807d87e |

Overall, `_text` on the long fixture went from about 4,627 us to about 1,435 us (-69%). The is_blank count went from 950,900 to 5,500.

The cost G39 removes came from this sweep's own quality fix Q02, which added `_without_cf`. Neither change alters a message, issue, order or public entry point.

Guard tests use work counts only, with no wall clock:
- `tests/test_sweep_p04_cp8_without_cf_work.py` pins the exact is_blank count and 12 literal exactness rows.
- `tests/test_sweep_p04_cp8_text_single_reading.py` pins exact normalise and is_blank counts and 10 literal behaviour rows.

Rejected:
- O1, `cp2g._exact` with a prebuilt Context: -14.5%, Impact 3, Confidence 3, Risk 5, score 1.8. The simple patch is also not exact under `_EXACT` for inputs over 80 digits; an exact variant scores the same.
- `Val` slots=True: retained -15.05% but peak -13.3% and no time gain. Impact 1, Risk 5, score 0.6.
- The `isnumeric` map swap in `_text`: about 5%, below the floor.

Confirm numbers on the final tree (O-RC2, then validator):
- o4-work-text: 100 / 200 / 5,500, identical twice.
- `_text` long text: median 1,435 us, IQR 61.
- CP-2G harness: 177.4 us, IQR 14.0, against baseline 178.5 / 6.1. No regression.
- Memory: 54,204 / 61,156 B, unchanged.
- Section batch: 17.68 s median over K=3, against 17.61. No regression.
- Validator rerun (fresh mx-precise, alone on the host), which ruled **0 new valid**:
  - Counts confirmed exactly, twice.
  - `_text` long text: median 1,465.1 us, IQR 87.3. That is +2.1% against the finder's figure, inside 2 × IQR.
  - CP-2G harness: 177.8 us, IQR 8.6.
  - Memory: first reading 54,204 / 61,156 B in two fresh processes.
  - The isnumeric swap was re-measured: 74.0 us of 1,472.7 us (5.0%), below 2 × IQR (110.8 us). It has no work-count gain and scores 2 × 2 / 5 = 0.8, so it is rejected.
- The memory probe's second in-process reading (60,984 / 53,988 B, `identical: False`) is an artefact of the probe's own reporting allocations. The pre-G39 base prints the same thing.
- Deviation: the committed `probes/oc2-isnumeric.probe` ends with an equivalence sweep over every code point (about 1.1M iterations). That breaks the brief's limit of at most 1,000 iterations per probe loop. The validator ran the probe without that sweep. The probe file is left as committed, because probes are not edited. The swap was rejected, so nothing rests on that sweep.

Reviews:
- G39: mx-precise PASS (1,000-input differential). mx-adversary found no High or Medium: a full code-point sweep U+0000..U+10FFFF with both joins was identical, and 1,000 guard decisions were identical.
- G40: mx-precise PASS (1,000-input differential, 0 mismatches). mx-adversary found nothing: 12,937 texts and 1,000 real-prose lines gave 0 mismatches, and its mutants were detected.
- Lows left open:
  - G39: the expected value for the lone-surrogate test row was learned from the code (documented in the test).
  - G40: the loop and its comment are compact.

Gates on the kind end, with exit codes:
- section, sweep and CP-module tests: 708 passed, exit 0;
- `quality_gate.py --checks code --base 930f567`: 0 findings, 17 files, 1,402 lines, exit 0;
- kind size: 120 of 800, exit 0.

Cross-section follow-ups (the test critical path lies outside OWNED):
- `cpos_forecast._tables`;
- `cpos_periods` `_number` (million-digit test);
- launcher and handoff plumbing (`cpos_launch.main`, `handoff_contract._checked_handoff`, `model/redact._spans`, fsync).

Observation, not registered: cp2g `_exact` silently rounds a default-context input above 80 significant digits. Raw CP-1/CP-1D amounts reach it via `b.num`. The behaviour is the same before and after every patch considered, and whether such an input can arrive is unverified.

Evidence gaps:
- CP-2H and CP-8 end-to-end latency were not measured: no retained full submission fixture exists, and building one would invent data.
- CP-2G compose path memory was not measured.
- All timings come from one shared cloud host.
- No Chrome DevTools or browser measurement: P04 owns no rendered surface.

Ledger lines:
- G39 agent=mx-scaffold fix-rounds=0 gates-first-pass=n
- G40 agent=mx-scaffold fix-rounds=0 gates-first-pass=n

Plain summary: P04's modules are a negligible share of test time, and CP-2G figure arithmetic is already fast. Only the analyst-text guard in CP-8 had real waste, and this sweep had partly added that waste itself. Two small, exactly equivalent changes cut that check by about 70% on long text. Neither changes any outcome, and both carry count-based guard tests.

## Final tree (run once, code at 3c807d87e, records at 8bc00c39d)

| Check | Exit | Result |
|---|---|---|
| Section tests: own, importer and `tests/test_sweep_p04_*.py`, `-m "not live and not browser and not slow"` | 0 | 418 passed |
| `tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings in 17 changed files, 1,402 lines in scope |
| `tools/quality_gate.py --checks imports` | 0 | 0 findings |
| `pytest tests/test_repo_rules.py` | 0 | 33 passed |
| Fast suite, shard 0 of 6 (known failures deselected) | 0 | 2,627 passed, 1 skipped |
| Fast suite, shard 1 of 6 | 1 | 2,695 passed, 4 skipped, 1 failed |
| Fast suite, shard 2 of 6 | 1 | 2,710 passed, 3 skipped, 1 failed |
| Fast suite, shard 3 of 6 | 0 | 2,630 passed, 2 skipped |
| Fast suite, shard 4 of 6 | 1 | 2,640 passed, 4 skipped, 1 failed |
| Fast suite, shard 5 of 6 | 1 | 2,784 passed, 1 failed |
| `tools/quality_gate.py --checks security` | 0 | 0 findings |
| `bash tools/gitleaks_tracked.sh` | n/a | not run: the gitleaks binary is not installed in this container |
| `git diff BASE...HEAD -- docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json` | 0 | empty |

The four shard failures are environmental. They are not caused by this section, and they fail the same way on the untouched base, 930f567 (4 failed there too, run in a scratch worktree). None is in `tests/known-failures.txt`.

The tests and causes:
- `tests/test_http_base.py::test_ipv6_uncompressed_bind_accepts_canonical_host_header` and `::test_ipv6_server_serves_requests_and_keeps_class_address_family_af_inet` fail with `OSError: [Errno 97] Address family not supported by protocol`, because the container has no IPv6.
- `tests/test_update_library.py::test_remove_folder_handles_symlinks_files_and_propagates_errors` reports "DID NOT RAISE OSError", and `::test_update_library_preserves_prior_refusal_when_staging_cleanup_fails` reports an empty cleanup log. The container runs as root, so permission-denied paths do not fail.
- This branch touches none of those files or the code they test.

Size, excluding the RUN folder: 17 files, +1,126 / -45 over the whole branch.
- Per kind: quality 795 at kind end, then 903 after Q22–Q24; refactoring 274; optimization 120. Each is within the 1,200 cap (owner, 2026-12-03); see D-SIZE for the literal measure.
- The new lines are mostly `tests/test_sweep_p04_*.py` guard tests.

## Overall

Addendum, 2026-12-03: the final-tree table above is for 5e24d3740. The tip then gained three test-only commits (Q22–Q24), and the checks rerun on that tip are listed in the Quality section. The six fast-suite shards were not rerun; they add only the three new files, which the section run covers.


| Kind | Stop state | Valid | New | Fixed |
|---|---|---|---|---|
| Quality | Blocked (round cap) | 23 (12 High/Medium) | 23 | 12: Q02, Q17-Q25, Q28, Q33 |
| Refactoring | Blocked (round cap) | 4 (F34, F35, F37, F38) | 4 | 3: F34, F35, F37, plus the Q02 residue |
| Optimization | Clean | 2 (G39, G40); 3 candidates rejected | 2 | 2: G39, G40 |

The register reached its 40-row cap at G40; no later round had a row to add.

Rows left open:
- Owner decisions: Q03, Q15, Q27, Q29, F36.
- Cross-section: Q04, Q05, RX1, RX2, RB1, RB2, and the test-path hotspots in cpos_forecast, cpos_periods and launcher/handoff.
- Open Lows: Q01, Q06-Q08, Q11, Q14, Q16, Q26, Q30-Q32, F38.

All ledger lines (one per fixed row):
- Q25 agent=mx-feature fix-rounds=0 gates-first-pass=y
- Q17 agent=mx-feature fix-rounds=0 gates-first-pass=n
- Q18 agent=mx-feature fix-rounds=0 gates-first-pass=n
- Q19 agent=mx-feature fix-rounds=0 gates-first-pass=n
- Q21 agent=mx-feature fix-rounds=0 gates-first-pass=n
- Q33 agent=mx-feature fix-rounds=1 gates-first-pass=n
- Q20 agent=mx-feature fix-rounds=1 gates-first-pass=y
- Q02 agent=mx-feature fix-rounds=1 gates-first-pass=n
- Q28 agent=mx-feature fix-rounds=0 gates-first-pass=y
- Q22 agent=mx-scaffold fix-rounds=0 gates-first-pass=y
- Q23 agent=mx-scaffold fix-rounds=0 gates-first-pass=y
- Q24 agent=mx-scaffold fix-rounds=0 gates-first-pass=y
- Q02-residue agent=mx-feature fix-rounds=0 gates-first-pass=n
- F34 agent=mx-feature fix-rounds=0 gates-first-pass=n
- F35 agent=mx-feature fix-rounds=0 gates-first-pass=n
- F37 agent=mx-feature fix-rounds=0 gates-first-pass=n
- G39 agent=mx-scaffold fix-rounds=0 gates-first-pass=n
- G40 agent=mx-scaffold fix-rounds=0 gates-first-pass=n

No row went above 3 fix rounds.

Plain summary: the sweep fixed the real correctness gaps it found in CP-2G, CP-2H and CP-8.
- The worst were in CP-8's prohibited-conclusion guard, which hidden characters could slip past, and in the CP-2G and CP-2H edge cases listed in the Quality section.
- It tidied CP-8's structure without changing any output.
- It cut the cost of CP-8's text guard by about 70%.

Every change carries a test written first. Every figure, unit, period and message keeps its meaning. Two kinds stopped at the round cap with only Low rows still open, and the owner decisions and cross-section items are listed for follow-up.

Not verified:
- Not run by this section controller: confidence-review, rewrite-tournament, `/sweep` (all three kinds, changed-update), the pre-merge review (mx-architect), `/security-review` and `/code-review`. mx-adversary reviewed every CP-8 trust-boundary fix in their place.
- No PR was opened (by brief), and no merge was done.
- gitleaks was not run (binary absent).
- The fast suite has four environmental failures (no IPv6, running as root). They are reproduced on the base and not proven green elsewhere.
- No browser or Impeccable check was done: P04 owns no rendered surface, and T7.8 rendering was checked at fact level only.
- No CP-2H or CP-8 end-to-end latency was measured.
- All timings come from one shared host.
- The probe `probes/oc2-isnumeric.probe` holds a loop over the 1,000-iteration bound. It was not executed in full.
- The owner leases cited in module docstrings are absent from the repo.
- The 1,200-line cap ruling (2026-12-03) reached this section as a message from the swarm coordinator session. It was not seen directly from the owner.
- The six fast-suite shards were not rerun after the three test-only Q22–Q24 commits.
- Q23's Low (a missing opening debt is not pinned) is not fixed.
