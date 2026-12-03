# P16-signal-core swarm loop report

Section: P16-signal-core. Base: `930f567249b07567f03f48ef0c69762736ffe98c`. Branch: `claude/swarm-p16`.
Recorded start (UTC): 2026-12-02T20:37:56Z. Wall-clock limit: 8 hours from start.
Controller: cloud session; model checked not Fable (Opus). uv 0.12.5 (pip install; `/usr/local/bin/uv` placed first on PATH because `~/.local/bin/uv` is 0.11.32).

## Baseline (untouched base)

| Command | Exit | Result |
|---|---|---|
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" <60 own test files>` | 0 | 1681 passed, 119.8 s |
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" <23 importer test files>` | 0 | 761 passed, 2 skipped (test_auth_gate.py:451, :540, case-sensitive filesystem), 82.5 s |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings, 0 changed files |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |

Baseline reds: none. The two importer skips are platform skips (case-sensitive filesystem), not failures; not registered as defects.

Own tests (60): every `tests/test_signal_*.py` except P15's eight, `test_signal_fetch.py` and `test_signal_identity.py` (listed by the brief as importer, read-only), plus `test_auth_admin_signal.py`, `test_auth_signal_migration.py`.

## Kind 1: quality — Blocked (round cap)

Answer key: `features.csv` (82 features F01-F82, 11 written exclusions X01-X11) and `tests.csv` (738 rows) frozen at
`ac6d2a2b8`, reviewed by a fresh mx-precise before freezing (44 rows corrected to code-only where the cited oracle did not
state the value). Unmapped entry points: 0 (every `_ROUTES` entry, the api_groups/api_admin/api_settings routes and the
CLI groups users/sources/topics/ingest/stories/threads/comments/groups map to a feature or a written exclusion).
`git diff ac6d2a2b8 -- RUN/features.csv RUN/tests.csv` is empty on the final quality tree.

Find loop: 4 rounds (cap). All 7 lenses ran (Execute, Inventory, Journeys, Hostile input and permissions in rounds 1
and 3; Data and ordering, Operations, Test strength in rounds 2 and 4). Round 4 still produced new valid rows, so the
loop stopped at the cap; per contract only the validated High and Medium rows were fixed.

Counts (register rows Q01-Q27): valid 16 (High 0, Medium 2, Low 11, Info 3); needs-decision 8; cross-section 1;
not-a-defect 2 (validator-invalid). Fixed 2 (Q11, Q22). Open 14 (all Low or Info; not fixed because of the round cap).
Invalid findings not given a row beyond Q12/Q21: 2 q4test sub-gaps (killed by existing tests).

| Row | Status | Commit | Ledger line |
|---|---|---|---|
| Q22 identity.clean_name keeps ZWNJ/ZWJ | fixed | b08f7314c | `Q22 agent=mx-feature fix-rounds=1 gates-first-pass=n` |
| Q11 digest In Signal switch | fixed | 7f0cf230a | `Q11 agent=mx-feature fix-rounds=1 gates-first-pass=n` |

Reviews: Q22 mx-precise pass, mx-adversary (identity is a trust boundary) no High/Medium; Q11 mx-precise pass.

