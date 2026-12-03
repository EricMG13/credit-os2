## Summary

Swarm loop sweep, section V5-financial, kind **optimization**. Base `738566800` (the refactoring kind's final tree). Stop state: **Clean**. Three rounds ran: round 1 used all four lenses, confirm 1 used work counts and memory, and confirm 2 used test critical path and latency. Confirm 2 found 0 new, and every valid row is fixed or closed below the contract threshold.

No figure, period, unit, id, message or public signature changes. Every fix was compared parent vs commit on real fixtures, and every output hash was identical.

- V5-O01: `validate_financial_review` checks each distinct review content once.
  - It uses a bounded `lru_cache(maxsize=4)` on the exact JSON text the function already produced.
  - In the promoted case, 200 validations of one review now run the checks once.
- V5-O05: identical review text is parsed once and shared, through the same kind of cache.
  - This works because the contracts are frozen.
  - Review parses in the promoted case fall from 363 to 95.
- V5-O03: the duplicate-row guard in `model_interface._Tables.row` uses a per-table id set.
  - 1,000 rows took 499,500 list visits; now there are none, and the guard is linear.
  - To clear an existing PLR0913 without noqa, two private signatures change: `row()`'s `references` folds into an `_Optional` evidence argument, and `canonical_tables._row` takes a `(table, identity)` key.
- V5-O04: `canonical_tables` replaces projected facts in place, so 38,469 superseded `Fact` objects are no longer kept alive.
  - tracemalloc peak falls from 308.1 MB to 190.3 MB, -38%.
- Combined effect: `canonical_tables` wall clock falls from 4.02 s to 2.88 s, -28%, beyond 2x the IQR.
  - The slowest section test is 12.6% faster, below the 15% bar, so no test-path gain is claimed.
- V5-O02 (a merged tree walk, 5.5%) is closed below the 15% threshold.

Records: `docs/sweeps/swarm-loop/runs/2026-12-02/V5/` (`register.md`, `rounds.md`, `report.md`, `probes/`).

## Checklist (unchecked; PR-specific)

- [ ] `tests/test_sweep_v5_validation_cache.py`, `test_sweep_v5_review_parse.py`, `test_sweep_v5_row_index.py` and `test_sweep_v5_projected_facts.py` pass on the combined candidate against current `main`. The projected-facts test takes about 40 s and must pass after other tests in one process.
- [ ] Probes exit 0 on the candidate: `o1workcounts-validate-repeat`, `oc-workcounts-find-book-reparse`, `q4ops-interface-row-quadratic`, `o1memory-projected-facts-copy`.
- [ ] No other open PR calls `model_interface._Tables.row(..., references=...)` or `canonical_tables._row(tables, table, identity, ...)` with the old private signatures. `narrative_projection.py`'s 5-argument `row()` calls still work.
- [ ] No other open PR mutates a `FinancialReview` or `FinancialBook` returned by `find_book` or `validated_book` (now a shared frozen parse), or patches callees of `validate_financial_review` without clearing `_validated` and `_parsed_review`.
- [ ] `canonical_tables` output for a retained run is byte-identical before and after (CP-8 and resume rely on it).
- [ ] `uv run python tools/quality_gate.py --checks code --base <merge base>`, `--checks imports` and `--checks security` exit 0.
- [ ] `git diff BASE...HEAD -- docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json` is empty.
- [ ] Ledger lines from `report.md` are written into `VERIFICATION.md` at merge (coordinator).

## Gates

| Command | Exit |
|---|---|
| own tests + sweep tests (472 passed, tree `4bca74479`) | 0 |
| importer tests (27 passed, 8 deselected) | 0 |
| `tools/quality_gate.py --checks code / imports / security --base 930f567` (0 findings) | 0 / 0 / 0 |
| `tests/test_repo_rules.py` (33 passed) | 0 |
| fast suite, 6 shards: 16,061 passed. The 4 failures also fail at BASE in this root, no-IPv6 container. | 1 (pre-existing) |
| PR size 366 lines from `738566800` (cap 1,200, RUN excluded) | 0 |

Not verified:
- Steps not run in this cloud section session: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update`, the pre-merge review (`mx-architect`), and `/code-review` and `/security-review` on a PR.
- The slow, live and browser suites were not run, and gitleaks was not run because the CLI is absent.
- Memory and latency were measured on one captured offline fixture.
- The retained size of the two caches at real issuer size is an estimate (about 5.35x the review JSON per parsed entry, up to 4 entries).
- Free-threaded Python was not run.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnBox8F5PmUyGSYSzGY
