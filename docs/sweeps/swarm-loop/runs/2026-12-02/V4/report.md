# Swarm loop sweep V4-modules (2026-12-02)

Section: V4-modules. Base: `930f567249b07567f03f48ef0c69762736ffe98c`. Branch: `claude/swarm-v4`.
Recorded start: 2026-12-02T20:38:01Z. Controller: cloud session (Opus 5.5). uv 0.12.5, container runs as root.

## Baseline (untouched base)

| Command | Exit | Result |
| --- | --- | --- |
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_cp4_legal_threshold.py tests/test_context_cites.py tests/test_cp4c_page_unit.py tests/test_deploy_vii_batch_low.py tests/test_financial_workflow.py tests/model/test_loop.py` | 0 | 327 passed, 8 deselected, 61 s |
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_cpos_launch.py` | 0 | 1140 passed, 1 skipped (historical verification, env var not set), 242 s |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings, 0 changed files |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |

Reds at base: none. The one skip needs a retained live run folder (`CPOS_RETAINED_DIRECT_RUN`); not a defect, not registered.

## Quality

Stop state: **Blocked (round cap)**. Four find rounds ran (KIND_START `97d8704a2`); fixes for validated High and Medium rows were made after round 4, then regression was run. The kind diff is 796 of 800 lines.

Counts: 22 valid rows (21 from the four rounds, 1 found by the adversary review of a fix); 22 new (none was already in a ledger as an open item); 9 fixed (V4-Q-01, 02, 05, 12, 15, 17, 18, 19, 22). The rest: 6 decision (V4-Q-03, 04, 08, 13, 16, 20), 3 cross-section (V4-Q-06, 07, 14), 3 Low left open (V4-Q-09, 10, 11; only High and Medium are fixed at the round cap), 1 deferred (V4-Q-21). 3 more finder reports were invalid.

Size cap ruling: the coordinator session relayed an owner ruling (2026-12-02 23:40 UTC) raising the V4 per-kind cap from 800 to 1,200 changed lines and asking for V4-Q-22 to be fixed as a quality fix. Quality size after V4-Q-22, counted as the sum of `git show --numstat` over the `fix(V4): V4-Q-*` commits since KIND_START `97d8704a2` (RUN and lockfiles excluded): 991 lines before V4-Q-22 round 2, 1,033 after (an upper bound: lines touched by several V4-Q-04 rounds count more than once). The plain `97d8704a2...HEAD` diff can no longer separate quality from refactoring commits. Within 1,200.

### Regression (tree `4179d686a`)

| Command | Exit | Result |
| --- | --- | --- |
| section batch 1 (threshold, loop, context cites, cp4c page, batch low, financial workflow, `tests/test_sweep_v4_*.py`) | 0 | 507 passed, 8 deselected, 62 s |
| section batch 2 (`tests/test_cpos_launch.py`) | 0 | 1140 passed, 1 skipped, 222 s |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings in 13 changed files, 945 lines in scope |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |
| all 25 probes, `uv run python` | see below | fixed rows exit 0 |

Probes still exiting 1 match open rows or invalid probe lines only: q1-hostile-prohibited-evasion (only its two `prohibited_issues_cp4` compliance lines, judged invalid as written in round 1: compliance status belongs to `python_owned_issues`; every CP-1A line passes), q1-execute-cp4-negated-compliance (prints only "The covenant was breached in Q3.", decision V4-Q-03), q1-hostile-cp0-blank-entity (V4-Q-06), q1-hostile-cp0-lone-surrogate (V4-Q-07), q2-data-b-cp4-headroom-precision (V4-Q-09), q2-data-a-snapshot-source-locator (V4-Q-10), q2-operations-envelope-partial-write (V4-Q-11), q3-inventory-spelled-sign-subunit (V4-Q-14), and three probes whose findings were invalid (q2-data-b-cp4-facility-name, q3-hostile-cp3-crossed-quote, q3-execute-cp5-exact-value-rounding).

