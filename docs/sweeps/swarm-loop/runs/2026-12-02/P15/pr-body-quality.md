## Summary

Swarm loop sweep, section P15 (Signal AI, digests, issuers, filings, market, logos), quality kind. Stop state: **Blocked (round cap)** — round 4 still found 4 new valid Low findings, so only the two validated Medium rows are fixed here.

- **Q-002** (`fix(P15): Q-002`, f6fdd2f11): one market series whose CSV is dated in year 0001 no longer aborts the whole daily market post; it becomes its own "Could not be read" row and the post goes out with the others (issuers spec ## 5).
- **Q-029** (`fix(P15): Q-029`, bf7842c6c): a malformed feed-declared logo address no longer aborts the logo pass; it is stored as that source's failure note (one-day retry applies), it is never fetched, and the other sources still get their icons (issuers spec ## 11).

Each fix starts with a failing test (`tests/test_sweep_p15_market_isolation.py`, `tests/test_sweep_p15_logo_isolation.py`). Register, rounds, probes and the answer key: `docs/sweeps/swarm-loop/runs/2026-12-02/P15/`. 25 Low/Info rows stay open and 7 rows wait on owner decisions (see `report.md`).

## Pre-merge checklist (unchecked)

- [ ] Rebase/merge onto current `main` and rerun the section tests (own + importer lists in `report.md`) on the combined candidate
- [ ] `tests/test_sweep_p15_market_isolation.py` and `tests/test_sweep_p15_logo_isolation.py` pass on the candidate
- [ ] Probes `q1host-market-year1-crash.probe` and `q3host-logo-declared-image-bad-url.probe` exit 0 on the candidate
- [ ] `uv run python tools/quality_gate.py --checks code --base <merge base>` and `--checks imports` exit 0
- [ ] No overlap with section P16 changes to `src/deploy_workflow/signal/` (P15 touched only `market.py` and `logos.py` here)
- [ ] Owner decisions Q-011, Q-021, Q-022, Q-023, Q-026, Q-027, Q-031 recorded or deferred
- [ ] `VERIFICATION.md` ledger lines added at merge (`Q-002 agent=mx-feature fix-rounds=1 gates-first-pass=y`, `Q-029 agent=mx-feature fix-rounds=1 gates-first-pass=n`)

## Gates (tree bf7842c6c)

| Check | Exit | Result |
|---|---|---|
| Own tests + `tests/test_sweep_p15_*` | 0 | 249 passed |
| Importer tests | 0 | 1303 passed |
| `tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings |
| `tools/quality_gate.py --checks imports` | 0 | 0 findings |
| Probe regression | — | 2 fixed probes exit 0; 38 open probes exit 1; none exit 99 |
| Reviews | — | mx-precise approve (Q-002, Q-029); mx-adversary approve (Q-029) |

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update`, the mx-architect pre-merge review, `/code-review` and `/security-review` (coordinator steps at PR time; skills not run in this cloud section session); the fast suite in six shards, `--checks security`, `tests/test_repo_rules.py` and gitleaks (run once on the final tree, see `report.md`); real-browser and Impeccable checks (no display change); live or paid model calls; GitHub reuse search (fixes in existing code).

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnAYPUdMmeMFdFuhhtW
