## Summary

Swarm loop sweep, section V5-financial, kind **refactoring**. Base `b4c4d1b33` (the quality kind's tree). Stop state: **Blocked (PR size)**. The find loop ended cleanly with 0 new in round 4, but six valid Low/Info rows did not fit under the 800-line cap.

- 7 rows fixed, plus V5-Q01 closed by its root-cause row:
  - V5-R04/Q01: one `outflow_amount` helper replaces 9 sign-flip copies. A known zero outflow is now an unsigned `0`, not `-0`.
  - V5-R01/R02: `find_book` / `validated_book` replace the review-validation and book-lookup prologue at 11 sites. An unknown book now raises `ValueError` instead of `StopIteration`.
  - V5-R03: one audit-basis warning helper and prefix constant.
  - V5-R07, V5-R08: `book_issues` and `_identity_issues` are split into ordered helpers with byte-identical output.
  - V5-R05: dead currency clause removed.
- Measured on the owned files: jscpd 8 clones / 78 lines → 4 / 35; ruff-gate 68 → 56 errors.
- No public signature changed. No figure, period, unit or route changed beyond the two intended defect fixes above.
- Open:
  - 6 rows parked for the size cap: V5-R09, R10, R14, R15, R16, R17.
  - 3 owner decisions: V5-R06 uncalled recompute validators; V5-R11 and V5-R12, a rule against private imports.
  - 2 cross-section rows: V5-R13, V5-R18.

Records: `docs/sweeps/swarm-loop/runs/2026-12-02/V5/` (`register.md`, `rounds.md`, `report.md`, `probes/`).

## Checklist (unchecked; PR-specific)

- [ ] `tests/test_sweep_v5_*.py` plus the own and importer section tests pass on the combined candidate against current `main`
- [ ] Probes exit 0 on the candidate: `r1dup-validated-book-prologue`, `r1defects-book-prologue-copies`, `r1defects-unknown-book-escapes`, `r1defects-outflow-copies-zero`, `r1defects-outflow-copies-disagree`, `q1inv-negative-zero-outflow`, `q1inv-negative-zero-reconciliation`, `r1dup-audit-basis-warn`, `r1ledger-dead-currency-clause`, `r1dead-cash-bridge-currency-clause`, `r2complexity-book-issues`, `r2complexity-identity-issues`
- [ ] `uv run ruff check --config tools/ruff-gate.toml` reports no C901/PLR091x for `financial_validation.py` and `statement_validation.py`
- [ ] `uv run python tools/quality_gate.py --checks code --base <merge base>` and `--checks imports` exit 0
- [ ] No other open PR still calls `statement_validation._identity_issues`'s old body, `financial_validation.book_issues` internals, or expects `StopIteration` for an unknown book id (`financial_workflow.py:2658` and `table_markdown.py:137` catch both)
- [ ] CP-8 / resume on a retained run made before this PR is unaffected by the `-0` → `0` change and the 15 changed zero-outflow `computation_id`s
- [ ] `git diff BASE...HEAD -- docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json` is empty
- [ ] Ledger lines from `report.md` written into `VERIFICATION.md` at merge (coordinator)
- [ ] Owner decisions V5-R06, V5-R11/R12 recorded

## Gates

| Command | Exit |
|---|---|
| own tests + new sweep tests (454 passed) | 0 |
| importer tests (27 passed, 8 deselected) | 0 |
| `tools/quality_gate.py --checks code --base 930f567` (0 findings, 34 files) | 0 |
| `tools/quality_gate.py --checks imports` | 0 |
| PR size 773 lines from `b4c4d1b33` (cap 800, RUN excluded) | 0 |

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update` and the pre-merge review (`mx-architect`) were not run in this cloud section session; the slow suite and the browser were not run; no fixture exercises real `audit_basis_explanations` selection (V5-R03 was characterised with `annual_warning` patched); CP-8 on a pre-change retained run was not exercised; the full fast suite in six shards runs once on the final tree (see `report.md`).

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnBox8F5PmUyGSYSzGY