### Cross-section findings

- V4-Q-06 (Medium): CP-0 blank entity accepted; cause in `readiness.py`, not owned.
- V4-Q-07 (Medium): lone surrogate in a CP-0 field crashes the envelope write; cause in `execution.py`, not owned.
- V4-Q-14 (Medium): a spelled sign or sub-unit is lost in display; cause in `display.py`, not owned.

### Owner decisions

- V4-Q-03: should CP-4 prose refuse a passive past-tense status ("The covenant was breached in Q3.")? The probe still reports it. Reversible choice applied: left accepted.
- V4-Q-04 (High, three fix rounds, `518a1c6cf`, `401ed3269`, `85232a1cc`): round 3 stops a threshold being read through an invisible or unexpected character, but its review found that legitimate grid rows are now refused (for example "3/31/2026 4.50:1.00", "Q4'25 5.00x", "year 1 4.50x"; the label rule at `cp4_legal.py:320`), and that "Year 1 4 50x" is still read as 50. No fourth round. Options: keep round 3 (safer, more refusals), drop the three commits (base behaviour), or authorize a further round. A second item: the review's proposal P-M2 conflicts with an assertion in `tests/test_sweep_v4_threshold_r2.py`, which this sweep may not weaken.
- V4-Q-22 (High, present at base) was fixed after the coordinator's ruling: CP-4 now refuses a threshold quote whose edge cuts a number of its governing text (`085f12c6b`, round 2 `8c40ec1da` after a review Medium on footnote marks; round 2 review PASS). Low left: "4.50:1.00.22.2" with quote "4.50:1.00" stays refused (ambiguous).
- V4-Q-08: which CP-3 facility term is "latest" when two rows share a date.
- V4-Q-13: the `call_scale` values have no documented oracle.
- V4-Q-16: CP-6 requires every thesis point to be challenged; confirm that is the rule.
- V4-Q-20: decision 0007 (CP-6 caps confidence below High under a restricted CP-5) has no test and no documented source.
- V4-Q-21 (deferred): the oracle gaps are real, but answer-key row F-V4-29 conflicts with `METHODOLOGY-REVIEW.md` lines 155-156, so the test cannot be written without a ruling.

### Evidence gaps

- `submit_cp2_step`, `submit_cp3_step`, `submit_cp5_step` and `submit_cp6_step` cannot be run offline: no test calls them, the promoted case takes about 110 s, and the pack refuses CP-1A to CP-6. Fixes in those paths are tested at function level only.
- The effect of the stricter CP-4 screens (V4-Q-02, 04, 05) on live retry rates was not measured, because live calls are not allowed.

### Ledger lines

- V4-Q-01 agent=mx-feature fix-rounds=2 gates-first-pass=y
- V4-Q-02 agent=mx-feature fix-rounds=1 gates-first-pass=y
- V4-Q-04 agent=mx-feature,mx-autonomous fix-rounds=3 gates-first-pass=y
- V4-Q-05 agent=mx-feature fix-rounds=1 gates-first-pass=y
- V4-Q-12 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- V4-Q-15 agent=mx-feature fix-rounds=1 gates-first-pass=y
- V4-Q-17 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- V4-Q-18 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- V4-Q-19 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- V4-Q-22 agent=mx-feature fix-rounds=2 gates-first-pass=y

Plain summary: quality found 22 real problems in the CP-0 to CP-6 engine modules. 8 were fixed with tests first: phrase screens that could be bypassed with invisible characters or negation, CP-1A conclusion wording, shared CP-3 facility names, and missing test oracles. The covenant threshold reader (V4-Q-04) got three rounds and is still not right, so it goes to the owner with six other decisions; the related cut-quote High (V4-Q-22) was fixed under the coordinator's ruling.

Not verified (quality): the fast suite and final-tree checks have not been run yet (they run once at the end); confidence-review, rewrite-tournament, `/sweep` and the pre-merge review were not run by this controller; the GitHub reuse search was skipped (bug fixes only); live model behaviour after the stricter screens was not checked.

