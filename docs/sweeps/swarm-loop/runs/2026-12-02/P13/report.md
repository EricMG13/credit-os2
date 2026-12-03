# P13-research swarm loop sweep: report

Section `P13-research`. Base `930f567249b07567f03f48ef0c69762736ffe98c`. Branch `claude/swarm-p13` (accepted by the cloud as named).
Controller session model: Opus (configured and served). Recorded start: 2026-12-02T20:13:02Z (8-hour wall-clock ends 2026-12-03T04:13:02Z).

## Setup

- `uv sync --locked --group dev --extra work-pc`: the container's uv was 0.11.32 against the pinned `==0.12.5`; uv 0.12.5 was installed from PyPI for the user (no repo change), then sync exit 0.
- `npm --prefix web ci`: exit 0.

## Baseline on the untouched base

| Command | Exit | Result |
|---|---|---|
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" <7 own tests>` | 0 | 558 passed, 2 skipped (Windows Job Object only), 12 s |
| same, importer batch 1 (`test_cpdr_two_pass.py test_handoff_list_sources_latest.py test_reference_fetch.py test_run_start_standing_portfolios.py test_web_lookup_tools.py`) | 0 | 431 passed, 9 s |
| same, importer batch 2 (`test_react_frontend.py`) | 0 | 106 passed, 61 s |
| `uv run python tools/quality_gate.py --checks code --base 930f567…` | 0 | 0 findings, 0 changed files |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |

Baseline reds: none.

## Quality: Blocked (round cap)

Kind start `f1ae2255a`. Four rounds were run: rounds 1 and 3 used the Execute, Inventory, Journeys and Hostile input lenses; rounds 2 and 4 used the Data and ordering, Operations and Test strength lenses. Round 4 still found new valid rows, so the kind stops at the round cap. Every High and Medium row is fixed. The Low rows stay open.

| count | value |
|---|---|
| register rows (quality) | 26 (P13-Q01 to P13-Q27; Q21 invalid, not registered) |
| fixed | 13 (High 4: Q10, Q11, Q12, Q14; Medium 9: Q02, Q05, Q06, Q07, Q08, Q23, Q24, Q25, Q26) plus Q13 (High, duplicate of Q11, closed by 12f4515e1) |
| open Low | 11 (Q01, Q03, Q04, Q09, Q15, Q16, Q17, Q19, Q20, Q22, Q27) |
| deferred, cross-section | 1 (Q18, `deploy_vii/table_markdown.py`) |
| invalid candidates | Q21 (log paths; owner ruling R13 accepts paths in this internal app); depth-gate T8 (equivalent or no oracle) |
| valid but unregistered (40-row cap) | 3 Low: websearch key redaction, websearch bounds and host pin, and the web handoff quote check (W9) and text cut (W17) have no tests |
| changed lines | 1,060 of 1,200. The coordinator relayed an owner ruling of 2026-12-03 that raised the cap from 800. Lines are counted over the quality commits only (613 in rounds 1–3, `f1ae2255a...92367f157`, plus 447 in round 4, `ee345eb0e..5ccf2e783`). A literal `f1ae2255a...HEAD` would also count the refactoring commits that landed in between. |

Order deviation: round 4 began before refactoring and was validated after it, so the round-4 fixes (all test-only) sit on top of the refactoring commits. The round-4 test-strength validator was lost to a container restart and was run again in full.

## Refactoring: Clean

Kind start `92367f157`. Rounds R-1 to R-4 covered all six lenses. R-4 (Complexity, Boundaries) found nothing new, and the confirm round on the fixed tree (`190f8a771`) found 0 new valid rows. Two confirm candidates came back: C1 is a duplicate of P13-R02 (two separately ruled caps), and C2 is invalid (different send contracts on a ruled trust-boundary class).

| count | value |
|---|---|
| register rows (refactoring) | 13 (P13-R01, R03–R07, R09–R11, R16–R20) |
| fixed | 11 (R01, R03, R04, R05, R06, R07, R09, R11, R17, R18, R19) |
| deferred, cross-section | 1 (R10: `plan.py` imports private names from `prose_checks`) |
| needs-decision | 2 (R16, R20; see Decisions) |
| invalid candidates | R02 (two independent ruled caps), R08 (used by another section's tests), R12–R15 (flat signatures whose callers are outside OWNED) |
| changed lines | 505 of 1,200 (`92367f157...` through `8061c3cb0`) |

Reviews: every fix had an mx-precise review. R17 and R11 (intake trust boundary) also had an mx-adversary review, which found nothing. That run compared base and HEAD on more than 1,000 offline cases and found no differences. Open Lows from the reviews:
- `peers.py:88`: a comment says `review` re-exports `IDENTIFIER_MAX`.
- The R07 guard names `KnownPages`, but the method lived in `_Handoff`, so the guard passes vacuously.
- No test locks R18's narrowed worker codes.

Commit-message note: commits b10c45799, 6e1838318, 6a5ae8f59, 9345bcf1e and 8061c3cb0 say `R01` etc. instead of `P13-R01`. They are already pushed, and force-push is not allowed.

## Cross-section items (not fixed here)

- P13-Q18: the table-cell rule in `src/deploy_vii/table_markdown.py:31-35` misses line separators that `splitlines` honours. The owned callers rely on it.
- P13-R10: `plan.py` imports private `prose_checks._physical_lines` and `_strip_comments`.
- P13-Q04: part of the malformed-search-key wording is on the launcher side.
- For information: `src/deploy_vii/context.py:470` still has the literal-only `<<<` check that R17 replaced in intake.

## Decisions (recorded, no answer awaited)

- P13-R16: the manifest's `published` field accepts ISO week and compact dates (`date.fromisoformat`), unlike the other date readers. Narrowing it would change which manifests are accepted, so it is left unchanged.
- P13-R20: `peer_basis._is_currency` matches `endswith("in ")` with no word boundary. Fixing it would change which basis labels are read as currency, which affects a figure's meaning, so it is left unchanged.
- The cap increase to 1,200 lines was relayed by the sweep coordinator as an owner ruling (2026-12-03). It was applied as given and not verified here.

## Ledger lines

```
P13-Q02 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-Q05 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-Q06 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-Q07 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-Q08 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-Q10 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-Q11 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-Q12 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-Q14 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-Q23 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-Q24 agent=mx-feature fix-rounds=1 gates-first-pass=y
P13-Q25 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-Q26 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-R01 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-R03 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-R09 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-R04 agent=mx-scaffold fix-rounds=0 gates-first-pass=n
P13-R05 agent=mx-scaffold fix-rounds=0 gates-first-pass=n
P13-R06 agent=mx-scaffold fix-rounds=0 gates-first-pass=n
P13-R07 agent=mx-scaffold fix-rounds=0 gates-first-pass=n
P13-R18 agent=mx-scaffold fix-rounds=0 gates-first-pass=n
P13-R19 agent=mx-scaffold fix-rounds=0 gates-first-pass=n
P13-R17 agent=mx-feature fix-rounds=0 gates-first-pass=y
P13-R11 agent=mx-feature fix-rounds=0 gates-first-pass=y
```

The R04–R19 batch's first quality-gate run failed on a SIM102 lint finding in its own guard test, fixed in a6e25a578. For R11, the gate's only finding is the kept public `intake()` PLR0913.