Gates after fixes (tree 7f0cf230a):
| Command | Exit | Result |
|---|---|---|
| section own tests + `tests/test_sweep_p16_*.py` | 0 | 1692 passed |
| section importer tests | 0 | 761 passed, 2 skipped |
| `tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings, 5 files |
| `tools/quality_gate.py --checks imports` | 0 | 0 findings |
| every probe in RUN/probes | as expected | fixed rows exit 0; open/decision rows exit 1; Info gap probes exit 0 |

Kind diff size (excluding RUN, locks): 109 lines (cap 800).

Decisions for the owner (register status `decision`): Q06 feed titles/links with format characters or spaces; Q07 any
writer can self-add to an invited group (Medium if ruled against); Q08 dot-segment URL spellings (an existing test pins
two sources); Q13 admin approve/pause bypass the proposal-revision guard (Medium; an existing test pins approve 200);
Q14 source id reuse (an existing test pins reuse); Q16 removing a source resurfaces other sources' folded items;
Q19 second notification switch: implement "pin to the top" (spec §5.9) or amend the spec to the desktop hand-off;
Q23 failed-check reasons show the resolved private address to signed-in readers.

Cross-section: Q20 (`cli.py` `ingest --loop` first-pass Ctrl-C traceback) -> P15. Review follow-ups outside OWNED:
`web/src/pages/signal/DigestPage.tsx:235-241` (with the digest switch off and the card outside the For-you window the
page no longer marks the issue read; web code); `accounts/store.py:449` exact-name uniqueness vs folded reserved check
(accounts).

Open Low/Info rows left for a later batch: Q01, Q02, Q03, Q04, Q05, Q09, Q10, Q15, Q17, Q18, Q24, Q25, Q26, Q27.

Evidence gaps: no browser or Impeccable run for the Q11 rail-mark change (analyst-visible); hashes in the register
include this container's uv deprecation line; the find loop did not converge.

## Kind 2: refactoring — Blocked (round cap)

Kind start `0cb699d9c` (final quality tree). Lenses: Ledger reconciliation, Defects, Duplicated truth, Dead and
unreachable (round 1); Complexity, Boundaries (round 2, clean). The find loop broke after round 2 (new = 0, every lens
run). Confirm round 3 found Q33 (introduced by the Q30 fix) and restarted the loop; confirm round 4 found Q36
(introduced by the Q35 round-2 fix). Round 4 is the cap, so the kind stops Blocked (round cap). Round 5 was run past the
cap before the controller applied it (new = 0, 2 findings invalid); it is evidence only and nothing from it was fixed.

Counts (register rows Q28-Q36): valid 5 (High 0, Medium 1, Low 3, Info 1); needs-decision 3 (Q28, Q32, Q34);
cross-section 1 (Q29 -> P15, Medium). Fixed 5 (Q30, Q31, Q33, Q35, Q36). Invalid findings with no row: 3 (round 4
r4dup; round 5 r5dup x2). Q35 came from the Q31 adversary review, not from a finder.

| Row | Status | Commits | Ledger line |
|---|---|---|---|
| Q30 feed encoding name echoed unbounded into the check reason and snapshot (Medium) | fixed | 277215cad | `Q30 agent=mx-feature fix-rounds=1 gates-first-pass=n` |
| Q31 ingest dropped a 304's replacement validators (Low) | fixed | 13fe38ac7, ab47fa5e8 | `Q31 agent=mx-feature fix-rounds=2 gates-first-pass=n` |
| Q33 error-text bound defined twice (Info) | fixed | 122bd6c2e, ba18611e0 | `Q33 agent=mx-scaffold fix-rounds=2 gates-first-pass=n` |
| Q35 a bare/`*`-led ETag stored and sent back as `If-None-Match: *` (Low) | fixed | 07daa3175, 74ba9a69e, 5f554732f | `Q35 agent=mx-feature fix-rounds=2 gates-first-pass=n` |
| Q36 `_is_star` split inside quotes, dropping legal tags such as `"a,*b"` (Low) | fixed | 44e213fe7 | `Q36 agent=mx-feature fix-rounds=1 gates-first-pass=y` |

Fix rounds above count every round; every round after the first fixed a review Low (no High or Medium was raised by
any review). Reviews: every fix had mx-precise; Q30, Q31, Q33, Q35, Q36 (fetch/ingest are trust-boundary and ordering
code) also had mx-adversary. No review raised a High or Medium.

Measurements (before -> after):
| Measure | Before | After (f5a4a6df3) |
|---|---|---|
| Q30 probe: stored check reason / snapshot bytes for a 1.9M-char encoding name | 1,900,059 chars / 5,704,885 bytes (budget 2,883,584) | 241 chars / 5,431 bytes |
| jscpd OWNED, min-tokens 30 / min-lines 4 (before = after Q30, before Q33) | 11 clones, 62 lines | 10 clones, 57 lines |
| jscpd OWNED, threshold 3 (gate) | 0 clones | 0 clones |
| ruff-gate on OWNED (max-complexity 15) | all pass | all pass |
| lint-imports | 5 kept | 5 kept |
| definitions of the 200-char error bound | 2 (fetch.py, feeds.py) | 1 (texts.short_error) |

Gates (tree f5a4a6df3):
| Command | Exit | Result |
|---|---|---|
| section own tests + `tests/test_sweep_p16_*.py` | 0 | 1748 passed |
| section importer tests | 0 | 761 passed, 2 skipped |
| `tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings, 14 files, 732 lines |
| `tools/quality_gate.py --checks imports --base 930f567` | 0 | 0 findings |
| every probe in RUN/probes | as expected | all 36 quality probes unchanged; refactoring fixed rows exit 0; decision rows Q28, Q32, Q34 exit 1; r3dup-copies exits 1 by its own AttributeError (probe defect, Q33 checks); r4defect exit 0; r5dup probes exit 1 (invalid, structural count) |

