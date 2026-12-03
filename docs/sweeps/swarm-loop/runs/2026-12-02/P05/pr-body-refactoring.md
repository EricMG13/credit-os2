## Summary

Swarm-loop sweep P05 (owners cp3, cp3c, cp3d, cp4, cp4c, cp5, cp6), refactoring kind. Four Low rows were fixed. Each fix
left outputs byte-identical. Each started from a pin test with hand-written literals, committed before the product edit,
plus a structure test that fails before the fix and passes after it:

- **P05-R02** cp4c `_fulcrum_and_totals` and `_allocation`. Split into `_t4e7_row`, `_t4e9_row` and `_vs_first`, which
  clears PLR0912 16 > 12, PLR0915 57 > 50 and PLR0915 52 > 50. This is the money path, so mx-adversary reviewed it:
  1,026 differential cases were byte-identical, including forced invariant raises.
- **P05-R03** cp3c `submission_issues`. The per-path loop body moved to `_path_issues`, which clears PLR0912 13 > 12.
- **P05-R04** cp3d `_observation_level`. Source and text checks moved to `_source_gate` and `_text_gate`, which clears
  PLR0911 11 > 6. The ruled check order and the first-issue-only rule are kept.
- **P05-R01** cp3d: removes the unread `_Composer.terms_refs` and the dead `_normalised` re-export. The cp3c and cp4c
  members first flagged as unread are kept, because frozen register reproducers read them. The first attempt was
  reverted for that reason.

After these fixes, no PLR0911, PLR0912 or PLR0915 remains in the owned files (5 before). The ruff gate count is 45 → 40,
and the kind diff is 1,060 lines, inside the owner's 1,200-line cap (ruling 2026-12-03).

Kind stop state: Blocked (PR size). The kind stopped under the earlier 800-line cap. Every row is now final, but no
CONFIRM round has run, so the kind is not Clean. See `docs/sweeps/swarm-loop/runs/2026-12-02/P05/report.md`.

## Pre-merge checklist (unchecked; verify on the combined candidate against current main)

- [ ] Section tests on the candidate: `tests/test_cpos_launch.py`, `tests/test_cp4c_page_unit.py`, `tests/test_owner_display_precision.py`, `tests/test_cp4_legal_threshold.py`, `tests/test_cp3_ev_metric_unit.py`, `tests/test_sweep_p05_*.py`
- [ ] Consumers of cp3c, cp3d and cp4c: `tests/test_method_scripts_cp3d.py`, `tests/test_method_scripts_recovery.py`, `tests/test_credit_os_catalogue.py`, `tests/test_chart_series_review.py`
- [ ] Ruff gate on the owned files: 40 findings, and no PLR09xx on the changed functions or their new helpers
- [ ] Ledger lines from report.md written to VERIFICATION.md at merge
- [ ] Quality gate `--checks code` and `--checks imports` on the candidate
- [ ] Low follow-ups noted by reviewers: the R02 and R03 structure tests ignore ruff's return code; two R04 multi-fault pin cases stop at quote-not-found

## Gates (on 963bfa346)

| Check | Exit | Result |
|---|---|---|
| `test_cpos_launch.py` | 0 | 1140 passed, 1 skipped |
| Other section files + sweep tests | 0 | 271 passed |
| `quality_gate.py --checks code` | 0 | 0 findings |
| `--checks imports` | 0 | 0 findings |
| `--checks security` | 0 | 0 findings |
| `tests/test_repo_rules.py` | 0 | 33 passed |

Final tree fast suite (963bfa346), 6 shards: 4 failures, platform-only and also failing at BASE (root user; no IPv6); see report.md.

Not verified: gitleaks (binary absent); confidence-review, rewrite-tournament and `/sweep refactoring discover
changed-update` (skills absent in the cloud container); the mx-architect pre-merge review, `/code-review` and
`/security-review` (merge-time, coordinator); a CONFIRM round for this kind; the GitHub reuse search (not applicable: no
new code beyond helper extraction and deletions); the weekly full suite.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnDdaMQ52D2AGNU8deC
