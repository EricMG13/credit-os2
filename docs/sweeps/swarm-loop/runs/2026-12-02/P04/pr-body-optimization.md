# P04 sweep: optimization (CP-8 analyst-text guard)

## Summary

The optimization pass of the P04 swarm sweep ran on the final refactored tree. Each round had one finder measuring at a time, and each measurement used a warm-up plus K=5 fresh processes. Two changes passed the CONTRACT §5 floors and score. Both are exactly equivalent rewrites of the CP-8 prohibited-conclusion guard, `_Checker._text`.

**The kind ended Clean:** the second confirm round found no new valid candidate and no regression.

Changes, all in `src/deploy_workflow/owners/cp8.py`:
- **G39:** `_without_cf` tests `is_blank` once per distinct character and strips with `str.translate`. Before, it tested every character.
  - On a 5,448-character fixture paragraph, `is_blank` calls dropped from 950,900 to 10,900.
- **G40:** `_text` reads a text once when it holds no invisible character, because the two joins are identical then. It also searches the raw text first.
  - Combined with G39, the long-text check went from about 4,627 us to 1,435 us (-69%).
  - `is_blank` calls dropped to 5,500.

Neither change alters a message, an issue, its order, or a public entry point.

Guard tests use work counts only, with no wall-clock assertion:
- `tests/test_sweep_p04_cp8_without_cf_work.py`
- `tests/test_sweep_p04_cp8_text_single_reading.py`

Rejected candidates:
- `cp2g._exact` with a prebuilt Context: score 1.8. It canonicalises every published CP-2G figure.
- `Val` slots: score 0.6.
- An `isnumeric` map swap: about 5%, below the floor.

The test critical path spends under 1% of its time in OWNED code. Its hotspots (`cpos_forecast`, `cpos_periods`, launcher and handoff) are listed as cross-section items in `docs/sweeps/swarm-loop/runs/2026-12-02/P04/report.md`.

## Checklist (unchecked; from the diff)

- [ ] `_Checker._text` returns the same issue list for every input as the base. The 1,000-input differentials and the full U+0000..U+10FFFF sweep in the reviews show 0 mismatches.
- [ ] Each prohibited conclusion is still caught when split by an invisible character, under both joins: the empty join and the space join.
- [ ] Text with no invisible character makes exactly one `normalise` call per `_text` (`tests/test_sweep_p04_cp8_text_single_reading.py`).
- [ ] `_without_cf` calls `is_blank` once per distinct non-space character (`tests/test_sweep_p04_cp8_without_cf_work.py`).
- [ ] Public entry points are unchanged: `cp8.DecisionLedgerSubmission`, `RULES`, `ENTRY_VALIDATOR`, `probe`, `submit`.
- [ ] The CP-2G harness, memory and section batch timings have not regressed against the baseline (see report.md).

## Gates

| Gate | Exit | Result |
|---|---|---|
| Section, sweep and CP-module tests | 0 | 708 passed |
| `tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings (17 files, 1,402 lines) |
| Kind size (excluding the RUN folder) | 0 | 120 / 800 |

The final-tree checks are in `report.md`.

Not verified:
- confidence-review, rewrite-tournament, `/sweep optimization discover changed-update`, the pre-merge review (mx-architect), `/security-review` and `/code-review` were not run by this section controller.
  - The CP-8 checker is a trust boundary. mx-adversary ran in place of `/security-review` and found no High or Medium.
- No browser or Chrome DevTools measurement was taken: P04 owns no rendered surface.
- CP-2H and CP-8 end-to-end latency were not measured: no retained full submission fixture exists.
- All timings come from one shared cloud host.