## Refactoring

Stop state: **Blocked (round cap)**. Four find rounds ran from KIND_START `5bcd5ec37`, on the tree quality left (round 1 23:00Z, round 4 ended 23:18Z). Six lenses were used: ledger reconciliation, defects, duplicated truth (jscpd), dead and unreachable, complexity (ruff-gate) and boundaries. After round 4, the validated High and Medium rows were fixed and regression was run.

Counts: 27 rows were found and 26 are valid (V4-R-11 is not a defect). All 26 are new: none was already in a ledger as an open item. 5 fixed (V4-R-05, 07, 21, 25, 26). The rest: 6 decisions (V4-R-06, 09, 10, 20, 22, 27), 3 cross-section (V4-R-14, 15, 16), 12 Low or Info rows left open (V4-R-01, 02, 03, 04, 08, 12, 13, 17, 18, 19, 23, 24).

Size: the kind diff from `5bcd5ec37` is 830 changed lines (`git diff --numstat 5bcd5ec37...HEAD`, RUN and lockfiles excluded). That count includes the two V4-Q-22 quality commits. The sum of `git show --numstat` over the `fix(V4): V4-R-*` commits is 891, which includes the reverted V4-R-22 round 3. Both are under the 1,200 cap.

Before and after, on the 10 OWNED files:

| Measure | Command | Before (`5bcd5ec37`) | After (`516e79aab`) |
| --- | --- | --- | --- |
| jscpd clones | `node web/node_modules/jscpd/run-jscpd.js --threshold 3 --format python <OWNED>` | 75 clones, 938 duplicated lines (8.42%) | 71 clones, 825 duplicated lines (7.39%) |
| ruff-gate | `uv run ruff check --config tools/ruff-gate.toml <OWNED>` | 7 (3 PLR0913, 1 PLR0912, 1 PLR0911, 1 TRY004, 1 ISC004) | 7, unchanged (the Complexity rows are Low and were left open) |
| import contracts | `uv run python tools/quality_gate.py --checks imports` | exit 0 | exit 0 |
| copies of the sentence-end rule | probe r1-dup-sentence-end | 2, which disagree on "Mr. Jones" | 1. CP-3 calls cp4 `sentence_context` with its own any-space rule, so the probe now fails on the removed name. |
| copies of composer text, staleness and bound-module helpers | probe r1-dup-helpers | 3 helper sets duplicated | 0. It still prints `_figures` and `_bind`, which the fix brief ruled are not duplicates. |

### Regression (tree `516e79aab`)

| Command | Exit | Result |
| --- | --- | --- |
| section batch 1 (threshold, loop, context cites, cp4c page, batch low, financial workflow, `tests/test_sweep_v4_*.py`) | 0 | 595 passed, 8 deselected, 51 s |
| section batch 2 (`tests/test_cpos_launch.py`) | 0 | 1140 passed, 1 skipped (needs `CPOS_RETAINED_DIRECT_RUN`), 196 s |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings in 24 changed files, 1725 lines in scope |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |
| all 46 probes, `uv run python` | see below | 18 exit 0, 28 exit 1, same as at `8132206c5` |

Every probe for a fixed row exits 0 except two structural probes. r1-dup-sentence-end now fails with an AttributeError because CP-3's `_SENTENCE_END` copy was removed. r1-dup-helpers prints only `_figures` and `_bind`, which the V4-R-05 brief ruled are not duplicates: each calls its own module's `_texts`/`_rows`/`_quotes`. The behaviour probes for those rows, r3-drift-a-cp3-hyphen-wrap-talk, r4-cp4-zw-sentence-break, r4-cp56-invisible and q3-execute-cp6-trade-term-whitespace, all exit 0. Every other probe that exits 1 belongs to an open, decision or cross-section row, from either the quality kind or this one.

### Fixes