Kind diff size (excluding RUN, locks): 430 lines (cap 800).

Decisions for the owner: Q28 the joiner-aware name cleaners (identity vs groups) differ on purpose or should be one;
Q32 `feeds.parse_feed` is used only by tests (remove or keep as API); Q34 a focused older thread makes the group page say
"Showing the latest 31 of 40 threads" (wording).

Cross-section: Q29 (P15, Medium): `issuers.py:318` `plain_text` refuses a `created_by` holding ZWNJ/ZWJ, which the Q22
quality fix now lets through `identity.clean_name`.

Unfixed review Lows (round cap), all needing a non-compliant feed server: Q35 (a) a `*` after a closing quote with no
comma (`"a" *`, `",*"*`) is still stored and sent, and Go's net/http reads it as the wildcard; the measured fix is to
refuse a value with any `*` outside double quotes; (b) values with an odd number of quotes keep a trailing `*`;
(c) the import path and run_due's catch-all copy the raw stored validator pair (no observable effect). Q35 residual: a
304 whose ETag contradicts the tag sent, racing a capped pass, can strand waiting entries. Pre-existing: a non-date
Last-Modified is stored and sent back (fetch checks printable text and length only).

Evidence gaps: fakes only (no real feed server, no network); interleavings simulated in one process, not two OS
processes; the Go comparison used the local Go standard library in-process; no browser check (no analyst-visible
change in this kind: refusal and check-reason texts keep their meaning and are bounded as before).

## Kind 3: optimization — Clean

Kind start `74d8a7e51` (final refactoring tree). One finder measured at a time (sequential; no concurrent suites during timed
runs). Lenses: test critical path, offline latency, memory, deterministic work counts. Round 1 ran all four; round 2 re-measured
work counts on the Q37 tree; confirm round 3 ran all four on the final tree d852771a1 with a regression check against the kind
start and found new = 0.

Candidates (CONTRACT §5 scoring, score = Impact x Confidence / Risk):
| Candidate | Measure | Before | After (trial or fix) | Gain | I/C/R = score | Verdict |
|---|---|---|---|---|---|---|
| Q37 batch topic names and other sources per card load | SQL statements, 400 stories: snapshot fmt1 / fmt2 / feed page | 805 / 879 / 34 | 525 / 599 / 5 | -34.8% / -31.9% / -85% | 4/3/2 = 6.0 | fixed 0eca2f58d, 973f4c7e0 |
| Q39 read each group rule once per build | thread_rules reads per group; SQL fmt1 / fmt2 (on the Q37 tree) | 124; 525 / 599 | 3; 404 / 478 | -97%; -23% / -20% | 3/3/3 = 3.0 | fixed d852771a1 |
| Q38 WAL synchronous=NORMAL | ingest.run_due 8x40 median ms | 129.6-205.5 (IQR up to 32) | 50.0-62.0 (IQR <= 6.8) | 57-74% | 5/3/5 = 3.0 | needs-decision (durability) |
| O-test-1 cache store.canonical_url | one test, median s (K=5) | 10.71 (IQR 0.02) | 10.08 (IQR ~0.06) | 5.9% (0.4% of batch) | 1/3/3 = 1.0 | below threshold |
| O-count-2 on the base tree | SQL fmt2 | 879 | 762 | 13.3% | 3/2/3 = 2.0 | below 15% there; re-measured as Q39 |
| O-count-3 preload thread stories | SQL fmt1 / fmt2; cards loaded at 900 threads | 525 / 599; 186 | 440 / 456; 900 | -16% / -24%; +384% cards | 3/3/4 = 2.25 | rejected as trialled (hidden unbounded work); a capped variant is unmeasured |
| feeds.parse streaming (iterparse) | peak bytes | 1,412,195 | not trialled | unmeasured | - | not pursued (touches the DTD refusal, Risk 5) |

