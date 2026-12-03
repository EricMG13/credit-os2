# V2-live section report

Section `V2-live`; base `930f567249b07567f03f48ef0c69762736ffe98c`; branch `claude/swarm-v2`.
Recorded start: 2026-12-02T20:36Z (wall-clock cap 8 h: 2026-12-03T04:36Z).
Controller model: Opus 5.5 (session check; not Fable).

## Baseline (untouched base)

| Command | Exit |
| --- | --- |
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" <own + importer tests>` | 1 (1 failed, 324 passed, 18 deselected, 63 s) |
| same, `--deselect` the known failure | 0 (324 passed, 19 deselected, 59 s) |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 (0 findings, 0 changed files) |
| `uv run python tools/quality_gate.py --checks imports` | 0 |

The one red is `tests/model/test_o5_done_when.py::test_the_live_pause_refuses_and_touches_no_environment`,
already in `tests/known-failures.txt` (ruling file missing); registered as V2-B01 (fixed-at-base: no, known).

Setup notes: uv 0.12.5 installed by pip at `/usr/local/bin/uv`; an older uv stays first on PATH, so every
command runs with `/usr/local/bin` prepended. `uv sync --locked --group dev --extra work-pc` and
`npm --prefix web ci` exit 0.

## Kind 1: quality — Blocked (round cap)

Answer key: `features.csv` (63 rows: 59 planned, 4 excluded) and `tests.csv` (535 rows), pinned at f822f1f4c, append-only
addition 20ad3cd74 after an mx-precise key review. Unmapped entry points: 0.
Rounds: 4 (cap). Lenses run: all 7. Round 4 still produced new valid findings, so the loop stopped at the cap.
Per the contract, only the validated High and Medium rows were fixed and regressed. No confirm round was run.