- V4-R-05 (Medium), `1019e560e`: one copy of the composer text (`ComposerText`), the staleness check (`stale_issues`) and the bound-module helper (`bound_module`). Before this, cp2, cp3 and cp6 each held a copy. Review PASS.
- V4-R-07, V4-R-21 (High) and V4-R-26 (Medium), `d0c477323` and round 2 `e8ded84a6`: CP-3 talk detection and CP-4 threshold sentences use one rule, cp4 `sentence_context` (with `_visible`). CP-3 keeps its any-space sentence end as a parameter, `SENTENCE_END_ANY_SPACE`. Round 2 review PASS. Low left: a sentence ending in "Co." or "Inc." is not split.
- V4-R-25 (Medium), `81866be3a`, `8132206c5` and `516e79aab`: phrase screens now check two readings of an invisible separator, one with the character removed and one with it replaced by a space. Every screen call site does this: business_context, cp3 `_found`, cp4 prohibited and python-owned, and cp6. The round 2 review found no base refusal lost and no duplicate issues.

### Cross-section findings

- V4-R-14 (Low): cp3 imports the private `context_cites` names `_cite_member`, `_Member` and `_members`. The fix belongs in the `context_cites.py` public API, which this section does not own.
- V4-R-15 (Info): `cp1_quality` imports `_id` (financial_periods) and `_DIMENSIONS` (narrative). Other modules in the package do the same.
- V4-R-16 (Info): lazy back-edges from `report_view` to `cp6_committee` and `cp4_legal` close a documented import cycle.

### Owner decisions

- V4-R-22 (Medium, three fix rounds; `f3fbcc34f`, `eb0c06b65`, `3aa100352` reverted by `3a1c67428`): CP-4's prohibited-conclusion screen copied the CP-1A list without its default-kind filter, so covenant prose with instrument-action words was refused. The tree keeps the round 2 state.
  - Round 2 review Medium: some contract prose is still refused.
  - Round 3 review High: "We must sell the notes." was accepted, so round 3 was reverted.
  - Options: keep round 2; apply round 3 plus the reviewer's patch, which adds `(we|i|investors?) must (not)? (buy|sell|hold) ... instrument` and requires an instrument noun after "hold"; or revert to base.
- V4-R-27 (Medium, three fix rounds; `81866be3a`, `8132206c5`, `516e79aab`): the CP-1A screen missed the analyst's own inflected "recommend". It now refuses "We recommended / have recommended / are recommending / strongly recommended the notes". Consent-solicitation prose is accepted.
  - The round 3 review High still applies: contractions and adverbs outside the closed list are accepted. Examples: "We've recommended the notes.", "We're recommending the bonds.", "We are currently recommending the notes.", "We should have recommended the notes."
  - Base also accepted all of these, and round 3 only adds refusals, so the tree keeps round 3 (reversible).
  - Options: (a) accept with the gap recorded; (b) an escalation round that expands contractions in screen normalisation and broadens the adverb slot, starting from failing tests on those sentences; (c) a ruling that only uncontracted auxiliaries are covered.
- V4-R-06 (Low): should the model-facing "no referencable figure" note have one wording? Its three copies have drifted into three wordings. Unifying them changes prompt text.
- V4-R-09 (Medium): the CP-1 entry points `CP1QualityReport`, `canonical_quality`, `validate_canonical_quality`, `refused_view`, `render_cp1_envelope`, `cp1_statement_preview` and `cp1_register_preview` have no production caller. They are answer-key entry points (F-V4-09/12, T-V4-067/074), so delete or keep is the owner's call.
- V4-R-10 (Low): `is_qa_blocked` has no production reader. Removing it means editing the V4-Q-12 guard test.
- V4-R-20 (Low): cp5 `validate_integrity` has no caller and is answer-key entry point F-V4-38. Delete or keep.

### Evidence gaps

- The new and wider screens were checked against hand-written sentences, not retained module output. Their effect on live retry rates was not measured, because live calls are not allowed.
- ruff-gate is unchanged at 7 because all Complexity rows are Low and were left open.