Guards (deterministic, no wall clock): `tests/test_sweep_p16_card_queries.py` (feed page <= 6 statements at every size; snapshot
growth 0; crosses the 500-id chunk), `tests/test_sweep_p16_rule_reads.py` (<= 3 thread_rules reads per group per build; write
paths read the store; the memo resets between builds).

Regression check on the final tree vs 74d8a7e51: SQL per snapshot 805/879 -> 404/478, feed page 34 -> 5, other routes unchanged;
22 output digests identical; snapshot and feed timings equal or faster (K=25 alternating pairs); ingest timing within IQR; memory:
snapshot retained -1 to -2%, group_view.build retained +4.2 KB (+3.1%), ingest.run_due retained +4.5 KB (+5-6%), both below the 15%
retained-heap bar and under 10 KiB, cause not traced.

| Row | Status | Commits | Ledger line |
|---|---|---|---|
| Q37 | fixed | 0eca2f58d, 61b986089 (test), 973f4c7e0 (round 2: the final-tree security gate found bandit B608 13 vs 12 in feedview.py) | `Q37 agent=mx-feature fix-rounds=2 gates-first-pass=n` |
| Q39 | fixed | d852771a1, 9c0c52311 (test) | `Q39 agent=mx-feature fix-rounds=1 gates-first-pass=y` |

Reviews: Q37 (both rounds) and Q39 each had mx-precise (pass; Lows only, all in the new guard tests, fixed test-only). No mx-adversary: both
are read-path query batching with byte-identical output; Q39's reviewer listed every write path (threads.py:121, 234, 377) and
confirmed each still reads the store through the default reader.

Kind diff size (excluding RUN, locks): 446 lines (cap 1,200 under the owner ruling of 2026-12-03, relayed by the coordinator;
800 when the sweep started). No P16 row was held back by size in any kind, so the ruling changed nothing here.

Decision for the owner: Q38 (synchronous=NORMAL store-wide; an ingest-only setting is unmeasured).
Cross-section: P15 `issuers.add_issuer` dominates the slowest own test (cProfile: `_unclaimed` recomputes `tokens` 91.7k calls;
`_link_source` re-canonicalises every source); unmeasured as a change.

Evidence gaps: container fsync and timings only (no SSD or Work PC); counts measured on seeded fixtures (400 stories, up to 3
groups, 900 threads), not live data; no browser check (API output byte-identical on the probe fixtures).

## Final tree (f8bf117ac; product code as of 973f4c7e0)

