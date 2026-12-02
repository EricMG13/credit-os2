# Refactoring sweep report · 2 December 2026

| Item / Check | Scope / Identity | Result |
|---|---|---|
| Base and tree | `0a5bc8ffc` (= origin/main) → `claude/sweep-prepare-30b072` | Comparison base `7ec20130b`, 649 commits unswept |
| Rows | [register.md](register.md) | Fixed 9 (R-02–R-10; R-10 from /code-review). Decision 1 (R-01). Deferred 6. Not-a-defect 2 |
| Whole-range gate | `quality_gate.py --checks code --base 7ec20130b` | 6 findings at start (10 once R-02 sees ranges) → 0 |
| Gates | candidate | Quality gate code/imports/security, 2,076 targeted pytest, Vitest 11,291 (8 shards), web lint/format/types/unused/Fallow 3.51.0/duplication/build/scripts/file gates, gitleaks: all exit 0 |
| Fidelity | CP-1A, CP-2D, CP-2G, CP-3C, CP-4 leads | 85 renders identical base vs candidate; proof:connected Chrome + Edge; Impeccable identical base vs candidate (7 pre-existing) |
| Reviews | per task | `mx-precise` PASS ×5; `mx-adversary` PASS on spend code (T2, T3); pre-merge `mx-architect` (Fable 5.2) PASS, 3 Low fixed |

Each task's ledger line is in `VERIFICATION.md`. Probes and logs: `.superpowers/sdd/sweep-refactoring-2026-12-02/` (gitignored).

Not verified: weekly full pytest; Vitest coverage threshold; live provider runs; ruff ranges other than I001 under the real tool; GitNexus re-index (invalid UTF-8); the `adversarial-reviewer` personas (skill not loadable in the reviewer).