### Ledger lines

- V4-R-05 agent=mx-feature fix-rounds=1 gates-first-pass=y
- V4-R-07 agent=mx-feature fix-rounds=2 gates-first-pass=y
- V4-R-21 agent=mx-feature fix-rounds=2 gates-first-pass=y
- V4-R-26 agent=mx-feature fix-rounds=2 gates-first-pass=y
- V4-R-22 agent=mx-feature,mx-autonomous fix-rounds=3 gates-first-pass=y
- V4-R-25 agent=mx-feature,mx-autonomous fix-rounds=3 gates-first-pass=y
- V4-R-27 agent=mx-feature,mx-autonomous fix-rounds=3 gates-first-pass=y

Plain summary: refactoring found 26 real structure problems in the CP-0 to CP-6 engine modules.
- Fixed (5): two drifted copies of the sentence-end rule now share one rule, three copies of the composer, staleness and bound-module helpers are now one, and phrase screens can no longer be bypassed with invisible separators.
- Owner decisions (6): two screen rows reached the three-round limit. CP-4's screen for instrument actions still refuses some contract prose, and CP-1A's "recommend" screen still accepts contractions. The other four ask whether to keep answer-key entry points that nothing calls, and whether to unify one prompt note.
- Duplication on the owned files fell from 938 to 825 lines.

Not verified (refactoring): the fast suite and final-tree checks run once at the end; confidence-review, rewrite-tournament, `/sweep` and the pre-merge review were not run by this controller; the GitHub reuse search was skipped (refactors of existing code); screens were not checked against retained or live module prose.

## Optimization

Stop state: **Blocked (round cap)**. Four find rounds ran from KIND_START `25e285c6d` on the final refactored tree (product `516e79aab`), one finder measuring at a time. All four lenses ran: test critical path, offline latency, memory (tracemalloc) and deterministic work counts. The one validated row was fixed after round 4. Rounds 2 and 4 returned no new row. Round 3 returned one cross-section row.

Counts: 2 valid rows, both new. 1 fixed (V4-O-01) and 1 cross-section (V4-O-02). 7 candidates were rejected by the finders or the validator on threshold or score; they are listed in `rounds.md`. Size: the kind diff from `25e285c6d` is 73 changed lines (`git diff --numstat`, RUN and lockfiles excluded).

| Row | Measure | Before (median, IQR) | After (median, IQR) | Change | Accepted by |
| --- | --- | --- | --- | --- | --- |
| V4-O-01 | `prose.is_blank` calls, 512-char text, 30 distinct chars (probe o1-work-screen-texts) | 872 per `screen_texts`, 436 per `_visible` | 29 each | -97% (deterministic, two identical runs) | >= 15% deterministic |
| V4-O-01 | cp4 `_threshold_issues`, 2,394-char span, 1 warm-up + K=5 processes | 1.8808 ms (0.0211) | 1.0067 ms (0.1059) | -46.5% | >= 10% and >= 2 x max IQR (0.2118 ms) |
| V4-O-01 | `screen_texts`, 512 chars, 1 warm-up + K=5 processes | 0.2330 ms (0.0083) | 0.0543 ms (0.0007) | -76.7% | >= 10% and >= 2 x max IQR (0.0166 ms) |

Score: V4-O-01 Impact 5 x Confidence 3 / Risk 4 = 3.75. Even rated Risk 5 (screen invariant), it scores 3.0, above the 2.0 floor. The validator found 0 output mismatches over 67,058 characters (all of U+0000..U+FFFF, U+E0000..U+E01FF and 1,000 astral characters). The fix commit is `0274ab2ef`. It adds two `lru_cache(maxsize=4096)` per-character predicates and the guard test `tests/test_sweep_v4_screen_work.py`, which asserts at most 2 `is_blank` calls per distinct character and pins the behaviour. The review was PASS, with one Low: a future test that patches `prose.is_blank` must call `cache_clear()`.

