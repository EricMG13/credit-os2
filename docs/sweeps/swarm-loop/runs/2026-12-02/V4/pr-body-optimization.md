## Summary

Optimization sweep of the V4 engine modules (`src/deploy_vii/` CP-0 to CP-6, business context), run on the final refactored tree with one finder measuring at a time. Four find rounds covered the test critical path, offline latency, memory and deterministic work counts. Stop state: Blocked (round cap). There were 2 valid rows: 1 fixed, 1 cross-section. 7 candidates were rejected on threshold or score. Full record: `docs/sweeps/swarm-loop/runs/2026-12-02/V4/report.md`.

Fixed:
- V4-O-01 (`0274ab2ef`): the phrase screens (`business_context.screen_texts`, cp4 `_visible`) now evaluate the invisible-character predicate once per distinct character, through a `lru_cache(maxsize=4096)` pure predicate. The output is identical: 0 mismatches over 67,058 characters.
  - `is_blank` calls per 512-char text: 872 down to 29.
  - cp4 `_threshold_issues`: 1.88 ms down to 1.01 ms (-46.5%).
  - `screen_texts`: 0.233 ms down to 0.054 ms (-76.7%).
  - All timings: K=5 after a warm-up, gains beyond 2 x IQR.
  - Guard test (call counts only, no wall-clock): `tests/test_sweep_v4_screen_work.py`.

Cross-section: V4-O-02. `cp1_registers` recomputes identical non-owned inputs: `narrative_inputs` 4 times and `kernel_registers` 9 times per call.

## Checklist

- [ ] V4-O-02 sent to the owners of `narrative.py`, `canonical_*.py`, `financial_adapter.py` and the `live/submission.py` callers
- [ ] Timing of V4-O-01 confirmed on a real issuer's covenant text
- [ ] Future tests that patch `prose.is_blank` call `cache_clear()` on the two cached predicates (review Low)
- [ ] Final-tree checks recorded in report.md pass on the merge candidate

## Gates (tree `0274ab2ef`)

| Command | Exit |
| --- | --- |
| section tests, batch 1 (608 passed) | 0 |
| section tests, `tests/test_cpos_launch.py` (1140 passed, 1 skipped) | 0 |
| `tools/quality_gate.py --checks code --base 930f567` | 0 |
| `tools/quality_gate.py --checks imports` | 0 |

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update` and the pre-merge review (`mx-architect`) were not run. The GitHub reuse search was skipped, because this is a change inside existing code. Timings come from one container on synthetic or fixture inputs, with no real issuer text and no live run.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRn9hxB22YeorT7t5XMN
