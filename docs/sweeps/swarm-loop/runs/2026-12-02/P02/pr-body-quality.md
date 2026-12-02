## Summary

Swarm-loop sweep, section P02-owners-cp1, kind quality (stopped at the round cap). Three Medium defects fixed in the CP-1 owner modules,
each starting from a failing test:

- **Q-01** `cpos_cp1_check._adds_up`: CP-1 statement identities (balance sheet, cash walk) now convert rows whose Unit is USD thousands
  to millions before summing (ruling 2026-11-13 "Own currency"); same-unit statements are unchanged byte for byte.
- **Q-12** `cp1c._basis`, `cp1d._states_basis`: a peer or bridge Basis line that also states another scale or currency is refused
  (fail closed allowlist: empty, `ifrs`, `net`, `peers`, `unaudited`).
- **Q-16a** `cpos_forecast._stated_block`, `coverage_periods`: a forecast inputs block that repeats a JSON key is refused on every path
  (previously only when `forecast_lines` was present; published DOWNSIDE EBITDA depended on key order).

Records: `docs/sweeps/swarm-loop/runs/2026-12-02/P02/` (register, rounds, report, answer key, probes).

## Checklist

- [ ] Section tests, extended net and `tests/test_cpos_launch.py` green on the combined candidate against current `main`
- [ ] Probes for Q-01, Q-12, Q-16a exit 0; other probes unchanged (exit 1)
- [ ] `tools/quality_gate.py --checks code` and `--checks imports` 0 findings on the candidate
- [ ] Owner accepts the Q-12 fail-closed Basis allowlist (lines with `; LTM`, `; IFRS 16`, `; consolidated` now refused)
- [ ] Owner decisions Q-05, Q-13, Q-14 recorded (not changed here)
- [ ] Cross-section rows Q-03 (cp2g), Q-16b (deploy_vii schema), Q-17 (peer_basis) routed to their sections
- [ ] Ledger lines added to VERIFICATION.md at merge:
  - Q-01 agent=mx-feature fix-rounds=1 gates-first-pass=y
  - Q-12 agent=mx-feature fix-rounds=3 gates-first-pass=y
  - Q-16a agent=mx-feature fix-rounds=2 gates-first-pass=y

## Gates (at 5ea746b55)

| Check | Result | Exit |
|---|---|---|
| section + `tests/test_sweep_p02_*.py` | 967 passed | 0 |
| importers B | 321 passed | 0 |
| extended net | 697 passed | 0 |
| `tests/test_cpos_launch.py` | 1140 passed, 1 skipped | 0 |
| quality gate code / imports | 0 / 0 findings | 0 / 0 |

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update`, the mx-architect pre-merge review,
`/code-review` and `/security-review` (skills not available in this cloud section session); the six-shard fast suite (run once on the final
tree, see report); browser/Impeccable (no analyst-visible layout change); slow and live tests; retained live payloads.
