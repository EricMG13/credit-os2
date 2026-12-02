## Summary

Swarm loop sweep, section P15 (Signal AI, digests, issuers, filings, market, logos), refactoring kind on top of the quality fixes. Stop state: **Clean**. The round-4 confirm round on the final tree found nothing new, and no High or Medium row is open. Four Low rows are deferred, three of them to section P16. Behaviour is unchanged.

- **R-001** (`1e9288650`): `ai_pass.BATCH` now reads `ai_tries.FULL_BATCH`, so the full batch size of 20 has one source.
- **R-004** (`32abe6389`): `digests._run_one` has one exception handler instead of two that repeated the record-and-hold rule. The log texts and the order of effects are unchanged.
- **R-006** (`6b0185140`): the filings contact regex is built from `MAX_CONTACT` (200).
- **R-008** (`04edc437c`): import order in `ai_run.py` and `cli.py` (ruff I001).
- **R-009** (`3ec6407e3`): one helper produces the market refusal "today's market post is written already: story N", which was written out in three places.
- **R-010** (`1db003915`): `ai_ledger.OUTCOME_MAX = 80` names the outcome-text limit that was written as three bare `[:80]` slices. The cuts stay where they were; amounts, statuses and reservations are untouched.
- **R-011** (`cde5391bd`): one `sqlite3.OperationalError` test in `digests._run_one`.

Each fix began with a structural guard that failed on the parent tree, plus behaviour pins with hand-written expected values: `tests/test_sweep_p15_refactor_guards.py`, `tests/test_sweep_p15_digest_handlers.py` and `tests/test_sweep_p15_refactor_round3.py`. mx-adversary compared the ledger and digest changes against their parents and found 0 mismatches.

Deferred:
- R-002, R-003, R-005: cross-section P16 (month names, 500-id chunk loop, private imports from `store.py` and `api_settings.py`).
- R-007: unused `digest` parameter in `digestview._written` and `_issue`. The fix needs an edit of the read-only importer test `tests/test_signal_digest.py:607`.

## Pre-merge checklist (unchecked)

- [ ] Merge onto current `main` and rerun the section tests (own + importer lists in `report.md`) on the combined candidate
- [ ] `tests/test_sweep_p15_refactor_guards.py`, `tests/test_sweep_p15_digest_handlers.py` and `tests/test_sweep_p15_refactor_round3.py` pass on the candidate
- [ ] The probes of the fixed rows exit 0 (r1def-batch-limit-two-sources, r1dup-full-batch, r1def-contact-limit-literal, r1def-run-one-duplicate-handlers, r1ledg-import-order, rcdup-market-written-message, rcdup-outcome-80-limit, rcdef/rcdead-run-one-double-isinstance)
- [ ] `uv run python tools/quality_gate.py --checks code --base <merge base>` and `--checks imports` exit 0; `ruff check --config tools/ruff-gate.toml` passes on the owned files
- [ ] No overlap with section P16 edits to `digests.py`, `market.py`, `ai_call.py`, `ai_ledger.py`, `ai_pass.py`, `filings.py`, `ai_run.py` or `cli.py`
- [ ] P16 picks up R-002, R-003 and R-005, or the owner defers them; the owner decides R-007 (whether the importer test may change)
- [ ] `VERIFICATION.md` ledger lines are added at merge (see `report.md`, Refactoring)

## Gates (tree cde5391bd)

| Check | Exit | Result |
|---|---|---|
| Own tests + `tests/test_sweep_p15_*` | 0 | 268 passed |
| Importer tests | 0 | 1303 passed |
| `tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings |
| `tools/quality_gate.py --checks imports` | 0 | 0 findings |
| jscpd threshold 3, owned files | — | 0 clones (before: digests.py 1257-1265 clone) |
| ruff-gate, owned files | 0 | all checks passed (before: 2 I001) |
| Reviews | — | mx-precise approve (all); mx-adversary approve (R-004, R-010, R-011); mx-invariants approve (R-004) |

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update`, the mx-architect pre-merge review, `/code-review` and `/security-review` are coordinator steps at PR time and were not run in this cloud section session. The fast suite in six shards, `--checks security`, `tests/test_repo_rules.py` and gitleaks run once on the final tree (see `report.md`). There is no display change, so no browser or Impeccable check. No live or paid model call was made. The GitHub reuse search was skipped, because these are refactors of existing code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnAYPUdMmeMFdFuhhtW
