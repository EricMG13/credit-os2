## Summary

Swarm-loop sweep P05 (owners cp3, cp3c, cp3d, cp4, cp4c, cp5, cp6), quality kind. Six Medium defects fixed, each starting
from a failing test in `tests/test_sweep_p05_*.py`:

- P05-Q12 cp4c refuses CP-1 total debt/EBITDA and CP-2G EBITDA not in run currency, MILLIONS, scale 1e6 (was composed and
  stamped as run-currency millions).
- P05-Q19 cp3d counts CP-0 third-party sources whose id contains a dot (was refusing valid observations).
- P05-Q20 cp4 Same-definition gate catches "ascribed/given/assigned thereto in the <Document>".
- P05-Q21 cp3c writes money cells and the T3D.9 trace with two places (0.425 US$ m was written "0").
- P05-Q24 cp4c T4E.3 copies CP-2A's EBITDA decline under CP-2A's stated period.
- P05-Q28 cp4c refuses two claim classes resolving to the same statement line (double-counted claim).

Kind stop state: Blocked (row budget, D-P05-02). 18 Low/Info rows deferred, 5 decisions, 2 cross-section rows; see
`docs/sweeps/swarm-loop/runs/2026-12-02/P05/register.md` and `report.md`.

## Pre-merge checklist (unchecked; verify on the combined candidate against current main)

- [ ] Section tests on the candidate: `tests/test_cpos_launch.py`, `tests/test_cp4c_page_unit.py`, `tests/test_owner_display_precision.py`, `tests/test_cp4_legal_threshold.py`, `tests/test_cp3_ev_metric_unit.py`, `tests/test_sweep_p05_*.py`
- [ ] Consumers of cp3c/cp4c output: `tests/test_chart_series_review.py`, `tests/test_cpos_register_scope.py`, `tests/test_method_scripts*.py`, `tests/test_credit_os_catalogue.py`
- [ ] Q21 display change: issuer library CP-3C pages in a browser (Impeccable), and a VERIFICATION.md fidelity entry
- [ ] Owner disposition on Q12 (refusal on a figure path), Q21 (places), Q24 (period label)
- [ ] Ledger lines from report.md written to VERIFICATION.md at merge
- [ ] Quality gate `--checks code` and `--checks imports` on the candidate

## Gates (on b4632125a)

`test_cpos_launch.py` exit 0 (1140 passed, 1 skipped); other section files + sweep tests exit 0 (239 passed);
`quality_gate.py --checks code` exit 0 (0 findings); `--checks imports` exit 0; `tests/test_repo_rules.py` exit 0.

Final tree (963bfa346; first run e949e5226): section tests, `--checks code`, `--checks imports`, `--checks security`, `tests/test_repo_rules.py` exit 0; fast suite in 6 shards: 4 failures, platform-only and also failing at BASE (root user; no IPv6); see report.md.

Not verified: gitleaks (binary absent); confidence-review, rewrite-tournament and `/sweep refactoring discover changed-update` (skills absent in the
cloud container); the mx-architect pre-merge review, `/code-review` and `/security-review` (merge-time, coordinator);
browser/Impeccable evidence for Q21; the GitHub reuse search (not applicable: no new feature); the weekly full suite.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnDdaMQ52D2AGNU8deC