| Command | Exit | Result |
|---|---|---|
| section own tests + `tests/test_sweep_p16_*.py` | 1 | 1758 passed, 1 failed: Q40 (pre-existing, fails on BASE with the same saved Hypothesis example) |
| section importer tests | 0 | 761 passed, 2 skipped |
| `tests/test_repo_rules.py` | 0 | 33 passed |
| fast suite shard 0 (`PYTEST_SHARD_INDEX=0 PYTEST_SHARD_TOTAL=6`, markers `not live and not browser and not slow`, `tests proof/test_launcher.py`, known failures deselected) | 1 | 2609 passed, 1 skipped, 1 failed: Q40 |
| shard 1 | 1 | 2686 passed, 4 skipped, 1 failed: `tests/test_update_library.py::test_update_library_preserves_prior_refusal_when_staging_cleanup_fails` (platform-only) |
| shard 2 | 1 | 2711 passed, 3 skipped, 1 failed: `tests/test_http_base.py::test_ipv6_uncompressed_bind_accepts_canonical_host_header` (platform-only) |
| shard 3 | 0 | 2625 passed, 2 skipped |
| shard 4 | 1 | 2632 passed, 4 skipped, 1 failed: `tests/test_update_library.py::test_remove_folder_handles_symlinks_files_and_propagates_errors` (platform-only) |
| shard 5 | 1 | 2779 passed, 1 failed: `tests/test_http_base.py::test_ipv6_server_serves_requests_and_keeps_class_address_family_af_inet` (platform-only) |
| `tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings, 19 files, 1371 lines |
| `tools/quality_gate.py --checks imports --base 930f567` | 0 | 0 findings |
| `tools/quality_gate.py --checks security --base 930f567` | 0 | 0 findings (it found bandit B608 13 vs 12 in feedview.py on the first final-tree run; fixed as Q37 round 2) |
| `bash tools/gitleaks_tracked.sh` | not run | gitleaks is not installed in this container (no network to fetch it) |
| `git diff 930f567...HEAD -- docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json` | - | empty |

Platform-only failures (no register row: the 40-row cap is reached): the four non-Signal failures above fail identically with
BASE's product code. The two `test_update_library.py` tests expect permission errors that root never gets (this container runs
as uid 0: "DID NOT RAISE OSError", "assert 'Could not remove staging' in ''"); the two `test_http_base.py` tests need IPv6, which this
container lacks ("[Errno 97] Address family not supported by protocol"). None touches P16 code.

Q40 (pre-existing, open): `tests/test_signal_group_bounds.py::test_identical_groups_get_the_same_floor_whatever_their_names_sort_to`
fails with a Hypothesis example found in this container (count=4, per_group=3, 176-character notes, extra=2849: delivered thread
counts 2 and 0). It fails with the product code of BASE, the optimization kind start and every later revision checked. CI starts
without this container's example database, so it passes there unless it draws the same case. Not fixed: the quality kind had
stopped and the row cap is reached.

Kind diff sizes (excluding RUN, locks): quality 109, refactoring 430, optimization 446; whole branch vs BASE 985 lines.

## Stop states

| Kind | Stop state | Rows | Fixed | Decisions | Open |
|---|---|---|---|---|---|
| quality | Blocked (round cap) | Q01-Q27 | 2 (Q11, Q22) | 8 | 14 Low/Info; Q20 deferred to P15; Q40 (found by the final-tree check, pre-existing) |
| refactoring | Blocked (round cap) | Q28-Q36 | 5 (Q30, Q31, Q33, Q35, Q36) | 3 | 0 rows; review Lows on Q35 recorded; Q29 deferred to P15 |
| optimization | Clean | Q37-Q39 | 2 (Q37, Q39) | 1 (Q38) | 0 |

Ledger lines (for VERIFICATION.md at merge; the coordinator writes them):
`Q22 agent=mx-feature fix-rounds=1 gates-first-pass=n`
`Q11 agent=mx-feature fix-rounds=1 gates-first-pass=n`
`Q30 agent=mx-feature fix-rounds=1 gates-first-pass=n`
`Q31 agent=mx-feature fix-rounds=2 gates-first-pass=n`
`Q33 agent=mx-scaffold fix-rounds=2 gates-first-pass=n`
`Q35 agent=mx-feature fix-rounds=2 gates-first-pass=n`
`Q36 agent=mx-feature fix-rounds=1 gates-first-pass=y`
`Q37 agent=mx-feature fix-rounds=2 gates-first-pass=n`
`Q39 agent=mx-feature fix-rounds=1 gates-first-pass=y`

Wall clock: start 2026-12-02T20:37:56Z; records closed about 2026-12-03T01:55Z (inside the 8-hour limit). Rows: 40 of 40.

Not verified: confidence-review, rewrite-tournament, /sweep refactoring discover changed-update, the pre-merge review
(mx-architect), /code-review and /security-review were not run in this cloud section (coordinator steps; fetch/ingest/identity are
trust-boundary code, so /security-review applies); gitleaks (not installed); no browser or Impeccable run for the Q11 rail-mark
change or any Signal page; behaviour against real feed servers (fakes only, no network); interleavings simulated in one process;
timings are this container's only; Q40 left open; 14 quality Low/Info rows and the Q35 review Lows left open by the round caps;
refactoring round 5 ran past the 4-round cap (evidence only); the security gate was first run on the final tree, not per kind.