What the rounds showed: owned code is a small part of every section test file's critical path. In batch 1 it is 0.7% of the slowest test's self time; in `tests/test_cpos_launch.py` it is at most 0.04% of the three slowest ids. The time goes to non-owned fixtures and validators: `envelope.handoff_issues`, `downstream_readiness`, `narrative` and Pydantic `validate_json`. No test-critical-path change in owned code could reach 15%.

### Regression (tree `0274ab2ef`)

| Command | Exit | Result |
| --- | --- | --- |
| section batch 1 | 0 | 608 passed, 8 deselected, 49 s |
| section batch 2 (`tests/test_cpos_launch.py`) | 0 | 1140 passed, 1 skipped, 193 s |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings in 25 changed files, 1793 lines in scope |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |
| all 53 probes | see below | the 46 quality and refactoring probes exit exactly as at `516e79aab` |

Of the seven optimization probes, o1-work-screen-texts (the V4-O-01 guard) now exits 0, as do o4-scale-cp5-integrity and o4-scale-composer-tables (information only). Four still exit 1, none for an open fixable row:
- o1-work-cp4-sentence-ends is invalid as a guard. It counts calls across its own 1,200-iteration timing loop, which also exceeds the 1,000-loop rule, and its candidate was rejected.
- o2-mem-sentence-context and o3-ends-repeat show `_sentence_ends` running once per quote occurrence. The candidate was rejected at score 1.0: milliseconds per row, and repeats are rare in the fixtures.
- o3-comp-stage-registers is the V4-O-02 cross-section row.

### Cross-section findings

- V4-O-02 (Info): one `cp1_registers` call recomputes identical non-owned inputs. `narrative_inputs` runs 4 times, `canonical_gaps` 4, `kernel_registers` 9 and `validate_financial_context` 5, each on a single distinct input. `cp1_quality_inputs` runs 4 times per promoted flow, and its `handoff_issues` takes 28 s of 40 s. The profile estimate, with no trial, is about 29% of a `cp1_registers` call. The duplicated work is in `narrative.py`, `canonical_*.py`, `financial_adapter.py`, `live/submission.py` and `deploy_workflow/financial_workflow.py`. The owned caller `_stage_registers` recomputes on purpose, to fail closed. A cache there would be a seam on the trusted-recompute path (Risk 4, score 1.5), so it is for those files' owners.

### Owner decisions

None from this kind. The rejected candidates are in `rounds.md`:
- cp5 `bind` per claim and the quadratic `_Composition.details` (8-17%, inside 2 x IQR, score ~1.0);
- cp4 sentence ends per occurrence (score 1.0);
- the `cp1_quality_inputs` round-trip (a documented trust check, Risk 5);
- the `str.translate` memory variant of `_visible` (-3.9% for the whole call).

### Evidence gaps

- All timings come from one container and from synthetic or test-fixture inputs. There was no real issuer-size governing text and no live run.
- o1-tests was lost to a container restart and run again from the start.
- I first dispatched the V4-O-01 fixer after round 1. I stopped it before it made any edit and dispatched it again after round 4, so no code changed during the find loop.

### Ledger lines

- V4-O-01 agent=mx-scaffold fix-rounds=1 gates-first-pass=y

Plain summary: optimization looked for time, memory and repeated work in the CP-0 to CP-6 engine modules. One real gain was found and fixed: the phrase screens checked every character for invisibility one at a time. They now remember the answer for each distinct character, which makes the CP-4 threshold check about 46% faster and the screen 77% faster with identical output. Tests in this section are slow because of shared fixtures and modules this section does not own, and one of those repeats work is sent to its owners.

Not verified (optimization): confidence-review, rewrite-tournament, `/sweep` and the pre-merge review were not run by this controller; the GitHub reuse search was skipped (a change inside existing code); no timing on real issuer text or another machine.

## Final tree (`0274ab2ef` product, records to `d92ac7615`)

