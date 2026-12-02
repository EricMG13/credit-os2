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