Counts (register rows V2-Q01..V2-Q36):
- valid (including decision rows): 29 — Medium 3 (V2-Q01, Q09, Q20), Low 14, Info 12; plus 1 cross-section (V2-Q02b). Decision rows: V2-Q02, Q04, Q05, Q21, Q22, Q27 (all Low).
- fixed: 3 (V2-Q01, V2-Q09, V2-Q20: all Medium).
- new valid per round (rounds.md counts exclude decision rows): r1 4 (1 + 3 decision), r2 10, r3 5 (3 + 2 decision), r4 10 (9 + 1 decision).
- invalid / not-a-defect: 7 (V2-Q03, V2-Q10, V2-Q14, V2-Q15, V2-Q17, V2-Q26, plus V2-Q03's residue).
- cross-section: 1 (V2-Q02b, `deploy_vii/contracts.py`). V2-Q36 (Medium, from the V2-Q20 adversary review) is pre-existing and mostly cross-section; it is deferred unvalidated.
- open (not fixed, Low/Info after the round cap): V2-Q06, Q07, Q08, Q11, Q12, Q13, Q16, Q18, Q19, Q23, Q24, Q25, Q28, Q29, Q30, Q31–Q35.
- decisions for the owner: V2-Q02, V2-Q04, V2-Q05, V2-Q21, V2-Q22, V2-Q27 (the register column says which choice each needs).

Regress after fixes (tree 24a7fbf45):

| Check | Exit |
| --- | --- |
| all 37 probes | the 15 fixed-row and unpinned probes exit 0; the 22 open, decision and not-a-defect probes exit 1, as expected |
| section tests + `tests/test_sweep_v2_*.py` (known failure deselected) | 0 (348 passed) |
| `quality_gate.py --checks code --base 930f567` | 0 (0 findings, 7 files, 231 lines) |
| `quality_gate.py --checks imports` | 0 |
| size `git diff --numstat 930f567...HEAD` (excluding RUN) | 195 lines (<= 800) |

Reviews: one mx-precise review for each fix, all PASS with Low findings only. The V2-Q20 fix is at the trust boundary (model text), so it also got an mx-adversary review: no High. Its Medium (V2-Q36) is pre-existing, so it was registered rather than reopened. No High or Medium reopened a fix.

Ledger lines:
- V2-Q01 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- V2-Q20 agent=mx-scaffold fix-rounds=1 gates-first-pass=n
- V2-Q09 agent=mx-feature fix-rounds=1 gates-first-pass=n

Plain summary (quality): the owned engine code is mostly sound against its oracles. Three real Medium defects were fixed:
- a 2000–2011 ISO date was read as the next fiscal year;
- an out-of-range number in model JSON crashed the payload parser instead of being refused;
- a pro forma period's cash or facility balance stood in for a missing or later reported one.

Everything else is Low or Info. Six owner decisions are listed above.

## Kind 2: refactoring (start)

KIND_START = 4ba33b962 (code identical to 24a7fbf45). Before-measurements on the owned set:
- `node web/node_modules/jscpd/run-jscpd.js --threshold 3 --format python <owned>`: exit 0; 4 clones, 38 duplicated lines (0.34%), 237 tokens, 42 files, 11,117 lines.
- `uv run ruff check --config tools/ruff-gate.toml <owned> --statistics`: exit 1; 18 findings (10 PLC0414, 3 PLR0913, 2 ISC004, 1 PLR0912, 1 PLR0911, 1 I001).
- `uv run python tools/quality_gate.py --checks imports`: exit 0.

## Kind 2: refactoring — Blocked (round cap)

Four rounds were run (lenses: Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable, Complexity, Boundaries; every lens ran). Round 4 still found new rows (V2-R36, R37, R40, all Info), and the 40-row register cap was reached at the same time. Per the contract, only the validated High and Medium owned rows were fixed and regressed; no confirm round was run.

Counts (40 rows, V2-R01..R40): High 0; Medium 2 (V2-R27 fixed; V2-R22 cross-section, deferred); Low 27; Info 9; invalid 2 (R25, R39).
- fixed 1 (R27); open 20 (12 Low, 8 Info); decision 10 (R03, R05, R10, R11, R28, R31, R32, R33, R34, R35); deferred cross-section 4 (R13, R14, R15, R22); duplicate 3 (R24->R32, R26->Q23, R38->R33); not-a-defect 2 (R25, R39).

Fix: V2-R27, commit e0d8a0aad. The "no row" reason pair NOT_SOURCED/NOT_APPLICABLE (counts as zero, as against a row with no figure) had four spellings in owned model code. It now has one, `NO_ROW` in `model/_cells.py`, used by `history.py` (5 sites) and `statements.py` (3 sites). Membership and operators are unchanged at every site, so missing versus zero is preserved exactly. Test `tests/test_sweep_v2_no_row_reasons.py` was red first (ImportError at collection; the scan matched 4 spellings at the parent).

Before / after (owned set):

| Measurement | Before (4ba33b962) | After (e0d8a0aad) |
| --- | --- | --- |
| jscpd, threshold 3 | exit 0; 4 clones, 38 lines (0.34%), 11,117 lines | exit 0; 4 clones, 38 lines (0.34%), 11,118 lines |
| ruff-gate (`tools/ruff-gate.toml`) | exit 1; 18 findings | exit 1; 18 findings (same codes) |
| `quality_gate.py --checks imports` | 0 | 0 |
| "no row" pair spellings in model/ | 4 | 1 |

Regress after the fix (tree e0d8a0aad):

| Check | Exit |
| --- | --- |
| all 78 probes | 16 exit 0 (fixed rows: Q01 x3, Q09, Q20 x2, R27; test-strength probes that pass on the real tree); 62 exit 1 (open, decision, deferred, duplicate, not-a-defect rows), as expected |
| section tests + `tests/test_sweep_v2_*.py` (known failure deselected) | 0 (351 passed) |
| `quality_gate.py --checks code --base 930f567` | 0 |
| `quality_gate.py --checks imports` | 0 |
| size `git diff --numstat 4ba33b962...HEAD` (excluding RUN) | 57 lines (<= 800) |

Review: one mx-precise review, PASS, Low only (the scan regex catches the set-brace spelling only; it covers model/*.py, not subpackages). No mx-adversary: a constant consolidation in model arithmetic selection with identical membership, no money value, ordering or trust boundary changed.

Validator notes kept for the owner: the probe r4-bound-hidden-noqa pins line numbers and could pass with no fix (V2-R39 is invalid in any case); r4-ledger-registers-reexport matches single-line imports only.

Ledger line:
- V2-R27 agent=mx-scaffold fix-rounds=1 gates-first-pass=n (ruff format reflow on the first gate run)

Plain summary (refactoring): the owned engine has little copy-paste (0.34%) and its import boundaries hold. Most findings are dead public code with no caller (settings loader, schema manifest/bisect, tools telemetry, pro forma column, check_part, PAYMENT_RANKS), which needs an owner decision because the names are public; and a handful of rules written twice (LTM span, finance-lease rule, ellipsis cut, debt-adjustment type) that are Low. One Medium owned duplication was fixed. The Medium "DEBT ADJUSTMENT" literal in four non-owned modules goes to that section's owner.

## Kind 3: optimization — Blocked (round cap)

KIND_START = d6f16754d (the refactoring kind's final tree). Contract §5 thresholds: a timed gain needs >= 10% and >= 2x the larger IQR (K=5 after one warm-up); a deterministic work count needs >= 15%; score = Impact x Confidence / Risk >= 2.0 with Confidence >= 2. Every accepted change leaves a deterministic guard test, never a wall-clock assertion.

Four rounds were run. Lenses: Deterministic work counts, Memory, Test critical path, Offline latency. Every lens ran; timed lenses ran alone. Rounds 2–4 were confirm rounds on the fixed tree, and each found a new valid Medium. Round 4 found two, so the loop stopped at the round cap. Round 4's Medium rows were fixed and regressed; no further confirm round was run.

Counts (12 rows, V2-O01..O12):
- High 0.
- Medium 7, all fixed: O01, O02, O03, O08, O09, O10, O11.
- Low 3, all open: O06 and O07 (reviewer Lows from the V2-O03 reviews), and O12 (a latent walker gap, raised in the V2-O10 reviews).
- Info 2, both deferred: O04 (below the threshold, and Risk 5 because it is the trust boundary), and O05 (cross-section; the time is spent in non-owned validation code).
- Memory lens: clean (no allocation over 15%).
- Test critical path lens: clean for owned code.

Fixes (each with a test that failed first and a deterministic guard; outputs pinned against literals from the unfixed code):

| Row | Commit | Change | Guard (red -> green) |
| --- | --- | --- | --- |
| V2-O02 | 4b47fbae7 | `model/dates.py`: `iso_date` gets a bounded `lru_cache(4096)`, so each date string is parsed once | 50 parses -> 1 |
| V2-O01 | 40426d240 | `normalise` builds the model JSON schema once instead of twice | 2 builds -> 1 |
| V2-O03 | bf55d4a3f, 0609b1f1a | `too_deep` strips JSON strings with one possessive regex and loops over brackets only | 260,011 line events -> under 5,000; 1,000-case differential against the old algorithm. Round 2 kept memory flat: 25.7 MB -> ~1 KB at 200k chars |
| V2-O08 | 13c55f04c | `model_json_schema()` once per model class (bounded private cache, 64), used by `strict_copy` (still deep-copied), `marked_fields` and `normalise` | 5 generations -> 1; SHA-256 output pins; mutation guard over three models |
| V2-O09 | 79869b32e | `_Walker.fill` descends only into dict and list values | 11,208 calls -> 2,905 |
| V2-O11 | 682907562 | `exact_json` encodes strings and keys with json's own encoders, byte for byte as before | 18,268 dumps -> 505; fixture SHA-256 pinned |
| V2-O10 | 9dc0c618c | `marked_fields.visit` descends only into dict and list values | 10,558 visits -> 2,905; pre-fix 678-field FinancialReview digest pinned |

Production change: 60 lines in two files (`live/schema.py`, `model/dates.py`). Exact amounts, missing versus zero, units, periods, dates and source identities are untouched: every fix is pinned to the pre-fix output.

Size cap: V2-O10 took the kind to 917 lines against 800. The whole overflow was its 186-line guard test. As a reversible choice I kept the fix and compacted that test to 69 lines (214eb92eb, 6e760c5c4; test-only). The kind is now exactly 800. Kept: the work guard, the pinned digest and count, the scalar and container behaviour checks, and an exact toy visit count. A fresh mx-precise rerun all four mutants (dict-skip, item-skip, list-of-list-skip, whole fix reverted); each fails at least one test. It reported one Low: the toy cases were trimmed beyond the brief's list, with no loss of mutant sensitivity. Owner ruling (2026-12-03): the per-kind size cap is now 1,200 lines. Under it, V2-O10 would have fitted uncompacted (917), so the keep-or-revert question is moot and no row was held back by size.

Before / after (FinancialReview payload, 334 KB; K=5 after one warm-up; median and IQR; base 930f567 against final HEAD, same container, run alone):

| Measurement | Before (930f567) | After (HEAD) | Change |
| --- | --- | --- | --- |
| `normalise` x50 | 2131 ms (IQR 84) | 500 ms (IQR 24) | -77% |
| `marked_fields` x50 | 795 ms (IQR 75) | 273 ms (IQR 35) | -66% |
| `exact_json` (measured at fix time) | — | — | -53% |
| `_Walker.fill` calls | 11,208 | 2,905 | -74% |
| `marked_fields.visit` calls | 10,558 | 2,905 | -72% |
| `too_deep` peak memory at 200k chars in strings (first regex vs final) | 25.7 MB | ~1 KB | flat |

Regress on the final tree (6e760c5c4):

| Check | Exit |
| --- | --- |
| optimization probes | 7 exit 0 (fixed rows); `o1-lat-storable-walk` exits 1 (V2-O04, deferred), as expected |
| all 85 probes | 23 exit 0 (fixed rows and the test-strength probes that pass on the real tree), 62 exit 1 (open, decision, deferred, duplicate, not-a-defect), as expected |
| section tests + `tests/test_sweep_v2_*.py` (known failure deselected) | 0 (423 passed) |
| `quality_gate.py --checks code --base 930f567` | 0 (0 findings, 16 files, 1,300 lines) |
| `quality_gate.py --checks imports` | 0 |
| size `git diff --numstat d6f16754d...HEAD` (excluding RUN) | 800 (<= 800) |

Reviews:
- Every fix got one mx-precise review and one mx-adversary review, because `live/schema.py` is the model-output trust boundary and V2-O02 sits in model date arithmetic. No High or Medium reopened a fix.
- V2-O03's first fix grew memory on long strings (an adversary Low). Under contract §5 (zero regression on protected dimensions) it went to a second Sonnet round, which closed it.
- Reviewer Lows on the test gaps were closed with test-only commits, each failing its mutant: bbdd328e5 for V2-O08, and f0bb7304a for V2-O09.

Ledger lines (guard-strengthening and size-cap commits are test-only, not driven by a High or Medium finding, and are not counted as rounds):
- V2-O01 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- V2-O02 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- V2-O03 agent=mx-feature fix-rounds=2 gates-first-pass=y
- V2-O08 agent=mx-feature fix-rounds=1 gates-first-pass=n (unused noqa)
- V2-O09 agent=mx-feature fix-rounds=1 gates-first-pass=y
- V2-O10 agent=mx-feature fix-rounds=1 gates-first-pass=n (lint/format in the test)
- V2-O11 agent=mx-feature fix-rounds=1 gates-first-pass=n (E501)

Plain summary (optimization): checking a model's answer is about four times faster. Checking one FinancialReview answer 50 times took about 2.1 s and now takes 0.5 s. The cause was repeated work:
- the schema was rebuilt for every call;
- each date was parsed thousands of times;
- the text was walked one character at a time;
- every number and string leaf was visited although nothing there can change.

Every result is byte-identical to before and pinned by tests. Three small Lows remain open, and two Info items are deferred: one below the threshold, one in another section's code.

## Final tree

Final HEAD 6e760c5c4 (code), checked 2026-12-03T00:25–00:50Z.

| Check | Exit |
| --- | --- |
| section tests + `tests/test_sweep_v2_*.py` (known failure deselected) | 0 (423 passed, 19 deselected) |
| `tools/quality_gate.py --checks code --base 930f567` | 0 (0 findings, 16 changed files, 1,300 lines) |
| `tools/quality_gate.py --checks imports` | 0 |
| `tools/quality_gate.py --checks security --base 930f567` | 0 (0 findings) |
| `tests/test_repo_rules.py` | 0 (33 passed) |
| fast suite, 6 shards (`PYTEST_SHARD_TOTAL=6`, `tests proof/test_launcher.py`, known failures deselected) | shards 0 and 3: 0; shards 1, 2, 4 and 5: 1, with 1 failure each (4 in all, listed below); 16,064 passed |
| gitleaks | not run (not installed in this container) |
| protected diff (`docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json`) | empty |

The four shard failures fail the same way on the untouched base 930f567 (run in a scratch worktree). They are container-only (platform-only), outside the section, and unrelated to this branch:
- `tests/test_http_base.py::test_ipv6_uncompressed_bind_accepts_canonical_host_header` and `::test_ipv6_server_serves_requests_and_keeps_class_address_family_af_inet` fail with `OSError: [Errno 97] Address family not supported` because the container has no IPv6.
- `tests/test_update_library.py::test_update_library_preserves_prior_refusal_when_staging_cleanup_fails` and `::test_remove_folder_handles_symlinks_files_and_propagates_errors` fail because the container runs as root, so a removal the test expects to be refused succeeds.

Branch diff from base (code and tests, excluding RUN): 16 files, +1,009 / -43. Production files: `live/schema.py`, `model/_cells.py`, `model/dates.py`, `model/history.py`, `model/statements.py`.

Stop states:
- quality: Blocked (round cap). 3 Medium fixed.
- refactoring: Blocked (round cap; the 40-row cap was reached too). 1 Medium fixed.
- optimization: Blocked (round cap). 7 Medium fixed.

Owner decisions:
- quality: V2-Q02, Q04, Q05, Q21, Q22, Q27.
- refactoring: V2-R03, R05, R10, R11, R28, R31, R32, R33, R34, R35.
- optimization: none (the V2-O10 keep-or-revert question is moot under the 2026-12-03 cap of 1,200 lines).

Cross-section findings for other sections' owners:
- V2-Q02b (`contracts.py`).
- V2-Q36 (pre-existing, mostly cross-section, unvalidated).
- V2-R13, R14, R15.
- V2-R22 ("DEBT ADJUSTMENT" literal in four non-owned modules).
- V2-O05 (test time spent in non-owned validation).

Ledger lines, all kinds:
- V2-Q01 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- V2-Q20 agent=mx-scaffold fix-rounds=1 gates-first-pass=n
- V2-Q09 agent=mx-feature fix-rounds=1 gates-first-pass=n
- V2-R27 agent=mx-scaffold fix-rounds=1 gates-first-pass=n
- V2-O01 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- V2-O02 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- V2-O03 agent=mx-feature fix-rounds=2 gates-first-pass=y
- V2-O08 agent=mx-feature fix-rounds=1 gates-first-pass=n
- V2-O09 agent=mx-feature fix-rounds=1 gates-first-pass=y
- V2-O10 agent=mx-feature fix-rounds=1 gates-first-pass=n
- V2-O11 agent=mx-feature fix-rounds=1 gates-first-pass=n

Gaps: the container restarted three times. Each restart lost one running agent (validator o2, fixer O09, validator o4). Each was relaunched from its brief on a clean tree, and no work was lost.

Plain summary: across three kinds, 11 Medium defects in the owned engine code were fixed, each with a test that failed first and a review. The fixes cover a wrong fiscal year for 2000–2011 dates, a parser crash on huge numbers, a pro forma balance standing in for a reported one, one duplicated "no row" rule, and seven performance fixes that make model-answer checking about four times faster with byte-identical output. Nothing was merged and no PR was opened. The remaining items are Low or Info, owner decisions, or other sections' code.

Not verified: confidence-review, rewrite-tournament, `/sweep` and the pre-merge mx-architect review are not run by a section controller. Browser, slow and live tests were not run, and there is no display change. gitleaks is not installed here. The four shard failures were not run on a non-root, IPv6-enabled host, so file-permission and IPv6 behaviour there is unchecked. The GitHub reuse search does not apply (no new feature or module). Timings come from one container, with gains far above the noise. The `exact_json` gain was measured only at fix time.

Cap ruling (owner, 2026-12-03; per-kind size cap 1,200): checked against this section's register. No kind stopped Blocked (PR size); every kind stopped Blocked (round cap). No validated High or Medium row was left open for size, and no fix was reverted for size. Nothing was re-fixed; stop states are unchanged, and no new ledger lines.