These checks ran once, on the tree all three kinds left. Its product files are identical to `0274ab2ef`.

| Command | Exit | Result |
| --- | --- | --- |
| section batch 1 | 0 | 608 passed, 8 deselected |
| section batch 2 (`tests/test_cpos_launch.py`) | 0 | 1140 passed, 1 skipped |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings in 25 changed files |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |
| `uv run python tools/quality_gate.py --checks security` | 0 | 0 findings |
| `uv run pytest tests/test_repo_rules.py` | 0 | 33 passed |
| fast suite shard 0 of 6 | 0 | 2647 passed, 1 skipped |
| fast suite shard 1 of 6 | 1 | 2726 passed, 4 skipped, 1 failed |
| fast suite shard 2 of 6 | 1 | 2752 passed, 3 skipped, 1 failed |
| fast suite shard 3 of 6 | 0 | 2654 passed, 2 skipped |
| fast suite shard 4 of 6 | 1 | 2666 passed, 4 skipped, 1 failed |
| fast suite shard 5 of 6 | 1 | 2801 passed, 1 failed |
| `bash tools/gitleaks_tracked.sh` | not run | the gitleaks binary is not installed in this container |
| `git diff 930f567...HEAD -- docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json` | 0 | empty (0 lines) |

The fast suite ran as `PYTEST_SHARD_INDEX=0..5 PYTEST_SHARD_TOTAL=6 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests proof/test_launcher.py`, deselecting the 2 ids in `tests/known-failures.txt`.

The 4 failures are not in `tests/known-failures.txt`. All 4 also fail at base `930f567`, which I ran in a worktree: 4 failed, with the same errors. Both causes are the container:
- `tests/test_http_base.py::test_ipv6_uncompressed_bind_accepts_canonical_host_header` and `::test_ipv6_server_serves_requests_and_keeps_class_address_family_af_inet` fail with `OSError: [Errno 97] Address family not supported by protocol`, because the container has no IPv6.
- `tests/test_update_library.py::test_update_library_preserves_prior_refusal_when_staging_cleanup_fails` and `::test_remove_folder_handles_symlinks_files_and_propagates_errors` fail with "DID NOT RAISE OSError" and a missing "Could not remove staging" log. The suite runs as root, so the permission failures they set up never happen.

Neither file imports `deploy_vii`, so this branch did not cause them. They are environment failures, not new defects. The weekly CI run is the place to confirm them.

Changed files since base: the 5 owned modules (`business_context.py`, `cp2_synthesis.py`, `cp3_relative_value.py`, `cp4_legal.py`, `cp6_committee.py`) and 20 new `tests/test_sweep_v4_*.py` files. Nothing outside OWNED was edited. No existing assertion, answer key, probe, CSV or `tests/known-failures.txt` was changed.

## Summary of the three kinds

| Kind | Stop state | Valid | New | Fixed | Decision | Cross-section | Size (changed lines) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| quality | Blocked (round cap) | 22 | 22 | 9 | 6 | 3 | 1,033 (per-commit sum, under the 1,200 ruling) |
| refactoring | Blocked (round cap) | 26 | 26 | 5 | 6 | 3 | 830 (kind diff) |
| optimization | Blocked (round cap) | 2 | 2 | 1 | 0 | 1 | 73 (kind diff) |

Owner decisions waiting:
- quality: V4-Q-03, 04, 08, 13, 16, 20, 21 (deferred);
- refactoring: V4-R-06, 09, 10, 20, 22, 27.

Cross-section rows for other sections: V4-Q-06, 07, 14, V4-R-14, 15, 16, V4-O-02.

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update`, the pre-merge review (`mx-architect`) and `/code-review`, all left to the PR stage. gitleaks, because its binary is absent. The 4 fast-suite environment failures, which were checked only by matching them against base in this container. The GitHub reuse search, which was skipped for bug fixes and changes inside existing code. Any live or paid model run, and any browser check, because no analyst page changed. Whether the stricter screens change model retry rates.
